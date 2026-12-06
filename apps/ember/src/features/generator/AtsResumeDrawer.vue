<script setup lang="ts">
/** The "ATS resume" tool: fill the form (or paste a resume to fill it), then render a DOCX or PDF
 * through `tool_gen_atsResume`. The draft stays in this drawer until it closes; nothing is stored. */
import { computed, nextTick, ref, useId, watch } from "vue";
import { ActionMessage, CopyButton, PanelHelp, RecordDrawer } from "@citadel/ui";
import { apiRequest } from "../../api/http";
import { toBase64 } from "../../api/files/AttachmentsClient";
import { McpServerClient } from "../../api/tools/McpServerClient";
import DownloadCards from "../../components/content/DownloadCards.vue";
import ResumeForm from "../../components/resume/ResumeForm.vue";
import ResumeFormats from "../../components/resume/ResumeFormats.vue";
import { emptyResume, hasContent, toToolArguments, type ResumeData, type ResumeFormat } from "../../components/resume/resumeData";
import { downloadMarkersOf, parseDownloads } from "../../utils/content/downloads";
import { errorMessage } from "../../utils/errors";

const emit = defineEmits<{ close: [] }>();

const MAX_RESUME_BYTES = 5 * 1024 * 1024;
const server = new McpServerClient();
const formId = useId();
const form = ref<HTMLFormElement>();
const outputHeading = ref<HTMLHeadingElement>();
const resume = ref<ResumeData>(emptyResume());
const formats = ref<ResumeFormat[]>(["docx"]);
const font = ref("Calibri");
const pasteText = ref("");
const importSource = ref<"file" | "text">();
const filling = computed(() => importSource.value !== undefined);
const dragOver = ref(false);
const fileInput = ref<HTMLInputElement | null>(null);
const fillNotice = ref("");
const fillError = ref("");
const busy = ref(false);
const error = ref("");
const downloads = ref<string[]>([]);
const resultText = ref("");
const resultMessage = ref("");
let run = 0;

watch([resume, formats, font], () => {
  // A new render makes the old links stale; downloads expire like other Armory downloads.
  downloads.value = [];
  resultText.value = resultMessage.value = "";
  error.value = "";
}, { deep: true });

const blocked = computed(() => !hasContent(resume.value)
  ? "Enter a name and one more detail to render a resume."
  : "");

const parseCards = computed(() => parseDownloads(downloads.value.join(" ")).downloads);
const hasOutput = computed(() => !!(error.value || downloads.value.length || resultText.value || resultMessage.value));
const pendingLabel = computed(() => {
  if (importSource.value === "file") return "Processing resume file…";
  if (importSource.value === "text") return "Processing resume text…";
  return busy.value ? "Creating resume…" : "";
});

function revealField(field: EventTarget | null): void {
  if (!(field instanceof HTMLElement)) return;
  const section = field.closest("details");
  if (section) section.open = true;
}

/** Asks the resume-writer agent to fill the form from pasted text or an attached PDF/DOCX/text file. */
async function fill(source: "file" | "text", body: () => Promise<Record<string, string>>): Promise<void> {
  if (filling.value || busy.value) return;
  const mine = ++run;
  importSource.value = source;
  fillError.value = fillNotice.value = "";
  try {
    const answer = await apiRequest<{ resume: ResumeData; truncated: boolean }>("POST", "/api/jobs/resume/structure", await body());
    if (mine === run) {
      resume.value = { ...emptyResume(), ...answer.resume };
      fillNotice.value = answer.truncated ? "Only the first part of the text fit; check the end of the resume." : "Form filled. Check every field.";
    }
  } catch (err) {
    if (mine === run) fillError.value = errorMessage(err);
  } finally {
    if (mine === run) importSource.value = undefined;
  }
  if (mine === run && fillNotice.value) {
    await nextTick();
    const name = form.value?.querySelector<HTMLInputElement>('input[autocomplete="name"]');
    if (name) {
      revealField(name);
      name.focus();
    }
  }
}

function fillFromPaste(): void {
  const text = pasteText.value.trim();
  if (text) void fill("text", async () => ({ text }));
  else fillError.value = "Paste your resume text first.";
}

function importFiles(files: FileList | null | undefined): void {
  if (!files?.length || filling.value || busy.value) return;
  fillNotice.value = "";
  const file = files[0]!;
  if (files.length !== 1) fillError.value = "Drop one resume file at a time.";
  else if (!/\.(pdf|docx|txt)$/i.test(file.name)) fillError.value = "Choose a PDF, DOCX, or TXT file.";
  else if (file.size > MAX_RESUME_BYTES) fillError.value = "Choose a resume file no larger than 5 MB.";
  else if (!file.size) fillError.value = "This file is empty. Choose a resume file with content.";
  else void fill("file", async () => ({ filename: file.name, data: await toBase64(file) }));
}

function pickFile(event: Event): void {
  const input = event.target as HTMLInputElement;
  importFiles(input.files);
  input.value = "";
}

function dragFileOver(event: DragEvent): void {
  const transfer = event.dataTransfer;
  if (!transfer?.types.includes("Files")) return;
  event.preventDefault();
  dragOver.value = !filling.value && !busy.value;
  transfer.dropEffect = dragOver.value ? "copy" : "none";
}

function dragFileLeave(event: DragEvent): void {
  const target = event.currentTarget as HTMLElement;
  if (!(event.relatedTarget instanceof Node) || !target.contains(event.relatedTarget)) dragOver.value = false;
}

function dropFile(event: DragEvent): void {
  const transfer = event.dataTransfer;
  if (!transfer?.types.includes("Files")) return;
  event.preventDefault();
  dragOver.value = false;
  if (busy.value || filling.value) return;
  (event.currentTarget as HTMLDetailsElement).open = true;
  importFiles(transfer.files);
}

async function generate(): Promise<void> {
  if (busy.value || filling.value || blocked.value) return;
  const mine = ++run;
  busy.value = true;
  error.value = "";
  try {
    const outcome = await server.runTool("tool_gen_atsResume", toToolArguments(resume.value, formats.value, font.value));
    if (mine === run) {
      if (outcome.isError || !outcome.structured) {
        error.value = outcome.text || "The generator returned no resume.";
      } else {
        const data = outcome.structured;
        const markers = Array.isArray(data.download_markers) ? data.download_markers : [];
        downloads.value = downloadMarkersOf(JSON.stringify({ download_markers: markers }));
        resultText.value = typeof data.text === "string" ? data.text : "";
        resultMessage.value = typeof data.message === "string" ? data.message : "";
      }
    }
  } catch (err) {
    if (mine === run) error.value = errorMessage(err);
  } finally {
    if (mine === run) busy.value = false;
  }
  if (mine === run) {
    await nextTick();
    outputHeading.value?.focus();
  }
}
</script>

<template>
  <RecordDrawer open title="ATS resume" :busy="busy || filling"
    :note="pendingLabel || blocked || (formats.length === 1 ? '1 format selected' : formats.length + ' formats selected')"
    @close="emit('close')">
    <template #help>
      <PanelHelp title="ATS resume">Enter your details or import a resume. The generator uses a single column, standard headings, and a standard font for applicant tracking systems.</PanelHelp>
    </template>

    <form :id="formId" ref="form" class="ats-form" @submit.prevent="generate" @invalid.capture="revealField($event.target)">
      <p class="ats-meta">Single-column layout with standard headings.</p>
      <fieldset class="ats-workspace" :disabled="busy || filling">
        <details class="ats-import" :class="{ 'drag-over': dragOver }"
          @dragover="dragFileOver" @dragleave="dragFileLeave" @drop="dropFile">
          <summary class="record-disclosure"><span>Import existing resume</span><span class="record-disclosure-hint">PDF, DOCX or TXT</span></summary>
          <div class="ats-import-body">
            <div class="ats-import-actions">
              <button type="button" class="chip" :aria-busy="importSource === 'file'" :aria-describedby="formId + '-drop-help'" @click="fileInput?.click()">Attach file</button>
              <p :id="formId + '-drop-help'" class="ats-meta">Drop one resume file here, up to 5 MB.</p>
            </div>
            <p class="ats-meta">Import replaces current details. Review them before generating.</p>
            <input ref="fileInput" type="file" accept=".pdf,.docx,.txt" hidden aria-label="Resume file" @change="pickFile" />
            <label class="admin-editor ats-paste-field">Or paste resume text
              <textarea v-model="pasteText" rows="3" maxlength="30000"></textarea>
            </label>
            <button type="button" class="chip ats-fill" :aria-busy="importSource === 'text'" :disabled="!pasteText.trim()" @click="fillFromPaste">Fill the form</button>
          </div>
        </details>
        <ActionMessage v-if="fillError && !filling" class="ats-import-status" kind="warning" :text="fillError" />
        <ActionMessage v-else-if="fillNotice && !filling" class="ats-import-status" kind="ok" :text="fillNotice" />

        <section class="ats-details" aria-label="Resume details">
          <h4>Resume details</h4>
          <ResumeForm v-model="resume" collapsible />
        </section>
        <section class="ats-export" aria-label="Export formats">
          <ResumeFormats v-model="formats" />
        </section>
      </fieldset>

      <section v-if="hasOutput" class="ats-output" :aria-labelledby="formId + '-result'">
        <h4 :id="formId + '-result'" ref="outputHeading" tabindex="-1">{{ error ? "Generation error" : "Resume ready" }}</h4>
        <ActionMessage v-if="error" kind="error" :text="error" />
        <p v-if="resultMessage" class="ats-meta">{{ resultMessage }}</p>
        <DownloadCards v-if="downloads.length" :downloads="parseCards" />
        <details v-if="resultText" class="ats-text">
          <summary class="record-disclosure"><span>Plain text</span></summary>
          <div class="ats-text-body">
            <CopyButton :text="resultText" label="Copy resume text" />
            <pre class="ats-plain">{{ resultText }}</pre>
          </div>
        </details>
      </section>
    </form>

    <template #footer>
      <progress v-if="pendingLabel" class="ats-progress" :aria-label="pendingLabel"></progress>
      <button type="submit" :form="formId" class="pill-btn primary ats-generate" :aria-busy="busy" :disabled="busy || filling || !!blocked">Generate resume</button>
    </template>
  </RecordDrawer>
</template>

<style scoped>
.ats-form { display: grid; gap: 14px; min-width: 0; max-width: 820px; margin-inline: auto; container-type: inline-size; }
.ats-workspace { display: grid; align-items: start; gap: 12px 16px; min-width: 0; margin: 0; padding: 0; border: 0; }
.ats-import, .ats-import-status { grid-column: 1 / -1; }
.ats-import, .ats-details, .ats-export, .ats-output { min-width: 0; border: 1px solid var(--border); border-radius: var(--radius-lg); }
.ats-meta { margin: 0; color: var(--muted); font-size: .85em; }
.ats-import-body { display: grid; gap: 12px; padding: 4px 12px 12px; }
.ats-import-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 8px; border: 1px dashed var(--border); border-radius: var(--radius-md); }
.ats-import.drag-over, .drag-over .ats-import-actions { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 8%, var(--bg)); }
.ats-import-actions .ats-meta { flex: 1 1 180px; }
.ats-import-body .chip { min-height: 44px; }
.ats-fill { justify-self: end; }
.ats-paste-field { gap: 6px; max-width: none; font-size: .85em; }
.ats-paste-field textarea { min-width: 0; width: 100%; resize: vertical; scrollbar-gutter: stable; }
.ats-details h4 { margin: 0; padding: 10px 12px; font-size: .95rem; }
.ats-export, .ats-output { padding: 12px; background: var(--surface); }
.ats-export :deep(.r-formats) { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px 10px; }
.ats-export :deep(.toggle) { min-height: 44px; }
.ats-output { display: grid; gap: 8px; }
.ats-output h4 { margin: 0; font-size: .95rem; }
.ats-text { border-top: 1px solid var(--border); }
.ats-text summary { margin-inline: -8px; padding-inline: 8px; }
.ats-text-body { display: grid; gap: 8px; justify-items: start; }
.ats-plain { width: 100%; margin: 0; font-size: .85em; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; background: var(--code-bg); padding: 12px; border-radius: var(--radius-md); }
.ats-generate { min-height: 44px; }
.ats-progress { order: -1; flex: 0 0 100%; min-width: 0; block-size: 8px; accent-color: var(--accent); }
@container (min-width: 550px) {
  .ats-workspace { grid-template-columns: minmax(0, 1fr) minmax(175px, .52fr); }
  .ats-export :deep(.r-formats) { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 767px) {
  .ats-paste-field textarea { font-size: max(1em, 16px); }
}
</style>

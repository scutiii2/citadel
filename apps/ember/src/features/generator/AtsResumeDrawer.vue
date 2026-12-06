<script setup lang="ts">
/** The "ATS resume" tool: fill the form (or paste a resume to fill it), then render a DOCX or PDF
 * through `tool_gen_atsResume`. The draft stays in this drawer until it closes; nothing is stored. */
import { computed, ref, watch } from "vue";
import { ActionMessage, CopyButton, PanelHelp, RecordDrawer } from "@citadel/ui";
import { apiRequest } from "../../api/http";
import { toBase64 } from "../../api/files/AttachmentsClient";
import { McpServerClient } from "../../api/tools/McpServerClient";
import DownloadCards from "../../components/content/DownloadCards.vue";
import ResumeForm from "../../components/resume/ResumeForm.vue";
import ResumeFormats from "../../components/resume/ResumeFormats.vue";
import { emptyResume, hasContent, toToolArguments, type ResumeData, type ResumeFormat } from "../../components/resume/resumeData";
import { downloadMarkersOf } from "../../utils/content/downloads";
import { errorMessage } from "../../utils/errors";

const emit = defineEmits<{ close: [] }>();

const server = new McpServerClient();
const resume = ref<ResumeData>(emptyResume());
const formats = ref<ResumeFormat[]>(["docx"]);
const font = ref("Calibri");
const pasteText = ref("");
const filling = ref(false);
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
}, { deep: true });

const blocked = computed(() => !hasContent(resume.value)
  ? "Enter a name and one more detail to render a resume."
  : "");

const parseCards = computed(() => downloads.value.flatMap((marker) => {
  const m = marker.match(/\[\[DOWNLOAD filename="([^"]+)" bytes="(\d+)" url="([^"]+)"(?: label="([^"]+)")?(?: expires="(\d+)")?\]\]/);
  if (!m) return [];
  return [{ filename: m[1], bytes: Number(m[2]), href: m[3].startsWith("/api/") ? m[3] : null, label: m[4] || "RESUME", expiresAt: m[5] ? Number(m[5]) : undefined }];
}));

/** Asks the resume-writer agent to fill the form from pasted text or an attached PDF/DOCX/text file. */
async function fill(body: () => Promise<Record<string, string>>): Promise<void> {
  if (filling.value || busy.value) return;
  const mine = ++run;
  filling.value = true;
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
    if (mine === run) filling.value = false;
  }
}

function fillFromPaste(): void {
  const text = pasteText.value.trim();
  if (text) void fill(async () => ({ text }));
  else fillError.value = "Paste your resume text first.";
}

function fillFromFile(event: Event): void {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (file) void fill(async () => ({ filename: file.name, data: await toBase64(file) }));
}

async function generate(): Promise<void> {
  if (busy.value || blocked.value) return;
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
}
</script>

<template>
  <RecordDrawer open title="ATS resume" :busy="busy || filling" :note="blocked" @close="emit('close')">
    <template #help>
      <PanelHelp title="ATS resume">Fill the form, then render resume files (DOCX, PDF, Markdown, HTML; tick the ones you want) that applicant tracking systems read reliably: one column, standard headings, standard fonts.</PanelHelp>
    </template>

    <form id="ats-resume-form" class="ats-form" @submit.prevent="generate">
      <ResumeForm v-model="resume" />
      <ResumeFormats v-model="formats" />

      <section class="ats-output" aria-label="Result">
        <p v-if="resultMessage" class="ats-meta">{{ resultMessage }}</p>
        <ActionMessage v-if="error" kind="error" :text="error" />
        <DownloadCards v-if="downloads.length" :downloads="parseCards" />
        <div v-if="resultText" class="ats-text">
          <div class="ats-text-head">
            <h4>Resume text</h4>
            <CopyButton :text="resultText" label="Copy resume text" />
          </div>
          <pre class="ats-plain">{{ resultText }}</pre>
        </div>
        <p v-if="!downloads.length && !error && !resultText" class="ats-meta">Your download and the plain text appear here after Generate.</p>
      </section>

      <section class="ats-paste" aria-label="Fill from an existing resume">
        <h3>Fill from an existing resume</h3>
        <p class="ats-meta">Attach a PDF, DOCX or text file, or paste its text; a model turns it into the form. Check every field afterwards.</p>
        <button type="button" class="pill-btn" :aria-busy="filling" :disabled="filling || busy" @click="fileInput?.click()">Attach PDF, DOCX or text</button>
        <input ref="fileInput" type="file" accept=".pdf,.docx,.txt" hidden aria-label="Resume file" @change="fillFromFile" />
        <label class="r-field">Resume text
          <textarea v-model="pasteText" rows="4" maxlength="30000" placeholder="Paste your current resume here."></textarea>
        </label>
        <button type="button" class="pill-btn" :aria-busy="filling" :disabled="filling || busy || !pasteText.trim()" @click="fillFromPaste">Fill the form</button>
        <ActionMessage v-if="fillError && !filling" kind="warning" :text="fillError" />
        <ActionMessage v-else-if="fillNotice && !filling" kind="ok" :text="fillNotice" />
      </section>
    </form>

    <template #footer>
      <button type="submit" form="ats-resume-form" class="pill-btn primary" :aria-busy="busy" :disabled="busy || !!blocked" autofocus>Generate resume</button>
    </template>
  </RecordDrawer>
</template>

<style scoped>
.ats-form { display: grid; gap: 18px; min-width: 0; }
.ats-output { padding: 12px 0; border-top: 1px solid var(--border); }
.ats-meta { margin: 0 0 8px; color: var(--muted); font-size: .85em; }
.ats-text { padding: 8px 0; border-top: 1px solid var(--border); }
.ats-text-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
.ats-plain { margin: 0; font-size: .8em; line-height: 1.6; white-space: pre-wrap; background: var(--code-bg); padding: 12px; border-radius: var(--radius-md); overflow-x: auto; scrollbar-gutter: stable; }
.ats-paste :deep(textarea) { min-height: 88px; }
@media (max-width: 767px) {
  .ats-text-head { flex-direction: column; align-items: flex-start; gap: 4px; }
  .ats-plain { font-size: .75rem; padding: 8px; }
}
</style>
<script setup lang="ts">
/** The "ATS resume" tool: import a file or text, or fill the form layer by layer, then render the chosen
 * formats through `tool_gen_atsResume`. The draft stays in this drawer until it closes; nothing is stored. */
import { computed, ref, useId, useTemplateRef, watch } from "vue";
import { ConfirmModal, PanelHelp, RecordDrawer, ToggleSwitch } from "@citadel/ui";
import { apiRequest } from "../../api/http";
import { toBase64 } from "../../api/files/AttachmentsClient";
import { McpServerClient } from "../../api/tools/McpServerClient";
import ResumeForm, { type ResumeSection } from "../../components/resume/ResumeForm.vue";
import ResumeFormats from "../../components/resume/ResumeFormats.vue";
import { emptyResume, hasContent, toToolArguments, type ResumeData, type ResumeFormat } from "../../components/resume/resumeData";
import { useAuthStore } from "../../stores/auth";
import { downloadMarkersOf, parseDownloads, type DownloadCard } from "../../utils/content/downloads";
import { errorMessage } from "../../utils/errors";
import { downloadAll } from "./downloadAll";
import ResumeViewer from "./ResumeViewer.vue";
import ResumeSheet from "./ResumeSheet.vue";
import { useResumeFill } from "./useResumeFill";
import { useWaitStages, type Waiting } from "./useWaitStages";
import { useResumeImprove } from "./useResumeImprove";
import ResumeReview from "./ResumeReview.vue";
import "./panel.css";

/** `skip` is the one "Skip animation" setting of all generators; the page owns it. */
const props = defineProps<{ skip?: boolean }>();
const emit = defineEmits<{ close: []; skip: [event: Event] }>();

type Step = "import" | ResumeSection;
const STEPS: { id: Step; label: string }[] = [
  { id: "import", label: "Import" },
  { id: "contact", label: "Contact" },
  { id: "experience", label: "Work" },
  { id: "education", label: "Education" },
  { id: "more", label: "Finish" },
];
const MAX_RESUME_BYTES = 5 * 1024 * 1024;
const FONT = "Calibri";

const server = new McpServerClient();
const auth = useAuthStore();
const formId = useId();
const panel = useTemplateRef<HTMLDivElement>("panel");
const fileInput = useTemplateRef<HTMLInputElement>("fileInput");

const resume = ref<ResumeData>(emptyResume());
const formats = ref<ResumeFormat[]>(["docx"]);
const current = ref<Step>("import");
const backwards = ref(false);
const pasteText = ref("");
/** The file whose details are in the form; empty until an import succeeds. */
const fileName = ref("");
/** That file itself, for the full-screen preview; unset for pasted text. */
const attached = ref<File>();
/** The file being read right now, so the preview can show it while it waits. */
const incoming = ref<File>();
const reading = ref(false);
const busy = ref(false);
const sealed = ref(false);
const notice = ref("");
const error = ref("");
const downloads = ref<DownloadCard[]>([]);
/** The PDF the full-screen preview shows. It is only offered for download when PDF is ticked. */
const preview = ref<DownloadCard>();
const over = ref<"hero" | "panel">();
const asking = ref<"regenerate" | "replace" | "improve">();
/** The import waiting for a yes, because another file's details are in the form. */
const replacement = ref<{ name: string; start: () => void }>();
let run = 0;

const at = computed(() => STEPS.findIndex(item => item.id === current.value));
const last = computed(() => at.value === STEPS.length - 1);

function go(id: Step): void {
  backwards.value = STEPS.findIndex(item => item.id === id) < at.value;
  current.value = id;
}
const move = (by: 1 | -1): void => go(STEPS[at.value + by]!.id);

const { typing, pour } = useResumeFill(resume, panel, go, () => !!props.skip);
const importing = computed(() => reading.value || typing.value);
const improve = useResumeImprove(resume);
const { proposed, reviewing, chosen, previous, changes } = improve;
const working = computed(() => importing.value || busy.value || improve.improving.value);
const ready = computed(() => hasContent(resume.value));
const done = computed(() => downloads.value.length > 0);
const waiting = computed<Waiting | undefined>(() => (reading.value ? "reading" : improve.improving.value ? "improving" : busy.value ? "writing" : undefined));
const stage = useWaitStages(() => waiting.value);
const formatNames = computed(() => formats.value.map(format => format.toUpperCase()).join(", "));

/** True when at least one field the improver may change has text. */
const canImprove = computed(() => {
  const r = resume.value;
  return r.summary.trim() !== ''
    || r.experience.some(job => job.bullets.some(bullet => bullet.trim()))
    || r.education.some(school => school.details.trim())
    || r.projects.some(project => project.description.trim() || project.bullets.some(bullet => bullet.trim()));
});

const headline = computed(() => {
  if (reading.value) return "Reading your resume…";
  if (typing.value) return `Filling ${STEPS[at.value]!.label}…`;
  if (busy.value) return "Writing your resume…";
  if (improve.improving.value) return "Improving your resume…";
  if (reviewing.value) return `${changes.value.length} suggested changes`;
  if (done.value) return "Resume ready";
  return ready.value ? "Press here to generate." : "Press here to import a resume.";
});
const hint = computed(() => {
  if (reviewing.value) return "Switch off any change you do not want.";
  if (stage.value) return stage.value;
  if (improve.empty.value) return "Nothing to improve found.";
  if (notice.value) return notice.value;
  if (done.value) return `${formatNames.value} ready to download.`;
  if (fileName.value) return ready.value ? `${fileName.value}. Drop a new file to replace it.` : "Enter a name and one more detail.";
  return ready.value ? resume.value.name : "PDF, DOCX or TXT. Or enter a name and one more detail.";
});

// A change makes the old files stale.
watch([resume, formats], () => {
  downloads.value = [];
  preview.value = undefined;
  notice.value = error.value = "";
}, { deep: true });

/** Asks the resume-writer to read pasted text or a file, then fills the form with what it found. */
async function fill(file: File | undefined, body: () => Promise<Record<string, string>>): Promise<void> {
  if (working.value) return;
  const mine = ++run;
  reading.value = true;
  incoming.value = file;
  improve.reset();
  error.value = notice.value = "";
  try {
    const data = await body();
    const answer = await apiRequest<{ resume: ResumeData; truncated: boolean }>("POST", "/api/jobs/resume/structure", data);
    if (mine !== run) return;
    reading.value = false;
    incoming.value = undefined;
    attached.value = file;
    fileName.value = file?.name ?? "";
    if (!(await pour({ ...emptyResume(), ...answer.resume }))) return;
    go("contact");
    asking.value = "improve";
    notice.value = answer.truncated ? "Only the first part of the text fit; check the end of the resume." : "Form filled. Check every field.";
  } catch (err) {
    if (mine === run) error.value = errorMessage(err);
  } finally {
    if (mine === run) {
      reading.value = false;
      incoming.value = undefined;
    }
  }
}

/** Starts an import, after a yes when it would replace a file that was already processed. */
function replacing(name: string, start: () => void): void {
  if (!fileName.value) return start();
  replacement.value = { name, start };
  asking.value = "replace";
}

function importFiles(files: FileList | File[] | null | undefined): void {
  if (!files?.length || working.value) return;
  const file = files[0]!;
  notice.value = "";
  if (files.length !== 1) error.value = "Drop one resume file at a time.";
  else if (!/\.(pdf|docx|txt)$/i.test(file.name)) error.value = "Choose a PDF, DOCX, or TXT file.";
  else if (file.size > MAX_RESUME_BYTES) error.value = "Choose a resume file no larger than 5 MB.";
  else if (!file.size) error.value = "This file is empty. Choose a resume file with content.";
  else replacing(file.name, () => void fill(file, async () => ({ filename: file.name, data: await toBase64(file) })));
}

function fillFromPaste(): void {
  const text = pasteText.value.trim();
  if (text) replacing("the pasted text", () => void fill(undefined, async () => ({ text })));
}

function pickFile(event: Event): void {
  const input = event.target as HTMLInputElement;
  importFiles(input.files);
  input.value = "";
}

function dragFile(event: DragEvent, zone: "hero" | "panel"): void {
  const transfer = event.dataTransfer;
  if (!transfer?.types.includes("Files")) return;
  event.preventDefault();
  over.value = working.value ? undefined : zone;
  transfer.dropEffect = over.value ? "copy" : "none";
}

function leaveFile(event: DragEvent): void {
  const zone = event.currentTarget as HTMLElement;
  if (!(event.relatedTarget instanceof Node) || !zone.contains(event.relatedTarget)) over.value = undefined;
}

function dropFile(event: DragEvent): void {
  if (!event.dataTransfer?.types.includes("Files")) return;
  event.preventDefault();
  over.value = undefined;
  importFiles(event.dataTransfer.files);
}

/** Runs the generator once; no cards means it did not make the files. */
async function render(wanted: ResumeFormat[]): Promise<{ cards: DownloadCard[]; failure: string }> {
  const outcome = await server.runTool("tool_gen_atsResume", toToolArguments(resume.value, wanted, FONT));
  const markers = outcome.structured?.download_markers;
  const cards = parseDownloads(downloadMarkersOf(JSON.stringify({ download_markers: markers })).join(" ")).downloads;
  if (!outcome.isError && cards.length) return { cards, failure: "" };
  return { cards: [], failure: (outcome.isError && outcome.text) || "The generator returned no resume." };
}

async function generate(): Promise<void> {
  if (working.value || !ready.value) return;
  const mine = ++run;
  busy.value = true;
  sealed.value = false;
  error.value = notice.value = "";
  try {
    const ticked = [...formats.value];
    const extra = !ticked.includes("pdf");
    let { cards, failure } = await render(extra ? [...ticked, "pdf"] : ticked);
    // A PDF refuses some letters. Then the ticked files are still made, without a PDF to preview.
    if (failure && extra && mine === run) ({ cards, failure } = await render(ticked));
    if (mine !== run) return;
    if (failure) {
      error.value = failure;
    } else {
      const isPdf = (card: DownloadCard): boolean => /\.pdf$/i.test(card.filename);
      preview.value = cards.find(isPdf);
      downloads.value = extra ? cards.filter(card => !isPdf(card)) : cards;
      sealed.value = !props.skip;
    }
  } catch (err) {
    if (mine === run) error.value = errorMessage(err);
  } finally {
    if (mine === run) busy.value = false;
  }
}

/** A resume that is already made is only made again after a yes. */
function requestGenerate(): void {
  if (working.value || reviewing.value || !ready.value) return;
  if (done.value) asking.value = "regenerate";
  else void generate();
}

function improveResume(): void {
  if (working.value || !canImprove.value) return;
  error.value = notice.value = "";
  void improve.improve(resume.value);
}

function confirmAsked(): void {
  const asked = asking.value;
  asking.value = undefined;
  if (asked === "improve") improveResume();
  else if (asked === "replace") replacement.value?.start();
  else if (asked === "regenerate") void generate();
}

async function download(): Promise<void> {
  error.value = notice.value = "";
  if (!auth.hasPermission("files.download")) error.value = "You do not have permission to download files.";
  else error.value = await downloadAll(downloads.value);
}

/** A press on a free part of the box: generate, or import while there is nothing to generate. */
function pressBox(event: Event): void {
  if (working.value || (event.target as Element).closest("button, a, [data-value]")) return;
  if (ready.value) requestGenerate();
  else fileInput.value?.click();
}
</script>

<template>
  <RecordDrawer card start-full open title="ATS resume" :busy="working" @close="emit('close')">
    <template #help>
      <PanelHelp title="ATS resume">Enter your details or import a resume. The generator uses a single column, standard headings, and a standard font for applicant tracking systems.</PanelHelp>
    </template>

    <!-- A file dropped beside a drop area must not replace the app with the file. -->
    <div class="gen-wrap" @dragover.prevent @drop.prevent>
      <div class="gen ats">
        <section
          class="gen-hero ats-hero" :class="{ pressable: !working, sealed }" aria-label="Resume"
          @click="pressBox" @dragover="dragFile($event, 'hero')" @dragleave="leaveFile" @drop="dropFile"
        >
          <p v-if="over === 'hero'" class="drop-cover">{{ fileName ? "Drop to replace " + fileName : "Drop to import" }}</p>
          <ResumeSheet class="ats-sheet" :resume="resume" :idle="!ready && !working && !skip" :writing="!!waiting && !skip" />
          <ResumeViewer class="ats-viewer" :resume="proposed" :file="incoming ?? attached" :made="done" :waiting="waiting" :still="!!skip" :pdf="!reviewing && auth.hasPermission('files.download') ? preview?.href ?? undefined : undefined" />
          <div class="ats-state">
            <button type="button" class="gen-start" :class="{ strong: done || working }" :disabled="working || reviewing" @click="ready ? requestGenerate() : fileInput?.click()">{{ headline }}</button>
            <p v-if="error || improve.error.value" class="error ats-small" role="alert">{{ error || improve.error.value }}</p>
            <p v-else class="gen-hint ats-small" role="status">{{ hint }}</p>
            <div v-if="done || fileName || ready" class="gen-actions ats-files">
              <button v-if="ready && canImprove && !reviewing" type="button" class="pill-btn" :disabled="working" @click="improveResume">Improve with AI</button>
              <button v-if="previous && !reviewing" type="button" class="pill-btn" :disabled="working" @click="improve.undo">Undo improvements</button>
              <button v-if="done" type="button" class="pill-btn" @click="download">Download</button>
              <button v-if="fileName" type="button" class="pill-btn" :disabled="working" @click="fileInput?.click()">Replace file</button>
            </div>
          </div>
        </section>

        <section v-if="reviewing" class="gen-options review" aria-label="Suggested changes">
          <ResumeReview :changes="changes" :chosen="chosen" />
        </section>

        <form v-else :id="formId" class="gen-options" @submit.prevent="requestGenerate">
          <ol class="steps" aria-label="Resume steps">
            <li v-for="(item, i) in STEPS" :key="item.id" :class="{ on: i <= at, here: i === at }">
              <button type="button" class="step" :disabled="importing" :aria-current="i === at ? 'step' : undefined" @click="go(item.id)"><i />{{ item.label }}</button>
            </li>
          </ol>

          <div
            ref="panel" class="gen-box ats-panel" :inert="typing || improve.improving.value"
            @dragover="current === 'import' && dragFile($event, 'panel')" @dragleave="leaveFile" @drop="current === 'import' && dropFile($event)"
          >
            <div :key="current" class="layer" :class="{ backwards }">
              <template v-if="current === 'import'">
                <div class="drop-zone" :class="{ over: over === 'panel' }">
                  <span>{{ over === "panel" ? "Drop it" : fileName || "Drop a resume file here, up to 5 MB" }}</span>
                  <button type="button" class="pill-btn" :disabled="working" @click="fileInput?.click()">{{ fileName ? "Replace file" : "Attach file" }}</button>
                </div>
                <label class="ats-paste">Or paste resume text<textarea v-model="pasteText" rows="5" maxlength="30000" /></label>
                <div class="gen-row">
                  <small class="gen-hint">Import replaces current details.</small>
                  <button type="button" class="pill-btn ats-fill" :disabled="working || !pasteText.trim()" @click="fillFromPaste">Fill the form</button>
                </div>
              </template>
              <template v-else>
                <div v-if="last" class="ats-formats"><ResumeFormats v-model="formats" /></div>
                <ResumeForm v-model="resume" :section="current" />
              </template>
            </div>
          </div>
        </form>
        <input ref="fileInput" type="file" accept=".pdf,.docx,.txt" hidden aria-label="Resume file" @change="pickFile" />
      </div>
    </div>

    <template #footer>
      <span class="ats-skip"><ToggleSwitch small :checked="!!skip" @change="emit('skip', $event)">Skip animation</ToggleSwitch></span>
      <span class="ats-nav">
        <template v-if="reviewing">
          <button type="button" class="pill-btn ghost ats-main" @click="improve.keepOriginal">Keep original</button>
          <button type="button" class="pill-btn primary ats-main" @click="improve.applyChanges">Apply {{ chosen }} {{ chosen === 1 ? "change" : "changes" }}</button>
        </template>
        <template v-else>
        <button v-if="at > 0" type="button" class="pill-btn ghost ats-main" :disabled="importing" @click="move(-1)">Back</button>
        <template v-if="done">
          <button type="button" class="ats-regen" aria-label="Regenerate resume" title="Regenerate resume" :disabled="working" @click="requestGenerate">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11a8 8 0 1 0-2.3 6.3M20 4v7h-7" /></svg>
          </button>
          <button key="download" type="button" class="pill-btn primary ats-main" @click="download">Download</button>
        </template>
        <button v-else-if="!last" key="next" type="button" class="pill-btn primary ats-main" autofocus :disabled="importing" @click="move(1)">Next</button>
        <button v-else key="make" type="submit" :form="formId" class="pill-btn primary ats-main" :aria-busy="busy" :disabled="working || !ready">Generate resume</button>
        </template>
      </span>
    </template>
  </RecordDrawer>

  <ConfirmModal
    :open="!!asking"
    :title="asking === 'improve' ? 'Improve your resume?' : asking === 'replace' ? 'Replace resume?' : 'Regenerate resume?'"
    :message="asking === 'improve' ? 'AI can rewrite your summary and bullet points so they read stronger. It uses only what is in your fields, and you review every change before it is used.' : asking === 'replace' ? `The details from ${fileName} and your edits will be replaced by ${replacement?.name}.` : 'The files made before are replaced by new ones.'"
    :confirm-label="asking === 'improve' ? 'Improve it' : asking === 'replace' ? 'Replace resume' : 'Regenerate resume'"
    :danger="asking === 'replace'"
    @confirm="confirmAsked"
    @close="asking = undefined"
  />
</template>

<style scoped>
/* Small card: a short value box, the step bar, and one layer in a box of fixed height. */
.ats-hero { grid-template-columns: auto minmax(0, 1fr); align-items: center; column-gap: 16px; min-height: 128px; padding: 8px 16px; text-align: left; }
.drop-cover { position: absolute; z-index: 1; inset: 0; display: grid; place-items: center; margin: 0; padding: 16px; border: 2px dashed var(--accent); border-radius: var(--radius-xl); background: color-mix(in srgb, var(--accent) 16%, var(--bg)); text-align: center; pointer-events: none; }
.ats-state { display: grid; justify-items: start; gap: 8px; min-width: 0; }
.ats-state .gen-start { min-height: 32px; text-align: left; }
.ats-state .gen-start.strong { color: var(--text); font-weight: 600; opacity: 1; }
.ats-small { margin: 0; font-size: 12px; overflow-wrap: anywhere; }
.ats-files { flex-wrap: wrap; }

.steps { display: flex; gap: 8px; margin: 0; padding: 0; list-style: none; }
.steps li { flex: 1; min-width: 0; color: var(--muted); font-size: 12px; transition: color .3s ease; }
.step { display: flex; flex-direction: column; gap: 8px; width: 100%; min-height: 32px; padding: 0; border: 0; border-radius: var(--radius-sm); background: none; color: inherit; font: inherit; text-align: left; }
.step:hover:not(:disabled) { color: var(--accent); }
.steps i { display: block; height: 4px; border-radius: var(--radius-full); background: var(--border); transition: background .35s ease; }
.steps li.on i { background: var(--accent); }
.steps li.here { color: var(--text); font-weight: 600; }

.ats-panel { height: 368px; padding-block: 8px; overflow: hidden auto; scrollbar-width: thin; }
.layer { display: grid; align-content: start; gap: 8px; animation: ats-layer 120ms ease-out; }
.layer.backwards { animation-name: ats-layer-back; }
@keyframes ats-layer { from { opacity: 0; transform: translateX(32px); } }
@keyframes ats-layer-back { from { opacity: 0; transform: translateX(-32px); } }
.drop-zone { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 16px; border: 1px dashed var(--border); border-radius: var(--radius-md); overflow-wrap: anywhere; }
.drop-zone.over { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 16%, transparent); }
.ats-paste { display: grid; gap: 8px; }
.ats-paste textarea { width: 100%; padding: 8px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); font: inherit; font-size: 16px; resize: none; }
.ats-formats { padding-bottom: 8px; border-bottom: 1px solid var(--border); }
.ats-formats :deep(.r-formats) { justify-content: space-between; gap: 8px; }
/* The field being filled, then a short flash once its text is in. */
.ats-panel :deep(.r-field .typing) { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 12%, var(--bg)); }
.ats-panel :deep(.r-field .typed) { animation: ats-typed 300ms ease-out; }
@keyframes ats-typed { from { border-color: var(--accent); box-shadow: 0 0 0 0 var(--accent); } to { box-shadow: 0 0 0 8px transparent; } }

/* Other actions are outlined, strong enough to read on the value box. */
.ats .pill-btn, .ats :deep(.add-entry) { min-height: 32px; padding: 0 16px; border: 1px solid color-mix(in srgb, var(--text) 24%, transparent); background: var(--bg); font-weight: 600; }
.ats .pill-btn:hover:not(:disabled), .ats :deep(.add-entry:hover:not(:disabled)) { border-color: var(--accent); color: var(--accent); }
.ats-skip { margin-inline-end: auto; }
.ats-nav { display: flex; align-items: center; gap: 8px; margin-inline-start: auto; }
.ats-main { min-height: 44px; }
.ats-regen { display: grid; place-items: center; width: 44px; height: 44px; padding: 0; border: 1px solid color-mix(in srgb, var(--text) 24%, transparent); border-radius: var(--radius-full); background: var(--bg); color: var(--text); }
.ats-regen:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
.ats-regen svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }

/* Full screen: the file previews on the left, the layers keep one column on the right. */
.ats-viewer { display: none; }
@container (min-width: 800px) {
  .gen.ats { grid-template-columns: minmax(0, 1fr) 512px; }
  .ats-hero { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) auto; justify-items: center; gap: 16px; height: calc(100dvh - 240px); min-height: 384px; padding: 16px; text-align: center; }
  .ats-sheet { display: none; }
  .ats-viewer { display: grid; }
  .ats-state { justify-items: center; }
  .ats-panel { height: calc(100dvh - 320px); min-height: 256px; }
}

/* Phone. */
@container (max-width: 420px) {
  .ats-hero { padding: 8px; }
  .steps { gap: 4px; }
  .step { min-height: 44px; }
  .ats-panel { height: 256px; }
  .ats-files { gap: 4px; }
  .ats .ats-files .pill-btn { padding: 0 8px; font-size: 12px; }
  .ats-formats :deep(.r-formats) { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .ats-formats :deep(.toggle) { flex-direction: column; justify-content: center; gap: 4px; min-height: 44px; font-size: 12px; }
}
</style>

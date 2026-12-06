<script setup lang="ts">
/** Converts the stored resume text into structured data and renders it. On open it asks Stronghold to
 * structure the stored text, then shows the form for review; Download DOCX/PDF render through
 * `tool_gen_atsResume`; "Use as my resume" replaces the stored text after a ConfirmModal (focus on
 * Cancel). The stored resume is untouched on failure. */
import { ActionMessage, ConfirmModal, RecordDrawer } from "@citadel/ui";
import { computed, ref, watch } from "vue";
import DownloadCards from "../../../components/content/DownloadCards.vue";
import ResumeForm from "../../../components/resume/ResumeForm.vue";
import { McpServerClient } from "../../../api/tools/McpServerClient";
import { emptyResume, toToolArguments, type ResumeData } from "../../../components/resume/resumeData";
import { downloadMarkersOf } from "../../../utils/content/downloads";
import { errorMessage } from "../../../utils/errors";
import { useJobsStore } from "../stores/jobs";


const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: [] }>();

const store = useJobsStore();
const server = new McpServerClient();
const resume = ref<ResumeData>(emptyResume());
const format = ref<"docx" | "pdf">("docx");
const font = ref("Calibri");
const structuring = ref(false);
const busy = ref(false);
const error = ref("");
const notice = ref("");
const downloadMarkers = ref<string[]>([]);
const renderedText = ref("");
const renderedName = ref("");
const confirmUse = ref(false);
let run = 0;

const rendered = computed(() => Boolean(renderedName.value && renderedText.value));

async function structure(): Promise<void> {
  if (structuring.value) return;
  const mine = ++run;
  structuring.value = true;
  error.value = "";
  try {
    const answer = await store.structureResume();
    if (mine === run) {
      if (!answer) error.value = store.error || "The converter did not answer. Try again.";
      else resume.value = { ...emptyResume(), ...answer.resume };
    }
  } catch (err) {
    if (mine === run) error.value = errorMessage(err);
  } finally {
    if (mine === run) structuring.value = false;
  }
}

async function render(format_choice: "docx" | "pdf"): Promise<void> {
  if (busy.value) return;
  const mine = ++run;
  busy.value = true;
  error.value = "";
  try {
    const outcome = await server.runTool("tool_gen_atsResume", toToolArguments(resume.value, format_choice, font.value));
    if (mine === run) {
      if (outcome.isError || !outcome.structured) {
        error.value = outcome.text || "The converter returned no resume.";
      } else {
        const markers = Array.isArray(outcome.structured.download_markers)
          ? outcome.structured.download_markers as string[]
          : [];
        downloadMarkers.value = downloadMarkersOf(JSON.stringify({ download_markers: markers }));
        renderedText.value = typeof outcome.structured.text === "string" ? outcome.structured.text : "";
        renderedName.value = typeof outcome.structured.filename === "string" ? outcome.structured.filename : "";
        format.value = format_choice;
      }
    }
  } catch (err) {
    if (mine === run) error.value = errorMessage(err);
  } finally {
    if (mine === run) busy.value = false;
  }
}

async function useAsResume(): Promise<void> {
  if (!rendered.value || busy.value) return;
  const mine = ++run;
  busy.value = true;
  error.value = "";
  try {
    await store.saveProfile({
      resume_name: renderedName.value,
      resume_text: renderedText.value,
      skills: [...(store.profile?.skills ?? [])],
    });
    confirmUse.value = false;
    notice.value = "Resume replaced. Check it in Resume and skills.";
  } catch (err) {
    confirmUse.value = false;
    error.value = errorMessage(err);
  } finally {
    if (mine === run) busy.value = false;
  }
}

const downloadCards = computed(() => downloadMarkers.value.map((marker) => {
  const m = marker.match(/\[\[DOWNLOAD filename="([^"]+)" bytes="(\d+)" url="([^"]+)"(?: label="([^"]+)")?(?: expires="(\d+)")?\]\]/);
  if (!m) return { filename: "resume.docx", bytes: 0, href: null, label: "RESUME" };
  return { filename: m[1], bytes: Number(m[2]), href: m[3].startsWith("/api/") ? m[3] : null, label: m[4] || "RESUME", expiresAt: m[5] ? Number(m[5]) : undefined };
}));

watch(() => props.open, async (open) => {
  if (!open) return;
  notice.value = "";
  await structure();
}, { immediate: true });
</script>

<template>
  <RecordDrawer :open="open" title="Make ATS-friendly" :busy="structuring || busy" @close="emit('close')">
    <div class="convert-panel">
      <p v-if="structuring" class="busy-state" role="status">Structuring the stored resume text…</p>
      <ActionMessage v-if="error" kind="error" :text="error" />
      <template v-else>
        <p class="banner" role="note">Check this against your resume. The converter can miss or reword things.</p>
        <ResumeForm v-model="resume" />
        <section class="ats-output" aria-label="Result">
          <ActionMessage v-if="notice" kind="ok" :text="notice" />
          <DownloadCards v-if="downloadMarkers.length" :downloads="downloadCards" />
          <pre v-if="renderedText" class="ats-plain">{{ renderedText }}</pre>
        </section>
      </template>
    </div>

    <template #footer>
      <button type="button" class="pill-btn" :aria-busy="busy" :disabled="busy || structuring" @click="render('docx')">Download DOCX</button>
      <button type="button" class="pill-btn" :aria-busy="busy" :disabled="busy || structuring" @click="render('pdf')">Download PDF</button>
      <button type="button" class="pill-btn primary" :aria-busy="busy" :disabled="!rendered || busy" @click="confirmUse = true">Use as my resume</button>
    </template>
  </RecordDrawer>

  <ConfirmModal :open="confirmUse" title="Replace resume?" message="This replaces your stored resume text with the converted version. Skills are kept." confirm-label="Use as my resume" danger @confirm="useAsResume" @close="confirmUse = false" />
</template>

<style scoped>
.convert-panel { display: grid; gap: 18px; min-width: 0; }
.busy-state { margin: 0; color: var(--muted); font-size: .85em; }
.banner { margin: 0; padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius-md); background: color-mix(in srgb, var(--warning) 15%, var(--bg)); color: var(--warning); font-size: .85em; }
.ats-output { padding-top: 8px; border-top: 1px solid var(--border); }
.ats-plain { margin: 0; font-size: .8em; line-height: 1.6; white-space: pre-wrap; background: var(--code-bg); padding: 12px; border-radius: var(--radius-md); overflow-x: auto; scrollbar-gutter: stable; }
@media (max-width: 767px) {
  .ats-plain { font-size: .75rem; padding: 8px; }
}
</style>
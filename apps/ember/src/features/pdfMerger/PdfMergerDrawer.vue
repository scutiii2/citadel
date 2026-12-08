<script setup lang="ts">
/** The PDF merger, a Generator tool. */
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { ConfirmModal, PanelHelp, RecordDrawer } from "@citadel/ui";
import { useAuthStore } from "../../stores/auth";
import SegmentedControl from "../../components/ui/forms/SegmentedControl.vue";
import DropZone from "./components/DropZone.vue";
import SourceList from "./components/SourceList.vue";
import PageStrip from "./components/PageStrip.vue";
import OutputPanel from "./components/OutputPanel.vue";
import MergeBar from "./components/MergeBar.vue";
import { useFilesStore } from "./stores/files";
import { usePlanStore } from "./stores/plan";
import "../generator/panel.css";

const emit = defineEmits<{ close: [] }>();
const files = useFilesStore();
const plan = usePlanStore();
const auth = useAuthStore();
const mode = ref<"pages" | "files">("pages");
const outputOpen = ref(false);
const dropZone = ref<InstanceType<typeof DropZone>>();
const modes = computed(() => [
  { value: "pages" as const, label: `Pages · ${plan.pages.length}` },
  { value: "files" as const, label: `Files · ${files.sources.length}` },
]);

const closing = ref(false);
const busy = computed(() => files.uploading > 0 || plan.status === "running");
let resolveLeave: ((leave: boolean) => void) | undefined;

function requestClose(): void {
  if (busy.value) closing.value = true;
  else emit("close");
}

function answer(leave: boolean): void {
  closing.value = false;
  if (resolveLeave) resolveLeave(leave);
  else if (leave) emit("close");
  resolveLeave = undefined;
}

onBeforeRouteLeave(() => {
  if (!busy.value) return true;
  resolveLeave?.(false);
  closing.value = true;
  return new Promise<boolean>((resolve) => { resolveLeave = resolve; });
});
watch(() => auth.account?.id, () => { mode.value = "pages"; outputOpen.value = false; }, { flush: "sync" });
onMounted(() => { void files.restore(); });
onBeforeUnmount(() => {
  resolveLeave?.(false);
  plan.stop();
  files.stop();
});
</script>

<template>
  <RecordDrawer card start-full open title="PDF merger" @close="requestClose">
    <template #help>
      <PanelHelp title="PDF merger">Combine PDFs and images into one file. Press a page to read it; hold it to move it. Files are kept for 1 hour.</PanelHelp>
    </template>
    <div class="gen-wrap pdf-merger">
      <div class="merger" :class="`mode-${mode}`">
        <div v-if="files.uploading || files.errors.length" class="notices">
          <p v-if="files.uploading" role="status">Uploading {{ files.uploading }} file(s)...</p>
          <p v-for="(message, index) in files.errors" :key="index" class="error" role="alert">{{ message }} <button type="button" class="link" @click="files.dismissError(index)">Dismiss</button></p>
        </div>
        <div class="tabs"><SegmentedControl mode="tabs" id-prefix="pdf" v-model="mode" :options="modes" aria-label="PDF workspace" /></div>
        <section id="pdf-panel-pages" class="pages" aria-label="Pages">
          <PageStrip v-if="plan.pages.length" />
          <button v-else type="button" class="gen-hero pressable start" @click="dropZone?.openPicker()">
            <span class="sheets" aria-hidden="true"><i v-for="n in 3" :key="n" :style="{ '--n': n }" /></span>
            <strong>Press here to choose files.</strong>
            <span class="gen-hint">You can also drag files onto the drop box.</span>
          </button>
        </section>
        <aside id="pdf-panel-files" class="sources gen-box" aria-label="Source files">
          <SourceList />
          <DropZone ref="dropZone" @files="files.upload($event)" />
          <p class="gen-hint">Files are kept for 1 hour. Save your merged PDF before it expires.</p>
        </aside>
      </div>
    </div>
    <RecordDrawer card :open="outputOpen" title="Output options" @close="outputOpen = false"><OutputPanel /></RecordDrawer>
    <template #footer>
      <div class="pdf-merger pdf-foot">
        <input v-model="plan.output.filename" class="filename" aria-label="Output file" placeholder="merged.pdf" />
        <button type="button" class="pill-btn" @click="outputOpen = true">Output options</button>
        <MergeBar />
      </div>
    </template>
  </RecordDrawer>
  <ConfirmModal
    :open="closing" title="Stop and close?" message="Files still uploading are dropped, and you will not see the result of a running merge."
    confirm-label="Stop and close" danger @confirm="answer(true)" @close="answer(false)"
  />
</template>

<style scoped src="./components/workspace.css"></style>
<style scoped>
.pdf-merger.gen-wrap { min-height: 100%; }
.merger { display: grid; grid-template-columns: minmax(0, 1fr) 384px; grid-template-rows: auto minmax(0, 1fr); grid-template-areas: "notices notices" "pages sources"; gap: 0 16px; min-width: 0; }
.merger .notices { grid-area: notices; margin: 0 0 8px; }
.tabs { display: none; }
.pages:has(.start) { align-content: stretch; }
.pages { grid-area: pages; display: grid; align-content: start; min-width: 0; }
.pages .start { align-content: center; justify-items: center; gap: 16px; height: 100%; min-height: 256px; color: var(--text); font: inherit; cursor: pointer; }
.sources { grid-area: sources; align-content: start; contain: size; min-height: 256px; overflow-y: auto; scrollbar-width: thin; }
.merger { min-height: 100%; }
@container (max-width: 799px) { .sources { contain: none; overflow: visible; } }
.sheets { display: grid; width: 96px; height: 128px; }
.sheets i { grid-area: 1 / 1; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); transform-origin: 50% 120%; rotate: calc((var(--n) - 2) * 10deg); animation: pdf-fan 3200ms ease-in-out infinite alternate; }
.sheets i:last-child { border-color: var(--accent); }
@keyframes pdf-fan { to { rotate: calc((var(--n) - 2) * 20deg); } }
.pdf-foot { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; width: 100%; }
.filename { flex: 1 1 256px; min-width: 0; min-height: 32px; padding: 0 16px; border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--bg); color: var(--text); font: inherit; }
.pdf-foot :deep(.merge-bar) { flex: 1 1 auto; justify-content: flex-end; padding: 0; }
.pdf-foot :deep(.merge-bar .status) { flex: 0 1 auto; }
@container (max-width: 799px) {
  .merger { grid-template-columns: minmax(0, 1fr); grid-template-areas: "notices" "tabs" "pages" "sources"; grid-template-rows: none; gap: 8px; }
  .tabs { grid-area: tabs; display: block; }
  .merger.mode-pages .sources, .merger.mode-files .pages { display: none; }
}
</style>

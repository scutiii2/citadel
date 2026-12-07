<script setup lang="ts">
/** The full-screen preview: the attached file, and the resume as a draft or as the generated PDF. While the
 * server reads or writes, the page it works on is scanned; `still` turns that movement off. */
import { ref, watch } from "vue";
import type { ResumeData } from "../../components/resume/resumeData";
import AttachedPreview from "./AttachedPreview.vue";
import GeneratedPreview from "./GeneratedPreview.vue";
import ResumePaper from "./ResumePaper.vue";
import type { Waiting } from "./useWaitStages";

const props = defineProps<{ resume: ResumeData; file?: File; made: boolean; pdf?: string; waiting?: Waiting; still?: boolean }>();

const tab = ref<"attached" | "made">("made");
watch(() => props.made, made => { if (made) tab.value = "made"; });
watch(() => props.file, file => { if (!file) tab.value = "made"; });
// Reading looks at the attached file; writing, and the typing after reading, look at the new resume.
watch(() => props.waiting, waiting => { tab.value = waiting === "reading" && props.file ? "attached" : "made"; });
</script>

<template>
  <div class="viewer" data-value>
    <div class="tabs" role="group" aria-label="Preview">
      <button type="button" :aria-pressed="tab === 'attached'" :disabled="!file" @click="tab = 'attached'">Attached file</button>
      <button type="button" :aria-pressed="tab === 'made'" @click="tab = 'made'">{{ made ? "Generated resume" : "Draft" }}</button>
    </div>
    <div class="stage">
    <div class="scroll" tabindex="0" role="region" :aria-label="tab === 'made' ? 'Resume preview' : 'Attached file preview'">
      <div class="paper">
        <AttachedPreview v-if="tab === 'attached' && file" :file="file" />
        <GeneratedPreview v-else-if="pdf" :href="pdf" :resume="resume" />
        <ResumePaper v-else :resume="resume" />
      </div>
    </div>
    <div v-if="waiting && !still" class="working" :class="waiting" aria-hidden="true">
      <i class="beam" />
      <span class="dots"><b /><b /><b /></span>
      <i class="bar" />
    </div>
    </div>
  </div>
</template>

<style scoped>
.viewer { grid-template-rows: auto minmax(0, 1fr); gap: 8px; width: 100%; height: 100%; min-height: 0; text-align: left; cursor: default; }
.tabs { display: flex; justify-content: center; gap: 8px; }
.tabs button { min-height: 32px; padding: 0 16px; border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--bg); color: var(--muted); font: inherit; }
.tabs button[aria-pressed="true"] { border-color: var(--accent); color: var(--text); font-weight: 600; }
.tabs button:disabled { opacity: .4; }
.stage { position: relative; display: grid; grid-template-rows: minmax(0, 1fr); min-height: 0; }
.scroll { min-height: 0; overflow-y: auto; scrollbar-width: thin; }
/* Laid over the page being worked on; it never takes a click. */
.working { position: absolute; inset: 0; max-width: 640px; margin-inline: auto; overflow: hidden; border-radius: var(--radius-md); background: color-mix(in srgb, var(--accent) 8%, transparent); pointer-events: none; animation: working-in 200ms ease-out; }
.beam { position: absolute; inset: 0 0 auto; height: 96px; background: linear-gradient(transparent, color-mix(in srgb, var(--accent) 40%, transparent)); border-bottom: 2px solid var(--accent); animation: working-scan 1600ms ease-in-out infinite alternate; }
/* Writing runs down the page and starts again, as a printer does. */
.writing .beam { animation: working-scan 1200ms linear infinite; }
.dots { position: absolute; bottom: 24px; left: 50%; display: flex; gap: 8px; padding: 8px 16px; border-radius: var(--radius-full); background: var(--bg); translate: -50% 0; }
.dots b { width: 8px; height: 8px; border-radius: var(--radius-full); background: var(--accent); animation: working-hop 900ms ease-in-out infinite; }
.dots b:nth-child(2) { animation-delay: 150ms; }
.dots b:nth-child(3) { animation-delay: 300ms; }
.bar { position: absolute; bottom: 0; left: 0; width: 40%; height: 4px; border-radius: var(--radius-full); background: var(--accent); animation: working-slide 1400ms ease-in-out infinite; }
@keyframes working-in { from { opacity: 0; } }
@keyframes working-scan { from { top: -96px; } to { top: 100%; } }
@keyframes working-hop { 40% { transform: translateY(-8px); } }
@keyframes working-slide { from { transform: translateX(-100%); } to { transform: translateX(250%); } }
.paper { max-width: 640px; margin-inline: auto; }
</style>

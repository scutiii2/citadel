<script setup lang="ts">
/** The full-screen preview: the attached file, and the resume as a draft or as the generated PDF. */
import { ref, watch } from "vue";
import type { ResumeData } from "../../components/resume/resumeData";
import AttachedPreview from "./AttachedPreview.vue";
import GeneratedPreview from "./GeneratedPreview.vue";
import ResumePaper from "./ResumePaper.vue";

const props = defineProps<{ resume: ResumeData; file?: File; made: boolean; pdf?: string }>();

const tab = ref<"attached" | "made">("made");
watch(() => props.made, made => { if (made) tab.value = "made"; });
watch(() => props.file, file => { if (!file) tab.value = "made"; });
</script>

<template>
  <div class="viewer" data-value>
    <div class="tabs" role="group" aria-label="Preview">
      <button type="button" :aria-pressed="tab === 'attached'" :disabled="!file" @click="tab = 'attached'">Attached file</button>
      <button type="button" :aria-pressed="tab === 'made'" @click="tab = 'made'">{{ made ? "Generated resume" : "Draft" }}</button>
    </div>
    <div class="scroll" tabindex="0" role="region" :aria-label="tab === 'made' ? 'Resume preview' : 'Attached file preview'">
      <div class="paper">
        <AttachedPreview v-if="tab === 'attached' && file" :file="file" />
        <GeneratedPreview v-else-if="pdf" :href="pdf" :resume="resume" />
        <ResumePaper v-else :resume="resume" />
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
.scroll { min-height: 0; overflow-y: auto; scrollbar-width: thin; }
.paper { max-width: 640px; margin-inline: auto; }
</style>

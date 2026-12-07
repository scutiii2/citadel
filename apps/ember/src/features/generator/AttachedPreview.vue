<script setup lang="ts">
/** The attached resume file as it is: PDF pages, a DOCX page, or plain text. Nothing leaves the browser. */
import { nextTick, onUnmounted, ref, useTemplateRef, watch } from "vue";
import PdfPages from "./PdfPages.vue";

const props = defineProps<{ file: File }>();

const pdf = ref("");
const text = ref("");
const failed = ref(false);
const docx = useTemplateRef<HTMLDivElement>("docx");

function release(): void {
  if (pdf.value) URL.revokeObjectURL(pdf.value);
  pdf.value = "";
}

/** Draws a DOCX into `box`. Embedded HTML parts and links are left out: the file is not trusted. */
async function drawDocx(file: File, box: HTMLElement): Promise<void> {
  const { renderAsync } = await import("docx-preview");
  const page = document.createElement("div");
  await renderAsync(file, page, undefined, { inWrapper: false, ignoreWidth: true, ignoreHeight: true, renderAltChunks: false });
  page.querySelectorAll("a").forEach(link => link.removeAttribute("href"));
  if (file === props.file) box.replaceChildren(...page.childNodes);
}

watch(() => props.file, async file => {
  release();
  text.value = "";
  failed.value = false;
  try {
    if (/\.pdf$/i.test(file.name)) pdf.value = URL.createObjectURL(file);
    else if (/\.txt$/i.test(file.name)) text.value = await file.text();
    else {
      await nextTick();
      if (docx.value) await drawDocx(file, docx.value);
    }
  } catch {
    failed.value = true;
  }
}, { immediate: true });

onUnmounted(release);
</script>

<template>
  <p v-if="failed" class="wait" role="alert">{{ file.name }} cannot be previewed.</p>
  <PdfPages v-else-if="pdf" :url="pdf" :label="file.name" @failed="failed = true" />
  <pre v-else-if="/\.txt$/i.test(file.name)" class="plain">{{ text }}</pre>
  <div v-else ref="docx" :key="file.name" class="plain docx" />
</template>

<style scoped>
.wait { margin: 0; color: var(--muted); text-align: center; }
.plain { min-height: 384px; margin: 0; padding: 32px; border-radius: var(--radius-sm); background: #fff; color: #111; overflow-wrap: anywhere; forced-color-adjust: none; }
pre { white-space: pre-wrap; font: inherit; }
.docx { overflow-x: auto; }
.docx :deep(img) { max-width: 100%; }
</style>

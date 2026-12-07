<script setup lang="ts">
/** Every page of a PDF, one under the other. */
import { nextTick, onUnmounted, ref, useTemplateRef, watch } from "vue";
import { forgetDocument, pageCount, renderPage } from "../pdfMerger/lib/pdfThumbs";

const props = defineProps<{ url: string; label: string }>();
const emit = defineEmits<{ failed: [] }>();

/** The widest the preview shows a page; narrower boxes scale the canvas down. */
const PAGE_WIDTH = 640;
const pages = ref(0);
const root = useTemplateRef<HTMLDivElement>("root");

watch(() => props.url, async (url, previous) => {
  if (previous) forgetDocument(previous);
  pages.value = 0;
  try {
    const count = await pageCount(url);
    if (url !== props.url) return;
    pages.value = count;
    await nextTick();
    const canvases = root.value?.querySelectorAll("canvas") ?? [];
    await Promise.all([...canvases].map((canvas, index) => renderPage(url, index, canvas, PAGE_WIDTH)));
  } catch {
    if (url === props.url) emit("failed");
  }
}, { immediate: true });

onUnmounted(() => forgetDocument(props.url));
</script>

<template>
  <div ref="root" class="pages">
    <p v-if="!pages" class="wait" role="status">Loading {{ label }}…</p>
    <canvas v-for="page in pages" :key="`${url} ${page}`" role="img" :aria-label="`${label}, page ${page}`" />
  </div>
</template>

<style scoped>
.pages { display: grid; gap: 16px; }
.wait { margin: 0; color: var(--muted); text-align: center; }
canvas { width: 100%; height: auto; border-radius: var(--radius-sm); background: #fff; }
</style>

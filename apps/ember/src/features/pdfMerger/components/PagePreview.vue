<script setup lang="ts">
// One page at reading size, turned the way it will be in the merged PDF.
import { ref, watch } from "vue";
import { RecordDrawer } from "@citadel/ui";
import { contentUrl } from "../api/PdfMergerClient";
import type { FileKind } from "../api/pdfMergerTypes";
import { renderPage } from "../lib/pdfThumbs";
import { apiUrl, authHeaders, credentialsMode } from "../../../utils/server";
import type { PageItem } from "../lib/segments";

const props = defineProps<{ item: PageItem; kind: FileKind; label: string }>();
const emit = defineEmits<{ close: [] }>();
const READ_WIDTH = 1024;
const canvas = ref<HTMLCanvasElement | null>(null);
const state = ref<"loading" | "ready" | "failed">("loading");

async function source(): Promise<HTMLCanvasElement | ImageBitmap> {
  const url = contentUrl(props.item.fileId);
  if (props.kind !== "pdf") {
    const response = await fetch(apiUrl(url), { headers: authHeaders(), credentials: credentialsMode() });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return createImageBitmap(await response.blob());
  }
  const page = document.createElement("canvas");
  await renderPage(url, props.item.page, page, READ_WIDTH);
  return page;
}

async function draw(target: HTMLCanvasElement): Promise<void> {
  try {
    const page = await source();
    const sideways = props.item.rotate % 180 !== 0;
    target.width = sideways ? page.height : page.width;
    target.height = sideways ? page.width : page.height;
    const pen = target.getContext("2d")!;
    pen.translate(target.width / 2, target.height / 2);
    pen.rotate((props.item.rotate * Math.PI) / 180);
    pen.drawImage(page, -page.width / 2, -page.height / 2);
    state.value = "ready";
  } catch {
    state.value = "failed";
  }
}

watch(canvas, (target) => target && void draw(target));
</script>

<template>
  <RecordDrawer card start-full open :title="label" @close="emit('close')">
    <div class="reading">
      <p v-if="state !== 'ready'" role="status">{{ state === "loading" ? "Loading page..." : "No preview for this page." }}</p>
      <canvas v-show="state === 'ready'" ref="canvas" role="img" :aria-label="label" />
    </div>
    <template #footer>
      <button type="button" class="back" autofocus @click="emit('close')">
        <svg class="line-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M19 12H5M11 6l-6 6 6 6" /></svg>
        Back
      </button>
    </template>
  </RecordDrawer>
</template>

<style scoped>
.back { display: inline-flex; align-items: center; gap: 8px; min-height: 44px; margin-right: auto; padding: 0 16px; border: 1px solid var(--border); border-radius: var(--radius-full); background: transparent; color: var(--text); font: inherit; cursor: pointer; }
.back:hover { background: var(--surface); }
.back:active { transform: scale(0.97); }
.reading { display: grid; justify-items: center; align-content: start; gap: 8px; }
.reading canvas { width: min(100%, 800px); height: auto; border: 1px solid var(--border); border-radius: var(--radius-sm); background: #fff; }
</style>

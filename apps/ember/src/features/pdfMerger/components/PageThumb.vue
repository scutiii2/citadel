<script setup lang="ts">
// One page preview. PDFs render to a canvas through pdf.js, images use <img>.
// Nothing loads until the thumbnail is near the viewport.
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { contentUrl } from '../api/PdfMergerClient'
import type { FileKind } from '../api/pdfMergerTypes'
import { renderPage } from '../lib/pdfThumbs'
import { mediaUrl } from '../../../utils/server'
import type { PageItem } from '../lib/segments'

const props = defineProps<{ item: PageItem; kind: FileKind; label: string }>()
const THUMB_WIDTH = 180
const root = ref<HTMLElement | null>(null)
const canvas = ref<HTMLCanvasElement | null>(null)
const failed = ref(false)
const imageSrc = ref('')
let gone = false
let observer: IntersectionObserver | null = null

async function show(): Promise<void> {
  try {
    if (props.kind !== 'pdf') {
      const src = await mediaUrl(contentUrl(props.item.fileId))
      if (gone) URL.revokeObjectURL(src)
      else imageSrc.value = src
      return
    }
    if (!canvas.value) return
    await renderPage(contentUrl(props.item.fileId), props.item.page, canvas.value, THUMB_WIDTH)
  } catch {
    failed.value = true
  }
}

onMounted(() => {
  if (!root.value) return
  if (typeof IntersectionObserver === 'undefined') {
    void show()
    return
  }
  observer = new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        observer?.disconnect()
        void show()
      }
    },
    { rootMargin: '200px' },
  )
  observer.observe(root.value)
})

onBeforeUnmount(() => {
  gone = true
  observer?.disconnect()
  if (imageSrc.value.startsWith('blob:')) URL.revokeObjectURL(imageSrc.value)
})
</script>

<template>
  <figure ref="root" class="thumb">
    <div class="paper">
      <canvas v-if="kind === 'pdf' && !failed" ref="canvas" :style="{ transform: `rotate(${item.rotate}deg) scale(${item.rotate % 180 ? 0.7 : 1})` }" />
      <img
        v-else-if="kind === 'image' && imageSrc && !failed"
        :src="imageSrc"
        :style="{ transform: `rotate(${item.rotate}deg) scale(${item.rotate % 180 ? 0.7 : 1})` }"
        alt=""
        draggable="false"
        @error="failed = true"
      />
      <span v-else-if="failed" class="muted small">No preview</span>
    </div>
    <figcaption class="small">{{ label }}</figcaption>
  </figure>
</template>

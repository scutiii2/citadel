<script setup lang="ts">
/** The generated PDF, shown as it downloads. Falls back to the drawn paper when it cannot be read. */
import { onUnmounted, ref, watch } from "vue";
import type { ResumeData } from "../../components/resume/resumeData";
import { mediaUrl } from "../../utils/server";
import PdfPages from "./PdfPages.vue";
import ResumePaper from "./ResumePaper.vue";

const props = defineProps<{ href: string; resume: ResumeData }>();

const url = ref("");
const failed = ref(false);

/** The Windows app gets a blob: URL, which has to be given back. */
function release(): void {
  if (url.value.startsWith("blob:")) URL.revokeObjectURL(url.value);
  url.value = "";
}

watch(() => props.href, async href => {
  release();
  failed.value = false;
  try {
    const next = await mediaUrl(href);
    if (href === props.href) url.value = next;
    else if (next.startsWith("blob:")) URL.revokeObjectURL(next);
  } catch {
    failed.value = true;
  }
}, { immediate: true });

onUnmounted(release);
</script>

<template>
  <ResumePaper v-if="failed" :resume="resume" />
  <PdfPages v-else-if="url" :url="url" label="Generated resume" @failed="failed = true" />
</template>

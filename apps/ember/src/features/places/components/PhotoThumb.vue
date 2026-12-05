<script setup lang="ts">
import { ImageTile } from "@citadel/ui";
import { onBeforeUnmount, onMounted, ref } from "vue";
import { mediaUrl } from "../../../utils/server";

/** One private photo. The Windows app cannot send its token from an <img>, so mediaUrl hands it a blob. */
const props = defineProps<{ path: string; name: string }>();
defineEmits<{ remove: [] }>();

const url = ref("");
let alive = true;
const release = (value: string) => { if (value.startsWith("blob:")) URL.revokeObjectURL(value); };

onMounted(async () => {
  try {
    const found = await mediaUrl(props.path);
    if (alive) url.value = found;
    else release(found);
  } catch { /* ImageTile shows the name when it has no picture. */ }
});
onBeforeUnmount(() => { alive = false; release(url.value); });
</script>

<template><ImageTile :src="url" :name="name" @remove="$emit('remove')" /></template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { posterUrl } from "../labels";

/** A fixed 2:3 poster; shows the name when there is no poster or it does not load. */
const props = defineProps<{ path: string; name: string; coverOnly?: boolean }>();
const failed = ref(false);
watch(() => props.path, () => { failed.value = false; });
</script>

<template>
  <span class="poster">
    <img v-if="path && !failed" :src="posterUrl(path)" alt="" loading="lazy" @error="failed = true" />
    <span v-else class="placeholder" aria-hidden="true">
      <svg v-if="coverOnly" class="line-icon" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2" /><path d="m10 8 6 4-6 4z" /></svg>
      <template v-else>{{ name }}</template>
    </span>
  </span>
</template>

<style scoped>
.poster { display: block; width: 100%; aspect-ratio: 2 / 3; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface); }
img { display: block; width: 100%; height: 100%; object-fit: cover; }
.placeholder { display: flex; align-items: center; justify-content: center; height: 100%; padding: 8px; color: var(--muted); font-size: .85em; text-align: center; overflow: hidden; overflow-wrap: anywhere; }
</style>

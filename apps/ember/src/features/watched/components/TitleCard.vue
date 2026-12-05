<script setup lang="ts">
import type { WatchTitle } from "../api/WatchedClient";
import { MEDIA_LABEL, STATUS_LABEL, starsText } from "../labels";
import PosterBox from "./PosterBox.vue";

/** One library title: poster, name and where it stands. The whole card opens it. */
defineProps<{ title: WatchTitle; selected: boolean }>();
const emit = defineEmits<{ open: [trigger: HTMLButtonElement] }>();
</script>

<template>
  <button type="button" class="title-card" :aria-pressed="selected" @click="emit('open', $event.currentTarget as HTMLButtonElement)">
    <PosterBox class="card-poster" :path="title.poster_path" :name="title.name" />
    <span class="title-name">{{ title.name }}</span>
    <span class="meta">{{ [title.year, MEDIA_LABEL[title.media], STATUS_LABEL[title.status]].filter(Boolean).join(" · ") }}</span>
    <span v-if="title.effective_rating !== null" class="meta">
      <span class="rating-star" aria-hidden="true">★ </span>{{ starsText(title.effective_rating) }}<template v-if="title.rating_is_average"> (episode average)</template>
    </span>
  </button>
</template>

<style scoped>
.title-card { display: flex; flex-direction: column; gap: 4px; width: 100%; min-width: 0; padding: 0; border: 0; border-radius: var(--radius-md); background: transparent; color: var(--text); font: inherit; text-align: start; cursor: pointer; }
.title-card:hover .title-name { color: var(--accent); }
.title-card[aria-pressed="true"] .card-poster { outline: 2px solid var(--accent); outline-offset: -2px; }
.card-poster { margin-bottom: 3px; }
.title-name { font-weight: 600; overflow-wrap: anywhere; }
.meta { color: var(--muted); font-size: .85em; }
.rating-star { color: var(--accent); }
</style>

<script setup lang="ts">
import { SelectableCard } from "@citadel/ui";
import type { WatchSeason, WatchTitle } from "../api/WatchedClient";
import { MEDIA_LABEL } from "../labels";
import PosterBox from "./PosterBox.vue";

defineProps<{
  title: Pick<WatchTitle, "name" | "year" | "media" | "genres" | "overview" | "poster_path">;
  latest?: WatchSeason | null;
}>();
const emit = defineEmits<{ open: []; preview: [] }>();
</script>

<template>
  <SelectableCard class="w-cover" :aria-label="title.name" @click="emit('open')" @focus="emit('preview')"
    @pointerenter="$event.pointerType === 'mouse' && emit('preview')">
    <PosterBox :path="title.poster_path" :name="title.name" cover-only />
    <span class="w-peek" aria-hidden="true">
      <span>{{ [title.year, title.genres.join(", ") || MEDIA_LABEL[title.media]].filter(Boolean).join(" · ") }}</span>
      <span v-if="latest" class="w-muted">Season {{ latest.season }} · {{ latest.episode_count }} episodes</span>
      <span v-if="title.overview" class="w-peek-overview">{{ title.overview }}</span>
    </span>
    <template v-if="$slots.actions" #actions><slot name="actions" /></template>
  </SelectableCard>
  <p class="w-cover-title" aria-hidden="true">{{ title.name }}</p>
</template>

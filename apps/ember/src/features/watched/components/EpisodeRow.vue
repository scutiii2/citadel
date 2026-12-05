<script setup lang="ts">
import { StarRating } from "@citadel/ui";
import { computed, ref, watch } from "vue";
import type { WatchTitle } from "../api/WatchedClient";
import { today } from "../labels";
import { useWatchedStore } from "../stores/watched";
import type { Act } from "./act";

/** One episode of a series: its stars, review and a quick "watched today". */
const props = defineProps<{ title: WatchTitle; season: number; episode: number; name: string; act: Act; busy: string }>();
const store = useWatchedStore();
const id = computed(() => `${props.season}x${props.episode}`);
const code = computed(() => `S${props.season} E${props.episode}`);
const saved = computed(() => props.title.episodes[id.value]);
const watches = computed(() => props.title.log.filter((row) => row.season === props.season && row.episode === props.episode).length);

// The stars follow the key presses at once; the server catches up through the drawer's queue.
const stars = ref(saved.value?.rating ?? null);
watch(() => saved.value?.rating, (value) => { stars.value = value ?? null; });

const reviewing = ref(false);
const draft = ref(saved.value?.review ?? "");
watch(() => saved.value?.review ?? "", (next, previous) => { if (draft.value === previous) draft.value = next; });
const dirty = computed(() => draft.value !== (saved.value?.review ?? ""));
defineExpose({ dirty });

function rate(value: number | null): void {
  stars.value = value;
  void props.act(`${id.value}-rate`, async (t) => {
    if (stars.value !== value) return; // a newer press is queued
    await store.rateEpisode(t.id, props.season, props.episode, { name: props.name, rating: value });
  });
}

const saveReview = () => props.act(`${id.value}-review`, (t) =>
  store.rateEpisode(t.id, props.season, props.episode, { name: props.name, review: draft.value }));
const watchedToday = () => props.act(`${id.value}-log`, (t) =>
  store.logWatch(t.id, { date: today(), season: props.season, episode: props.episode }));
const clear = () => props.act(`${id.value}-clear`, (t) => store.deleteEpisode(t.id, props.season, props.episode));
</script>

<template>
  <li class="episode">
    <span class="w-what">
      <strong>{{ code }}</strong> {{ name }}
      <span v-if="watches" class="w-muted"> · watched {{ watches === 1 ? "once" : `${watches} times` }}</span>
    </span>
    <StarRating :model-value="stars" :label="`Rating of ${code}`" @update:model-value="rate" />
    <div class="w-row">
      <button type="button" class="link-btn" :aria-label="`Log ${code} as watched today`" :aria-busy="busy === `${id}-log`" :disabled="!!busy" @click="watchedToday">Watched today</button>
      <button type="button" class="link-btn" :aria-expanded="reviewing" :aria-label="`Review of ${code}`" @click="reviewing = !reviewing">{{ saved?.review ? "Edit review" : "Review" }}</button>
      <button v-if="saved" type="button" class="link-btn danger" :aria-label="`Remove rating and review of ${code}`" :disabled="!!busy" @click="$emit('remove', clear)">Remove</button>
    </div>
    <form v-if="reviewing" class="review" @submit.prevent="saveReview">
      <label class="w-field">Review of {{ code }} <textarea v-model="draft" rows="3" maxlength="5000" /></label>
      <div class="w-row w-end">
        <button type="submit" class="pill-btn ghost" :aria-busy="busy === `${id}-review`" :disabled="!!busy || !dirty">Save review</button>
      </div>
    </form>
  </li>
</template>

<style scoped>
.review { display: flex; flex-direction: column; flex-basis: 100%; gap: 8px; }
</style>

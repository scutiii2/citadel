<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import { errorMessage } from "../../../utils/errors";
import { watchedClient, type WatchTitle } from "../api/WatchedClient";
import type { Act } from "./act";
import EpisodeRow from "./EpisodeRow.vue";

/** A series' episodes: seasons from TMDB, loaded one at a time. A manual series, or a TMDB failure,
 * takes season and episode numbers instead. */
const props = defineProps<{ title: WatchTitle; act: Act; busy: string }>();
defineEmits<{ remove: [run: () => Promise<boolean>] }>();

type Season = Awaited<ReturnType<typeof watchedClient.seasons>>[number];
type Episode = Awaited<ReturnType<typeof watchedClient.episodes>>[number];

const seasons = ref<Season[]>([]);
const loading = ref(false);
const error = ref("");
const open = ref<number>();
const loaded = ref<Record<number, Episode[]>>({});
const loadingSeason = ref<number>();
const seasonError = ref("");
const season = ref<number | "">(1);
const episode = ref<number | "">("");
const added = ref<Array<[number, number]>>([]);

const byHand = computed(() => props.title.tmdb_id === null || !!error.value);
/** Episodes with a record or a log row, plus the numbers just typed. */
const typed = computed(() => {
  const keys = new Set([
    ...Object.keys(props.title.episodes),
    ...props.title.log.filter((row) => row.season !== null).map((row) => `${row.season}x${row.episode}`),
    ...added.value.map(([s, e]) => `${s}x${e}`),
  ]);
  return [...keys].map((key) => key.split("x").map(Number) as [number, number]).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
});

async function loadSeasons(): Promise<void> {
  if (props.title.tmdb_id === null) return;
  loading.value = true;
  error.value = "";
  try { seasons.value = await watchedClient.seasons(props.title.id); }
  catch (err) { error.value = errorMessage(err); }
  finally { loading.value = false; }
}
onMounted(loadSeasons);

async function toggle(number: number): Promise<void> {
  if (open.value === number) { open.value = undefined; return; }
  open.value = number;
  seasonError.value = "";
  if (loaded.value[number]) return;
  loadingSeason.value = number;
  try { loaded.value[number] = await watchedClient.episodes(props.title.id, number); }
  catch (err) { if (open.value === number) seasonError.value = errorMessage(err); }
  finally { if (loadingSeason.value === number) loadingSeason.value = undefined; }
}

function addTyped(): void {
  if (season.value === "" || episode.value === "") return;
  added.value.push([Number(season.value), Number(episode.value)]);
  episode.value = "";
}
</script>

<template>
  <section class="w-section" aria-label="Episodes">
    <h4 class="w-heading">Episodes</h4>
    <StateMessage v-if="loading" kind="loading">Loading seasons …</StateMessage>
    <StateMessage v-else-if="error" kind="error" @retry="loadSeasons">Seasons unavailable: {{ error }}</StateMessage>
    <template v-if="!byHand && !loading">
      <p v-if="!seasons.length" class="w-muted">TMDB lists no seasons.</p>
      <div v-for="s in seasons" :key="s.season">
        <button type="button" class="pill-btn ghost" :aria-expanded="open === s.season" @click="toggle(s.season)">
          {{ s.name || `Season ${s.season}` }} · {{ s.episode_count }} episodes
        </button>
        <template v-if="open === s.season">
          <StateMessage v-if="loadingSeason === s.season" kind="loading">Loading episodes …</StateMessage>
          <StateMessage v-else-if="seasonError" kind="error" @retry="open = undefined; toggle(s.season)">Episodes unavailable: {{ seasonError }}</StateMessage>
          <ul v-else class="w-list">
            <EpisodeRow v-for="e in loaded[s.season]" :key="e.episode" :title="title" :season="e.season" :episode="e.episode"
              :name="e.name" :act="act" :busy="busy" @remove="$emit('remove', $event)" />
          </ul>
        </template>
      </div>
    </template>
    <template v-if="byHand">
      <form class="w-row" @submit.prevent="addTyped">
        <label class="w-field w-number">Season <input v-model="season" type="number" inputmode="numeric" min="0" max="200" required /></label>
        <label class="w-field w-number">Episode <input v-model="episode" type="number" inputmode="numeric" min="1" max="5000" required /></label>
        <button type="submit" class="pill-btn ghost">Show episode</button>
      </form>
      <ul class="w-list">
        <EpisodeRow v-for="[s, e] in typed" :key="`${s}x${e}`" :title="title" :season="s" :episode="e"
          :name="title.episodes[`${s}x${e}`]?.name ?? ''" :act="act" :busy="busy" @remove="$emit('remove', $event)" />
      </ul>
    </template>
  </section>
</template>

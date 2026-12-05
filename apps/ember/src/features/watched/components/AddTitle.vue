<script setup lang="ts">
import { ActionMessage, RecordDrawer } from "@citadel/ui";
import { onBeforeUnmount, ref, watch } from "vue";
import { isApiStatus } from "../../../api/http";
import { errorMessage } from "../../../utils/errors";
import { watchedClient, type Found, type WatchTitle } from "../api/WatchedClient";
import { MEDIA_LABEL, posterUrl } from "../labels";
import { useWatchedStore } from "../stores/watched";

/** Finds a title online and adds it, or adds one typed by hand. Manual entry works without a title service. */
const props = defineProps<{ open: boolean; status?: WatchTitle["status"] }>();
const emit = defineEmits<{ close: []; added: [id: string] }>();

const DEBOUNCE_MS = 300;
const store = useWatchedStore();
const query = ref("");
const results = ref<Found[]>([]);
const searching = ref(false);
const searched = ref(false);
const searchError = ref("");
const error = ref("");
const busy = ref("");
const manual = ref(false);
const media = ref<WatchTitle["media"]>("movie");
const name = ref("");
const year = ref<number | "">("");
let run = 0;
let timer: ReturnType<typeof setTimeout> | undefined;

function reset(): void {
  run++;
  clearTimeout(timer);
  query.value = name.value = searchError.value = error.value = busy.value = "";
  results.value = [];
  searching.value = searched.value = manual.value = false;
  year.value = "";
  media.value = "movie";
}

watch(() => props.open, reset);
onBeforeUnmount(reset);

watch(query, (text) => {
  const mine = ++run; // any keystroke makes an answer still in flight stale
  clearTimeout(timer);
  searchError.value = "";
  searched.value = false;
  const wanted = text.trim();
  if (!wanted) {
    results.value = [];
    searching.value = false;
    return;
  }
  searching.value = true;
  timer = setTimeout(() => void search(wanted, mine), DEBOUNCE_MS);
});

async function search(wanted: string, mine: number): Promise<void> {
  try {
    const found = await watchedClient.search(wanted);
    if (mine !== run) return;
    results.value = found;
    searched.value = true;
  } catch (err) {
    if (mine !== run) return;
    results.value = [];
    const off = isApiStatus(err, 503) && /1001|not configured/i.test(errorMessage(err));
    searchError.value = off ? "TMDB is not configured, so search is off. Add the title manually." : `Search failed: ${errorMessage(err)}`;
    manual.value = true;
  } finally {
    if (mine === run) searching.value = false;
  }
}

const inLibrary = (found: Found) => store.titles.find((t) => t.media === found.media && t.tmdb_id === found.tmdb_id);

async function add(key: string, fields: { media: WatchTitle["media"]; tmdb_id?: number; name?: string; year?: number }): Promise<void> {
  if (busy.value) return;
  const mine = run;
  busy.value = key;
  error.value = "";
  try {
    const added = await store.add({ ...fields, status: props.status });
    if (mine !== run) return;
    if (added) emit("added", added.id);
    else error.value = store.error;
  } catch (err) {
    if (mine === run) error.value = errorMessage(err);
  } finally {
    if (mine === run) busy.value = "";
  }
}

function choose(found: Found): void {
  const have = inLibrary(found);
  if (have) emit("added", have.id);
  else void add(`tmdb-${found.media}-${found.tmdb_id}`, { media: found.media, tmdb_id: found.tmdb_id });
}

function addManual(): void {
  const typed = name.value.trim();
  if (typed) void add("manual", { media: media.value, name: typed, ...(year.value === "" ? {} : { year: Number(year.value) }) });
}
</script>

<template>
  <RecordDrawer :open="open" title="Add a title" @close="emit('close')">
    <div class="w-panel">
      <label class="w-field">Search movies and series
        <input v-model="query" type="search" autofocus autocomplete="off" maxlength="200" />
      </label>
      <p v-if="searching" class="w-muted" role="status">Searching …</p>
      <ActionMessage v-if="searchError" kind="warning" :text="searchError" />
      <p v-else-if="searched && !results.length" class="w-muted" role="status">Nothing found. Add it manually.</p>
      <ul v-if="results.length" class="w-list">
        <li v-for="found in results" :key="`${found.media}-${found.tmdb_id}`">
          <img v-if="found.poster_path" class="thumb" :src="posterUrl(found.poster_path, 'w92')" alt="" loading="lazy" />
          <span class="w-what">
            <strong>{{ found.name }}</strong>
            <span class="w-muted"> {{ [found.year, MEDIA_LABEL[found.media]].filter(Boolean).join(" · ") }}</span>
          </span>
          <button
            type="button" class="pill-btn ghost"
            :aria-label="`${inLibrary(found) ? 'Open' : 'Add'} ${found.name}`"
            :aria-busy="busy === `tmdb-${found.media}-${found.tmdb_id}`" :disabled="!!busy"
            @click="choose(found)"
          >{{ inLibrary(found) ? "Open" : "Add" }}</button>
        </li>
      </ul>
      <button type="button" class="link-btn toggle" :aria-expanded="manual" @click="manual = !manual">Add manually</button>
      <form v-if="manual" class="w-panel" @submit.prevent="addManual">
        <label class="w-field">Type
          <select v-model="media"><option value="movie">Movie</option><option value="series">Series</option></select>
        </label>
        <label class="w-field">Name <input v-model="name" type="text" required maxlength="300" /></label>
        <label class="w-field">Year (optional) <input v-model="year" type="number" inputmode="numeric" min="1870" max="2200" /></label>
        <div class="w-row w-end">
          <button type="submit" class="pill-btn primary" :aria-busy="busy === 'manual'" :disabled="!!busy || !name.trim()">Add title</button>
        </div>
      </form>
      <ActionMessage v-if="error" kind="error" :text="error" />
    </div>
  </RecordDrawer>
</template>

<style scoped>
.thumb { width: 40px; aspect-ratio: 2 / 3; object-fit: cover; border-radius: var(--radius-sm); }
.toggle { align-self: flex-start; }
</style>

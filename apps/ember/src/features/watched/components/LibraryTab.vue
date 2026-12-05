<script setup lang="ts">
import { ActionMessage } from "@citadel/ui";
import { computed, ref } from "vue";
import SearchField from "../../../components/ui/lists/SearchField.vue";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import { errorMessage } from "../../../utils/errors";
import { matchesWords } from "../../../utils/search";
import type { WatchTitle } from "../api/WatchedClient";
import { STATUS_LABEL, TITLE_ATTRIBUTION, today } from "../labels";
import { useWatchedStore } from "../stores/watched";
import AddTitle from "./AddTitle.vue";
import ShareDialog from "./ShareDialog.vue";
import TitleCard from "./TitleCard.vue";

/** The poster grid of the Library, and of the Watchlist (`watchlist`), which fixes the status and
 * adds "Mark watched". */
const props = defineProps<{ watchlist?: boolean; selectedId: string }>();
const emit = defineEmits<{ open: [id: string, trigger?: HTMLButtonElement] }>();
const adding = defineModel<boolean>("adding", { required: true });
const sharing = defineModel<boolean>("sharing", { required: true });
const store = useWatchedStore();

const query = ref("");
const media = ref("");
const status = ref("");
const stars = ref(0);
const genre = ref("");
const marking = ref("");
const actionError = ref("");

const base = computed(() => props.watchlist ? store.titles.filter((t) => t.status === "watchlist") : store.titles);
const genres = computed(() => [...new Set(base.value.flatMap((t) => t.genres))].sort());
const filtering = computed(() => !!(query.value.trim() || media.value || status.value || stars.value || genre.value));
const shown = computed(() => base.value.filter((t) =>
  (!media.value || t.media === media.value)
  && (!status.value || t.status === status.value)
  && (!stars.value || (t.effective_rating ?? 0) >= stars.value)
  && (!genre.value || t.genres.includes(genre.value))
  && matchesWords(query.value, t.name, t.review)));

function clearFilters(): void {
  query.value = media.value = status.value = genre.value = "";
  stars.value = 0;
}

function added(id: string): void {
  adding.value = false;
  emit("open", id);
}

async function markWatched(title: WatchTitle): Promise<void> {
  if (marking.value) return;
  marking.value = title.id;
  actionError.value = "";
  try {
    const saved = await store.save(title.id, { updated_at: title.updated_at, status: "watched" });
    if (saved) await store.logWatch(title.id, { date: today() });
    actionError.value = store.error;
  } catch (err) {
    actionError.value = errorMessage(err);
  } finally {
    marking.value = "";
  }
}
</script>

<template>
  <div class="w-panel">
    <SearchField id="watched-title-search" v-model="query" label="Search your titles" placeholder="Search your titles" />
    <div v-if="base.length" class="w-filters w-field" role="group" aria-label="Filters">
      <select v-model="media" aria-label="Type"><option value="">Type</option><option value="movie">Movies</option><option value="series">Series</option></select>
      <select v-if="!watchlist" v-model="status" aria-label="Status"><option value="">Status</option><option v-for="(label, value) in STATUS_LABEL" :key="value" :value="value">{{ label }}</option></select>
      <select v-if="!watchlist" v-model.number="stars" aria-label="Minimum stars"><option :value="0">Stars</option><option v-for="n in 5" :key="n" :value="n * 2">{{ n }} or more</option></select>
      <select v-model="genre" aria-label="Genre"><option value="">Genre</option><option v-for="g in genres" :key="g" :value="g">{{ g }}</option></select>
    </div>
    <ActionMessage v-if="actionError" kind="error" :text="actionError" />
    <div v-if="store.status === 'ready'" class="w-shelf-heading">
      <h3>{{ watchlist ? "Your watchlist" : "Your library" }}</h3>
      <span class="w-muted" role="status">{{ shown.length }} {{ shown.length === 1 ? "title" : "titles" }}</span>
    </div>

    <StateMessage v-if="store.status === 'idle' || store.status === 'loading'" kind="loading">Loading …</StateMessage>
    <StateMessage v-else-if="store.status === 'error'" kind="error" @retry="store.load()">Could not load your titles: {{ store.error }}</StateMessage>
    <StateMessage v-else-if="!base.length" kind="empty">
      {{ watchlist ? "Your watchlist is empty. Add a movie or series you want to watch." : "No titles yet. Add a movie or series you watched." }}
    </StateMessage>
    <StateMessage v-else-if="!shown.length" kind="empty">
      No titles match these filters.
      <template #action><button type="button" class="pill-btn ghost" @click="clearFilters">Clear filters</button></template>
    </StateMessage>
    <ul v-else class="w-grid w-poster-grid" :aria-label="watchlist ? 'Watchlist' : 'Library'">
      <li v-for="title in shown" :key="title.id" class="item">
        <TitleCard :title="title" :selected="selectedId === title.id" @open="emit('open', title.id, $event)" />
        <button v-if="watchlist" type="button" class="pill-btn ghost" :aria-label="`Mark ${title.name} watched`"
          :aria-busy="marking === title.id" :disabled="!!marking" @click="markWatched(title)">Mark watched</button>
      </li>
    </ul>
    <p class="w-attribution">{{ TITLE_ATTRIBUTION }}</p>

    <AddTitle :open="adding" :status="watchlist ? 'watchlist' : undefined" @close="adding = false" @added="added" />
    <ShareDialog v-if="!watchlist" :open="sharing" :filtered-ids="filtering ? shown.map((t) => t.id) : null" @close="sharing = false" />
  </div>
</template>

<style scoped>
.item { display: flex; flex-direction: column; justify-content: space-between; gap: 8px; min-width: 0; }
</style>

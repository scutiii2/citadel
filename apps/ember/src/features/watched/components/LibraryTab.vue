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
import TitleDrawer from "./TitleDrawer.vue";

/** The poster grid of the Library, and of the Watchlist (`watchlist`), which fixes the status and
 * adds "Mark watched". */
const props = defineProps<{ watchlist?: boolean }>();
const store = useWatchedStore();

const query = ref("");
const media = ref("");
const status = ref("");
const stars = ref(0);
const genre = ref("");
const adding = ref(false);
const sharing = ref(false);
const openId = ref("");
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
const opened = computed(() => store.titles.find((t) => t.id === openId.value));

function clearFilters(): void {
  query.value = media.value = status.value = genre.value = "";
  stars.value = 0;
}

function added(id: string): void {
  adding.value = false;
  openId.value = id;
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
    <div class="w-row">
      <SearchField v-model="query" class="search" label="Search your titles" placeholder="Search…" />
      <button type="button" class="pill-btn primary" data-test="add-title" @click="adding = true">Add title</button>
      <button v-if="!watchlist" type="button" class="pill-btn ghost" :disabled="!store.titles.length" @click="sharing = true">Share</button>
    </div>
    <div v-if="base.length" class="w-row" role="group" aria-label="Filters">
      <label class="w-field">Type
        <select v-model="media"><option value="">All</option><option value="movie">Movies</option><option value="series">Series</option></select>
      </label>
      <label v-if="!watchlist" class="w-field">Status
        <select v-model="status"><option value="">All</option><option v-for="(label, value) in STATUS_LABEL" :key="value" :value="value">{{ label }}</option></select>
      </label>
      <label v-if="!watchlist" class="w-field">Stars
        <select v-model.number="stars"><option :value="0">Any</option><option v-for="n in 5" :key="n" :value="n * 2">{{ n }} or more</option></select>
      </label>
      <label class="w-field">Genre
        <select v-model="genre"><option value="">All</option><option v-for="g in genres" :key="g" :value="g">{{ g }}</option></select>
      </label>
    </div>
    <ActionMessage v-if="actionError" kind="error" :text="actionError" />

    <StateMessage v-if="store.status === 'idle' || store.status === 'loading'" kind="loading">Loading …</StateMessage>
    <StateMessage v-else-if="store.status === 'error'" kind="error" @retry="store.load()">Could not load your titles: {{ store.error }}</StateMessage>
    <StateMessage v-else-if="!base.length" kind="empty">
      {{ watchlist ? "Your watchlist is empty. Add a movie or series you want to watch." : "No titles yet. Add a movie or series you watched." }}
    </StateMessage>
    <StateMessage v-else-if="!shown.length" kind="empty">
      No titles match these filters.
      <template #action><button type="button" class="pill-btn ghost" @click="clearFilters">Clear filters</button></template>
    </StateMessage>
    <ul v-else class="w-grid" :aria-label="watchlist ? 'Watchlist' : 'Library'">
      <li v-for="title in shown" :key="title.id" class="item">
        <TitleCard :title="title" @open="openId = title.id" />
        <button v-if="watchlist" type="button" class="pill-btn ghost" :aria-label="`Mark ${title.name} watched`"
          :aria-busy="marking === title.id" :disabled="!!marking" @click="markWatched(title)">Mark watched</button>
      </li>
    </ul>
    <p class="w-attribution">{{ TITLE_ATTRIBUTION }}</p>

    <AddTitle :open="adding" :status="watchlist ? 'watchlist' : undefined" @close="adding = false" @added="added" />
    <ShareDialog v-if="!watchlist" :open="sharing" :filtered-ids="filtering ? shown.map((t) => t.id) : null" @close="sharing = false" />
    <TitleDrawer v-if="opened" :key="opened.id" :title="opened" @close="openId = ''" />
  </div>
</template>

<style scoped>
.search { flex: 1 1 12rem; }
.item { display: flex; flex-direction: column; justify-content: space-between; gap: 8px; min-width: 0; }
</style>

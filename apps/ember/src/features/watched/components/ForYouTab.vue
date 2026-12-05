<script setup lang="ts">
import { ActionMessage } from "@citadel/ui";
import { computed, onMounted, ref } from "vue";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import { errorMessage } from "../../../utils/errors";
import { watchedClient, type Recommendation } from "../api/WatchedClient";
import { MEDIA_LABEL, TITLE_ATTRIBUTION } from "../labels";
import { useWatchedStore } from "../stores/watched";
import PosterBox from "./PosterBox.vue";

/** What to watch next: suggestions from highly rated titles, what is popular this week, and what already waits on the watchlist. */
const store = useWatchedStore();
const items = ref<Recommendation[]>([]);
const popular = ref<Recommendation[]>([]);
const note = ref("");
const loading = ref(true);
const loadError = ref("");
const actionError = ref("");
const busy = ref("");
const groups = computed(() => [
  { title: "Suggested for you", items: items.value },
  { title: "Popular this week", items: popular.value },
].filter((group) => group.items.length));
const waiting = computed(() => store.titles.filter((t) => t.status === "watchlist"));
const key = (item: Recommendation) => `${item.media}-${item.tmdb_id}`;

async function load(): Promise<void> {
  loading.value = true;
  loadError.value = "";
  try {
    const answer = await watchedClient.recommendations();
    items.value = answer.items;
    popular.value = answer.popular ?? []; // a server not yet updated sends none
    note.value = answer.note;
  } catch (err) {
    loadError.value = errorMessage(err);
  } finally {
    loading.value = false;
  }
}
onMounted(load);

/** Runs one action on a suggestion and takes its card away when the server accepted it. */
async function act(item: Recommendation, action: string, work: () => Promise<unknown>): Promise<void> {
  if (busy.value) return;
  busy.value = `${action}-${key(item)}`;
  actionError.value = "";
  try {
    await work();
    items.value = items.value.filter((other) => key(other) !== key(item));
    popular.value = popular.value.filter((other) => key(other) !== key(item));
  } catch (err) {
    actionError.value = errorMessage(err);
  } finally {
    busy.value = "";
  }
}

const addToList = (item: Recommendation) => act(item, "add", async () => {
  if (!await store.add({ media: item.media, tmdb_id: item.tmdb_id, status: "watchlist" })) throw new Error(store.error || "Not added.");
});
const hide = (item: Recommendation) => act(item, "hide", () => watchedClient.hide(item.media, item.tmdb_id));
</script>

<template>
  <div class="w-panel">
    <StateMessage v-if="loading" kind="loading">Looking for suggestions …</StateMessage>
    <StateMessage v-else-if="loadError" kind="error" @retry="load">Suggestions unavailable: {{ loadError }}</StateMessage>
    <template v-else>
      <p v-if="note" class="w-muted" role="status">{{ note }}</p>
      <ActionMessage v-if="actionError" kind="error" :text="actionError" />
      <StateMessage v-if="!groups.length && !note" kind="empty">No new suggestions right now.</StateMessage>
      <section v-for="(group, index) in groups" :key="group.title" class="suggestion-section" :aria-label="group.title">
        <div class="w-shelf-heading" :class="{ 'w-first-section': index === 0 }">
          <h3>{{ group.title }}</h3>
          <span class="w-muted">{{ group.items.length }} {{ group.items.length === 1 ? "title" : "titles" }}</span>
        </div>
        <ul class="w-grid w-poster-grid">
          <li v-for="item in group.items" :key="key(item)" class="suggestion">
            <PosterBox :path="item.poster_path" :name="item.name" />
            <strong class="title-name">{{ item.name }}</strong>
            <p class="w-muted">{{ [item.year, MEDIA_LABEL[item.media]].filter(Boolean).join(" · ") }}</p>
            <p v-if="item.because.length" class="w-muted">Because you liked {{ item.because.join(", ") }}</p>
            <div class="actions">
              <button type="button" class="pill-btn ghost" :aria-label="`Add ${item.name} to watchlist`" :aria-busy="busy === `add-${key(item)}`" :disabled="!!busy" @click="addToList(item)">Add to watchlist</button>
              <button type="button" class="link-btn" :aria-label="`Hide ${item.name}`" :aria-busy="busy === `hide-${key(item)}`" :disabled="!!busy" @click="hide(item)">Hide</button>
            </div>
          </li>
        </ul>
      </section>
      <section v-if="waiting.length" class="suggestion-section" aria-label="Already on your watchlist">
        <div class="w-shelf-heading" :class="{ 'w-first-section': !groups.length }"><h3>Already on your watchlist</h3></div>
        <ul class="w-list">
          <li v-for="title in waiting" :key="title.id">
            <span class="w-what">{{ title.name }}<span class="w-muted"> · {{ [title.year, MEDIA_LABEL[title.media]].filter(Boolean).join(" · ") }}</span></span>
          </li>
        </ul>
      </section>
    </template>
    <p class="w-attribution">{{ TITLE_ATTRIBUTION }}</p>
  </div>
</template>

<style scoped>
.suggestion-section { display: grid; gap: 14px; }
.suggestion { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.suggestion > :first-child { margin-bottom: 3px; }
.title-name { overflow-wrap: anywhere; }
.actions { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; margin-top: auto; padding-top: 6px; }
.actions .pill-btn { max-width: 100%; white-space: normal; }
</style>

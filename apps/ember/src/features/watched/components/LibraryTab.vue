<script setup lang="ts">
import { ActionMessage, ConfirmModal, PageLayout, PanelHelp, RecordDrawer, SelectableCard } from "@citadel/ui";
import "@citadel/ui/infoPage.css";
import { computed, nextTick, onMounted, onScopeDispose, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import SearchField from "../../../components/ui/lists/SearchField.vue";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import { errorMessage } from "../../../utils/errors";
import { matchesWords } from "../../../utils/search";
import { watchedClient, type DiscoveryShelf, type Recommendation, type WatchPlaylist, type WatchSeason, type WatchTitle } from "../api/WatchedClient";
import { MEDIA_LABEL, TITLE_ATTRIBUTION } from "../labels";
import { useWatchedStore } from "../stores/watched";
import AddTitle from "./AddTitle.vue";
import PosterBox from "./PosterBox.vue";
import ShareDialog from "./ShareDialog.vue";
import SharedTab from "./SharedTab.vue";
import TitleCard from "./TitleCard.vue";
import TitleDrawer from "./TitleDrawer.vue";

type Item = WatchTitle | Recommendation;
type ShelfId = "continue" | DiscoveryShelf | "playlists";
const formats = [{ value: "movie", label: "Films" }, { value: "series", label: "Series" }] as const;
const store = useWatchedStore();
const route = useRoute();
const legacyTab = route.query.tab;
const query = ref("");
const filtersOpen = ref(false);
const selectedFormats = ref<WatchTitle["media"][]>([]);
const expanded = ref<ShelfId | undefined>(legacyTab === "foryou" ? "for-you" : legacyTab === "watchlist" || legacyTab === "shared" ? "playlists" : undefined);
const playlistId = ref(legacyTab === "watchlist" ? "watch-next" : "");
const titleId = ref("");
const recommendation = ref<Recommendation>();
const creating = ref(false);
const adding = ref(false);
const sharing = ref(false);
const sharesOpen = ref(legacyTab === "shared");
const playlistName = ref("");
const removing = ref<WatchPlaylist>();
const busy = ref("");
const actionError = ref("");
const announcement = ref("");
const personalized = ref<Recommendation[]>([]);
const suggestions = ref<Recommendation[]>([]);
const recommendationNote = ref("");
const recLoading = ref(true);
const recError = ref("");
type DiscoveryProgress = { page: number | null; pending: boolean; message: string; error: string };
const discovery = reactive<Record<DiscoveryShelf, DiscoveryProgress>>({
  "for-you": { page: 1, pending: false, message: "", error: "" },
  suggestions: { page: 1, pending: false, message: "", error: "" },
});
const custom = ref<WatchPlaylist[]>([]);
const listsLoading = ref(true);
const listsError = ref("");
const seasons = ref(new Map<number, WatchSeason | null>());
const seasonRequests = new Set<number>();
let active = true;
onScopeDispose(() => { active = false; });

const key = (item: Item) => "id" in item ? item.id : item.media + ":" + item.tmdb_id;
const isDiscoveryShelf = (id: ShelfId): id is DiscoveryShelf => id === "for-you" || id === "suggestions";
const queued = (title: WatchTitle) => title.watch_next ?? title.status === "watchlist";
const match = (title: Item) => (!selectedFormats.value.length || selectedFormats.value.includes(title.media)) &&
  matchesWords(query.value, title.name, title.genres.join(" "), "review" in title ? title.review : "");
const libraryById = computed(() => new Map(store.titles.map(title => [title.id, title])));
const catalog = computed(() => new Map(store.titles.filter(title => title.tmdb_id !== null)
  .map(title => [title.media + ":" + title.tmdb_id, title])));
const playlists = computed<WatchPlaylist[]>(() => [
  { id: "watch-next", name: "Watch Next", title_ids: store.titles.filter(queued).map(title => title.id) },
  { id: "favorites", name: "Favorites", title_ids: store.titles.filter(title => title.favorite).map(title => title.id) },
  { id: "all", name: "All titles", title_ids: store.titles.map(title => title.id) },
  ...custom.value,
]);
const currentPlaylist = computed(() => playlists.value.find(list => list.id === playlistId.value));
const selectedTitle = computed(() => libraryById.value.get(titleId.value));

function members(list: WatchPlaylist) {
  return list.title_ids.flatMap(id => {
    const title = libraryById.value.get(id);
    return title ? [title] : [];
  });
}

const shownPlaylists = computed(() => playlists.value.filter(list =>
  (!selectedFormats.value.length && matchesWords(query.value, list.name)) || members(list).some(match),
));
const shelves = computed<{ id: ShelfId; name: string; items: Item[] }[]>(() => [
  { id: "continue", name: "Continue Watching", items: store.titles.filter(title => title.status === "watching").filter(match) },
  { id: "for-you", name: "For you", items: personalized.value.filter(match) },
  { id: "suggestions", name: "Suggestions", items: suggestions.value.filter(match) },
  { id: "playlists", name: "Playlists", items: currentPlaylist.value ? members(currentPlaylist.value).filter(match) : [] },
]);
const count = (size: number, noun = "title") => size + " " + noun + (size === 1 ? "" : "s");
const isRecommendation = (item: Item): item is Recommendation => !("id" in item);
const isQueued = (item: Item) => {
  const title = libraryTitle(item);
  return !!title && queued(title);
};

async function loadRecommendations() {
  recLoading.value = true;
  recError.value = "";
  try {
    const result = await watchedClient.recommendations();
    personalized.value = result.items;
    const primary = new Set(result.items.map(key));
    suggestions.value = (result.popular ?? []).filter(item => !primary.has(key(item)));
    recommendationNote.value = result.note;
  } catch (err) {
    recError.value = errorMessage(err);
  } finally {
    recLoading.value = false;
  }
}

async function searchMore(shelf: DiscoveryShelf) {
  const progress = discovery[shelf];
  if (progress.page === null || progress.pending) return;
  progress.pending = true;
  progress.message = progress.error = "";
  try {
    const batch = await watchedClient.moreRecommendations(shelf, progress.page);
    if (!active) return;
    const seen = new Set([...personalized.value.map(key), ...suggestions.value.map(key), ...catalog.value.keys()]);
    const fresh = batch.items.filter(item => {
      const id = key(item);
      if (seen.has(id)) return false;
      seen.add(id);
      return true;
    });
    const target = shelf === "for-you" ? personalized : suggestions;
    target.value.push(...fresh);
    progress.page = batch.next_page;
    const visible = fresh.filter(match).length;
    const added = visible ? `Added ${count(visible)}.` : "";
    progress.message = progress.page === null ? [added, "No more titles available."].filter(Boolean).join(" ")
      : added || "No new matches in this batch.";
  } catch (err) {
    progress.error = errorMessage(err);
  } finally {
    progress.pending = false;
  }
}

async function loadPlaylists() {
  listsLoading.value = true;
  listsError.value = "";
  try {
    custom.value = await watchedClient.playlists();
  } catch (err) {
    listsError.value = errorMessage(err);
  } finally {
    listsLoading.value = false;
  }
}
onMounted(() => { void loadRecommendations(); void loadPlaylists(); });

function toggleFormat(media: WatchTitle["media"]) {
  selectedFormats.value = selectedFormats.value.includes(media)
    ? selectedFormats.value.filter(value => value !== media) : [...selectedFormats.value, media];
}

function toggleShelf(id: ShelfId) {
  expanded.value = expanded.value === id ? undefined : id;
  if (!expanded.value) playlistId.value = "";
}

async function openPlaylist(list: WatchPlaylist) {
  expanded.value = "playlists";
  playlistId.value = list.id;
  await nextTick();
  document.getElementById("watched-back-playlists")?.focus();
}

async function closePlaylist() {
  const id = playlistId.value;
  playlistId.value = "";
  await nextTick();
  (document.getElementById("watched-list-" + id) ?? document.getElementById("watched-toggle-playlists"))?.focus();
}

async function loadSeason(item: Item) {
  const id = item.tmdb_id;
  if (item.media !== "series" || !id || seasons.value.has(id) || seasonRequests.has(id)) return;
  seasonRequests.add(id);
  try {
    seasons.value.set(id, await watchedClient.latestSeason(id));
  } catch {
    // Catalog metadata is optional. The title and its saved records stay available.
  } finally {
    seasonRequests.delete(id);
  }
}

function openTitle(item: Item) {
  actionError.value = "";
  void loadSeason(item);
  if (isRecommendation(item)) recommendation.value = item;
  else titleId.value = item.id;
}

function titleAdded(id: string) {
  adding.value = false;
  const title = libraryById.value.get(id);
  if (!title) return;
  openTitle(title);
  if (playlistId.value === "watch-next" && !queued(title))
    void act("watch-next", () => saveMembership(title, { watch_next: true }));
}

async function act(id: string, work: () => Promise<void>) {
  if (busy.value) return;
  busy.value = id;
  actionError.value = "";
  try { await work(); }
  catch (err) { actionError.value = errorMessage(err); }
  finally { busy.value = ""; }
}

async function saveMembership(title: WatchTitle, fields: { favorite?: boolean; watch_next?: boolean }) {
  if (!await store.save(title.id, { updated_at: title.updated_at, ...fields }))
    throw new Error(store.error || "Playlist change could not be saved.");
}

const libraryTitle = (item: Item) => "id" in item ? item : catalog.value.get(key(item));

/** The library title for a card; a suggestion is added first, kept off Watch Next. */
async function ensureTitle(item: Item): Promise<WatchTitle> {
  const known = libraryTitle(item);
  if (known) return known;
  const added = await store.add({ media: item.media, tmdb_id: item.tmdb_id ?? undefined, status: "watchlist" });
  if (!added) throw new Error(store.error || "Title could not be added.");
  await saveMembership(added, { watch_next: false });
  return libraryById.value.get(added.id) ?? added;
}

/** Adds to Watch Next, or takes it off again when it is already there. The title stays in the library. */
function bookmark(item: Item) {
  void act(key(item), async () => {
    const title = libraryTitle(item);
    if (title && queued(title)) {
      await saveMembership(title, { watch_next: false });
      announcement.value = "Removed " + item.name + " from Watch Next.";
      return;
    }
    const added = title ?? await store.add({ media: item.media, tmdb_id: item.tmdb_id ?? undefined, status: "watchlist" });
    if (!active) return;
    if (!added) throw new Error(store.error || "Title could not be added.");
    if (!queued(added)) await saveMembership(added, { watch_next: true });
    announcement.value = "Added " + item.name + " to Watch Next.";
  });
}

/** Favorites: toggles at once when the rating is complete, otherwise opens the title to finish it. */
function favorite(item: Item) {
  const title = libraryTitle(item);
  if (title && (title.favorite || rated(title))) return toggleFavorite(title);
  void act(key(item), async () => {
    const target = await ensureTitle(item);
    if (!active) return;
    recommendation.value = undefined;
    titleId.value = target.id;
    await nextTick(); // opening a title resets these, so they are set after it
    favoritePending.value = true;
  });
}

function pickPlaylist(item: Item) {
  void act(key(item), async () => {
    const target = await ensureTitle(item);
    if (!active) return;
    recommendation.value = undefined;
    titleId.value = target.id;
    await nextTick();
    choosingPlaylist.value = true;
  });
}

function hideRecommendation(item: Recommendation) {
  void act(key(item), async () => {
    await watchedClient.hide(item.media, item.tmdb_id);
    personalized.value = personalized.value.filter(other => key(other) !== key(item));
    suggestions.value = suggestions.value.filter(other => key(other) !== key(item));
    recommendation.value = undefined;
    announcement.value = "Hidden " + item.name + ".";
  });
}

const contains = (list: WatchPlaylist, title: WatchTitle) => list.title_ids.includes(title.id);
const rated = (title: WatchTitle) => title.effective_rating !== null && !!title.review.trim();
const favoritePending = ref(false);
const choosingPlaylist = ref(false);
watch(titleId, () => { favoritePending.value = false; choosingPlaylist.value = false; });
// A title joins Favorites only once its rating is complete: a star rating and a saved review.
watch(() => selectedTitle.value && rated(selectedTitle.value), done => {
  const title = selectedTitle.value;
  if (!done || !favoritePending.value || !title || title.favorite) return;
  favoritePending.value = false;
  void act("favorites", async () => {
    await saveMembership(title, { favorite: true });
    announcement.value = "Added to Favorites.";
  });
});

function toggleWatchNext(title: WatchTitle) {
  const included = !queued(title);
  void act("watch-next", async () => {
    await saveMembership(title, { watch_next: included });
    announcement.value = included ? "Added to Watch Next." : "Removed from Watch Next.";
  });
}

function toggleFavorite(title: WatchTitle) {
  if (!title.favorite && !rated(title)) {
    favoritePending.value = !favoritePending.value;
    return;
  }
  favoritePending.value = false;
  void act("favorites", async () => {
    await saveMembership(title, { favorite: !title.favorite });
    announcement.value = title.favorite ? "Removed from Favorites." : "Added to Favorites.";
  });
}

function toggleMembership(list: WatchPlaylist, title: WatchTitle) {
  const included = !contains(list, title);
  void act(list.id, async () => {
    const changed = await watchedClient.setPlaylistTitle(list.id, title.id, included);
    custom.value = custom.value.map(other => other.id === changed.id ? changed : other);
    announcement.value = included ? "Added to " + list.name + "." : "Removed from " + list.name + ".";
  });
}

function startPlaylist() {
  playlistName.value = "";
  actionError.value = "";
  creating.value = true;
}

function createPlaylist() {
  const name = playlistName.value.trim();
  if (!name) return;
  void act("create", async () => {
    const list = await watchedClient.createPlaylist(name);
    custom.value.push(list);
    query.value = "";
    selectedFormats.value = [];
    creating.value = false;
    await openPlaylist(list);
  });
}

function deletePlaylist() {
  const list = removing.value;
  if (!list) return;
  void act("delete", async () => {
    try {
      await watchedClient.removePlaylist(list.id);
      custom.value = custom.value.filter(other => other.id !== list.id);
      await closePlaylist();
    } finally {
      removing.value = undefined;
    }
  });
}
</script>

<template>
  <PageLayout class="watched info-content w-workspace" title="Watched" wide>
    <template #actions>
      <div class="brain-header w-toolbar">
        <div class="brain-actions">
          <PanelHelp title="Watched">Browse movies and series, find something to watch, and organize private playlists.</PanelHelp>
          <button class="admin-icon accent" type="button" aria-label="Create playlist" title="Create playlist"
            :disabled="listsLoading" @click="startPlaylist">
            <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
          </button>
          <button class="admin-icon brain-filter-button" :class="{ 'has-filters': selectedFormats.length }" type="button"
            aria-label="Library filters" title="Library filters" :aria-expanded="filtersOpen"
            aria-controls="watched-filters" @click="filtersOpen = !filtersOpen">
            <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M7 12h10m-7 6h4" /></svg>
          </button>
          <SearchField v-model="query" class="w-search" label="Search library" placeholder="Search…" maxlength="200" />
        </div>
      </div>
    </template>

    <div v-show="filtersOpen" id="watched-filters" class="brain-filters" role="group" aria-label="Title format">
      <button v-for="format in formats" :key="format.value" class="chip" type="button"
        :aria-pressed="selectedFormats.includes(format.value)" @click="toggleFormat(format.value)">{{ format.label }}</button>
    </div>
    <p class="sr-only" role="status">{{ announcement }}</p>
    <ActionMessage v-if="actionError && !creating && !selectedTitle && !recommendation" kind="error" :text="actionError" />
    <StateMessage v-if="store.status === 'error'" kind="error" @retry="store.load()">Could not load your titles: {{ store.error }}</StateMessage>

    <section v-for="shelf in shelves" v-show="!expanded || expanded === shelf.id" :key="shelf.id"
      class="w-shelf" :class="{ 'w-isolated': expanded === shelf.id }" :aria-label="shelf.name">
      <header class="w-shelf-header">
        <template v-if="shelf.id === 'playlists' && currentPlaylist">
          <button id="watched-back-playlists" class="link-btn w-shelf-link" type="button" @click="closePlaylist">All playlists</button>
          <h2 class="w-shelf-title">{{ currentPlaylist.name }}</h2>
        </template>
        <h2 v-else class="w-shelf-title">{{ shelf.name }}</h2>
        <span class="w-shelf-count" role="status">{{ shelf.id === 'playlists' && !currentPlaylist
          ? count(shownPlaylists.length, "playlist") : count(shelf.items.length) }}</span>
        <button :id="'watched-toggle-' + shelf.id" class="link-btn w-shelf-link" type="button"
          :aria-label="(expanded === shelf.id ? 'Collapse ' : 'View more ') + shelf.name"
          :aria-expanded="expanded === shelf.id" @click="toggleShelf(shelf.id)">
          {{ expanded === shelf.id ? '<< Collapse' : 'View More >>' }}
        </button>
      </header>

      <div v-if="expanded === shelf.id && isDiscoveryShelf(shelf.id) && !recLoading && !recError" class="w-row w-discovery-tools">
        <button class="pill-btn ghost" type="button" :aria-busy="discovery[shelf.id].pending"
          :disabled="discovery[shelf.id].pending || discovery[shelf.id].page === null" @click="searchMore(shelf.id)">
          Search for more
        </button>
        <p v-if="discovery[shelf.id].message" class="w-muted" role="status">{{ discovery[shelf.id].message }}</p>
        <ActionMessage v-if="discovery[shelf.id].error" kind="error" :text="discovery[shelf.id].error" />
      </div>

      <template v-if="shelf.id === 'playlists'">
        <div v-if="expanded === 'playlists'" class="w-row w-playlist-tools">
          <template v-if="currentPlaylist">
            <button v-if="currentPlaylist.id === 'all' || currentPlaylist.id === 'watch-next'" class="link-btn" type="button"
              data-test="add-title" @click="adding = true">Add title</button>
            <button v-if="currentPlaylist.title_ids.length" class="link-btn" type="button" @click="sharing = true">Share playlist</button>
            <button v-if="custom.some(list => list.id === currentPlaylist?.id)" class="link-btn danger" type="button"
              @click="removing = currentPlaylist">Remove playlist</button>
          </template>
          <button v-else class="link-btn" type="button" @click="sharesOpen = true">Shared lists</button>
        </div>
        <StateMessage v-if="listsError" kind="error" @retry="loadPlaylists">Could not load custom playlists: {{ listsError }}</StateMessage>
      </template>
      <template v-if="shelf.id === 'playlists' && !currentPlaylist">
        <ul v-if="shownPlaylists.length" class="w-posters" :class="{ 'w-rail': !expanded }"
          aria-label="Playlists" :tabindex="!expanded ? 0 : undefined">
          <li v-for="list in shownPlaylists" :key="list.id">
            <SelectableCard :id="'watched-list-' + list.id" class="w-cover w-playlist-cover" :aria-label="list.name" @click="openPlaylist(list)">
              <PosterBox :path="members(list).find(title => title.poster_path)?.poster_path ?? ''" :name="list.name" cover-only />
            </SelectableCard>
            <p class="w-cover-title" aria-hidden="true">{{ list.name }}</p>
            <p class="w-muted">{{ count(list.title_ids.length) }}</p>
          </li>
        </ul>
        <StateMessage v-else kind="empty">No matching playlists.</StateMessage>
        <StateMessage v-if="listsLoading" kind="loading">Loading playlists…</StateMessage>
      </template>
      <template v-else>
        <StateMessage v-if="isDiscoveryShelf(shelf.id) && recLoading" kind="loading">Loading recommendations…</StateMessage>
        <StateMessage v-else-if="isDiscoveryShelf(shelf.id) && recError" kind="error"
          @retry="loadRecommendations">{{ recError }}</StateMessage>
        <StateMessage v-else-if="shelf.id === 'continue' && (store.status === 'idle' || store.status === 'loading')" kind="loading">Loading titles…</StateMessage>
        <ul v-else-if="shelf.items.length" class="w-posters" :class="{ 'w-rail': !expanded }"
          :aria-label="shelf.id === 'playlists' ? currentPlaylist?.name : shelf.name" :tabindex="!expanded ? 0 : undefined">
          <li v-for="item in shelf.items" :key="key(item)">
            <TitleCard :title="item" :latest="item.tmdb_id ? seasons.get(item.tmdb_id) : undefined"
              @open="openTitle(item)" @preview="loadSeason(item)">
              <template #actions>
                <div class="w-card-actions">
                  <button class="admin-icon w-bookmark" :class="{ 'w-bookmarked': isQueued(item) }" type="button" :aria-busy="busy === key(item)"
                    :aria-disabled="!!busy"
                    :aria-label="isQueued(item) ? 'Remove ' + item.name + ' from Watch Next' : 'Add ' + item.name + ' to Watch Next'"
                    :title="isQueued(item) ? 'In Watch Next, press to remove' : 'Add to Watch Next'" @click="bookmark(item)">
                    <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 5a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v15l-6-4-6 4z" /></svg>
                  </button>
                  <button class="admin-icon w-bookmark" :class="{ 'w-bookmarked': libraryTitle(item)?.favorite }" type="button"
                    :aria-disabled="!!busy"
                    :aria-label="libraryTitle(item)?.favorite ? 'Remove ' + item.name + ' from Favorites' : 'Add ' + item.name + ' to Favorites'"
                    :title="libraryTitle(item)?.favorite ? 'In Favorites, press to remove' : 'Add to Favorites'" @click="favorite(item)">
                    <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z" /></svg>
                  </button>
                  <button class="admin-icon w-bookmark" type="button" :aria-disabled="!!busy"
                    :aria-label="'Add ' + item.name + ' to a playlist'" title="Add to playlist" @click="pickPlaylist(item)">
                    <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h11M4 12h7M4 17h7M17 14v6M14 17h6" /></svg>
                  </button>
                </div>
              </template>
            </TitleCard>
          </li>
        </ul>
        <StateMessage v-else kind="empty">{{ query || selectedFormats.length ? "No matching titles."
          : shelf.id === "for-you" && recommendationNote ? recommendationNote : "No titles yet." }}</StateMessage>
      </template>
    </section>
    <p class="w-attribution">{{ TITLE_ATTRIBUTION }}</p>

    <RecordDrawer :open="creating" title="Create playlist" :busy="busy === 'create'" @close="creating = false">
      <template #help><PanelHelp title="Create playlist">Create a private list, then add titles from their details.</PanelHelp></template>
      <form class="w-panel" @submit.prevent="createPlaylist">
        <label class="w-field">Playlist name <input v-model="playlistName" autofocus required maxlength="120" /></label>
        <ActionMessage v-if="actionError" kind="error" :text="actionError" />
        <button class="pill-btn primary" type="submit" :aria-busy="busy === 'create'" :disabled="!!busy || !playlistName.trim()">Create playlist</button>
      </form>
    </RecordDrawer>

    <RecordDrawer :open="!!recommendation" :title="recommendation?.name ?? ''" :busy="!!busy" @close="recommendation = undefined">
      <div v-if="recommendation" class="w-panel">
        <div class="w-recommendation">
          <div class="w-detail-art"><PosterBox :path="recommendation.poster_path" :name="recommendation.name" /></div>
          <div class="w-what">
            <p class="w-muted">{{ [recommendation.year, MEDIA_LABEL[recommendation.media], ...recommendation.genres].filter(Boolean).join(" · ") }}</p>
            <template v-if="recommendation.tmdb_id && seasons.get(recommendation.tmdb_id)">
              <p class="w-muted">Latest season {{ seasons.get(recommendation.tmdb_id)?.season }} · {{ seasons.get(recommendation.tmdb_id)?.episode_count }} episodes</p>
            </template>
            <p v-if="recommendation.because.length" class="w-muted">Because you liked {{ recommendation.because.join(", ") }}</p>
            <p v-if="recommendation.overview" class="w-text">{{ recommendation.overview }}</p>
          </div>
        </div>
        <ActionMessage v-if="actionError" kind="error" :text="actionError" />
        <div class="w-row">
          <button class="pill-btn primary" type="button" :disabled="!!busy"
            @click="bookmark(recommendation)">{{ isQueued(recommendation) ? "Remove from Watch Next" : "Add to Watch Next" }}</button>
          <button class="pill-btn ghost" type="button" :disabled="!!busy" @click="favorite(recommendation)">Add to Favorites</button>
          <button class="pill-btn ghost" type="button" :disabled="!!busy" @click="pickPlaylist(recommendation)">Add to playlist</button>
          <button class="link-btn" type="button" :disabled="!!busy" @click="hideRecommendation(recommendation)">Hide recommendation</button>
        </div>
      </div>
    </RecordDrawer>

    <ConfirmModal :open="!!removing" title="Remove playlist?" :message="'Remove ' + (removing?.name ?? '') + '? Its titles stay in your library.'"
      confirm-label="Remove playlist" :busy="busy === 'delete'" danger @confirm="deletePlaylist" @close="removing = undefined" />
    <AddTitle :open="adding" :status="playlistId === 'watch-next' ? 'watchlist' : undefined" @close="adding = false" @added="titleAdded" />
    <RecordDrawer :open="sharesOpen" title="Shared lists" @close="sharesOpen = false">
      <SharedTab v-if="sharesOpen" />
    </RecordDrawer>
    <ShareDialog v-if="sharing && currentPlaylist" :open="sharing"
      :playlist-ids="currentPlaylist.id === 'all' ? undefined : currentPlaylist.title_ids" @close="sharing = false" />
    <TitleDrawer v-if="selectedTitle" :key="selectedTitle.id" :title="selectedTitle"
      :latest="selectedTitle.tmdb_id ? seasons.get(selectedTitle.tmdb_id) : undefined" @close="titleId = ''; actionError = ''">
      <fieldset class="w-membership">
        <legend>Add to</legend>
        <ActionMessage v-if="actionError" kind="error" :text="actionError" />
        <div class="w-row">
          <button class="pill-btn ghost" type="button" :disabled="!!busy" :aria-busy="busy === 'watch-next'"
            @click="toggleWatchNext(selectedTitle)">{{ queued(selectedTitle) ? "Remove from Watch Next" : "Add to Watch Next" }}</button>
          <button class="pill-btn ghost" type="button" :disabled="!!busy" :aria-busy="busy === 'favorites'"
            :aria-describedby="favoritePending ? 'watched-favorite-help' : undefined" @click="toggleFavorite(selectedTitle)">
            {{ selectedTitle.favorite ? "Remove from Favorites" : favoritePending ? "Cancel Favorites" : "Add to Favorites" }}</button>
          <button class="pill-btn ghost" type="button" :aria-expanded="choosingPlaylist" aria-controls="watched-playlist-choices"
            @click="choosingPlaylist = !choosingPlaylist">Add to playlist</button>
        </div>
        <p v-if="favoritePending" id="watched-favorite-help" class="w-muted" role="status">
          Give it a star rating and save a review above. It joins Favorites once both are done.</p>
        <div v-if="choosingPlaylist" id="watched-playlist-choices">
          <p v-if="!custom.length" class="w-muted">No playlists yet. Create one from the Playlists shelf.</p>
          <div v-else class="w-row">
            <button v-for="list in custom" :key="list.id" class="pill-btn ghost" type="button" :disabled="!!busy"
              :aria-pressed="contains(list, selectedTitle)" :aria-busy="busy === list.id"
              @click="toggleMembership(list, selectedTitle)">{{ list.name }}</button>
          </div>
        </div>
      </fieldset>
    </TitleDrawer>
  </PageLayout>
</template>

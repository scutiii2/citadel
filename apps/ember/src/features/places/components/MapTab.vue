<script setup lang="ts">
import { ActionMessage } from "@citadel/ui";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import SearchField from "../../../components/ui/lists/SearchField.vue";
import { errorMessage } from "../../../utils/errors";
import { placesClient, type Hit, type Place } from "../api/PlacesClient";
import type { Prefill } from "../filters";
import { CATEGORY_LABEL, nearAddress, OSM_ATTRIBUTION } from "../labels";
import { LANDMARK_KINDS, mergeLandmarks } from "../nearby";
import PlacesMap from "./PlacesMap.vue";

/** Opens on the viewer's surroundings with the landmarks there. Search OpenStreetMap (on submit only,
 * per its usage policy), or click the map to drop a pin. */
/** `places` are the filtered pins; `saved` is every saved place. */
const props = defineProps<{ places: Place[]; saved: Place[] }>();
const emit = defineEmits<{ open: [id: string]; add: [prefill: Prefill] }>();

const map = ref<InstanceType<typeof PlacesMap>>();
const query = ref("");
const results = ref<Hit[]>();
const searching = ref(false);
const error = ref("");
const dropped = ref<{ lat: number; lon: number; hit: Hit | null; busy: boolean } | null>(null);
let searches = 0;
let picks = 0;

const me = ref<{ lat: number; lon: number } | null>(null);
const locating = ref(false);
const locationNote = ref("");
const landmarks = ref<Hit[]>([]);
const looking = ref(false);
const landmarkNote = ref("");
let lookups = 0;
let alive = true;
let giveUp: ReturnType<typeof setTimeout> | undefined;
onBeforeUnmount(() => { alive = false; clearTimeout(giveUp); });

/** What is saved is read from the store's places, so it follows an add or a delete made after the lookup. */
const savedIds = computed(() => new Map(props.saved.filter((p) => p.osm_ref).map((p) => [p.osm_ref, p.id])));
const marked = (hits: Hit[]): Hit[] => hits.map((hit) => ({ ...hit, saved_id: savedIds.value.get(hit.osm_ref) ?? null }));
const found = computed(() => results.value && marked(results.value));
const around = computed(() => marked(landmarks.value));

/** One request per kind, all at once; each kind joins the list the moment its answer arrives. */
async function showLandmarks(lat: number, lon: number): Promise<void> {
  const run = ++lookups;
  looking.value = true;
  landmarkNote.value = "";
  landmarks.value = [];
  let failure = "";
  await Promise.all(LANDMARK_KINDS.map(async (kind) => {
    try {
      const hits = await placesClient.nearby(lat, lon, kind);
      if (run === lookups) landmarks.value = mergeLandmarks(landmarks.value, hits, lat, lon);
    } catch (err) {
      failure = errorMessage(err);
    }
  }));
  if (run !== lookups) return;
  looking.value = false;
  if (!landmarks.value.length) landmarkNote.value = failure ? `Could not load landmarks: ${failure}` : "No named landmarks within 2 km.";
  else if (failure) landmarkNote.value = `Some landmarks could not be loaded: ${failure}`;
}

/** Browsers give a position only to a secure page (HTTPS, localhost or the Windows app). */
function locate(): void {
  if (!window.isSecureContext || !navigator.geolocation) {
    locationNote.value = "Your location needs an HTTPS address. Click the map to see landmarks around a pin.";
    return;
  }
  locating.value = true;
  locationNote.value = "";
  // The browser's own time limit starts only after the permission prompt is answered, so an unanswered prompt would wait for ever.
  clearTimeout(giveUp);
  giveUp = setTimeout(() => {
    locating.value = false;
    locationNote.value = "No answer yet. Answer the location prompt in the address bar, then tap Near me again.";
  }, 35_000);
  askPosition(true);
}

/** A PC without GPS often cannot answer a precise request, so any failure but a refusal gets a coarse second try. */
function askPosition(precise: boolean): void {
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      if (!alive || !locating.value) return;
      clearTimeout(giveUp);
      locating.value = false;
      me.value = { lat: coords.latitude, lon: coords.longitude };
      map.value?.focus(coords.latitude, coords.longitude, 16);
      void showLandmarks(coords.latitude, coords.longitude);
    },
    (failure) => {
      if (!alive || !locating.value) return;
      const denied = failure.code === failure.PERMISSION_DENIED;
      if (precise && !denied) return askPosition(false);
      clearTimeout(giveUp);
      locating.value = false;
      locationNote.value = denied
        ? "Location is blocked. Allow it for this site to see what is around you."
        : `Your location could not be found (${failure.code === failure.TIMEOUT ? "no answer in time" : "this device gave no position"}). Click the map to see landmarks around a pin.`;
    },
    precise
      ? { enableHighAccuracy: true, timeout: 10_000, maximumAge: 60_000 }
      : { enableHighAccuracy: false, timeout: 20_000, maximumAge: 600_000 },
  );
}
/** Chrome and Edge hide a location prompt that no tap asked for behind a small address-bar icon, so opening the tab asks
 * only when the viewer already allowed it; otherwise the Near me button asks. */
onMounted(async () => {
  const state = await navigator.permissions?.query({ name: "geolocation" }).then((p) => p.state, () => "unknown");
  if (state === "prompt") locationNote.value = "Tap Near me to see what is around you.";
  else locate();
});

function chooseLandmark(hit: Hit): void {
  if (hit.saved_id) emit("open", hit.saved_id);
  else emit("add", fromHit(hit));
}

/** Centre on a search result and list what is around it, with no need for the viewer's own position. */
function lookAround(hit: Hit): void {
  map.value?.focus(hit.lat, hit.lon, 16);
  void showLandmarks(hit.lat, hit.lon);
}

async function search(): Promise<void> {
  const q = query.value.trim();
  if (q.length < 2) return;
  const run = ++searches;
  searching.value = true;
  error.value = "";
  try {
    const hits = await placesClient.search(q);
    if (run === searches) results.value = hits;
  } catch (err) {
    if (run !== searches) return;
    results.value = undefined;
    error.value = errorMessage(err);
  } finally {
    if (run === searches) searching.value = false;
  }
}

const fromHit = (hit: Hit): Prefill => ({
  name: hit.name, lat: hit.lat, lon: hit.lon, category: hit.category as Place["category"], address: hit.address, osm_ref: hit.osm_ref,
});

async function pick(lat: number, lon: number): Promise<void> {
  const run = ++picks;
  dropped.value = { lat, lon, hit: null, busy: true };
  let hit: Hit | null = null;
  try { hit = await placesClient.reverse(lat, lon); } catch { /* The pin can be added with a typed name. */ }
  if (run === picks) dropped.value = { lat, lon, hit, busy: false };
}

function removePin(): void {
  picks++;
  dropped.value = null;
}

function addDropped(): void {
  const pin = dropped.value;
  if (!pin) return;
  removePin();
  // The pin stays where the click was; OpenStreetMap supplies only the words.
  emit("add", pin.hit ? { ...fromHit(pin.hit), lat: pin.lat, lon: pin.lon } : { lat: pin.lat, lon: pin.lon });
}
</script>

<template>
  <form class="places-row" @submit.prevent="search">
    <SearchField v-model="query" class="search" label="Search OpenStreetMap" placeholder="Search OpenStreetMap…" maxlength="200" />
    <button type="submit" class="pill-btn primary" :aria-busy="searching" :disabled="searching || query.trim().length < 2">Search</button>
  </form>
  <ActionMessage v-if="error" kind="error" :text="error" />
  <p v-else-if="found && !found.length" class="places-muted" role="status">Nothing found. Click the map to drop a pin.</p>
  <ul v-if="found?.length" class="places-list" aria-label="Search results">
    <li v-for="hit in found" :key="hit.osm_ref">
      <span class="places-what"><strong>{{ hit.name }}</strong> <span class="places-muted">{{ hit.address }}</span></span>
      <button type="button" class="link-btn" :aria-label="`Show ${hit.name} on the map`" @click="map?.focus(hit.lat, hit.lon)">Show</button>
      <button type="button" class="link-btn" :aria-label="`Landmarks around ${hit.name}`" :disabled="looking" @click="lookAround(hit)">Nearby</button>
      <button v-if="hit.saved_id" type="button" class="pill-btn ghost" :aria-label="`Open ${hit.name}`" @click="emit('open', hit.saved_id)">Open</button>
      <button v-else type="button" class="pill-btn ghost" :aria-label="`Add ${hit.name}`" @click="emit('add', fromHit(hit))">Add</button>
    </li>
  </ul>
  <div class="places-row">
    <button type="button" class="pill-btn ghost" data-test="near-me" :aria-busy="locating" :disabled="locating" @click="locate">Near me</button>
    <span v-if="locationNote" class="places-muted places-what" role="status">{{ locationNote }}</span>
  </div>
  <div v-if="dropped" class="places-row" role="status">
    <span class="places-what">{{ dropped.busy ? "Looking up the pin …" : dropped.hit?.name ?? "Dropped pin" }}</span>
    <button type="button" class="pill-btn primary" :disabled="dropped.busy" @click="addDropped">Add this place</button>
    <button type="button" class="pill-btn ghost" :disabled="looking" @click="showLandmarks(dropped.lat, dropped.lon)">Landmarks here</button>
    <button type="button" class="pill-btn ghost" @click="removePin">Remove pin</button>
  </div>
  <PlacesMap
    ref="map" :places="places" :landmarks="around" :me="me" :dropped="dropped"
    @open="emit('open', $event)" @landmark="chooseLandmark" @pick="pick"
  />
  <p class="places-attribution">{{ OSM_ATTRIBUTION }}</p>
  <slot name="filters" />
  <section v-if="looking || landmarks.length || landmarkNote" class="places-section" aria-label="Landmarks nearby">
    <h4 class="places-heading">Landmarks nearby</h4>
    <p v-if="looking" class="places-muted" role="status">Looking around …</p>
    <p v-else-if="landmarkNote" class="places-muted" role="status">{{ landmarkNote }}</p>
    <ul v-if="landmarks.length" class="places-list">
      <li v-for="hit in around" :key="hit.osm_ref">
        <span class="places-what"><strong>{{ hit.name }}</strong> <span class="places-muted">{{ [CATEGORY_LABEL[hit.category as Place["category"]], nearAddress(hit.name, hit.address)].filter(Boolean).join(" · ") }}</span></span>
        <button type="button" class="link-btn" :aria-label="`Show ${hit.name} on the map`" @click="map?.focus(hit.lat, hit.lon)">Show</button>
        <button type="button" class="pill-btn ghost" :aria-label="`${hit.saved_id ? 'Open' : 'Add'} ${hit.name}`" @click="chooseLandmark(hit)">{{ hit.saved_id ? "Open" : "Add" }}</button>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.search { flex: 1 1 12rem; }
</style>

<script setup lang="ts">
import { ActionMessage } from "@citadel/ui";
import { ref } from "vue";
import SearchField from "../../../components/ui/lists/SearchField.vue";
import { errorMessage } from "../../../utils/errors";
import { placesClient, type Hit, type Place } from "../api/PlacesClient";
import type { Prefill } from "../filters";
import { OSM_ATTRIBUTION } from "../labels";
import PlacesMap from "./PlacesMap.vue";

/** Search OpenStreetMap (on submit only, per its usage policy), or click the map to drop a pin. */
defineProps<{ places: Place[] }>();
const emit = defineEmits<{ open: [id: string]; add: [prefill: Prefill] }>();

const map = ref<InstanceType<typeof PlacesMap>>();
const query = ref("");
const results = ref<Hit[]>();
const searching = ref(false);
const error = ref("");
const dropped = ref<{ lat: number; lon: number; hit: Hit | null; busy: boolean } | null>(null);
let searches = 0;
let picks = 0;

async function search(): Promise<void> {
  const q = query.value.trim();
  if (q.length < 2) return;
  const run = ++searches;
  searching.value = true;
  error.value = "";
  try {
    const found = await placesClient.search(q);
    if (run === searches) results.value = found;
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
  <p v-else-if="results && !results.length" class="places-muted" role="status">Nothing found. Click the map to drop a pin.</p>
  <ul v-if="results?.length" class="places-list" aria-label="Search results">
    <li v-for="hit in results" :key="hit.osm_ref">
      <span class="places-what"><strong>{{ hit.name }}</strong> <span class="places-muted">{{ hit.address }}</span></span>
      <button type="button" class="link-btn" :aria-label="`Show ${hit.name} on the map`" @click="map?.focus(hit.lat, hit.lon)">Show</button>
      <button v-if="hit.saved_id" type="button" class="pill-btn ghost" :aria-label="`Open ${hit.name}`" @click="emit('open', hit.saved_id)">Open</button>
      <button v-else type="button" class="pill-btn ghost" :aria-label="`Add ${hit.name}`" @click="emit('add', fromHit(hit))">Add</button>
    </li>
  </ul>
  <slot name="filters" />
  <div v-if="dropped" class="places-row" role="status">
    <span class="places-what">{{ dropped.busy ? "Looking up the pin …" : dropped.hit?.name ?? "Dropped pin" }}</span>
    <button type="button" class="pill-btn primary" :disabled="dropped.busy" @click="addDropped">Add this place</button>
    <button type="button" class="pill-btn ghost" @click="removePin">Remove pin</button>
  </div>
  <PlacesMap ref="map" :places="places" :dropped="dropped" @open="emit('open', $event)" @pick="pick" />
  <p class="places-attribution">{{ OSM_ATTRIBUTION }}</p>
</template>

<style scoped>
.search { flex: 1 1 12rem; }
</style>

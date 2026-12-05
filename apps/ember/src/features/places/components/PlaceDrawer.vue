<script setup lang="ts">
import { ActionMessage, ConfirmModal, RecordDrawer, StarRating } from "@citadel/ui";
import { computed, ref, watch } from "vue";
import DangerZone from "../../../components/ui/status/DangerZone.vue";
import { errorMessage } from "../../../utils/errors";
import type { Place } from "../api/PlacesClient";
import { CATEGORY_LABEL, STATUS_LABEL, starsText, today } from "../labels";
import { usePlacesStore } from "../stores/places";
import CommentFeed from "./CommentFeed.vue";

/** One place: details, stars, visits, comments and deletion. The parent keys it by place id,
 * so drafts never move from one place to another. */
const props = defineProps<{ place: Place }>();
const emit = defineEmits<{ close: [] }>();
const store = usePlacesStore();

const busy = ref("");
const error = ref("");
let queue: Promise<unknown> = Promise.resolve();
let waiting = 0;

/** Changes run one at a time. Resolves true when the server took the change. */
function act(key: string, work: (current: Place) => Promise<unknown>): Promise<boolean> {
  waiting++;
  const run = queue.then(async () => {
    busy.value = key;
    error.value = "";
    try {
      const current = store.places.find((p) => p.id === props.place.id);
      if (!current) return false;
      await work(current);
      error.value = store.error; // a stale save (409) leaves the server's text there
      return !store.error;
    } catch (err) {
      error.value = errorMessage(err);
      return false;
    } finally {
      if (--waiting === 0) busy.value = "";
    }
  });
  queue = run;
  return run;
}

type Changes = Omit<Parameters<typeof store.save>[1], "updated_at">;
const save = (key: string, changes: Changes) => act(key, (p) => store.save(p.id, { updated_at: p.updated_at, ...changes }));

/** Saves a field when it is left; a refused value goes back to what the server holds. */
function field(event: Event, key: "name" | "category" | "status" | "address" | "tags"): void {
  const input = event.target as HTMLInputElement;
  const held = () => (key === "tags" ? props.place.tags.join(", ") : props.place[key]);
  const value = input.value.trim();
  if (value === held() || (key === "name" && !value)) { input.value = held(); return; }
  const changes = key === "tags" ? { tags: value.split(",").map((t) => t.trim()).filter(Boolean) } : { [key]: value };
  void save(key, changes as Changes).then(() => { input.value = held(); });
}

const stars = ref(props.place.rating);
watch(() => props.place.rating, (value) => { stars.value = value; });
function rate(value: number | null): void {
  stars.value = value;
  void save("rating", { rating: value }).then((taken) => { if (!taken) stars.value = props.place.rating; });
}

const date = ref(today());
const note = ref("");
const visits = computed(() => [...props.place.visits].sort((a, b) => b.date.localeCompare(a.date)));
async function addVisit(): Promise<void> {
  if (!date.value) return;
  if (await act("visit", (p) => store.addVisit(p.id, { date: date.value, note: note.value.trim() }))) note.value = "";
}

/** One pending confirmation for every removal in the drawer. */
const confirming = ref<{ title: string; message: string; label: string; run: () => Promise<unknown> }>();

function askRemoveVisit(row: Place["visits"][number]): void {
  confirming.value = {
    title: "Delete visit?", message: `Delete the visit of ${row.date}?`, label: "Delete visit",
    run: () => act(`visit-${row.id}`, (p) => store.deleteVisit(p.id, row.id)),
  };
}

function askDelete(): void {
  confirming.value = {
    title: "Delete place?", message: `Delete "${props.place.name}" with its rating, visits, comments and photos? This cannot be undone.`,
    label: "Delete place", run: () => act("delete", (p) => store.remove(p.id)),
  };
}

function confirm(): void {
  const pending = confirming.value;
  confirming.value = undefined;
  void pending?.run();
}
</script>

<template>
  <RecordDrawer :open="true" :title="place.name" :busy="!!busy" @close="emit('close')">
    <div class="places-panel">
      <ActionMessage v-if="error" kind="error" :text="error" />
      <label class="places-field">Name <input :value="place.name" type="text" maxlength="200" @change="field($event, 'name')" /></label>
      <label class="places-field">Category
        <select :value="place.category" @change="field($event, 'category')"><option v-for="(label, value) in CATEGORY_LABEL" :key="value" :value="value">{{ label }}</option></select>
      </label>
      <label class="places-field">Status
        <select :value="place.status" @change="field($event, 'status')"><option v-for="(label, value) in STATUS_LABEL" :key="value" :value="value">{{ label }}</option></select>
      </label>
      <label class="places-field">Tags (comma separated) <input :value="place.tags.join(', ')" type="text" @change="field($event, 'tags')" /></label>
      <label class="places-field">Address <input :value="place.address" type="text" maxlength="500" @change="field($event, 'address')" /></label>
      <p class="places-muted">{{ place.lat.toFixed(5) }}, {{ place.lon.toFixed(5) }}</p>

      <div class="places-field">
        <span>Your rating: {{ starsText(stars) }}</span>
        <StarRating :model-value="stars" label="Your rating" @update:model-value="rate" />
        <button v-if="stars !== null" type="button" class="link-btn clear" @click="rate(null)">Clear rating</button>
      </div>

      <section class="places-section" aria-label="Visits">
        <h4 class="places-heading">Visits</h4>
        <form class="places-row" @submit.prevent="addVisit">
          <label class="places-field">Date <input v-model="date" type="date" :max="today()" required /></label>
          <label class="places-field note">Note (optional) <input v-model="note" type="text" maxlength="1000" /></label>
          <button type="submit" class="pill-btn ghost" :aria-busy="busy === 'visit'" :disabled="!!busy">Log visit</button>
        </form>
        <p v-if="!visits.length" class="places-muted">No visits logged yet.</p>
        <ul v-else class="places-list">
          <li v-for="row in visits" :key="row.id">
            <span class="places-what">{{ row.date }} <span v-if="row.note" class="places-muted">{{ row.note }}</span></span>
            <button type="button" class="link-btn danger" :aria-label="`Delete visit of ${row.date}`" :disabled="!!busy" @click="askRemoveVisit(row)">Delete</button>
          </li>
        </ul>
      </section>

      <CommentFeed :place-id="place.id" />

      <DangerZone label="Delete this place and its records.">
        <button type="button" class="pill-btn delete" :disabled="!!busy" @click="askDelete">Delete place</button>
      </DangerZone>
    </div>
  </RecordDrawer>
  <ConfirmModal
    :open="!!confirming" :title="confirming?.title ?? ''" :message="confirming?.message ?? ''"
    :confirm-label="confirming?.label" danger @confirm="confirm" @close="confirming = undefined"
  />
</template>

<style scoped>
.clear { align-self: flex-start; }
.note { flex: 1 1 12rem; }
.delete { border-color: var(--danger); color: var(--danger); background: transparent; }
</style>

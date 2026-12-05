<script setup lang="ts">
import { ActionMessage, ConfirmModal, RecordDrawer, StarRating } from "@citadel/ui";
import { computed, ref, watch } from "vue";
import CharacterCount from "../../../components/ui/status/CharacterCount.vue";
import DangerZone from "../../../components/ui/status/DangerZone.vue";
import { errorMessage } from "../../../utils/errors";
import type { WatchTitle } from "../api/WatchedClient";
import { MEDIA_LABEL, STATUS_LABEL, starsText, today } from "../labels";
import { useWatchedStore } from "../stores/watched";
import type { Act } from "./act";
import EpisodeList from "./EpisodeList.vue";
import PosterBox from "./PosterBox.vue";

/** One title: status, stars, review, watch log, episodes and deletion. The parent keys it by title id,
 * so drafts never move from one title to another. */
const props = defineProps<{ title: WatchTitle }>();
const emit = defineEmits<{ close: [] }>();
const store = useWatchedStore();

const busy = ref("");
const error = ref("");
let queue: Promise<unknown> = Promise.resolve();
let waiting = 0;

/** Changes run one at a time. Resolves true when the server took the change. */
const act: Act = (key, work) => {
  waiting++;
  const run = queue.then(async () => {
    busy.value = key;
    error.value = "";
    try {
      const current = store.titles.find((t) => t.id === props.title.id);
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
};

const stars = ref(props.title.rating);
watch(() => props.title.rating, (value) => { stars.value = value; });
function rate(value: number | null): void {
  stars.value = value;
  void act("rating", async (t) => {
    if (stars.value !== value) return; // a newer press is queued
    await store.save(t.id, { updated_at: t.updated_at, rating: value });
    stars.value = store.titles.find((x) => x.id === t.id)?.rating ?? null;
  }).then((taken) => { if (!taken) stars.value = props.title.rating; });
}

function setStatus(event: Event): void {
  const select = event.target as HTMLSelectElement;
  const status = select.value;
  void act("status", (t) => store.save(t.id, { updated_at: t.updated_at, status }))
    .then(() => { select.value = props.title.status; });
}

const review = ref(props.title.review);
watch(() => props.title.review, (next, previous) => { if (review.value === previous) review.value = next; });
const dirty = computed(() => review.value !== props.title.review);
const saveReview = () => act("review", (t) => store.save(t.id, { updated_at: t.updated_at, review: review.value }));

const date = ref(today());
const note = ref("");
const logging = ref(false);
const draft = computed(() => dirty.value || !!note.value.trim());
const log = computed(() => [...props.title.log].sort((a, b) => b.date.localeCompare(a.date)));
async function addLog(): Promise<void> {
  if (!date.value) return;
  if (await act("log", (t) => store.logWatch(t.id, { date: date.value, note: note.value.trim() }))) {
    note.value = "";
    logging.value = false;
  }
}

/** One pending confirmation for every removal in the drawer. */
const confirming = ref<{ title: string; message: string; label: string; run: () => Promise<unknown> }>();

function askRemoveLog(row: WatchTitle["log"][number]): void {
  confirming.value = {
    title: "Delete watch?", message: `Delete the watch of ${row.date} from the log?`, label: "Delete watch",
    run: () => act(`row-${row.id}`, (t) => store.deleteLog(t.id, row.id)),
  };
}

function askRemoveEpisode(run: () => Promise<boolean>): void {
  confirming.value = { title: "Remove episode record?", message: "Its rating and review are deleted.", label: "Remove", run };
}

function askDelete(): void {
  confirming.value = {
    title: "Delete title?", message: `Delete "${props.title.name}" with its ratings, review and watch log? This cannot be undone.`,
    label: "Delete title", run: () => act("delete", (t) => store.deleteTitle(t.id)),
  };
}

function confirm(): void {
  const pending = confirming.value;
  confirming.value = undefined;
  void pending?.run();
}

defineExpose({ busy, dirty: draft });
</script>

<template>
  <RecordDrawer :open="true" title="Title details" embedded :confirm-close="draft" :busy="!!busy" @close="emit('close')">
    <div class="w-panel">
      <ActionMessage v-if="error" kind="error" :text="error" />
      <div class="about">
        <div class="art"><PosterBox :path="title.poster_path" :name="title.name" /></div>
        <div class="w-what">
          <h4 class="record-title">{{ title.name }}</h4>
          <p class="w-muted">{{ [title.year, MEDIA_LABEL[title.media]].filter(Boolean).join(" · ") }}</p>
          <p v-if="title.genres.length" class="w-muted">{{ title.genres.join(" · ") }}</p>
          <details v-if="title.overview" class="overview">
            <summary>Overview</summary>
            <p class="w-text">{{ title.overview }}</p>
          </details>
        </div>
      </div>

      <label class="w-field">Status
        <select :value="title.status" :disabled="busy === 'status'" @change="setStatus">
          <option v-for="(label, value) in STATUS_LABEL" :key="value" :value="value">{{ label }}</option>
        </select>
      </label>

      <div class="w-field">
        <span>Your rating</span>
        <div class="w-row">
          <StarRating :model-value="stars" label="Your rating" @update:model-value="rate" />
          <span>{{ stars === null ? "Not rated" : `${stars / 2} / 5` }}</span>
        </div>
        <button v-if="stars !== null" type="button" class="link-btn clear" @click="rate(null)">Clear rating</button>
        <span v-if="title.rating_is_average">Shown as {{ starsText(title.effective_rating) }} (episode average).</span>
      </div>

      <form class="review-form" @submit.prevent="saveReview">
        <label class="w-field">Review <textarea v-model="review" rows="3" maxlength="5000" /></label>
        <div class="review-actions w-row">
          <button type="submit" class="pill-btn ghost" :aria-busy="busy === 'review'" :disabled="!!busy || !dirty">Save review</button>
          <CharacterCount :length="review.length" :max="5000" />
        </div>
      </form>

      <section class="w-section" aria-label="Watch log">
        <h4 class="w-heading">Watch log</h4>
        <p v-if="!log.length" class="w-muted">No watches logged yet.</p>
        <ul v-else class="w-list">
          <li v-for="row in log" :key="row.id">
            <span class="w-what"><time :datetime="row.date">{{ row.date }}</time><template v-if="row.season !== null"> · S{{ row.season }} E{{ row.episode }}</template>
              <span v-if="row.note" class="w-muted log-note">{{ row.note }}</span></span>
            <button type="button" class="link-btn danger" :aria-label="`Delete watch of ${row.date}`" :disabled="!!busy" @click="askRemoveLog(row)">Delete</button>
          </li>
        </ul>
        <details :open="logging" @toggle="logging = ($event.currentTarget as HTMLDetailsElement).open">
          <summary class="pill-btn ghost">Log watch</summary>
          <form class="log-form w-row" @submit.prevent="addLog">
            <label class="w-field">Date <input v-model="date" type="date" :max="today()" required /></label>
            <label class="w-field note">Note (optional) <input v-model="note" type="text" maxlength="500" /></label>
            <button type="submit" class="pill-btn primary" :aria-busy="busy === 'log'" :disabled="!!busy">Save watch</button>
          </form>
        </details>
      </section>

      <EpisodeList v-if="title.media === 'series'" :title="title" :act="act" :busy="busy" @remove="askRemoveEpisode" />

      <DangerZone class="delete-zone" label="Delete this title and its records.">
        <button type="button" class="pill-btn delete" :disabled="!!busy" @click="askDelete">Delete title</button>
      </DangerZone>
    </div>
  </RecordDrawer>
  <ConfirmModal
    :open="!!confirming" :title="confirming?.title ?? ''" :message="confirming?.message ?? ''"
    :confirm-label="confirming?.label" danger @confirm="confirm" @close="confirming = undefined"
  />
</template>

<style scoped>
.about { display: flex; gap: 16px; align-items: flex-start; padding-bottom: 16px; border-bottom: 1px solid var(--border); }
.art { flex: none; width: 104px; }
.record-title { margin: 0 0 4px; font-size: 1.45em; line-height: 1.25; overflow-wrap: anywhere; }
.overview { margin-top: 8px; font-size: .9em; }
.review-form { display: grid; gap: 8px; }
.review-actions { justify-content: space-between; }
.log-form { margin-top: 12px; align-items: end; }
.log-note { display: block; }
summary { cursor: pointer; }
summary.pill-btn { display: list-item; width: fit-content; }
.clear { align-self: flex-start; }
.note { flex: 1 1 12rem; }
.delete { border-color: var(--danger); color: var(--danger); background: transparent; }
.delete-zone { margin-top: 20px; }
</style>

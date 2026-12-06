<script setup lang="ts">
import { ActionMessage, ConfirmModal, RecordDrawer, ToggleSwitch } from "@citadel/ui";
import { ref, watch } from "vue";
import { formatUtc } from "../../../utils/time";
import { errorMessage } from "../../../utils/errors";
import type { JobSearch } from "../api/JobsClient";
import { useJobsStore } from "../stores/jobs";

/** Saved job searches. Each one runs by itself at its interval; Refresh on the page runs them now.
 * The server allows 5 per account and answers 409 with the reason when the limit is reached. */
const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: [] }>();

const store = useJobsStore();
const name = ref("");
const query = ref("");
const interval = ref(6);
const remote = ref(false);
const busy = ref(false);
const error = ref("");
const notice = ref("");
const removing = ref<JobSearch | null>(null);

watch(() => props.open, (open) => {
  if (open) error.value = notice.value = "";
});

async function run(work: () => Promise<unknown>, done = ""): Promise<boolean> {
  if (busy.value) return false;
  busy.value = true;
  error.value = notice.value = "";
  try {
    await work();
    // A stale save or the 5-search limit answers 409: the store reloads and keeps the server's text in `error`.
    if (store.error) error.value = store.error;
    else notice.value = done;
    return !store.error;
  } catch (err) {
    error.value = errorMessage(err);
    return false;
  } finally {
    busy.value = false;
  }
}

async function add(): Promise<void> {
  const ok = await run(() => store.addSearch({
    name: name.value.trim() || query.value.trim().slice(0, 80), query: query.value.trim(),
    remote: remote.value ? true : null, types: [], interval_hours: interval.value, enabled: true,
  }), "Saved. Press Refresh to search now.");
  if (ok) name.value = query.value = "";
}

const toggle = (search: JobSearch, enabled: boolean) =>
  run(() => store.patchSearch(search.id, { updated_at: search.updated_at, enabled }));

async function remove(): Promise<void> {
  const search = removing.value;
  removing.value = null;
  if (search) await run(() => store.deleteSearch(search.id), "Deleted.");
}
</script>

<template>
  <RecordDrawer :open="open" title="Saved searches" :busy="busy" @close="emit('close')">
    <div class="jobs-panel">
      <p class="muted">Each search looks for jobs in the Philippines and runs on its own. Every run uses one request from your monthly budget.</p>

      <ul v-if="store.searches.length" class="list">
        <li v-for="search in store.searches" :key="search.id">
          <div class="what">
            <strong>{{ search.name }}</strong>
            <span class="muted">“{{ search.query }}” · every {{ search.interval_hours }} h<template v-if="search.remote"> · remote</template></span>
            <span class="muted">{{ search.last_run ? `Last run ${formatUtc(search.last_run)}, ${search.last_new ?? 0} new` : "Not run yet" }}</span>
            <ActionMessage v-if="search.last_error" kind="error" :text="search.last_error" />
          </div>
          <ToggleSwitch :checked="search.enabled" :disabled="busy" @change="toggle(search, ($event.target as HTMLInputElement).checked)">On</ToggleSwitch>
          <button type="button" class="pill-btn danger" :disabled="busy" :aria-label="`Delete ${search.name}`" @click="removing = search">Delete</button>
        </li>
      </ul>
      <p v-else class="muted">No saved searches yet.</p>

      <form class="form" @submit.prevent="add">
        <h3 class="heading">New search</h3>
        <label class="field">What to look for <input v-model="query" type="text" required maxlength="200" placeholder="python developer" /></label>
        <label class="field">Name (optional) <input v-model="name" type="text" maxlength="80" placeholder="Same as the search" /></label>
        <label class="field">Run every
          <select v-model.number="interval">
            <option :value="6">6 hours</option>
            <option :value="12">12 hours</option>
            <option :value="24">24 hours</option>
          </select>
        </label>
        <ToggleSwitch :checked="remote" @change="remote = ($event.target as HTMLInputElement).checked">Ask for remote jobs</ToggleSwitch>
        <p class="muted">The source may still return some on-site jobs.</p>
        <div class="row end">
          <button type="submit" class="pill-btn primary" :aria-busy="busy" :disabled="busy || !query.trim()">Add search</button>
        </div>
      </form>

      <ActionMessage v-if="error" kind="error" :text="error" />
      <ActionMessage v-else-if="notice" kind="ok" :text="notice" />
    </div>

    <ConfirmModal :open="!!removing" title="Delete this search?" :message="`“${removing?.name ?? ''}” stops running. Jobs it found stay in your list.`" confirm-label="Delete" danger @confirm="remove" @close="removing = null" />
  </RecordDrawer>
</template>

<style scoped>
.jobs-panel { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.muted { margin: 0; color: var(--muted); font-size: .85em; overflow-wrap: anywhere; }
.list { display: flex; flex-direction: column; margin: 0; padding: 0; list-style: none; }
.list > li { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 10px 0; border-bottom: 1px solid var(--border); }
.what { display: flex; flex-direction: column; gap: 2px; flex: 1 1 12rem; min-width: 0; }
.form { display: flex; flex-direction: column; gap: 12px; padding-top: 4px; }
.heading { margin: 0; font-size: 1em; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.row.end { justify-content: flex-end; }
.field { display: flex; flex-direction: column; gap: 4px; min-width: 0; color: var(--muted); font-size: .85em; }
.field :is(input, select) { min-width: 0; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); font: inherit; }
@media (pointer: coarse) { .field :is(input, select), .pill-btn { min-height: 44px; font-size: max(1em, 16px); } }
</style>

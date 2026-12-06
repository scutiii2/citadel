<script setup lang="ts">
import { ActionMessage, CopyButton, RecordDrawer, ToggleSwitch } from "@citadel/ui";
import { computed, ref, watch } from "vue";
import { errorMessage } from "../../../utils/errors";
import { publicOrigin } from "../../../utils/server";
import { watchedClient } from "../api/WatchedClient";

/** Shares a frozen copy of the list with one account or as a public link. The link's secret exists only
 * in the answer that creates it, so it lives here, is shown once and is dropped on close. */
const props = defineProps<{ open: boolean; filteredIds?: string[] | null; playlistIds?: string[] }>();
const emit = defineEmits<{ close: []; created: [] }>();

const name = ref("");
const filtered = ref(false);
const reviews = ref(false);
const link = ref(false);
const username = ref("");
const expiry = ref<1 | 7 | 30 | null>(7);
const busy = ref(false);
const error = ref("");
const done = ref<{ url: string; recipient: string }>();
let run = 0;

watch(() => props.open, () => {
  run++;
  name.value = username.value = error.value = "";
  filtered.value = reviews.value = link.value = busy.value = false;
  expiry.value = 7;
  done.value = undefined;
});

const empty = computed(() => filtered.value && !props.filteredIds?.length);
const ready = computed(() => !!name.value.trim() && !empty.value && (link.value || !!username.value.trim()));

async function create(): Promise<void> {
  if (!ready.value || busy.value) return;
  const mine = run;
  busy.value = true;
  error.value = "";
  const recipient = username.value.trim();
  try {
    const made = await watchedClient.createShare({
      title: name.value.trim(),
      include_reviews: reviews.value,
      ...(props.playlistIds ? { ids: props.playlistIds } : filtered.value && props.filteredIds ? { ids: props.filteredIds } : {}),
      ...(link.value ? { link: true, expires_in_days: expiry.value } : { recipient }),
    });
    if (mine !== run) return;
    done.value = made.token ? { url: `${publicOrigin()}/shared-watch/${made.token}`, recipient: "" } : { url: "", recipient };
    emit("created");
  } catch (err) {
    if (mine === run) error.value = errorMessage(err);
  } finally {
    if (mine === run) busy.value = false;
  }
}
</script>

<template>
  <RecordDrawer :open="open" title="Share your list" :busy="busy" @close="emit('close')">
    <div v-if="done" class="w-panel" role="status">
      <template v-if="done.url">
        <p class="w-text"><strong>Copy this link now.</strong> It is shown only once.</p>
        <div class="w-row">
          <label class="w-field url">Share link <input type="text" readonly :value="done.url" @focus="($event.target as HTMLInputElement).select()" /></label>
          <CopyButton :text="done.url" label="Copy link" />
        </div>
      </template>
      <p v-else class="w-text">Shared with {{ done.recipient }}.</p>
    </div>
    <form v-else id="watch-share" class="w-panel" @submit.prevent="create">
      <p class="w-muted">A copy of the list as it is now. Later changes are not added.</p>
      <label class="w-field">List name <input v-model="name" type="text" autofocus required maxlength="120" /></label>
      <ToggleSwitch v-if="filteredIds && !playlistIds" :checked="filtered" @change="filtered = ($event.target as HTMLInputElement).checked">
        Only the {{ filteredIds.length }} titles the filter shows
      </ToggleSwitch>
      <ToggleSwitch :checked="reviews" @change="reviews = ($event.target as HTMLInputElement).checked">Include reviews</ToggleSwitch>
      <ToggleSwitch :checked="link" @change="link = ($event.target as HTMLInputElement).checked">Public link: anyone who has it can read</ToggleSwitch>
      <label v-if="link" class="w-field">Link works for
        <select v-model="expiry">
          <option :value="1">1 day</option><option :value="7">7 days</option><option :value="30">30 days</option><option :value="null">No expiry</option>
        </select>
      </label>
      <label v-else class="w-field">Username <input v-model="username" type="text" autocomplete="off" autocapitalize="none" maxlength="64" /></label>
      <p v-if="empty" class="w-muted" role="status">The filter shows no titles.</p>
      <ActionMessage v-if="error" kind="error" :text="error" />
    </form>
    <template #footer>
      <button v-if="done" type="button" class="pill-btn primary" @click="emit('close')">Done</button>
      <button v-else type="submit" form="watch-share" class="pill-btn primary" :aria-busy="busy" :disabled="busy || !ready">Share list</button>
    </template>
  </RecordDrawer>
</template>

<style scoped>
.url { flex: 1 1 12rem; }
</style>

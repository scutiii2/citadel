<script setup lang="ts">
import { ActionMessage, ConfirmModal, RecordDrawer } from "@citadel/ui";
import { onMounted, ref } from "vue";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import { errorMessage } from "../../../utils/errors";
import { formatUtc } from "../../../utils/time";
import { watchedClient, type WatchShare, type WatchShareDetail } from "../api/WatchedClient";
import { MEDIA_LABEL, STATUS_LABEL, starsText } from "../labels";
import { useWatchedStore } from "../stores/watched";
import ShareDialog from "./ShareDialog.vue";

/** Lists sent to this account, and lists and links it sent. Names and reviews in a received list are
 * another account's text and are only ever shown as plain text. */
const store = useWatchedStore();
const sent = ref<WatchShare[]>([]);
const received = ref<WatchShare[]>([]);
const loading = ref(true);
const loadError = ref("");
const actionError = ref("");
const opening = ref("");
const detail = ref<WatchShareDetail>();
const rowError = ref("");
const adding = ref<number>();
const removing = ref<{ share: WatchShare; mine: boolean }>();
const deleting = ref(false);
const sharing = ref(false);
let loads = 0;

async function load(): Promise<void> {
  const run = ++loads;
  loadError.value = "";
  try {
    const lists = await watchedClient.shares();
    if (run !== loads) return;
    sent.value = lists.sent;
    received.value = lists.received;
  } catch (err) {
    if (run === loads) loadError.value = errorMessage(err);
  } finally {
    if (run === loads) loading.value = false;
  }
}
onMounted(load);

async function open(share: WatchShare): Promise<void> {
  if (opening.value) return;
  opening.value = share.id;
  actionError.value = rowError.value = "";
  try { detail.value = await watchedClient.share(share.id); }
  catch (err) { actionError.value = errorMessage(err); }
  finally { opening.value = ""; }
}

type Row = WatchShareDetail["rows"][number];
const have = (row: Row) => store.titles.some((t) => t.media === row.media
  && (row.tmdb_id === null ? t.name === row.name && t.year === row.year : t.tmdb_id === row.tmdb_id));

async function add(row: Row, index: number): Promise<void> {
  if (adding.value !== undefined) return;
  adding.value = index;
  rowError.value = "";
  try {
    await store.add({
      media: row.media, status: "watchlist",
      ...(row.tmdb_id === null ? { name: row.name, ...(row.year === null ? {} : { year: row.year }) } : { tmdb_id: row.tmdb_id }),
    });
    rowError.value = store.error;
  } catch (err) {
    rowError.value = errorMessage(err);
  } finally {
    adding.value = undefined;
  }
}

async function remove(): Promise<void> {
  const pending = removing.value;
  if (!pending || deleting.value) return;
  deleting.value = true;
  actionError.value = "";
  try {
    await watchedClient.deleteShare(pending.share.id);
    await load();
  } catch (err) {
    actionError.value = errorMessage(err);
  } finally {
    deleting.value = false;
    removing.value = undefined;
  }
}

const about = (share: WatchShare) => `${share.count === 1 ? "1 title" : `${share.count} titles`} · ${formatUtc(share.created_at)}`;
</script>

<template>
  <div class="w-panel">
    <div class="w-row w-end">
      <button type="button" class="pill-btn primary" :disabled="!store.titles.length" @click="sharing = true">New share</button>
    </div>
    <ActionMessage v-if="actionError" kind="error" :text="actionError" />
    <StateMessage v-if="loading" kind="loading">Loading …</StateMessage>
    <StateMessage v-else-if="loadError" kind="error" @retry="load">Could not load shares: {{ loadError }}</StateMessage>
    <template v-else>
      <section class="w-section" aria-label="Received">
        <h3 class="w-heading">Received</h3>
        <p v-if="!received.length" class="w-muted">Nobody has shared a list with you.</p>
        <ul v-else class="w-list">
          <li v-for="share in received" :key="share.id">
            <span class="w-what"><strong>{{ share.title }}</strong><br /><span class="w-muted">From {{ share.owner_name }} · {{ about(share) }}</span></span>
            <div class="w-row">
              <button type="button" class="pill-btn ghost" :aria-label="`Open ${share.title}`" :aria-busy="opening === share.id" :disabled="!!opening" @click="open(share)">Open</button>
              <button type="button" class="link-btn danger" :aria-label="`Remove ${share.title}`" @click="removing = { share, mine: false }">Remove</button>
            </div>
          </li>
        </ul>
      </section>
      <section class="w-section" aria-label="Sent">
        <h3 class="w-heading">Sent</h3>
        <p v-if="!sent.length" class="w-muted">You have not shared a list.</p>
        <ul v-else class="w-list">
          <li v-for="share in sent" :key="share.id">
            <span class="w-what"><strong>{{ share.title }}</strong><br />
              <span class="w-muted">{{ share.link ? "Public link" : `To ${share.recipient_name}` }} · {{ about(share) }}<template v-if="share.expires_at"> · expires {{ formatUtc(share.expires_at) }}</template></span></span>
            <button type="button" class="link-btn danger" :aria-label="`Revoke ${share.title}`" @click="removing = { share, mine: true }">Revoke</button>
          </li>
        </ul>
      </section>
    </template>

    <RecordDrawer :open="!!detail" :title="detail?.title ?? ''" @close="detail = undefined">
      <div v-if="detail" class="w-panel">
        <p class="w-muted">From {{ detail.owner_name }}</p>
        <ActionMessage v-if="rowError" kind="error" :text="rowError" />
        <ul class="w-list">
          <li v-for="(row, index) in detail.rows" :key="index">
            <span class="w-what">
              <strong>{{ row.name }}</strong>
              <span class="w-muted"> {{ [row.year, MEDIA_LABEL[row.media], STATUS_LABEL[row.status], starsText(row.rating)].filter(Boolean).join(" · ") }}</span>
              <span v-if="row.review" class="w-text review">{{ row.review }}</span>
            </span>
            <span v-if="have(row)" class="w-muted">In your library</span>
            <button v-else type="button" class="pill-btn ghost" :aria-label="`Add ${row.name} to watchlist`" :aria-busy="adding === index" :disabled="adding !== undefined" @click="add(row, index)">Add to watchlist</button>
          </li>
        </ul>
      </div>
    </RecordDrawer>
    <ShareDialog :open="sharing" @close="sharing = false" @created="load" />
    <ConfirmModal
      :open="!!removing" :title="removing?.mine ? 'Revoke share?' : 'Remove list?'"
      :message="removing?.mine ? `&quot;${removing.share.title}&quot; can no longer be opened.` : `&quot;${removing?.share.title}&quot; is removed from your received lists.`"
      :confirm-label="removing?.mine ? 'Revoke' : 'Remove'" :busy="deleting" danger @confirm="remove" @close="removing = undefined"
    />
  </div>
</template>

<style scoped>
.review { display: block; margin-top: 4px; }
</style>

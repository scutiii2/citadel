<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { SelectableCard } from "@citadel/ui";
import "@citadel/ui/infoPage.css";
import SearchField from "../../../components/ui/lists/SearchField.vue";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import { useAuthStore } from "../../../stores/auth";
import { errorMessage } from "../../../utils/errors";
import { formatUtc } from "../../../utils/time";
import type { BrainFileRow, SearchHit } from "../../notes/api/BrainClient";
import { globalClient } from "../api/GlobalClient";
import GlobalFileDialog from "./GlobalFileDialog.vue";

defineProps<{ canWrite: boolean; inHeader?: boolean }>();
const auth = useAuthStore();
const fallbackLimit = 20_000;
const maxChars = ref(fallbackLimit);
const status = ref<"loading" | "ready" | "error">("loading");
const error = ref("");
const files = ref<BrainFileRow[]>([]);
const folders = ref<string[]>([]);
const folder = ref<string | null>(null);
const filtersOpen = ref(false);
const query = ref("");
const hits = ref<SearchHit[] | null>(null);
const searchError = ref("");
const opened = ref<{ id: string | null } | null>(null);
const note = ref("");
let active = true;
let listings = 0;
let searches = 0;
let timer: ReturnType<typeof setTimeout> | undefined;

async function load(): Promise<void> {
  if (!active || !auth.account) return;
  const run = ++listings;
  status.value = "loading";
  error.value = "";
  try {
    const result = await globalClient.list(folder.value ?? undefined);
    if (run !== listings) return;
    files.value = result.files;
    folders.value = result.folders;
    status.value = "ready";
  } catch (err) {
    if (run !== listings) return;
    error.value = errorMessage(err);
    status.value = "error";
  }
}

function cancelSearch(): void {
  searches++;
  clearTimeout(timer);
  hits.value = null;
  searchError.value = "";
}
async function search(): Promise<void> {
  cancelSearch();
  const q = query.value.trim();
  if (!q || !auth.account) return;
  const run = searches;
  try {
    const result = await globalClient.search(q);
    if (run === searches) hits.value = result;
  } catch (err) {
    if (run === searches) searchError.value = errorMessage(err);
  }
}

watch(folder, load, { flush: "sync" });
watch(query, (text) => {
  cancelSearch();
  if (text.trim() && auth.account) timer = setTimeout(search, 300);
}, { flush: "sync" });

function clear(): void {
  active = false;
  folder.value = null;
  filtersOpen.value = false;
  query.value = "";
  listings++;
  cancelSearch();
  files.value = [];
  folders.value = [];
  opened.value = null;
  maxChars.value = fallbackLimit;
  status.value = "ready";
  error.value = note.value = "";
}
watch(() => auth.account?.id, clear, { flush: "sync" });
onBeforeUnmount(clear);

onMounted(async () => {
  if (!auth.account) return;
  const account = auth.account;
  void load();
  const summary = await globalClient.summary().catch(() => null);
  if (active && auth.account?.id === account.id && summary) maxChars.value = summary.max_record_chars;
});
function finished(message: string): void {
  opened.value = null;
  note.value = message;
  void load();
  if (query.value.trim()) void search();
}
</script>

<template>
  <div class="global-files">
    <div class="toolbar" :class="{ 'in-header': inHeader }">
      <Teleport defer to="#global-actions" :disabled="!inHeader">
      <button v-if="canWrite" type="button" class="admin-icon accent" aria-label="New file" title="New file" @click="opened = { id: null }">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
      </button>
      <button v-if="!query.trim() && (folders.length || folder)" type="button" class="admin-icon brain-filter-button" :class="{ 'has-filters': folder !== null }"
        aria-label="Global file filters" title="Global file filters" :aria-expanded="filtersOpen" aria-controls="global-file-filters" @click="filtersOpen = !filtersOpen">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M7 12h10m-7 6h4" /></svg>
      </button>
      <SearchField v-model="query" class="search" label="Search global files" placeholder="Search…" maxlength="200" />
      </Teleport>
    </div>
    <div v-show="filtersOpen && !query.trim()" id="global-file-filters" class="brain-filters" role="group" aria-label="Folders">
      <button v-for="entry in folders" :key="entry" type="button" class="chip" :aria-pressed="entry === folder" @click="folder = folder === entry ? null : entry">{{ entry }}</button>
      <button type="button" class="pill-btn ghost" :disabled="folder === null" @click="folder = null">Clear</button>
    </div>
    <p v-if="note" role="status" class="feedback"><span aria-hidden="true">✓</span> {{ note }}</p>
    <template v-if="query.trim()">
      <StateMessage v-if="searchError" kind="error" class="load-state" @retry="search"><span class="warning" aria-hidden="true">⚠</span> Could not search files. {{ searchError }}</StateMessage>
      <StateMessage v-else-if="hits === null" kind="loading">Searching files…</StateMessage>
      <StateMessage v-else-if="!hits.length" kind="empty">No files match your search.</StateMessage>
    </template>
    <template v-else>
      <StateMessage v-if="status === 'loading'" kind="loading">Loading files…</StateMessage>
      <StateMessage v-else-if="status === 'error'" kind="error" class="load-state" @retry="load"><span class="warning" aria-hidden="true">⚠</span> Could not load files. {{ error }}</StateMessage>
      <StateMessage v-else-if="!files.length" kind="empty">{{ folder ? "No files in this folder." : "No files yet." }}</StateMessage>
    </template>
    <ul v-if="query.trim() ? hits?.length : status === 'ready' && files.length" class="record-card-grid">
      <li v-for="file in (query.trim() ? hits : files)" :key="file.id">
        <SelectableCard :data-file-id="file.id" :aria-label="'Open ' + file.title" @click="opened = { id: file.id }">
          <strong>{{ file.title }}</strong>
          <span v-if="'snippet' in file" class="excerpt">{{ file.snippet }}</span>
          <span v-if="file.tags.length" class="tags"><span v-for="tag in file.tags" :key="tag" class="tag">{{ tag }}</span></span>
          <span class="meta">{{ file.folder || "Top folder" }} · {{ formatUtc(file.updated_at) }}</span>
        </SelectableCard>
      </li>
    </ul>
    <GlobalFileDialog v-if="opened" :open="true" :file-id="opened.id" :can-write="canWrite" :max-chars="maxChars" @close="opened = null" @done="finished" />
  </div>
</template>

<style scoped>
.global-files { display: grid; gap: 12px; min-width: 0; }
.toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.toolbar.in-header { display: none; }
.toolbar button, .search, .load-state :deep(button) { min-height: 44px; }
.search { flex: 0 1 280px; min-width: 0; }
.chip { overflow-wrap: anywhere; max-width: 100%; }
.chip[aria-pressed="true"] { border-color: var(--accent); }
.record-card-grid { --card-background: color-mix(in srgb, var(--context-builtin-tools) 8%, var(--surface)); }
.tags { display: flex; flex-wrap: wrap; gap: 4px; }
.tag { padding: 2px 8px; border-radius: var(--radius-full); background: var(--bg); font-size: .76em; }
.excerpt { font-size: .9em; }
.feedback { margin: 0; color: var(--text); }
.meta { color: var(--muted); font-size: .8em; }
.global-files .load-state { color: var(--text); }
.warning { color: var(--warning); }
@media (max-width: 767px) { .search { flex: 1; } }
</style>

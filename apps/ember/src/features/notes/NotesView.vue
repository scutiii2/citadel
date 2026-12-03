<script setup lang="ts">
import { ConfirmModal, PageLayout, PanelHelp, RecordDrawer } from "@citadel/ui";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import "@citadel/ui/infoPage.css";
import SearchField from "../../components/ui/lists/SearchField.vue";
import StateMessage from "../../components/ui/status/StateMessage.vue";
import { ApiError } from "../../api/http";
import { useAuthStore } from "../../stores/auth";
import { useUnsavedGuard } from "../../composables/useUnsavedGuard";
import { readStored, writeStored } from "../../utils/browser/storage";
import { errorMessage } from "../../utils/errors";
import { serverBase } from "../../utils/server";
import ProposalsDialog from "../proposals/components/ProposalsDialog.vue";
import { useProposalsStore } from "../proposals/stores/proposals";
import ShareDialog, { type ShareTarget } from "../sharing/components/ShareDialog.vue";
import { headingsOf } from "../sharing/utils/headings";
import { brainClient, type BrainFile, type FileChanges, type NoteVersion } from "./api/BrainClient";
import FileEditor from "./components/FileEditor.vue";
import { formatUtc } from "../../utils/time";
import { noteTags } from "./noteContent";
import FileList from "./components/FileList.vue";
import PopupMenu from "../../components/ui/menus/PopupMenu.vue";
import { pointFromContext, type MenuPoint } from "../../components/ui/menus/menuPoint";
import { useBrainStore } from "./stores/brain";

/** The account's long-term memory board. The drawer holds a draft until Save. */

const NEW = "new";
const store = useBrainStore();
const proposals = useProposalsStore();
const suggesting = ref(false);
const auth = useAuthStore();

// The open file: an id, NEW for one not saved yet, or null for none.
const selected = ref<string | null>(null);
// The version the editor holds as saved (its revision goes with every save); null for a new file.
const opened = ref<BrainFile | null>(null);
const opening = ref(false);
const openError = ref("");
let openRun = 0; // a late answer for a file the user has left is dropped
const form = reactive({ title: "", body: "", tags: [] as string[], agentEditable: false });
const saved = reactive({ title: "", body: "", tags: [] as string[], agentEditable: false });
const tagText = ref("");
const editor = ref<InstanceType<typeof FileEditor> | null>(null);
const newFileButton = ref<HTMLButtonElement | null>(null);
// The newer version the server holds, while a refused save waits for the user's choice.
const conflict = ref<BrainFile | null>(null);
const saving = ref(false);
const removing = ref(false);
const reverting = ref(false);
const formError = ref("");
const notice = ref("");
const query = ref("");
const compactSearch = ref(false);
const searchTrigger = ref<HTMLButtonElement | null>(null);
const archive = ref(false);
const tagFilter = ref("");
const history = ref<NoteVersion[] | null>(null);
const historyOpen = ref(false);
const historyBusy = ref(false);
const historyError = ref("");
const shareTarget = ref<ShareTarget | null>(null);
const pinned = ref(new Set<string>());
const pinKey = computed(() => auth.account ? `ember.notes.pins:${serverBase()}:${auth.account.id}` : "");

watch(pinKey, (key) => {
  let ids: unknown;
  try {
    ids = key ? JSON.parse(readStored(key) ?? "[]") : [];
  } catch {
    ids = [];
  }
  pinned.value = new Set(Array.isArray(ids) ? ids.filter((id): id is string => typeof id === "string") : []);
}, { immediate: true, flush: "sync" });

function setPinned(id: string, enabled: boolean): void {
  if (!pinKey.value) return;
  if (enabled) pinned.value.add(id);
  else pinned.value.delete(id);
  writeStored(pinKey.value, JSON.stringify([...pinned.value]));
}

async function togglePin(id: string): Promise<void> {
  setPinned(id, !pinned.value.has(id));
  await nextTick();
  document.getElementById("note-pin-" + id)?.focus({ preventScroll: true });
}

const busy = computed(() => saving.value || removing.value || reverting.value || opening.value);
const sameTags = (a: string[], b: string[]) => a.length === b.length && a.every((tag, i) => tag === b[i]);
// A tag typed but not added yet counts as an unsaved edit, so it is never lost silently.
const dirty = computed(
  () =>
    selected.value !== null &&
    !opening.value &&
    (form.title.trim() !== saved.title ||
      form.body !== saved.body ||
      form.agentEditable !== saved.agentEditable ||
      !sameTags(form.tags, saved.tags) ||
      tagText.value.trim() !== ""),
);
const canSave = computed(() => (selected.value === NEW || opened.value !== null) && form.title.trim() !== "" && dirty.value && !busy.value && conflict.value === null);
const canRevert = computed(() => opened.value?.edited === true && !dirty.value && !busy.value && conflict.value === null);
const revertHint = computed(() => (opened.value?.edited && dirty.value ? "Save or discard your changes first." : ""));
const canShare = computed(() => opened.value !== null && !dirty.value && !busy.value && conflict.value === null);
const shareHint = computed(() => {
  if (conflict.value) return "Resolve the file conflict before sharing.";
  if (dirty.value) return "Save your changes first. A share sends the saved file.";
  if (busy.value) return "Wait for the file change to finish before sharing.";
  return "";
});

function share(): void {
  const file = opened.value;
  if (file && canShare.value) {
    shareTarget.value = { kind: "file", fileId: file.id, label: file.title, headings: headingsOf(file.body) };
  }
}

const maxChars = computed(() => store.summary?.max_record_chars ?? 20_000);
const knownTags = computed(() => {
  const counts = new Map<string, number>();
  for (const file of store.files) for (const tag of noteTags(file)) counts.set(tag, (counts.get(tag) ?? 0) + 1);
  return [...counts]
    .filter(([tag]) => !form.tags.includes(tag))
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([tag, count]) => ({ tag, count }));
});

const inScope = (file: { archived?: boolean }) => !!file.archived === archive.value;
const boardFiles = computed(() => store.files.filter(inScope));
const boardTags = computed(() => [...new Set(boardFiles.value.flatMap(noteTags))].sort());
const shown = computed(() => (store.hits ?? store.files)
  .filter((file) => inScope(file) && (!tagFilter.value || noteTags(file).includes(tagFilter.value))));

function switchArchive(): void {
  tagFilter.value = "";
  archive.value = !archive.value;
}

async function setCompactSearch(open: boolean): Promise<void> {
  compactSearch.value = open;
  if (!open) query.value = "";
  await nextTick();
  if (open) document.getElementById("notes-query")?.focus();
  else searchTrigger.value?.focus();
}

function clearFilters(): void {
  query.value = "";
  tagFilter.value = "";
}

function refreshSearch(): void {
  if (!query.value.trim() || !auth.account) return;
  clearTimeout(timer);
  void store.search(query.value, { archived: archive.value, tag: tagFilter.value });
}

function formatBytes(bytes: number): string {
  return bytes < 1_000_000 ? `${Math.round(bytes / 1000)} KB` : `${(bytes / 1_000_000).toFixed(1)} MB`;
}
const quotaLevel = computed<"" | "near" | "full">(() => {
  const s = store.summary;
  if (!s) return "";
  if (s.files >= s.max_files || s.bytes >= s.max_total_bytes) return "full";
  return s.files >= s.max_files * 0.8 || s.bytes >= s.max_total_bytes * 0.8 ? "near" : "";
});
const quotaText = computed(() => {
  const s = store.summary;
  return s ? `${s.files} of ${s.max_files} files · ${formatBytes(s.bytes)} of ${formatBytes(s.max_total_bytes)}` : "";
});
const drawerTitle = computed(() => selected.value === NEW ? "New note" : opened.value?.title || "Note editor");

// Search waits for a pause in typing; an empty box shows the list again.
let timer: ReturnType<typeof setTimeout> | undefined;
watch([query, archive, tagFilter], ([value]) => {
  clearTimeout(timer);
  store.clearSearch();
  if (value.trim() && auth.account) timer = setTimeout(refreshSearch, 300);
}, { flush: "sync" });

function loadNotes(): void {
  void store.load();
  void proposals.load();
}

onMounted(loadNotes);
onBeforeUnmount(() => {
  resetPage();
  proposals.forget();
  store.forget();
});

/** Fills the editor, and what counts as saved, from a file (or empty for a new one). */
function fillEditor(file: BrainFile | null, initialTags: string[] = []): void {
  saved.title = form.title = file?.title ?? "";
  saved.body = form.body = file?.body ?? "";
  form.tags = [...(file?.tags ?? initialTags)];
  saved.tags = [...form.tags];
  saved.agentEditable = form.agentEditable = file?.agent_editable ?? false;
  opened.value = file;
  conflict.value = null;
  tagText.value = "";
}

async function show(target: string | null): Promise<void> {
  if (!auth.account) return;
  shareTarget.value = null;
  const run = ++openRun;
  selected.value = target;
  formError.value = "";
  notice.value = "";
  openError.value = "";
  opening.value = false;
  resetHistory();
  fillEditor(null, target === NEW && tagFilter.value ? [tagFilter.value] : []);
  if (target !== null && target !== NEW) {
    opening.value = true;
    try {
      const file = await brainClient.get(target);
      if (run === openRun) fillEditor(file);
    } catch (err) {
      if (run === openRun) openError.value = errorMessage(err);
    } finally {
      if (run === openRun) opening.value = false;
    }
  }
  await nextTick();
  await nextTick();
  if (run === openRun && target !== null) editor.value?.focusTitle();
}

function go(target: string | null): void {
  if (busy.value || target === selected.value) return;
  void show(target);
}

async function runNoteAction(id: string, action: "share" | "archive" | "history" | "delete"): Promise<void> {
  if (busy.value || dirty.value) return;
  await show(id);
  if (opened.value?.id !== id || !canShare.value) return;
  if (action === "share") share();
  else if (action === "archive") await moveNote();
  else if (action === "history") toggleHistory();
  else confirmDelete.value = true;
}

function focusBoard(): void {
  newFileButton.value?.focus();
}

const boardMenu = ref<MenuPoint | null>(null);
function chooseBoardAction(action: string): void {
  boardMenu.value = null;
  focusBoard();
  if (action === "new") startNew();
  else switchArchive();
}

// Leaving the page with unsaved edits asks first, like the Settings page.
const { open: leaveOpen, answer: answerLeave } = useUnsavedGuard({ dirty: () => dirty.value, busy: () => busy.value });

function startNew(): void {
  if (!auth.account || store.status !== "ready") return;
  if (quotaLevel.value === "full") {
    notice.value = "Your brain is full. Delete a file, or ask an administrator to raise the limit.";
    return;
  }
  go(NEW);
}

function resetHistory(): void {
  history.value = null;
  historyOpen.value = historyBusy.value = false;
  historyError.value = "";
}

async function loadHistory(): Promise<void> {
  const file = opened.value;
  if (!file || historyBusy.value) return;
  const run = openRun;
  historyBusy.value = true;
  historyError.value = "";
  try {
    const latest = await brainClient.history(file.id);
    if (run === openRun && opened.value?.revision === file.revision) history.value = latest.history ?? [];
  } catch (error) {
    if (run === openRun && opened.value?.revision === file.revision) historyError.value = errorMessage(error);
  } finally {
    if (run === openRun && opened.value?.revision === file.revision) historyBusy.value = false;
  }
}

function toggleHistory(): void {
  historyOpen.value = !historyOpen.value;
  if (historyOpen.value && history.value === null) void loadHistory();
}

function restoreVersion(version: NoteVersion): void {
  if (dirty.value || busy.value || conflict.value) return;
  form.title = version.title;
  form.body = version.body;
  form.tags = [...version.tags];
  historyOpen.value = false;
  editor.value?.focusTitle();
}

async function moveNote(): Promise<void> {
  const file = opened.value;
  if (!file || !canShare.value) return;
  const run = openRun;
  const archived = !file.archived;
  saving.value = true;
  formError.value = "";
  try {
    await store.save(file.id, { archived }, file.revision);
    if (run !== openRun) return;
    saving.value = false;
    void show(null);
    if (tagFilter.value && !boardTags.value.includes(tagFilter.value)) tagFilter.value = "";
    refreshSearch();
    notice.value = archived ? "Note archived." : "Moved back to Notes.";
  } catch (err) {
    if (run !== openRun) return;
    if (err instanceof ApiError && err.status === 412) await loadConflict(file.id, run);
    else formError.value = errorMessage(err);
  } finally {
    if (run === openRun) saving.value = false;
  }
}

function changesFromEditor(): FileChanges {
  const changes: FileChanges = {};
  if (form.title.trim() !== saved.title) changes.title = form.title.trim();
  if (form.body !== saved.body) changes.body = form.body;
  if (!sameTags(form.tags, saved.tags)) changes.tags = [...form.tags];
  if (form.agentEditable !== saved.agentEditable) changes.agent_editable = form.agentEditable;
  return changes;
}

async function save(): Promise<void> {
  const id = selected.value;
  const revision = opened.value?.revision;
  if (!auth.account || id === null || busy.value) return;
  const run = openRun;
  editor.value?.commitTags(); // a tag still in the box is part of the file
  if (tagText.value.trim() !== "") return; // it could not be added (too many tags): its message is showing
  if (!canSave.value || (id !== NEW && revision === undefined)) return;
  saving.value = true;
  formError.value = "";
  try {
    if (revision === undefined) {
      await store.create({ title: form.title.trim(), body: form.body, tags: [...form.tags], folder: "" });
    } else {
      await store.save(id, changesFromEditor(), revision);
    }
    if (run !== openRun) return;
    saving.value = false;
    if (id === NEW) {
      archive.value = false;
      query.value = "";
      if (!form.tags.includes(tagFilter.value)) tagFilter.value = "";
    } else refreshSearch();
    void show(null);
    notice.value = "Saved.";
  } catch (err) {
    if (run !== openRun) return;
    if (err instanceof ApiError && err.status === 412 && id !== NEW) await loadConflict(id, run);
    else formError.value = errorMessage(err);
  } finally {
    if (run === openRun) saving.value = false;
  }
}

/** The server refused because the file changed: fetch its newer version and ask what to do. */
async function loadConflict(id: string, run: number): Promise<void> {
  try {
    const latest = await brainClient.get(id);
    if (run === openRun) conflict.value = latest;
  } catch (err) {
    if (run === openRun) formError.value = errorMessage(err);
  }
}
/** Drops the user's edits for the newer version. */
function showTheirs(): void {
  const theirs = conflict.value;
  if (theirs === null) return;
  fillEditor(theirs);
  resetHistory();
  notice.value = "Showing the newer version.";
  void store.load();
}
/** Saves the user's edits over the newer version: only the fields the user changed are sent. */
async function keepMine(): Promise<void> {
  const theirs = conflict.value;
  if (theirs === null) return;
  opened.value = theirs;
  resetHistory();
  conflict.value = null;
  await save();
}

const confirmRevert = ref(false);
async function revert(): Promise<void> {
  const file = opened.value;
  if (!auth.account || file === null || !canRevert.value) return;
  const run = openRun;
  reverting.value = true;
  formError.value = "";
  try {
    const restored = await store.revert(file.id, file.revision);
    if (run !== openRun) return;
    fillEditor(restored);
    resetHistory();
    refreshSearch();
    notice.value = "Original text restored.";
  } catch (err) {
    if (run !== openRun) return;
    if (err instanceof ApiError && err.status === 412) await loadConflict(file.id, run);
    else formError.value = errorMessage(err);
  } finally {
    if (run === openRun) {
      reverting.value = false;
      confirmRevert.value = false;
    }
  }
}

const confirmDelete = ref(false);
async function remove(): Promise<void> {
  const id = selected.value;
  if (!auth.account || id === null || id === NEW || busy.value) return;
  const run = openRun;
  removing.value = true;
  formError.value = "";
  try {
    await store.remove(id);
    if (run !== openRun) return;
    if (pinned.value.has(id)) setPinned(id, false);
    removing.value = false;
    confirmDelete.value = false;
    void show(null);
    notice.value = "File deleted.";
  } catch (err) {
    if (run !== openRun) return;
    formError.value = errorMessage(err);
    removing.value = false;
    confirmDelete.value = false;
  }
}

function suggested(message: string): void {
  suggesting.value = false;
  notice.value = message;
  void store.load();
}

function resetPage(): void {
  ++openRun;
  clearTimeout(timer);
  selected.value = null;
  opening.value = saving.value = removing.value = reverting.value = false;
  openError.value = formError.value = notice.value = "";
  confirmDelete.value = confirmRevert.value = false;
  shareTarget.value = null;
  suggesting.value = false;
  answerLeave(false);
  query.value = "";
  tagFilter.value = "";
  archive.value = false;
  compactSearch.value = false;
  resetHistory();
  fillEditor(null);
}

watch(() => auth.account?.id, () => {
  resetPage();
  if (auth.account) loadNotes();
}, { flush: "sync" });
</script>

<template>
  <PageLayout class="notes info-content" :class="{ 'search-open': compactSearch }" :title="$slots.sections ? 'Brain' : 'Notes'" wide fill>
    <template v-if="$slots.sections" #toolbar><slot name="sections" /></template>
    <template #actions>
      <div class="scope">
        <button type="button" class="chip archive-toggle" :aria-pressed="archive" @click="switchArchive">
          <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 8h16v13H4zM3 3h18v5H3zM10 12h4" /></svg>
          <span>Archive</span>
        </button>
        <select v-model="tagFilter" aria-label="Filter by tag" class="tag-filter">
          <option value="">All tags</option>
          <option v-for="tag in boardTags" :key="tag">{{ tag }}</option>
        </select>
      </div>
      <button ref="searchTrigger" type="button" class="admin-icon compact-search" aria-label="Search notes" @click="setCompactSearch(true)">
        <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 4 4" /></svg>
      </button>
      <SearchField id="notes-query" v-model="query" class="notes-search" label="Search notes" placeholder="Search…" maxlength="200"
        @keydown.escape="compactSearch && setCompactSearch(false)" />
      <button v-if="compactSearch" type="button" class="admin-icon close-search" aria-label="Close search" @click="setCompactSearch(false)">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6" /></svg>
      </button>
      <PanelHelp title="Notes">
        <p>Search and filter your notes by tag. Open Archive to find notes moved off the board.</p>
        <p>Pins are saved on this device for this account.</p>
        <button v-if="proposals.items.length" type="button" class="chip compact-suggestions" :disabled="busy" @click="suggesting = true">
          Suggestions ({{ proposals.items.length }})
        </button>
      </PanelHelp>
      <button v-if="proposals.items.length > 0" type="button" class="admin-icon suggestions-btn"
        :aria-label="'Suggestions (' + proposals.items.length + ')'" :title="'Suggestions (' + proposals.items.length + ')'"
        :disabled="busy" @click="suggesting = true">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18h6m-5 4h4M8 14a6 6 0 1 1 8 0c-.7.6-1.4-1.4-1.4 2H9c0-.6-.3-1.4-1-2Z" /></svg>
        <span class="suggestions-count" aria-hidden="true">{{ proposals.items.length }}</span>
      </button>
      <button ref="newFileButton" type="button" class="admin-icon accent" aria-label="New note" title="New note"
        :disabled="busy || store.status !== 'ready'" @click="startNew">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
      </button>
    </template>

    <div class="board pane-scroll"
      :id="$slots.sections ? 'brain-panel-notes' : undefined" :role="$slots.sections ? 'tabpanel' : undefined"
      :aria-labelledby="$slots.sections ? 'brain-tab-notes' : undefined" :tabindex="$slots.sections ? 0 : undefined"
      @contextmenu.prevent="boardMenu = pointFromContext($event, newFileButton)">
      <div class="board-status">
        <p v-if="quotaText" class="quota" :class="quotaLevel" data-test="quota">
          <svg v-if="quotaLevel" class="line-icon" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M8 2l6.5 11.5h-13zM8 6.5v3M8 11.5v.5" /></svg>
          {{ quotaText }}<template v-if="quotaLevel === 'full'"> · full</template><template v-else-if="quotaLevel === 'near'"> · nearly full</template>
        </p>
        <p v-if="store.summary?.skipped" class="muted note" role="status">
          {{ store.summary.skipped }} {{ store.summary.skipped === 1 ? "file" : "files" }} in your brain folder could not be read and {{ store.summary.skipped === 1 ? "is" : "are" }} not shown.
        </p>
        <p v-if="notice && selected === null" class="note" role="status">{{ notice }}</p>
        <p v-if="store.status === 'ready' && store.error" class="error" role="alert">Could not refresh your files: {{ store.error }}</p>
      </div>
      <StateMessage v-if="store.status === 'idle' || store.status === 'loading'" kind="loading">Loading …</StateMessage>
      <StateMessage v-else-if="store.status === 'error'" kind="error" @retry="store.load()">Could not load your files: {{ store.error }}</StateMessage>
      <div v-else-if="!archive && !store.files.length && !store.summary?.skipped && !query.trim()" class="first-note">
        <div class="note-illustration" aria-hidden="true">
          <svg class="line-icon" viewBox="0 0 24 24">
            <path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2zM14 2v6h6M16 13H8m8 4H8" />
          </svg>
        </div>
        <StateMessage class="first-note-message" kind="empty" title="Write your first note">
          Use <strong>+</strong> above to save an idea, a plan, or something your agents should remember.
        </StateMessage>
      </div>
      <FileList v-else class="board-files" :rows="shown" :pinned="pinned" :is-search="!!query.trim()"
        :archived="archive" :filtered="!!tagFilter" :search-busy="store.searching" :search-error="store.searchError"
        @select="go" @pin="togglePin" @action="runNoteAction" @clear-search="clearFilters" />
    </div>
    <PopupMenu v-if="boardMenu" :x="boardMenu.x" :y="boardMenu.y" label="Notes actions"
      :items="[{ id: 'new', label: 'New note', disabled: busy || store.status !== 'ready' }, { id: 'archive', label: archive ? 'Show Notes' : 'Show Archive' }]"
      @select="chooseBoardAction" @close="boardMenu = null; focusBoard()" />

    <RecordDrawer :open="selected !== null" :title="drawerTitle" :confirm-close="dirty"
      :busy="saving || removing || reverting" :note="dirty ? 'Unsaved changes' : notice || undefined"
      :fallback-focus="focusBoard" @close="show(null)">
      <template v-if="selected !== null">
        <StateMessage v-if="opening" kind="loading">Opening …</StateMessage>
        <StateMessage v-else-if="openError" kind="error" @retry="selected !== null && show(selected)">Could not open this file: {{ openError }}</StateMessage>
        <template v-else>
          <FileEditor
            :key="selected ?? ''"
            ref="editor"
            v-model:title="form.title"
            v-model:body="form.body"
            v-model:tags="form.tags"
            v-model:tagText="tagText"
            v-model:agentEditable="form.agentEditable"
            :file="opened"
            :known-tags="knownTags"
            :max-chars="maxChars"
            :can-revert="canRevert"
            :revert-hint="revertHint"
            :can-share="canShare"
            :share-hint="shareHint"
            :disabled="busy"
            @share="share"
            @revert="confirmRevert = true"
            @remove="confirmDelete = true"
          />
          <div v-if="opened" class="note-tools">
            <button type="button" class="chip" :aria-expanded="historyOpen" @click="toggleHistory">Version history</button>
            <button type="button" class="chip" :disabled="!canShare" @click="moveNote">{{ opened.archived ? "Move to Notes" : "Archive note" }}</button>
          </div>
          <section v-if="historyOpen" class="history" aria-label="Version history">
            <StateMessage v-if="historyBusy" kind="loading">Loading history …</StateMessage>
            <StateMessage v-else-if="historyError" kind="error" @retry="loadHistory">Could not load history: {{ historyError }}</StateMessage>
            <StateMessage v-else-if="!history?.length" kind="empty" title="No earlier versions">Earlier versions appear after you save edits.</StateMessage>
            <details v-for="version in history" :key="version.revision" class="history-version">
              <summary>{{ formatUtc(version.updated_at) }} · Version {{ version.revision }}</summary>
              <strong>{{ version.title }}</strong>
              <p v-if="version.tags.length" class="muted">{{ version.tags.join(", ") }}</p>
              <p class="version-text">{{ version.body.replace("<!-- ember:note-items -->", "") }}</p>
              <button type="button" class="chip" :disabled="dirty || busy || !!conflict" @click="restoreVersion(version)">Use version</button>
            </details>
            <p v-if="dirty && history?.length" class="muted">Save your changes before using another version.</p>
          </section>
          <p v-if="formError" class="error form-error" role="alert">{{ formError }}</p>
          <div v-if="conflict" class="conflict" role="alert">
            <p>{{ conflict.last_editor === "agent" ? "An agent" : "Another session" }} changed this file after you opened it.</p>
            <div class="conflict-actions">
              <button type="button" class="chip" @click="showTheirs">Show their version (drops my changes)</button>
              <button v-if="dirty" type="button" class="chip" @click="keepMine">Save mine anyway</button>
            </div>
          </div>
        </template>
      </template>
      <template #footer>
        <button type="button" class="primary" :aria-busy="saving" :disabled="!canSave" @click="save">Save</button>
      </template>
    </RecordDrawer>

    <ProposalsDialog v-if="suggesting" :open="suggesting" @close="suggesting = false" @done="suggested" />
    <ShareDialog v-if="shareTarget" :open="true" :target="shareTarget" @close="shareTarget = null" />
    <ConfirmModal
      :open="confirmDelete"
      title="Delete this file?"
      message="This note and its version history will be permanently deleted."
      confirm-label="Delete file"
      danger
      :busy="removing"
      @confirm="remove"
      @close="confirmDelete = false"
    />
    <ConfirmModal
      :open="confirmRevert"
      title="Restore the original text?"
      message="The text, title and tags from before your first change come back. Your changes are replaced."
      confirm-label="Restore original"
      danger
      :busy="reverting"
      @confirm="revert"
      @close="confirmRevert = false"
    />
    <ConfirmModal
      :open="leaveOpen"
      title="Leave without saving?"
      message="This file has changes you have not saved."
      confirm-label="Leave page"
      danger
      @confirm="answerLeave(true)"
      @close="answerLeave(false)"
    />
  </PageLayout>
</template>

<style scoped>
.notes :deep(.page-head) { align-items: center; margin-bottom: 12px; padding-bottom: 12px; border-bottom: 1px solid var(--border); }
.notes :deep(.page-actions) { flex: 1; flex-wrap: nowrap; min-width: 0; }
.scope { display: flex; align-items: center; flex: none; gap: 8px; }
.archive-toggle { display: inline-flex; align-items: center; gap: 6px; min-height: 36px; }
.archive-toggle svg { width: 15px; height: 15px; }
.archive-toggle[aria-pressed="true"] { background: color-mix(in srgb, var(--accent) 9%, var(--bg)); color: var(--accent); }
.tag-filter { width: auto; max-width: 125px; min-height: 36px; }
.compact-search, .close-search, .compact-suggestions { display: none; }
.notes-search { flex: 0 1 280px; min-width: 80px; margin-inline-start: auto; }
.suggestions-count { position: absolute; inset-block-start: 0; inset-inline-end: 0; min-width: 1.2em; border-radius: var(--radius-full); color: var(--accent-contrast); background: var(--accent); font-size: .7em; }
.board { display: flex; flex-direction: column; min-height: 0; flex: 1; padding: 0 6px 24px; overflow-y: auto; scrollbar-gutter: stable; overscroll-behavior: contain; }
.board-files { width: 100%; }
.board-status { width: 100%; max-width: 1120px; margin-inline: auto; }
.first-note { display: grid; flex: 1 0 auto; align-content: center; justify-items: center; gap: 20px; padding: 24px 12px; text-align: center; }
.note-illustration { position: relative; isolation: isolate; display: grid; place-items: center; width: 80px; height: 88px; color: var(--accent); }
.note-illustration::before, .note-illustration::after { content: ""; position: absolute; z-index: -1; width: 56px; height: 70px; border: 1px solid var(--border); border-radius: var(--radius-lg); }
.note-illustration::before { transform: translateX(-10px) rotate(-12deg); background: var(--surface); }
.note-illustration::after { transform: translateX(5px) rotate(8deg); background: color-mix(in srgb, var(--accent) 12%, var(--bg)); }
.note-illustration svg { width: 29px; height: 29px; transform: translateX(5px) rotate(8deg); }
.first-note-message { max-width: 32ch; padding: 0; font-size: .95em; }
.first-note-message :deep(h3) { margin: 0 0 8px; font-size: 1.25em; font-weight: 650; }
.first-note-message strong { color: var(--text); }
.quota { display: flex; align-items: center; gap: 6px; margin: 0 0 12px; font-size: .85em; color: var(--muted); font-variant-numeric: tabular-nums; }
.quota.near .line-icon { color: var(--warning); }
.quota.full .line-icon { color: var(--danger); }
.note { margin: 0 0 8px; font-size: .85em; }
.conflict { display: flex; flex-direction: column; gap: 8px; margin: 12px 20px; padding: 12px; border: 1px solid var(--warning); border-radius: var(--radius-md); font-size: .9em; }
.conflict p { margin: 0; }
.conflict-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.conflict-actions button { overflow-wrap: anywhere; }
.form-error { margin: 12px 20px; }
.note-tools { display: flex; flex-wrap: wrap; gap: 6px; padding-block: 12px; }
.history { border-top: 1px solid var(--border); }
.history-version { padding-block: 8px; border-bottom: 1px solid var(--border); overflow-wrap: anywhere; }
.history-version summary { cursor: pointer; color: var(--muted); }
.version-text { white-space: pre-wrap; }
.notes :deep(.record-drawer .writing) { padding-inline: 0; }
.notes :deep(.record-drawer .tools) { padding-inline: 0; }
@media (max-width: 767px) {
  .notes :deep(.page-column) { padding: 12px 12px 0; }
  .notes :deep(.page-head) { flex-direction: row; gap: 0; }
  .notes :deep(.page-head-copy) { position: absolute; width: 1px; height: 1px; overflow: clip; clip-path: inset(50%); white-space: nowrap; }
  .notes :deep(.page-actions) { gap: 4px; }
  .scope { gap: 4px; }
  .archive-toggle { min-height: 44px; padding-inline: 7px; }
  .archive-toggle svg { display: none; }
  .tag-filter { max-width: 80px; min-height: 44px; padding-inline: 4px; }
  .notes-search { flex: 1; min-width: 0; gap: 4px; padding-inline: 6px; }
  .notes :deep(.board button:not(.card-body)), .conflict-actions button,
  .notes :deep(.record-drawer [role="option"]) { min-width: 44px; min-height: 44px; }
}
@media (max-width: 420px) {
  .notes:not(.search-open) .notes-search,
  .notes.search-open .scope,
  .notes.search-open :deep(.page-actions > .admin-icon:not(.close-search)) { display: none; }
  .notes:not(.search-open) .compact-search,
  .notes.search-open .close-search { display: grid; }
  .compact-search { margin-inline-start: auto; }
  .archive-toggle { width: 44px; justify-content: center; }
  .archive-toggle svg { display: block; }
  .archive-toggle span { position: absolute; width: 1px; height: 1px; overflow: clip; clip-path: inset(50%); }
}
@media (max-width: 359px) {
  .notes .suggestions-btn { display: none; }
  .compact-suggestions { display: inline-flex; min-height: 44px; }
}
</style>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { isApiStatus } from "../../../api/http";
import { ConfirmModal, PanelHelp, RecordDrawer } from "@citadel/ui";
import CharacterCount from "../../../components/ui/status/CharacterCount.vue";
import DangerZone from "../../../components/ui/status/DangerZone.vue";
import { useAuthStore } from "../../../stores/auth";
import { errorMessage } from "../../../utils/errors";
import { formatUtc } from "../../../utils/time";
import { FILE_TITLE_MAX, folderProblem, normalizeFolder, type BrainFile } from "../../notes/api/BrainClient";
import { globalClient, type GlobalFileChanges } from "../api/GlobalClient";

const props = defineProps<{ open: boolean; fileId: string | null; canWrite: boolean; maxChars: number }>();
const emit = defineEmits<{ close: []; done: [message: string] }>();
const auth = useAuthStore();
const loaded = ref<BrainFile | null>(null);
const title = ref("");
const body = ref("");
const folder = ref("");
const loadError = ref("");
const error = ref("");
const busy = ref(false);
const stale = ref(false);
const confirmDelete = ref(false);
const confirmCancel = ref(false);
const editing = ref(false);
const titleInput = ref<HTMLInputElement>();
const editButton = ref<HTMLButtonElement>();
let run = 0;

const cleanFolder = computed(() => normalizeFolder(folder.value));
const problem = computed(() => folderProblem(cleanFolder.value));
const tooLong = computed(() => body.value.length > props.maxChars);
const changes = computed(() => {
  const change: GlobalFileChanges = {};
  if (loaded.value && title.value.trim() !== loaded.value.title) change.title = title.value.trim();
  if (loaded.value && body.value !== loaded.value.body) change.body = body.value;
  if (loaded.value && cleanFolder.value !== loaded.value.folder) change.folder = cleanFolder.value;
  return change;
});
const writing = computed(() => props.canWrite && (props.fileId === null || editing.value));
const dirty = computed(() => writing.value && (props.fileId === null
  ? !!(title.value || body.value || folder.value)
  : Object.keys(changes.value).length > 0));
const canSave = computed(() => props.open && writing.value && !busy.value && !stale.value &&
  !!title.value.trim() && title.value.trim().length <= FILE_TITLE_MAX && !problem.value && !tooLong.value &&
  (props.fileId === null || Object.keys(changes.value).length > 0));

function clear(): void {
  run++;
  loaded.value = null;
  title.value = body.value = folder.value = loadError.value = error.value = "";
  busy.value = stale.value = confirmDelete.value = false;
  editing.value = confirmCancel.value = false;
}
function close(): void {
  clear();
  emit("close");
}
watch(() => auth.account?.id, close, { flush: "sync" });
watch(() => props.canWrite, (allowed) => {
  if (!allowed) {
    editing.value = confirmCancel.value = confirmDelete.value = false;
    fillForm();
  }
});
onBeforeUnmount(clear);

function fillForm(): void {
  title.value = loaded.value?.title ?? "";
  body.value = loaded.value?.body ?? "";
  folder.value = loaded.value?.folder ?? "";
}

async function startEditing(): Promise<void> {
  editing.value = true;
  await nextTick();
  titleInput.value?.focus();
}

async function cancelEditing(): Promise<void> {
  confirmCancel.value = false;
  if (props.fileId === null) {
    close();
    return;
  }
  editing.value = false;
  if (!stale.value) error.value = "";
  fillForm();
  await nextTick();
  await nextTick();
  editButton.value?.focus();
}

watch(() => [props.open, props.fileId] as const, async ([open, id]) => {
  clear();
  if (!open || id === null) return;
  const current = run;
  try {
    const file = await globalClient.get(id);
    if (current !== run) return;
    loaded.value = file;
    fillForm();
  } catch (err) {
    if (current === run) loadError.value = errorMessage(err);
  }
}, { immediate: true, flush: "sync" });

async function write(work: () => Promise<unknown>, message: string): Promise<void> {
  const current = run;
  busy.value = true;
  error.value = "";
  try {
    await work();
    if (current !== run) return;
    clear();
    emit("done", message);
  } catch (err) {
    if (current !== run) return;
    stale.value = isApiStatus(err, 412);
    error.value = stale.value
      ? "This file changed since someone opened it. Close it and open it again."
      : errorMessage(err);
    confirmDelete.value = false;
  } finally {
    if (current === run) busy.value = false;
  }
}

function save(): void {
  if (!canSave.value) return;
  const file = loaded.value;
  if (file) void write(() => globalClient.update(file.id, changes.value, file.revision), "Saved.");
  else void write(() => globalClient.create({ title: title.value.trim(), body: body.value, folder: cleanFolder.value }), "Created.");
}

function remove(): void {
  const file = loaded.value;
  if (!file || !props.open || !props.canWrite || busy.value || stale.value || !confirmDelete.value) return;
  void write(() => globalClient.remove(file.id), "Deleted.");
}
</script>

<template>
  <RecordDrawer :open="open" :title="fileId === null ? 'New global file' : writing ? 'Edit global file' : 'Global file'"
    :busy="busy" :confirm-close="dirty" :note="dirty ? 'Unsaved changes' : undefined" @close="close">
    <template #help><PanelHelp title="Global file">Everyone on this instance and every agent can read this file. Writers can change its text or folder.</PanelHelp></template>
    <div v-if="open" class="file-dialog">
      <p v-if="loadError" class="error" role="alert">{{ loadError }}</p>
      <p v-else-if="fileId !== null && !loaded" role="status">Loading file…</p>
      <form v-else-if="writing" id="global-file-editor" class="file-dialog" @submit.prevent="save">
        <label class="field">
          <span class="sr-only">Title</span>
          <input ref="titleInput" v-model="title" class="record-document-title" aria-label="Title" type="text" placeholder="Untitled file"
            :maxlength="FILE_TITLE_MAX" :autofocus="fileId === null" :disabled="busy || stale" required />
        </label>
        <label class="field composer">
          <span class="sr-only">Text</span>
          <textarea v-model="body" aria-label="Text" rows="9" placeholder="Write a note…" :disabled="busy || stale" :aria-invalid="tooLong"
            :aria-describedby="tooLong ? 'global-file-count global-file-text-problem' : 'global-file-count'" />
          <CharacterCount id="global-file-count" :class="{ 'sr-only': body.length < maxChars * .9 }" :length="body.length" :max="maxChars" suffix=" characters" />
        </label>
        <label class="field">
          <span class="label">Folder</span>
          <input v-model="folder" aria-label="Folder" type="text" maxlength="130" :disabled="busy || stale"
            :aria-invalid="!!problem" :aria-describedby="problem ? 'global-file-folder-problem' : undefined" />
        </label>
        <p v-if="problem" id="global-file-folder-problem" class="error problem" role="alert">
          <svg class="line-icon" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M8 2l6.5 11.5h-13zM8 6.5v3M8 11.5v.5" /></svg>
          {{ problem }}
        </p>
        <p v-if="tooLong" id="global-file-text-problem" class="error problem" role="alert">
          <svg class="line-icon" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M8 2l6.5 11.5h-13zM8 6.5v3M8 11.5v.5" /></svg>
          Text must be {{ maxChars }} characters or fewer.
        </p>
        <p v-if="error" class="error problem" role="alert">
          <svg class="line-icon" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M8 2l6.5 11.5h-13zM8 6.5v3M8 11.5v.5" /></svg>
          {{ error }}
        </p>
      </form>
      <template v-else-if="loaded">
        <h2 class="record-document-title">{{ loaded.title }}</h2>
        <p class="meta">{{ loaded.folder || "Top folder" }} · Updated {{ formatUtc(loaded.updated_at) }}</p>
        <pre class="text">{{ loaded.body }}</pre>
        <details v-if="canWrite && !stale" class="manage">
          <summary>Manage file</summary>
          <DangerZone label="Permanently delete this global file">
            <button type="button" class="danger drawer-action" :disabled="busy" @click="confirmDelete = true">Delete</button>
          </DangerZone>
        </details>
        <p v-if="error" class="error problem" role="alert">{{ error }}</p>
      </template>
    </div>
    <template #footer>
      <template v-if="writing && !loadError">
        <button type="button" class="chip drawer-action" :disabled="busy" @click="dirty ? confirmCancel = true : cancelEditing()">Cancel</button>
        <button type="submit" form="global-file-editor" class="primary drawer-action" :disabled="!canSave" :aria-busy="busy" @click.prevent="save">
          {{ fileId === null ? "Create" : "Save" }}
        </button>
      </template>
      <button v-else-if="canWrite && loaded && !stale" ref="editButton" type="button" class="primary drawer-action" :disabled="busy" @click="startEditing">Edit</button>
      <button v-else type="button" class="chip drawer-action" :disabled="busy" @click="close">Close</button>
    </template>
  </RecordDrawer>
  <ConfirmModal v-if="canWrite && confirmCancel" :open="open" title="Discard changes?" message="Your unsaved changes will be lost."
    danger confirm-label="Discard changes" @close="confirmCancel = false" @confirm="cancelEditing" />
  <ConfirmModal v-if="confirmDelete && canWrite" :open="open" title="Delete global file?" message="This removes the file for everyone."
    danger confirm-label="Delete" :busy="busy" @close="confirmDelete = false" @confirm="remove" />
</template>

<style scoped>
.file-dialog { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
div.file-dialog { padding-block-start: 12px; }
.file-dialog .error { color: var(--text); }
p { margin: 0; overflow-wrap: anywhere; }
.meta, .label { font-size: .85em; color: var(--muted); }
.text { margin: 0; font: inherit; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.field { display: flex; flex-direction: column; gap: 4px; }
.composer, .manage { padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-lg); }
.field :is(input, textarea) { min-height: 44px; min-width: 0; padding: 6px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); }
.field .record-document-title, .composer textarea { padding: 0; border: 0; background: transparent; }
.composer textarea { font-size: max(1em, 16px); line-height: 1.6; resize: vertical; scrollbar-gutter: stable; }
.composer:has(textarea:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; }
.composer textarea:focus-visible { outline: none; }
.composer .character-count { align-self: flex-end; }
.manage { padding-block: 0; }
.manage[open] { padding-block-end: 12px; }
.manage summary { padding-block: 12px; cursor: pointer; }
.problem { display: flex; align-items: flex-start; gap: 8px; }
.problem .line-icon { flex-shrink: 0; margin-top: 2px; color: var(--warning); }
.drawer-action { min-height: 44px; }
@media (max-width: 767px) {
  .field input:not(.record-document-title) { font-size: max(1em, 16px); }
}
</style>

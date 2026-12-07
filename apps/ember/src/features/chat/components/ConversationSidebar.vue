<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { isTouchOnly } from "../../../utils/browser/touch";
import type { ChatSearchHit, MatchSpan } from "../api/ChatsClient";
import { MAX_FOLDERS, type ChatFolder } from "../api/FoldersClient";
import type { Conversation } from "../../../api/types";
import { chatMenuItems, folderMenuItems, parseChatChoice } from "../utils/chatMenu";
import { dropOps, type DropTarget } from "../utils/chatDrop";
import { buildLayout } from "../utils/chatSections";
import { ConfirmModal, DeleteButton } from "@citadel/ui";
import ChatRow from "./ChatRow.vue";
import ChatSection from "./ChatSection.vue";
import PopupMenu from "../../../components/ui/menus/PopupMenu.vue";
import type { MenuPoint } from "../../../components/ui/menus/menuPoint";

// locked: a turn is running - switching or starting chats is blocked.
// query / searchActive / hits: the search box and, once it holds enough
// characters, the results that replace the chat list.
// folders / collapsedFolders: the chat folders, and which of them are folded.
const props = withDefaults(
  defineProps<{
    conversations: Conversation[];
    activeId: string | null;
    locked: boolean;
    /** The chat list is still being fetched. */
    loading?: boolean;
    /** An answer is being written. */
    busy?: boolean;
    /** The chat something besides an answer runs in (summarizing ...), and what. */
    workingChat?: { chatId: string | null; label: string } | null;
    query?: string;
    searchActive?: boolean;
    hits?: ChatSearchHit[];
    searching?: boolean;
    searchError?: string;
    folders?: ChatFolder[];
    /** Why the folder list could not be loaded; empty when it could. */
    folderError?: string;
    foldersMoving?: boolean;
    folderMoveError?: string;
    /** Ids of the folders shown folded. */
    collapsedFolders?: number[];
  }>(),
  {
    busy: false,
    workingChat: null,
    query: "",
    searchActive: false,
    hits: () => [],
    searching: false,
    searchError: "",
    folders: () => [],
    folderError: "",
    foldersMoving: false,
    folderMoveError: "",
    collapsedFolders: () => [],
  },
);
const emit = defineEmits<{
  new: [];
  /** messageIndex: a search result's first matching message. */
  select: [id: string, messageIndex?: number];
  delete: [id: string];
  rename: [id: string, title: string];
  deleteAll: [];
  deleteMany: [ids: string[]];
  search: [query: string];
  pin: [id: string, pinned: boolean];
  /** folderId null: out of its folder. */
  move: [id: string, folderId: number | null];
  /** "Move to > New folder...": the parent creates a folder, then moves the chat into it. */
  moveNew: [id: string];
  toggleFolder: [id: number];
  newFolder: [];
  retryFolders: [];
  renameFolder: [folder: ChatFolder];
  moveFolder: [folder: ChatFolder, direction: "up" | "down"];
  deleteFolder: [folder: ChatFolder];
}>();

const searchText = ref(props.query);
const composing = ref(false);
watch(() => props.query, (value) => { if (!composing.value) searchText.value = value; });
function searchInput(event: Event): void {
  searchText.value = (event.target as HTMLInputElement).value;
  if (!composing.value && !(event as InputEvent).isComposing) emit("search", searchText.value);
}
function finishSearchComposition(event: CompositionEvent): void {
  composing.value = false;
  searchInput(event);
}
function searchKeydown(event: KeyboardEvent): void {
  if (event.isComposing || composing.value || event.keyCode === 229) return;
  if (event.key === "Enter") { event.preventDefault(); emit("search", searchText.value); }
  if (event.key === "Escape") { event.preventDefault(); searchText.value = ""; emit("search", ""); }
}

/** `text` split around the match, for a <mark>; no match: all one part. */
function parts(text: string, span: MatchSpan | null): { before: string; match: string; after: string } {
  if (!span) return { before: text, match: "", after: "" };
  return {
    before: text.slice(0, span.start),
    match: text.slice(span.start, span.start + span.length),
    after: text.slice(span.start + span.length),
  };
}

const folderNames = computed(() => new Map(props.folders.map((folder) => [folder.id, folder.name])));
function folderName(hit: ChatSearchHit): string | undefined {
  const id = hit.folder_id === undefined
    ? props.conversations.find((chat) => chat.id === hit.id)?.folderId
    : hit.folder_id;
  return id == null ? undefined : folderNames.value.get(id);
}

// The row being renamed (its draft text lives in the row).
const renamingId = ref<string | null>(null);

function finishRename(id: string, save: boolean, title: string): void {
  if (renamingId.value !== id) return;
  renamingId.value = null;
  if (save) emit("rename", id, title);
}

// The chat being dragged. Set one tick after dragstart: Chrome cancels a drag
// whose source DOM changes inside the dragstart handler, and showing the drop
// zones changes the DOM.
const draggingId = ref<string | null>(null);
const dragging = computed(() => props.conversations.find((c) => c.id === draggingId.value) ?? null);
let dragTimer: ReturnType<typeof setTimeout> | undefined;

const layout = computed(() => buildLayout(props.conversations, props.folders, draggingId.value !== null));

type SectionRef = { kind: "pinned" | "folder" | "unfiled"; folder: ChatFolder | null };

/** A row may be dragged unless something else owns it right now. */
function canDrag(c: Conversation): boolean {
  return !selecting.value && renamingId.value !== c.id && !answering(c) && !isTouchOnly();
}

function startDrag(c: Conversation): void {
  menu.value = null;
  clearTimeout(dragTimer);
  dragTimer = setTimeout(() => {
    draggingId.value = c.id;
  }, 0);
}

function endDrag(): void {
  clearTimeout(dragTimer);
  draggingId.value = null;
}

// An Esc-cancelled drag may never deliver dragend to the row, so the window listens too.
// A row that unmounted mid-drag (chat deleted elsewhere) is caught by the watch.
watch(dragging, (chat) => {
  if (chat === null) endDrag();
});
onMounted(() => window.addEventListener("dragend", endDrag));
onBeforeUnmount(() => {
  window.removeEventListener("dragend", endDrag);
  clearTimeout(dragTimer);
});

function targetOf(section: SectionRef): DropTarget | null {
  if (section.kind === "pinned") return { kind: "pinned" };
  if (section.kind === "unfiled") return { kind: "unfiled" };
  return section.folder ? { kind: "folder", folderId: section.folder.id } : null;
}

function accepts(section: SectionRef): boolean {
  const chat = dragging.value;
  const target = targetOf(section);
  return chat !== null && target !== null && dropOps(chat, target).length > 0;
}

function dropOn(section: SectionRef): void {
  const chat = dragging.value;
  const target = targetOf(section);
  endDrag();
  if (!chat || !target) return;
  for (const op of dropOps(chat, target)) {
    if (op.op === "move") emit("move", chat.id, op.folderId);
    else emit("pin", chat.id, op.pinned);
  }
}

const HINTS = { pinned: "Drop here to pin", unfiled: "Drop here to take it out of its folder" } as const;
function hintOf(kind: "pinned" | "folder" | "unfiled"): string | null {
  return kind === "folder" ? null : HINTS[kind];
}

const SECTION_TITLES = { pinned: "Pinned", unfiled: "Chats" } as const;
/** A section's header; null (no header) while the list is flat. */
function titleOf(section: { kind: "pinned" | "folder" | "unfiled"; folder: ChatFolder | null }): string | null {
  if (!layout.value.grouped) return null;
  return section.kind === "folder" ? (section.folder?.name ?? "") : SECTION_TITLES[section.kind];
}

// The open popup menu: for a chat row or for a folder header (by id, so it
// always works on the chat or folder as it is now), with where it opened and
// the button that gets focus back after Esc.
type OpenMenu = ({ kind: "chat"; id: string } & MenuPoint) | ({ kind: "folder"; id: number } & MenuPoint);
const menu = ref<OpenMenu | null>(null);

/** What the open menu is for, as it is now; null once it has gone away. */
const menuOwner = computed(() => {
  const m = menu.value;
  if (!m) return null;
  if (m.kind === "chat") {
    const chat = props.conversations.find((c) => c.id === m.id);
    return chat ? { kind: "chat" as const, chat } : null;
  }
  const folder = props.folders.find((f) => f.id === m.id);
  return folder ? { kind: "folder" as const, folder } : null;
});

// The chat or folder went away (deleted elsewhere, the list reloaded): the menu goes too.
watch(menuOwner, (owner) => {
  if (!owner) menu.value = null;
});

/** A new owner gets a new menu, so it is placed and focused afresh and no old flyout stays open. */
const menuKey = computed(() => (menu.value ? `${menu.value.kind}:${menu.value.id}` : ""));

const menuItems = computed(() => {
  const owner = menuOwner.value;
  if (!owner) return [];
  return owner.kind === "chat"
    ? chatMenuItems(owner.chat, props.folders, answering(owner.chat))
    : folderMenuItems(props.loading, props.folders.findIndex((f) => f.id === owner.folder.id), props.folders.length, props.foldersMoving);
});

// A press on the "..." button of the menu that is open closes it (the button
// keeps its pointerdown from the menu, which would otherwise close it first and
// let the click reopen it). Another row's button replaces the menu.
function openChatMenu(chat: Conversation, point: MenuPoint): void {
  if (menu.value?.kind === "chat" && menu.value.id === chat.id) void dismissMenu();
  else menu.value = { kind: "chat", id: chat.id, ...point };
}

function openFolderMenu(folder: ChatFolder, point: MenuPoint): void {
  if (menu.value?.kind === "folder" && menu.value.id === folder.id) void dismissMenu();
  else menu.value = { kind: "folder", id: folder.id, ...point };
}

/** Esc, a press outside, Tab or a resize: focus goes back to the button. */
async function dismissMenu(): Promise<void> {
  const trigger = menu.value?.trigger ?? null;
  menu.value = null;
  await nextTick();
  trigger?.focus();
}

async function chooseFromMenu(id: string): Promise<void> {
  if (menuItems.value.find((item) => item.id === id)?.disabled) return;
  const trigger = menu.value?.trigger;
  const open = menuOwner.value;
  menu.value = null; // a choice hands focus on (a rename box, a dialog), so it is not given back
  if (!open) return;
  if (open.kind === "folder") {
    if (id === "rename") emit("renameFolder", open.folder);
    else if (id === "delete") emit("deleteFolder", open.folder);
    else if (id === "move-up" || id === "move-down") {
      emit("moveFolder", open.folder, id === "move-up" ? "up" : "down");
      await nextTick();
      trigger?.focus();
    }
    return;
  }
  const choice = parseChatChoice(id);
  if (!choice) return;
  const chat = open.chat;
  switch (choice.action) {
    case "pin":
      emit("pin", chat.id, true);
      break;
    case "unpin":
      emit("pin", chat.id, false);
      break;
    case "rename":
      renamingId.value = chat.id;
      break;
    case "delete":
      confirmDelete(chat);
      break;
    case "move":
      emit("move", chat.id, choice.folderId);
      break;
    case "moveNew":
      emit("moveNew", chat.id);
      break;
  }
}

// A delete waits here for the confirmation dialog. Friction scales with what is
// lost: one chat or a ticked few ask once, "Delete all" asks for a typed phrase.
type PendingDelete = { kind: "one"; chat: Conversation } | { kind: "chosen"; ids: string[] } | { kind: "all" };
const pendingDelete = ref<PendingDelete | null>(null);

const DELETE_ALL_PHRASE = "delete all";

function chatCount(n: number): string {
  return `${n} chat${n === 1 ? "" : "s"}`;
}

const deleteCopy = computed(() => {
  const p = pendingDelete.value;
  if (!p) return { title: "", message: "", requireText: "" };
  switch (p.kind) {
    case "one":
      return { title: "Delete chat", message: `Delete "${p.chat.title}"? This can't be undone.`, requireText: "" };
    case "chosen":
      return { title: "Delete chats", message: `Delete ${chatCount(p.ids.length)}? This can't be undone.`, requireText: "" };
    case "all":
      return {
        title: "Delete all chats",
        message: `Delete all ${chatCount(props.conversations.length)}? This can't be undone.`,
        requireText: DELETE_ALL_PHRASE,
      };
  }
});

function confirmDelete(c: Conversation): void {
  pendingDelete.value = { kind: "one", chat: c };
}

function confirmDeleteAll(): void {
  pendingDelete.value = { kind: "all" };
}

function runPendingDelete(): void {
  const p = pendingDelete.value;
  pendingDelete.value = null;
  if (!p) return;
  if (p.kind === "one") emit("delete", p.chat.id);
  else if (p.kind === "all") emit("deleteAll");
  else {
    emit("deleteMany", p.ids);
    stopSelecting();
  }
}

// Select mode: tick chats, then delete the ticked ones together.
const selecting = ref(false);
const ticked = ref<Set<string>>(new Set());

/** An answer is being written for this chat (it runs, or it is the open chat of
 * a busy page): it can be neither moved nor deleted from under its turn. */
function answering(c: Conversation): boolean {
  return c.running === true || props.workingChat?.chatId === c.id || (props.busy && c.id === props.activeId);
}

/** A chat that is answering right now can't be ticked for deletion. */
function isLocked(c: Conversation): boolean {
  return props.locked && c.id === props.activeId;
}

const selectable = computed(() => props.conversations.filter((c) => !isLocked(c)));
// Only chats still in the list count: one deleted elsewhere drops out.
const chosen = computed(() => selectable.value.filter((c) => ticked.value.has(c.id)).map((c) => c.id));
const allChosen = computed(() => selectable.value.length > 0 && chosen.value.length === selectable.value.length);

function startSelecting(): void {
  menu.value = null;
  endDrag();
  renamingId.value = null;
  ticked.value = new Set();
  selecting.value = true;
}

function stopSelecting(): void {
  selecting.value = false;
  ticked.value = new Set();
}

function toggle(c: Conversation): void {
  if (isLocked(c)) return;
  const next = new Set(ticked.value);
  if (!next.delete(c.id)) next.add(c.id);
  ticked.value = next;
}

function toggleAll(): void {
  ticked.value = allChosen.value ? new Set() : new Set(selectable.value.map((c) => c.id));
}

function confirmDeleteChosen(): void {
  pendingDelete.value = { kind: "chosen", ids: chosen.value }; // the Delete button is off while this is empty
}

// Search results replace the list; there is nothing to tick in them.
watch(
  () => props.searchActive,
  (active) => {
    if (!active) return;
    stopSelecting();
    menu.value = null;
    endDrag();
  },
);
// Nothing left to select.
watch(
  () => props.conversations.length,
  (count) => {
    if (count === 0) stopSelecting();
  },
);
</script>

<template>
  <!-- The menu is fixed to the page, so it would drift from its row: a scroll
       of the sidebar (the element that scrolls) closes it. -->
  <aside class="sidebar" @scroll="menu = null">
    <slot name="header" />
    <div class="top">
      <button type="button" class="new-chat" :disabled="locked" @click="emit('new')">
        <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
          <path d="M12 5v14M5 12h14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" />
        </svg>
        New chat
      </button>
      <button
        v-if="!searchActive && !selecting"
        type="button"
        class="new-folder"
        aria-label="New folder"
        :disabled="folders.length >= MAX_FOLDERS"
        :title="folders.length >= MAX_FOLDERS ? `${MAX_FOLDERS} folders is the limit` : 'New folder'"
        @click="emit('newFolder')"
      >
        <svg class="line-icon" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
          <path d="M2 4h4l1.5 1.5H14V12H2zM8 7.5v3M6.5 9h3" />
        </svg>
      </button>
    </div>

    <div v-if="conversations.length > 0 || query" class="search">
      <svg class="line-icon search-icon" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
        <path d="M7 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10M11 11l3.5 3.5" />
      </svg>
      <input
        type="search"
        :value="searchText"
        placeholder="Search chats"
        aria-label="Search chats"
        maxlength="100"
        @input="searchInput"
        @compositionstart="composing = true"
        @compositionend="finishSearchComposition"
        @keydown="searchKeydown"
      />
    </div>

    <template v-if="searchActive">
      <p v-if="searchError" class="empty error" role="alert">Search failed: {{ searchError }}</p>
      <p v-else-if="searching && hits.length === 0" class="empty">Searching …</p>
      <p v-else-if="hits.length === 0" class="empty">No chats match "{{ query.trim() }}".</p>
      <ul v-else class="list" :aria-busy="searching">
        <li
          v-for="h in hits"
          :key="h.id"
          :class="['row', 'hit', { active: h.id === activeId, locked }]"
          @click="emit('select', h.id, h.message_index ?? undefined)"
        >
          <button type="button" class="hit-body hit-select" :aria-current="h.id === activeId ? 'page' : undefined" @click.stop="emit('select', h.id, h.message_index ?? undefined)">
            <span class="title">
              {{ parts(h.title, h.title_match).before }}<mark v-if="h.title_match">{{ parts(h.title, h.title_match).match }}</mark>{{ parts(h.title, h.title_match).after }}
            </span>
            <span v-if="folderName(h)" class="folder-label" :title="folderName(h)">{{ folderName(h) }}</span>
            <span v-if="h.snippet" class="snippet">
              {{ parts(h.snippet.text, h.snippet).before }}<mark>{{ parts(h.snippet.text, h.snippet).match }}</mark>{{ parts(h.snippet.text, h.snippet).after }}
            </span>
            <span v-if="h.message_matches > 1" class="count">{{ h.message_matches }} messages match</span>
          </button>
        </li>
      </ul>
    </template>
    <p v-else-if="conversations.length === 0 && folders.length === 0" class="empty">
      {{ loading ? "Loading chats …" : "No saved chats yet." }}
    </p>
    <div v-else class="sections">
      <ChatSection
        v-for="s in layout.sections"
        :key="s.key"
        :title="titleOf(s)"
        :count="s.chats.length"
        :collapsible="s.kind === 'folder'"
        :pinned="s.kind === 'pinned'"
        :collapsed="s.kind === 'folder' && s.folder !== null && collapsedFolders.includes(s.folder.id)"
        :menu="s.kind === 'folder' && !selecting"
        :expanded="s.kind === 'folder' && menu?.kind === 'folder' && menu.id === s.folder?.id"
        :accepting="accepts(s)"
        :hint="hintOf(s.kind)"
        @toggle="s.folder && emit('toggleFolder', s.folder.id)"
        @open-menu="(point) => s.folder && openFolderMenu(s.folder, point)"
        @drop="dropOn(s)"
      >
        <ChatRow
          v-for="c in s.chats"
          :key="c.id"
          :chat="c"
          :active="c.id === activeId"
          :locked="locked"
          :locked-here="isLocked(c)"
          :working="workingChat?.chatId === c.id ? workingChat.label : ''"
          :selecting="selecting"
          :ticked="ticked.has(c.id)"
          :renaming="renamingId === c.id"
          :expanded="menu?.kind === 'chat' && menu.id === c.id"
          :draggable="canDrag(c)"
          @select="emit('select', c.id)"
          @toggle="toggle(c)"
          @start-rename="renamingId = c.id"
          @finish-rename="(save, title) => finishRename(c.id, save, title)"
          @open-menu="(point) => openChatMenu(c, point)"
          @drag-start="startDrag(c)"
          @drag-end="endDrag"
        />
      </ChatSection>
    </div>
    <p v-if="folderMoveError && !searchActive" class="empty error" role="alert">
      Could not move folder: {{ folderMoveError }}
    </p>
    <p v-if="folderError && !searchActive" class="empty error folder-error" role="alert">
      Folders failed to load: {{ folderError }}
      <button type="button" class="link" @click="emit('retryFolders')">Retry</button>
    </p>

    <PopupMenu
      v-if="menu"
      :key="menuKey"
      :items="menuItems"
      :x="menu.x"
      :y="menu.y"
      :label="menu.kind === 'chat' ? 'Chat actions' : 'Folder actions'"
      @select="chooseFromMenu"
      @close="dismissMenu"
    />

    <div v-if="selecting" class="select-bar">
      <div class="summary">
        <label class="all">
          <input type="checkbox" :checked="allChosen" :disabled="selectable.length === 0" @change="toggleAll" />
          Select all
        </label>
        <span class="count-chosen" aria-live="polite">{{ chosen.length }} selected</span>
      </div>
      <div class="actions">
        <button type="button" class="cancel" @click="stopSelecting">Cancel</button>
        <DeleteButton
          :label="chosen.length ? `Delete ${chatCount(chosen.length)}` : 'Delete'"
          :disabled="chosen.length === 0"
          @click="confirmDeleteChosen"
        />
      </div>
    </div>
    <div v-else-if="!searchActive && conversations.length > 0" class="footer">
      <button type="button" class="link" @click="startSelecting">Select</button>
      <button v-if="conversations.length > 1" type="button" class="link delete-all" :disabled="locked" @click="confirmDeleteAll">
        Delete all chats
      </button>
    </div>
    <ConfirmModal
      v-if="pendingDelete"
      open
      :title="deleteCopy.title"
      :message="deleteCopy.message"
      :require-text="deleteCopy.requireText"
      confirm-label="Delete"
      danger
      @confirm="runPendingDelete"
      @close="pendingDelete = null"
    />
  </aside>
</template>

<style scoped>
.hit-select { width: 100%; padding: 0; border: 0; color: inherit; background: transparent; font: inherit; text-align: left; cursor: pointer; }
.sidebar {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 260px;
  height: 100%;
  padding: 8px;
  overflow-y: auto; scrollbar-gutter: stable;
  border-right: 1px solid var(--border);
  /* The same surface, rows and current mark as the main sidebar (NavRail). */
  background: var(--bg);
}
.top {
  display: flex;
  gap: 8px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border);
}
.new-chat,
.new-folder {
  display: flex;
  align-items: center;
  height: 40px;
  border: none;
  border-radius: var(--radius-md);
  cursor: pointer;
  color: var(--muted);
  background: transparent;
  font: inherit;
}
.new-chat {
  flex: 1;
  gap: 16px;
  padding: 0 8px;
}
.new-chat svg {
  width: 20px;
  height: 20px;
}
.new-folder {
  justify-content: center;
  width: 40px;
  padding: 0;
}
.new-folder svg {
  stroke-width: 1.6;
}
.new-chat:hover:not(:disabled),
.new-folder:hover:not(:disabled) {
  color: var(--text);
  background: var(--surface);
}
.new-chat:active:not(:disabled) {
  transform: scale(0.97);
}
.new-chat:disabled,
.new-folder:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}
.empty {
  padding: 0 8px;
  font-size: 0.9em;
  color: var(--muted);
}
.empty.error {
  color: var(--danger);
}
.search {
  position: relative;
}
.search-icon {
  position: absolute;
  top: 50%;
  left: 8px;
  transform: translateY(-50%);
  stroke: var(--muted);
  stroke-width: 1.6;
  pointer-events: none;
}
.search input {
  box-sizing: border-box;
  width: 100%;
  height: 40px;
  padding: 0 8px 0 40px;
  border: none;
  border-radius: var(--radius-md);
  outline: none;
  color: var(--text);
  background: var(--surface);
  font: inherit;
}
.search input:focus-visible {
  outline: 2px solid var(--accent); outline-offset: 2px;
}
.hit {
  align-items: flex-start;
}
.hit-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.folder-label {
  color: var(--muted);
  font-size: 0.8em;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.snippet {
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  font-size: 0.8em;
  overflow-wrap: anywhere;
}
.count {
  font-size: 0.75em;
  opacity: 0.8;
}
mark {
  padding: 0 1px;
  border-radius: var(--radius-sm);
  color: inherit;
  background: color-mix(in srgb, var(--accent) 30%, transparent);
}
.list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.row {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 40px;
  padding: 0 8px;
  border-radius: var(--radius-md);
  cursor: pointer;
  color: var(--muted);
}
.row:hover {
  color: var(--text);
  background: var(--surface);
}
.row.active {
  color: var(--accent);
  background: var(--surface);
  font-weight: 600;
}
.row.active::before {
  content: "";
  position: absolute;
  inset-inline-start: -8px;
  top: 8px;
  bottom: 8px;
  width: 4px;
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  background: var(--accent);
}
.row.locked:not(.active) {
  cursor: default;
}
.title {
  flex: 1;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.footer,
.select-bar {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid var(--border);
}
.footer {
  flex-wrap: wrap;
  justify-content: space-between;
}
.sections {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.link {
  padding: 6px 12px;
  border: none;
  border-radius: var(--radius-md);
  cursor: pointer;
  font-size: 0.85em;
  color: var(--muted);
  background: transparent;
}
.link:hover:not(:disabled) {
  color: var(--text);
}
.delete-all:hover:not(:disabled) {
  color: var(--danger);
}
.link:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}
.select-bar {
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  font-size: 0.85em;
  color: var(--muted);
}
.summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 8px;
}
.select-bar .all {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 32px;
  color: var(--text);
  cursor: pointer;
}
.actions {
  display: flex;
  gap: 8px;
}
.cancel {
  flex: 1;
  height: 40px;
  border: 1px solid var(--border);
  border-radius: var(--radius-full);
  color: var(--text);
  background: transparent;
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}
.cancel:hover {
  background: var(--surface);
}
/* A dusty brick red: clearly destructive, apart from the orange accent, and easy on the eyes. */
.select-bar, .sections {
  --delete-red: light-dark(#a8443f, #a3524e);
}
.actions :deep(button.delete-button) {
  display: flex;
  flex: 2;
  align-items: center;
  justify-content: center;
  gap: 8px;
  height: 40px;
  padding: 0 16px;
  border-color: var(--delete-red);
  color: #fff;
  background: var(--delete-red);
}
/* The bin sits beside the label: on a button this wide, its usual fixed place looks detached. */
.actions :deep(.bin) {
  position: static;
}
.actions :deep(button.delete-button:hover:not(:disabled)) {
  filter: brightness(1.1);
}
/* A ticked row is marked for deletion, so it turns red too (this also outranks the open chat's accent). */
.sections :deep(.row.ticked) {
  color: var(--text);
  background: color-mix(in srgb, var(--delete-red) 16%, transparent);
}
.sections :deep(.row.ticked::before) {
  content: none;
}
/* Drawn here rather than by the browser: a soft rounded box that fills and shows a tick. */
.select-bar .all input,
.sections :deep(.row input[type="checkbox"]) {
  appearance: none;
  display: grid;
  place-content: center;
  flex: none;
  box-sizing: border-box;
  width: 20px;
  height: 20px;
  margin: 0;
  border: 2px solid color-mix(in srgb, var(--muted) 60%, transparent);
  border-radius: var(--radius-sm);
  background: transparent;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s;
}
.select-bar .all input::after,
.sections :deep(.row input[type="checkbox"]::after) {
  content: "";
  width: 4px;
  height: 8px;
  margin-top: -2px;
  border: solid #fff;
  border-width: 0 2px 2px 0;
  transform: rotate(45deg) scale(0);
  transition: transform 0.15s;
}
.select-bar .all input:hover:not(:disabled),
.sections :deep(.row input[type="checkbox"]:hover:not(:disabled)) {
  border-color: var(--muted);
}
.select-bar .all input:checked,
.sections :deep(.row input[type="checkbox"]:checked) {
  border-color: var(--delete-red);
  background: var(--delete-red);
}
.select-bar .all input:checked::after,
.sections :deep(.row input[type="checkbox"]:checked::after) {
  transform: rotate(45deg) scale(1);
}
.select-bar .all input:focus-visible,
.sections :deep(.row input[type="checkbox"]:focus-visible) {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
.select-bar .all input:disabled,
.sections :deep(.row input[type="checkbox"]:disabled) {
  cursor: default;
  opacity: 0.4;
}
@media (max-width: 767px), (pointer: coarse) {
  .new-chat, .new-folder, .row, .search input { min-height: 44px; }
  .new-folder { min-width: 44px; }
  .cancel, .actions :deep(button.delete-button) { height: 44px; }
}
</style>

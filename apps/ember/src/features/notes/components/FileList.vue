<script setup lang="ts">
import { SelectableCard } from "@citadel/ui";
import { computed, shallowRef } from "vue";
import PopupMenu from "../../../components/ui/menus/PopupMenu.vue";
import { pointFromContext, type MenuPoint } from "../../../components/ui/menus/menuPoint";
import type { MenuItem } from "../../../components/ui/menus/menuTypes";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import MoreButton from "../../chat/components/MoreButton.vue";
import { noteTags } from "../noteContent";
import type { BrainFileRow, SearchHit } from "../api/BrainClient";

const props = defineProps<{
  rows: (BrainFileRow | SearchHit)[];
  pinned: ReadonlySet<string>;
  isSearch: boolean;
  archived?: boolean;
  filtered?: boolean;
  searchBusy: boolean;
  searchError: string;
}>();

type NoteAction = "share" | "archive" | "history" | "delete";
const emit = defineEmits<{ select: [id: string]; pin: [id: string]; action: [id: string, action: NoteAction]; clearSearch: [] }>();
const menu = shallowRef<(MenuPoint & { id: string }) | null>(null);
const menuItems = computed<MenuItem[]>(() => [
  { id: "open", label: "Open note" },
  ...(!props.archived ? [{ id: "pin", label: menu.value && props.pinned.has(menu.value.id) ? "Unpin note" : "Pin note" }] : []),
  { id: "share", label: "Share a copy…" },
  { id: "archive", label: props.archived ? "Move to Notes" : "Archive note" },
  { id: "history", label: "Version history" },
  { id: "delete", label: "Delete note…", danger: true },
]);

function openMenu(id: string, point: MenuPoint): void {
  menu.value = { ...point, id };
}

function openCardMenu(id: string, event: MouseEvent): void {
  const card = event.currentTarget as HTMLElement;
  const trigger = (event.target as Element).closest("button") ?? card.querySelector("button");
  openMenu(id, pointFromContext(event, trigger));
}

function closeMenu(): void {
  menu.value?.trigger?.focus();
  menu.value = null;
}

function choose(action: string): void {
  const id = menu.value?.id;
  closeMenu();
  if (!id || !props.rows.some((row) => row.id === id)) return;
  if (action === "open") emit("select", id);
  else if (action === "pin") emit("pin", id);
  else if (action === "share" || action === "archive" || action === "history" || action === "delete") emit("action", id, action);
}

const groups = computed(() => (props.archived ? [{ title: "Archived notes", rows: props.rows }] : [
  { title: "Pinned", rows: props.rows.filter((row) => props.pinned.has(row.id)) },
  { title: "Other notes", rows: props.rows.filter((row) => !props.pinned.has(row.id)) },
]).filter((group) => group.rows.length));
const plain = (text: string) => text.replace(/<!-- ember:note-items -->\s*/g, "").replace(/\*\*([^*]+)\*\*|\*([^*]+)\*/g, "$1$2");
</script>

<template>
  <div class="file-board">
    <span v-if="isSearch" class="sr-only">Search results</span>
    <p v-if="searchBusy" class="muted search-message" role="status">Searching …</p>
    <p v-if="searchError" class="error search-message" role="alert">{{ searchError }}</p>
    <StateMessage v-if="!groups.length && !searchBusy && !searchError" kind="empty" :title="isSearch ? 'No notes match your search.' : filtered ? 'No notes with this tag.' : archived ? 'No archived notes.' : 'No files here yet.'">
      <template v-if="isSearch || filtered" #action>
        <button type="button" class="pill-btn ghost" @click="$emit('clearSearch')">{{ filtered ? 'Clear filters' : 'Clear search' }}</button>
      </template>
    </StateMessage>
    <section v-for="group in groups" :key="group.title" class="file-group" :aria-label="group.title">
      <h3>{{ group.title }}</h3>
      <ul class="file-grid" aria-label="Files">
        <li v-for="row in group.rows" :key="row.id" :class="noteTags(row)[0] && 'tone-' + noteTags(row)[0]!.slice(-1).charCodeAt(0) % 3"
          @contextmenu.stop.prevent="openCardMenu(row.id, $event)">
          <SelectableCard :data-file-id="row.id" :aria-label="'Open ' + row.title" @click="$emit('select', row.id)">
            <strong class="file-title">{{ row.title }}</strong>
            <span v-if="row.preview || ('snippet' in row && row.snippet)" class="excerpt">{{ plain((isSearch && 'snippet' in row && row.snippet) || row.preview || ('snippet' in row && row.snippet) || '') }}</span>
            <span v-if="row.checklist?.length || row.choices?.length" class="card-items">
              <span v-for="(item, index) in row.checklist" :key="'task-' + index" class="card-item">
                <span class="item-box" :class="{ checked: item.checked }" aria-hidden="true">{{ item.checked ? '✓' : '' }}</span>
                <span :class="{ done: item.checked }">{{ item.text }}</span>
              </span>
              <span v-for="(item, index) in row.choices" :key="'choice-' + index" class="card-item">
                <span class="item-box circle" :class="{ checked: item.checked }" aria-hidden="true">{{ item.checked ? '•' : '' }}</span>
                <span>{{ item.text }}</span>
              </span>
            </span>
            <span v-if="noteTags(row).length || row.source !== 'manual' || row.agent_editable || row.edited" class="labels">
              <span v-for="tag in noteTags(row)" :key="tag" class="status-badge">{{ tag }}</span>
              <span v-if="row.source === 'automatic'" class="status-badge agent-mark">
                <svg class="line-icon" viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M8 2l6.5 11.5h-13zM8 6.5v3M8 11.5v.5" /></svg>Agent file
              </span>
              <span v-else-if="row.source === 'shared'" class="status-badge">Shared by {{ row.shared_from || "another account" }}</span>
              <span v-if="row.agent_editable && row.source !== 'automatic'" class="status-badge">Agents can edit</span>
              <span v-if="row.edited" class="status-badge">Edited</span>
            </span>
            <template #actions>
              <button v-if="!archived" :id="'note-pin-' + row.id" type="button" class="admin-icon pin" :aria-label="'Pin ' + row.title"
                :aria-pressed="pinned.has(row.id)" :title="pinned.has(row.id) ? 'Unpin note' : 'Pin note'" @click="$emit('pin', row.id)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 3 6 6-3 1-4 5v3l-2 1-7-7 1-2h3l5-4zM8 16l-5 5" /></svg>
              </button>
              <MoreButton class="admin-icon" :label="'Actions for ' + row.title" :expanded="menu?.id === row.id" @open="openMenu(row.id, $event)" />
            </template>
          </SelectableCard>
        </li>
      </ul>
    </section>
    <PopupMenu v-if="menu" :key="menu.id" :items="menuItems" :x="menu.x" :y="menu.y" label="Note actions" @select="choose" @close="closeMenu" />
  </div>
</template>

<style scoped>
.file-board { max-width: 1120px; margin-inline: auto; }
.file-group + .file-group { margin-top: 24px; }
.file-group h3 { margin: 0 0 10px 2px; color: var(--muted); font-size: .85em; }
.file-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 216px), 1fr)); align-items: start; gap: 12px; padding: 0; margin: 0; list-style: none; }
.file-grid li { min-width: 0; }
.tone-0 { --card-background: color-mix(in srgb, var(--accent) 7%, var(--bg)); }
.tone-1 { --card-background: color-mix(in srgb, var(--context-agents) 8%, var(--bg)); }
.tone-2 { --card-background: color-mix(in srgb, var(--context-builtin-tools) 8%, var(--bg)); }
.file-title { padding-inline-end: 72px; font-weight: 650; }
.excerpt { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 4; line-clamp: 4; overflow: clip; font-size: .87em; white-space: pre-line; }
.labels { display: flex; flex-wrap: wrap; gap: 5px; }
.labels .status-badge { max-width: 100%; background: var(--bg); }
.card-items { display: grid; gap: 4px; font-size: .84em; }
.card-item { display: flex; align-items: baseline; gap: 7px; }
.item-box { display: inline-grid; flex: none; align-self: center; place-content: center; width: 14px; height: 14px; border: 1px solid var(--muted); border-radius: var(--radius-sm); color: var(--accent); }
.item-box.circle { border-radius: var(--radius-full); font-size: 1.3em; }
.item-box.checked { border-color: var(--accent); }
.done { text-decoration: line-through; color: var(--muted); }
.agent-mark { display: inline-flex; align-items: center; gap: 4px; }
.agent-mark svg { flex: none; color: var(--warning); }
.search-message { font-size: .8em; }
.search-message { margin: 0 0 12px; }
.pin[aria-pressed="true"] { color: var(--accent); }
.pin[aria-pressed="true"] svg { fill: color-mix(in srgb, currentColor 20%, transparent); }
@media (max-width: 767px) {
  .file-grid { grid-template-columns: repeat(auto-fill, minmax(min(100%, 166px), 1fr)); gap: 9px; }
  .file-title { margin-top: 32px; padding-inline-end: 0; }
}
</style>

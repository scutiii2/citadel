<script setup lang="ts">
import { SelectableCard } from "@citadel/ui";
import { computed, shallowRef } from "vue";
import PopupMenu from "../../../components/ui/menus/PopupMenu.vue";
import { pointFromContext, type MenuPoint } from "../../../components/ui/menus/menuPoint";
import type { MenuItem } from "../../../components/ui/menus/menuTypes";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import MoreButton from "../../chat/components/MoreButton.vue";
import { noteTags } from "../noteContent";
import { agoLabel } from "../../../utils/time";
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
/** A muted card colour that follows the first tag, so related notes look alike. Untagged notes stay plain. */
const tint = (row: BrainFileRow) => {
  const tag = noteTags(row)[0];
  return tag && `tone-${tag.charCodeAt(tag.length - 1) % 3}`;
};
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
        <li v-for="row in group.rows" :key="row.id" :class="tint(row)"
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
            <span class="labels">
              <span v-if="row.source === 'automatic'" class="agent-mark" role="img" aria-label="Written by an agent" title="Written by an agent">
                <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z" /></svg>
              </span>
              <span v-for="tag in noteTags(row)" :key="tag" class="status-badge">{{ tag }}</span>
              <span v-if="row.source === 'shared'" class="status-badge">Shared by {{ row.shared_from || "another account" }}</span>
              <span v-if="row.agent_editable && row.source !== 'automatic'" class="status-badge">Agents can edit</span>
              <span v-if="row.edited" class="status-badge">Edited</span>
              <time class="when" :datetime="row.updated_at">{{ agoLabel(row.updated_at) }}</time>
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
.file-group + .file-group { margin-top: 24px; }
.file-group h3 { margin: 0 0 8px; color: var(--muted); font-size: 14px; }
.file-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 256px), 1fr)); gap: 16px; padding: 0; margin: 0; list-style: none; }
.file-grid li { display: grid; min-width: 0; }
/* Greyed hues only: sage, clay and mauve. */
.tone-0 { --tint: #86998b; }
.tone-1 { --tint: #a39085; }
.tone-2 { --tint: #948b9e; }
.file-grid li > :deep(.selectable-card) { --card-background: color-mix(in srgb, var(--tint, var(--bg)) 18%, var(--bg)); display: flex; flex-direction: column; transition: border-color .15s, transform .15s; }
.file-grid li > :deep(.selectable-card:hover) { border-color: var(--accent); transform: translateY(-2px); }
.file-grid :deep(.card-body) { display: flex; flex: 1; flex-direction: column; gap: 8px; min-height: 192px; padding: 16px; }
.file-grid :deep(.card-actions) { display: flex; }
.file-title { padding-inline-end: 72px; font-weight: 650; }
.excerpt { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; line-clamp: 3; overflow: clip; color: var(--muted); font-size: 14px; white-space: pre-line; }
.labels { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: auto; padding-top: 8px; color: var(--muted); font-size: 12px; }
.labels .status-badge { max-width: 100%; border: 0; background: var(--surface); }
.when { margin-inline-start: auto; }
.card-items { display: grid; gap: 4px; font-size: .84em; }
.card-item { display: flex; align-items: baseline; gap: 7px; }
.item-box { display: inline-grid; flex: none; align-self: center; place-content: center; width: 16px; height: 16px; border: 1px solid var(--muted); border-radius: var(--radius-sm); color: var(--accent); }
.item-box.circle { border-radius: var(--radius-full); font-size: 1.3em; }
.item-box.checked { border-color: var(--accent); }
.done { text-decoration: line-through; color: var(--muted); }
.agent-mark { display: inline-flex; color: var(--accent); }
.agent-mark svg { width: 16px; height: 16px; }
.search-message { font-size: .8em; }
.search-message { margin: 0 0 12px; }
.pin[aria-pressed="true"] { color: var(--accent); }
.pin[aria-pressed="true"] svg { fill: color-mix(in srgb, currentColor 20%, transparent); }
@media (max-width: 767px) {
  .file-grid { grid-template-columns: 1fr; gap: 8px; }
  .file-grid :deep(.card-body) { min-height: 0; }
  .file-title { padding-inline-end: 88px; }
}
</style>

<script setup lang="ts">
// The Settings page's "Sidebar" card: one row per page the account may open, in
// the order the rail shows them (pinned first). Drag a row, or use the arrows,
// to reorder; pin keeps a page at the top; the switch shows or hides it in the
// rail (a hidden page stays reachable from the Overview page). Every change
// is emitted as a draft when v-model is supplied; other consumers save immediately.
import { computed, ref } from "vue";
import { SettingRow } from "@citadel/ui";
import { ToggleSwitch } from "@citadel/ui";
import { NAV_PAGES, visiblePages } from "../../../router/pages";
import { usePageVisibilityStore } from "../../../stores/navigation/pageVisibility";
import { useAuthStore } from "../../../stores/auth";
import { useNavPrefsStore } from "../../../stores/navigation/navPrefs";
import type { NavPrefs } from "../../../api/navigation/NavPreferencesClient";
import { checked } from "../../../utils/browser/dom";
import { liftDragImage } from "../../../utils/browser/dragImage";
import { arrange, dropPage, isDefault, setHidden, setPinned } from "../../../utils/navigation/navArrangement";

const PIN_ICON = "M12 17v5M9 3h6l-1 6 3 3v2H7v-2l3-3z";
const GRIP_ICON = "M9 6h.01M9 12h.01M9 18h.01M15 6h.01M15 12h.01M15 18h.01";

const auth = useAuthStore();
const pageVisibility = usePageVisibilityStore();
const navPrefs = useNavPrefsStore();

const props = defineProps<{ modelValue?: NavPrefs }>();
const emit = defineEmits<{ 'update:modelValue': [value: NavPrefs] }>();
const prefs = computed(() => props.modelValue ?? navPrefs.prefs);
function update(value: NavPrefs): void {
  if (props.modelValue) emit('update:modelValue', value);
  else void navPrefs.update(value);
}
function reset(): void {
  if (props.modelValue) emit('update:modelValue', { order: [], pinned: [], hidden: [] });
  else void navPrefs.reset();
}
const pages = computed(() => visiblePages((p) => auth.hasPermission(p), pageVisibility.hidden));
const groups = computed(() => arrange(pages.value, prefs.value));
const rows = computed(() => [
  ...groups.value.pinned.map((page) => ({ page, placement: "pinned" as const })),
  ...groups.value.rest.map((page) => ({ page, placement: "rest" as const })),
  ...groups.value.footer.map((page) => ({ page, placement: "footer" as const })),
]);
const hidden = computed(() => new Set(prefs.value.hidden));
const modified = computed(() => !isDefault(prefs.value, NAV_PAGES));

const dragging = ref<string | null>(null);
const over = ref<string | null>(null);
// The dragged row's height, so the drop slot takes exactly the space the row will fill.
const slotHeight = ref(0);

/** Which side of the hovered row the dragged one will land on: after it when moving down, before it when moving up. */
const slotSide = computed<"before" | "after" | null>(() => {
  const from = rows.value.findIndex((r) => r.page.to === dragging.value);
  const to = rows.value.findIndex((r) => r.page.to === over.value);
  if (from < 0 || to < 0 || from === to) return null;
  return from < to ? "after" : "before";
});

function hasSlot(id: string, side: "before" | "after"): boolean {
  return over.value === id && slotSide.value === side;
}

function endDrag(): void {
  dragging.value = over.value = null;
}

function onDragOver(id: string): void {
  over.value = id === dragging.value ? null : id;
}

/** The list is left only when the pointer goes outside it; moving onto the slot must not drop the slot. */
function onListDragLeave(event: DragEvent): void {
  if (!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node | null)) over.value = null;
}

/** The neighbour a row would swap with, if it is in the same group. */
function neighbour(index: number, delta: -1 | 1): string | null {
  const row = rows.value[index];
  const other = rows.value[index + delta];
  return row && other && row.placement === other.placement ? other.page.to : null;
}

function move(index: number, delta: -1 | 1): void {
  const row = rows.value[index];
  const target = neighbour(index, delta);
  if (row && target) update(dropPage(pages.value, prefs.value, row.page.to, target));
}

function onDrop(target: string): void {
  const from = dragging.value;
  endDrag();
  if (from && from !== target) update(dropPage(pages.value, prefs.value, from, target));
}

function onDragStart(event: DragEvent, id: string): void {
  dragging.value = id;
  const row = event.currentTarget as HTMLElement | null;
  slotHeight.value = row?.offsetHeight ?? 0;
  if (row) liftDragImage(event, row);
  event.dataTransfer?.setData("text/plain", id); // Firefox starts no drag without data
  if (event.dataTransfer) event.dataTransfer.effectAllowed = "move";
}
</script>

<template>
  <div class="sidebar-editor">
    <SettingRow
      setting-id="sidebar-pages"
      label="Pages"
      description="Order, pin or hide the pages in the sidebar. Hidden pages stay on the Overview page."
      :modified="modified"
      @reset="reset"
    />
    <p v-if="navPrefs.error" class="error" role="alert">{{ navPrefs.error }}</p>
    <ul class="rows" aria-label="Sidebar pages" @dragleave="onListDragLeave">
      <template v-for="(row, i) in rows" :key="row.page.to">
      <li
        v-if="hasSlot(row.page.to, 'before')"
        class="slot"
        aria-hidden="true"
        :style="{ height: `${slotHeight}px` }"
        @dragover.prevent
        @drop.prevent="onDrop(row.page.to)"
      ></li>
      <li
        :class="['row', { off: hidden.has(row.page.to), dragging: dragging === row.page.to }]"
        draggable="true"
        @dragstart="onDragStart($event, row.page.to)"
        @dragend="endDrag"
        @dragover.prevent="onDragOver(row.page.to)"
        @drop.prevent="onDrop(row.page.to)"
      >
        <svg class="line-icon grip" viewBox="0 0 24 24" aria-hidden="true"><path :d="GRIP_ICON" /></svg>
        <svg class="line-icon page-icon" viewBox="0 0 24 24" aria-hidden="true">
          <path v-for="d in row.page.icon" :key="d" :d="d" />
        </svg>
        <span class="name">{{ row.page.label }}</span>
        <span v-if="row.placement !== 'rest'" class="tag">{{ row.placement === 'footer' ? 'Footer' : 'Pinned' }}</span>
        <span class="actions">
          <button
            type="button"
            class="icon-btn"
            :aria-label="`Move ${row.page.label} up`"
            :disabled="!neighbour(i, -1)"
            @click="move(i, -1)"
          >
            <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 15l6-6 6 6" /></svg>
          </button>
          <button
            type="button"
            class="icon-btn"
            :aria-label="`Move ${row.page.label} down`"
            :disabled="!neighbour(i, 1)"
            @click="move(i, 1)"
          >
            <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
          </button>
          <button
            type="button"
            :class="['icon-btn', { on: row.placement !== 'rest' }]"
            :aria-pressed="row.placement !== 'rest'"
            :aria-label="row.placement === 'footer' ? `Unpin ${row.page.label} from footer` : `Pin ${row.page.label} to the top`"
            :title="row.placement === 'rest' ? 'Pin to the top' : 'Unpin'"
            @click="update(setPinned(pages, prefs, row.page.to, row.placement === 'rest'))"
          >
            <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path :d="PIN_ICON" /></svg>
          </button>
          <ToggleSwitch
            small
            :aria-label="`Show ${row.page.label} in the sidebar`"
            :checked="!hidden.has(row.page.to)"
            @change="update(setHidden(pages, prefs, row.page.to, !checked($event)))"
          />
        </span>
      </li>
      <li
        v-if="hasSlot(row.page.to, 'after')"
        class="slot"
        aria-hidden="true"
        :style="{ height: `${slotHeight}px` }"
        @dragover.prevent
        @drop.prevent="onDrop(row.page.to)"
      ></li>
      </template>
    </ul>
  </div>
</template>

<style scoped>
.rows {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0 0 6px;
  padding: 0;
  list-style: none;
}
.row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  cursor: grab;
}
.row:hover {
  background: var(--bg);
}
.row.off .name,
.row.off .page-icon {
  opacity: 0.5;
}
.row.dragging {
  opacity: 0.4;
}
/* Where the dragged row will land: an empty slot as tall as the row itself, so the list reflows once, not on drop. */
.slot {
  box-sizing: border-box;
  border: 1px dashed var(--accent);
  border-radius: var(--radius-md);
  background: var(--code-bg);
}
.grip {
  flex: none;
  width: 16px;
  height: 16px;
  color: var(--muted);
}
.page-icon {
  flex: none;
  width: 20px;
  height: 20px;
}
.name {
  flex: 1;
  min-width: 0;
}
.tag {
  padding: 1px 8px;
  border-radius: var(--radius-full);
  font-size: 0.75em;
  color: var(--accent);
  background: var(--code-bg);
}
.actions {
  display: flex;
  align-items: center;
  gap: 2px;
}
.icon-btn {
  flex: none;
  min-width: 44px;
  min-height: 44px;
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  padding: 0;
  border: none;
  border-radius: var(--radius-md);
  cursor: pointer;
  color: var(--muted);
  background: transparent;
}
.icon-btn svg {
  width: 16px;
  height: 16px;
}
.icon-btn:hover:not(:disabled) {
  color: var(--text);
  background: var(--code-bg);
}
.icon-btn.on {
  color: var(--accent);
}
.icon-btn:disabled {
  cursor: not-allowed;
  opacity: 0.3;
}
.actions :deep(.toggle) {
  margin-left: 6px;
}
.error {
  margin: 0 0 6px;
  color: var(--danger);
  font-size: 0.9em;
}
:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
</style>

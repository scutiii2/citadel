<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onDeactivated, ref, useId, useTemplateRef, watch } from "vue";
import { useOutsideClose } from "../../../composables/useOutsideClose";
import { useAuthStore } from "../../../stores/auth";
import ShareDialog, { type ShareTarget } from "../../sharing/components/ShareDialog.vue";
import { useStackStore } from "../stores/stack";
import StackPanel from "./StackPanel.vue";
import { PanelDrawer } from "@citadel/ui";

/** The Memory control in the chat header: how much short-term memory the chat holds, and the panel to manage it.
 * A non-modal drawer inside the chat: Esc or a press outside closes it. The memory is
 * private to the chat: it is dropped when the chat changes and when this control goes away. */
const props = defineProps<{
  chatId: string | null;
  locked: boolean;
  /** The header has no room: its ⋮ menu opens the drawer instead of the pill. */
  hideButton?: boolean;
}>();
const emit = defineEmits<{ dismissed: [] }>();

const store = useStackStore();
const auth = useAuthStore();
const active = ref(true);
const panelId = useId();
const open = ref(false);
const shareTarget = ref<ShareTarget | null>(null);
const box = useTemplateRef<HTMLElement>("box");
const button = useTemplateRef<HTMLButtonElement>("button");
const panel = useTemplateRef<InstanceType<typeof StackPanel>>("panel");

const shown = computed(() => (active.value && auth.account && props.chatId ? store.entry(props.chatId) : null));
const view = computed(() => shown.value?.view ?? null);
const level = computed(() => (view.value?.full ? "full" : view.value?.warn ? "warn" : ""));
const countText = computed(() => (view.value ? `${view.value.used}/${view.value.limit}` : ""));

function close(): void {
  shareTarget.value = null;
  open.value = false;
}

function closeOnEscape(event: KeyboardEvent): void {
  if (event.key !== "Escape" || event.repeat || shareTarget.value) return;
  dismiss();
}

/** Closes the drawer and puts focus back on what opened it. */
function dismiss(): void {
  close();
  if (props.hideButton) emit("dismissed");
  else button.value?.focus();
}

function shareItem(itemId: number): void {
  if (!props.chatId || !open.value || shown.value?.pending || shown.value?.compacting) return;
  shareTarget.value = { kind: "stack_item", chatId: props.chatId, itemId, label: "a short-term memory item" };
}

watch(open, (isOpen) => {
  if (isOpen) {
    document.addEventListener("keydown", closeOnEscape);
    if (props.chatId) void store.load(props.chatId);
  } else {
    document.removeEventListener("keydown", closeOnEscape);
  }
});
useOutsideClose(box, open, close);

watch([() => props.chatId, () => auth.account?.id, active], ([next, accountId, isActive], [previous]) => {
  if (previous) store.forget(previous);
  close();
  if (next && accountId !== undefined && isActive) void store.load(next);
}, { immediate: true });

// ChatView is cached when another page opens. Drop its private panel and document listeners then, too.
onActivated(() => { active.value = true; });
onDeactivated(() => { active.value = false; });

// Agents save to memory while they answer: look again when the answer is done.
watch(() => props.locked, (locked, wasLocked) => {
  if (wasLocked && !locked && active.value && props.chatId) void store.load(props.chatId);
});

onBeforeUnmount(() => {
  document.removeEventListener("keydown", closeOnEscape);
  if (props.chatId) store.forget(props.chatId);
});

defineExpose({
  show: (): void => { open.value = true; },
  /** "3/40", and "full" or "nearly full" when it is. */
  summary: computed(() => [countText.value, level.value === "full" ? "full" : level.value ? "nearly full" : ""].filter(Boolean).join(" ")),
});

async function add(text: string): Promise<void> {
  const origin = panel.value;
  if (props.chatId && (await store.add(props.chatId, text)) && panel.value === origin) origin?.clearDraft();
}
</script>

<template>
  <div v-if="chatId && shown" ref="box" class="stack-box">
    <button
      v-show="!hideButton" ref="button" type="button" class="stack-button" :class="level" data-test="stack-button" aria-haspopup="dialog" :aria-expanded="open" :aria-controls="open ? panelId : undefined"
      title="Short-term memory: the short facts saved for this chat" @click="open ? close() : (open = true)"
    >
      <svg class="line-icon" viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path :d="level ? 'M8 2l6.5 11.5h-13zM8 6.5v3M8 11.5v.5' : 'M3 3h10v10H3zM6 3v10M8.5 6H11M8.5 9H11'" /></svg>
      <span class="word">Memory</span>
      <span v-if="countText" class="count">{{ countText }}</span>
      <span v-if="level === 'full'" class="level">full</span>
      <span v-else-if="level === 'warn'" class="level">nearly full</span>
    </button>
    <PanelDrawer :open="open" title="Short-term memory" @close="dismiss">
    <StackPanel
      ref="panel"
      :id="panelId"
      :status="shown.status === 'idle' ? 'loading' : shown.status"
      :view="view"
      :error="shown.error"
      :add-error="shown.addError"
      :pending="shown.pending"
      :compacting="shown.compacting"
      :notice="shown.notice"
      :locked="locked"
      @add="add"
      @pin="(id, pinned) => store.setPinned(chatId!, id, pinned)"
      @share="shareItem"
      @remove="(id) => store.remove(chatId!, id)"
      @compact="store.compact(chatId!)"
      @retry="store.load(chatId!)"
    />
    </PanelDrawer>
    <ShareDialog v-if="shareTarget" :open="true" :target="shareTarget" @close="shareTarget = null" />
  </div>
</template>

<style scoped>
.stack-button {
  display: inline-flex; align-items: center; gap: 4px; height: 28px; min-height: 28px; padding: 0 8px; border: none; border-radius: var(--radius-full);
  cursor: pointer; background: var(--bg); color: var(--muted); font: inherit; font-size: 0.75rem; font-weight: 600; white-space: nowrap;
}
.stack-button:hover, .stack-button[aria-expanded="true"] { background: var(--surface); color: var(--text); }
.stack-button.warn .line-icon { color: var(--warning); }
.stack-button.full .line-icon { color: var(--danger); }
.count { font-variant-numeric: tabular-nums; }
/* The icon and the count are enough to see; the words stay for screen readers. */
.word, .level { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
</style>

<script lang="ts">
import type { InjectionKey } from "vue";

export const FULLSCREEN_DRAWERS_KEY: InjectionKey<boolean> = Symbol("fullscreenDrawers");
</script>

<script setup lang="ts">
import { inject, nextTick, ref, watch } from "vue";
import BaseModal from "../BaseModal.vue";
import ConfirmModal from "./ConfirmModal.vue";

const props = defineProps<{
  open: boolean;
  title: string;
  editable?: boolean;
  editing?: boolean;
  /** Confirm before closing a dirty form that is already in edit mode. */
  confirmClose?: boolean;
  busy?: boolean;
  /** Why the main button is disabled, shown beside the buttons. Leave empty when it is enabled. */
  note?: string;
  saveLabel?: string;
  fallbackFocus?: () => void;
  /** Dock the drawer inside a workspace without blocking the surrounding page. */
  embedded?: boolean;
}>();
const emit = defineEmits<{ edit: []; close: []; discard: []; save: [] }>();
const fullscreen = inject(FULLSCREEN_DRAWERS_KEY, false);
const expanded = ref(fullscreen);
const confirmation = ref<"save" | "discard" | "close">();
const editButton = ref<HTMLButtonElement>();
const body = ref<HTMLElement>();
let opener: HTMLElement | undefined;

watch(() => props.open, async (open) => {
  if (open) {
    opener = document.activeElement instanceof HTMLElement ? document.activeElement : undefined;
    return;
  }
  expanded.value = fullscreen;
  confirmation.value = undefined;
  // Both the record and its confirmation can close in the same Vue update.
  await nextTick();
  await nextTick();
  if (props.open || !body.value?.isConnected) return;
  if (opener?.isConnected && opener !== document.body && opener.getClientRects().length) {
    opener.focus({ preventScroll: true });
  } else if (document.activeElement === document.body) {
    props.fallbackFocus?.();
  }
  opener = undefined;
});

watch(() => props.editing, async (editing) => {
  await nextTick();
  await nextTick();
  if (!props.open) return;
  if (editing) body.value?.querySelector<HTMLElement>("input:not(:disabled), textarea:not(:disabled), select:not(:disabled)")?.focus();
  else editButton.value?.focus();
});

function requestClose(close: boolean) {
  if (props.busy || confirmation.value) return;
  if (props.editing || (close && props.confirmClose)) confirmation.value = close ? "close" : "discard";
  else emit("close");
}

function requestSave() {
  if (!props.busy && !confirmation.value) confirmation.value = "save";
}

function confirm() {
  const action = confirmation.value;
  confirmation.value = undefined;
  if (action === "save") emit("save");
  else if (action === "discard") emit("discard");
  else if (action === "close") emit("close");
}

defineExpose({ requestSave, requestCancel: () => requestClose(false) });
</script>

<template>
  <BaseModal :open="open" :title="title" side :embedded="embedded" class="record-drawer"
    :class="{ expanded, fullscreen, 'can-edit': editable, 'has-help': $slots.help }" @close="requestClose(true)">
    <div class="drawer-tools">
      <slot name="help" />
      <button v-if="editable && !editing" ref="editButton" type="button" class="admin-icon" aria-label="Edit" title="Edit" data-test="edit" @click="emit('edit')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14 5 5 5m-15 9 1-5L16 3l5 5L10 19l-6 1z" /></svg>
      </button>
      <button v-if="!embedded" type="button" class="admin-icon" aria-label="Expand drawer" :aria-pressed="expanded" @click="expanded = !expanded">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="expanded ? 'M8 3v5H3m13-5v5h5M3 16h5v5m13-5h-5v5' : 'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5'" /></svg>
      </button>
    </div>
    <div ref="body" class="drawer-body"><slot /></div>
    <footer v-if="$slots.footer" class="drawer-footer"><p v-if="note" class="drawer-note" role="status">{{ note }}</p><slot name="footer" /></footer>
  </BaseModal>
  <ConfirmModal
    :open="!!confirmation"
    :title="confirmation === 'save' ? 'Save changes?' : 'Discard changes?'"
    :message="confirmation === 'save' ? 'Apply these changes?' : 'Your changes will be lost.'"
    :confirm-label="confirmation === 'save' ? saveLabel || 'Save changes' : 'Discard changes'"
    :danger="confirmation !== 'save'"
    @confirm="confirm"
    @close="confirmation = undefined"
  />
</template>

<style scoped>
dialog.record-drawer.side-modal:modal { display: flex; flex-direction: column; inset: 0 0 0 auto; width: min(520px, 100vw); height: 100dvh; max-height: 100dvh; padding: 0; border-radius: 0; overflow: hidden; }
dialog.record-drawer.expanded:modal { width: 90vw; }
dialog.record-drawer.expanded.fullscreen:modal { width: 100vw; max-width: 100vw; }
.record-drawer.embedded { display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; border-inline-start: 1px solid var(--border); }
.record-drawer.embedded > :deep(header) { flex-shrink: 0; border-bottom: 1px solid var(--border); }
.record-drawer.embedded > :deep(header h3) { padding-inline-end: 0; }
.record-drawer.embedded .drawer-body { padding-top: 20px; }
.record-drawer > :deep(header) { min-height: 68px; margin: 0; padding: 12px 16px 12px 24px; }
.record-drawer > :deep(header h3) { min-width: 0; padding-inline-end: 46px; overflow-wrap: anywhere; }
.record-drawer:is(.can-edit, .has-help) > :deep(header h3) { padding-inline-end: 90px; }
.record-drawer.can-edit.has-help > :deep(header h3) { padding-inline-end: 134px; }
.record-drawer > :deep(header .close) { flex: none; width: 44px; height: 44px; padding: 0; border-radius: var(--radius-md); }
.record-drawer > :deep(header .close:hover) { background: var(--surface); color: var(--text); }
.drawer-tools { position: absolute; inset: 12px 60px auto auto; display: flex; }
.drawer-tools :deep(.admin-icon) { width: 44px; height: 44px; }
.drawer-body { flex: 1; min-height: 0; overflow: auto; scrollbar-gutter: stable; overscroll-behavior: contain; padding: 0 24px 24px; }
.drawer-note { flex: 1 1 12rem; min-width: 0; margin: 0; color: var(--muted); font-size: 0.85em; overflow-wrap: anywhere; }
.drawer-footer { display: flex; flex-shrink: 0; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; border-top: 1px solid var(--border); padding: 12px 24px calc(12px + env(safe-area-inset-bottom, 0px)); }
@media (max-width: 767px) {
  dialog.record-drawer.expanded:modal { width: 100vw; max-width: 100vw; }
  .record-drawer > :deep(header) { padding-inline: 16px 8px; }
  .drawer-tools { inset-inline-end: 52px; }
  .drawer-body, .drawer-footer { padding-inline: 16px; }
}
</style>

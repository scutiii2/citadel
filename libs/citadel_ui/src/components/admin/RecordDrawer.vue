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
  /** A record card: a centred modal on wide screens and an 85% bottom sheet on narrow ones, not a side drawer. */
  card?: boolean;
  /** Open full screen, for content that needs the room. Narrow screens keep the bottom sheet. */
  startFull?: boolean;
}>();
const emit = defineEmits<{ edit: []; close: []; discard: []; save: [] }>();
const fullscreen = inject(FULLSCREEN_DRAWERS_KEY, false);
// A card opens small even where side drawers open full screen.
const startExpanded = () => !!props.startFull || (!props.card && fullscreen);
const expanded = ref(startExpanded());
const confirmation = ref<"save" | "discard" | "close">();
const editButton = ref<HTMLButtonElement>();
const body = ref<HTMLElement>();
let opener: HTMLElement | undefined;

watch(() => props.open, async (open) => {
  if (open) {
    opener = document.activeElement instanceof HTMLElement ? document.activeElement : undefined;
    // Reset on the way in, so a full-screen card keeps its size while it fades out.
    expanded.value = startExpanded();
    return;
  }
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
  <BaseModal :open="open" :title="title" :side="!card" class="record-drawer"
    :class="{ expanded, fullscreen: fullscreen && !card, 'record-card': card, 'can-edit': editable, 'has-help': $slots.help }" @close="requestClose(true)">
    <div class="drawer-tools">
      <slot name="help" />
      <button v-if="editable && !editing" ref="editButton" type="button" class="admin-icon" aria-label="Edit" title="Edit" data-test="edit" @click="emit('edit')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14 5 5 5m-15 9 1-5L16 3l5 5L10 19l-6 1z" /></svg>
      </button>
      <button type="button" class="admin-icon expand" :aria-label="card ? 'Full screen' : 'Expand drawer'" :aria-pressed="expanded" @click="expanded = !expanded">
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

/* The record card. Layout and position never depend on [open]: both are still needed while it animates out. */
dialog.record-drawer.record-card.record-card {
  position: fixed; inset: 0; margin: auto; flex-direction: column;
  /* Grows with its content so a short form never scrolls; the screen is the only limit. */
  width: min(640px, calc(100vw - 64px)); max-width: none; height: fit-content; min-height: min(512px, calc(100dvh - 64px)); max-height: calc(100dvh - 64px); interpolate-size: allow-keywords;
  padding: 0; overflow: hidden; scrollbar-gutter: auto; background: var(--bg);
  opacity: 0; transform: scale(.96);
  transition: opacity .2s, transform .3s cubic-bezier(.2,.8,.2,1), width .3s cubic-bezier(.2,.8,.2,1), height .3s cubic-bezier(.2,.8,.2,1), overlay .3s allow-discrete, display .3s allow-discrete;
}
dialog.record-drawer.record-card.record-card[open] { display: flex; opacity: 1; transform: none; }
dialog.record-drawer.record-card.record-card.expanded { width: calc(100vw - 64px); height: calc(100dvh - 64px); }
dialog.record-drawer.record-card::backdrop { opacity: 0; transition: opacity .3s, overlay .3s allow-discrete, display .3s allow-discrete; }
dialog.record-drawer.record-card[open]::backdrop { opacity: 1; }
@starting-style {
  dialog.record-drawer.record-card.record-card[open] { opacity: 0; transform: scale(.96); }
  dialog.record-drawer.record-card[open]::backdrop { opacity: 0; }
}
.record-card .drawer-body { flex-basis: auto; padding-top: 8px; }
/* On a screen too short for the content the small card still scrolls, without a bar. */
.record-card:not(.expanded) .drawer-body { scrollbar-width: none; scrollbar-gutter: auto; }
/* Delete sits apart on the left, quiet beside the filled primary button, in a softer red than --danger. */
.record-card .drawer-footer :deep(button.delete-button) {
  --soft-delete: light-dark(#a8443f, #e08a85);
  height: 44px; margin-inline-end: auto; border-color: color-mix(in srgb, var(--soft-delete) 45%, transparent); color: var(--soft-delete);
}
.record-card .drawer-footer :deep(button.delete-button:hover:not(:disabled)) { border-color: var(--soft-delete); background: color-mix(in srgb, var(--soft-delete) 12%, transparent); }
.record-card .drawer-footer :deep(button.delete-button .bin) { top: 13px; }
@media (max-width: 767px) {
  dialog.record-drawer.record-card.record-card, dialog.record-drawer.record-card.record-card.expanded {
    inset: auto 0 0; margin: 0; width: 100%; height: 85dvh; max-height: 85dvh; border-radius: var(--radius-xl) var(--radius-xl) 0 0; border-width: 1px 0 0; opacity: 1; transform: translateY(100%);
  }
  dialog.record-drawer.record-card.record-card[open] { transform: none; }
  @starting-style { dialog.record-drawer.record-card.record-card[open] { transform: translateY(100%); } }
  .record-card > :deep(header)::before { content: ""; position: absolute; top: 8px; left: 50%; width: 32px; height: 4px; margin-left: -16px; border-radius: var(--radius-full); background: var(--border); }
  .record-card .expand { display: none; }
}
</style>

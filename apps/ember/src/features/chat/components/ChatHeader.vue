<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from "vue";
import type { AgentUsage, ContextPart } from "../../../api/types";
import { useOutsideClose } from "../../../composables/useOutsideClose";
import { MENU_WIDTH } from "../../../components/ui/menus/menuPoint";
import type { MenuItem } from "../../../components/ui/menus/menuTypes";
import type { ContextAccuracy } from "../utils/contextAccuracy";
import { useAuthStore } from "../../../stores/auth";
import ActionButton from "../../../components/ui/buttons/ActionButton.vue";
import ContextPanel from "./ContextPanel.vue";
import { PanelDrawer } from "@citadel/ui";
import ThinkingBar from "../../../components/ui/status/ThinkingBar.vue";
import StackMenu from "./StackMenu.vue";
import EntryAgentTag from "./EntryAgentTag.vue";
import PopupMenu from "../../../components/ui/menus/PopupMenu.vue";

/** The bar above a chat: the chat list button, the title, the context and
 * memory pills (each opens a drawer), who the chat talks to, and the menu of
 * actions. Summarize and Clear (they change what the agent remembers) are off
 * while an answer is being written (`locked`). The menu shows once the chat has
 * messages. */
const props = defineProps<{
  title: string;
  chatId?: string | null;
  hasMessages: boolean;
  /** Share of the agent's context in use, or null before an answer. */
  contextPercent: number | null;
  /** What fills the context, for the panel the meter opens; leave out (or null)
   * and the meter is plain text. */
  breakdown?: { tokens: number; window: number; parts: ContextPart[]; exact?: boolean; agentUsage?: AgentUsage[]; agentLabel?: string } | null;
  /** How the next questions are counted; with it the panel shows an Estimate / Exact switch. */
  accuracy?: ContextAccuracy;
  locked: boolean;
  /** An answer is being written: the bar along the header's bottom edge moves. */
  busy?: boolean;
  /** The chat list drawer is open (the menu button says so). */
  drawerOpen?: boolean;
}>();

const emit = defineEmits<{ menu: []; export: []; share: []; summarize: []; clear: []; "update:accuracy": [value: ContextAccuracy] }>();

const menuButton = useTemplateRef<HTMLButtonElement>("menuButton");
defineExpose({ focusMenu: (): void => menuButton.value?.focus({ preventScroll: true }) });

const auth = useAuthStore();

const CONTEXT_HINT = "How full the agent's memory of this chat is. At 60% the chat is summarized automatically.";
const contextTitle = computed(() =>
  props.contextPercent === null && props.breakdown ? "Prompt cost for each agent that ran this answer."
    : props.breakdown?.agentLabel ? `How full ${props.breakdown.agentLabel}'s context was for the last answer. Click for what fills it.`
    : props.breakdown ? `How full the agent's memory of this chat is. Click for what fills it. At 60% the chat is summarized automatically.` : CONTEXT_HINT,
);

// The context panel opens from the meter and closes on Esc or a press outside it.
const panelOpen = ref(false);
const contextBox = useTemplateRef<HTMLElement>("contextBox");

// A phone's header holds the chat list button, the title, the agent and ⋮ only: context
// and memory are in the menu there, and in any row too narrow to leave the title a few words.
const PHONE = 767;
const WIDE_ROW = 480;
const headerRow = useTemplateRef<HTMLElement>("headerRow");
const compact = ref(false);
let resizes: ResizeObserver | null = null;

onMounted(() => {
  if (typeof ResizeObserver === "undefined" || !headerRow.value) return;
  resizes = new ResizeObserver(([entry]) => {
    const width = entry?.contentRect.width ?? 0;
    // contentRect leaves out the 16px padding on each side. Width 0 is a hidden page.
    if (width) compact.value = window.innerWidth <= PHONE || width + 32 < WIDE_ROW;
  });
  resizes.observe(headerRow.value);
});

const stackMenu = useTemplateRef<InstanceType<typeof StackMenu>>("stackMenu");

function focusPanelOpener(): void {
  if (compact.value) moreButton()?.focus();
  else contextBox.value?.querySelector<HTMLElement>("button.context")?.focus();
}

function closePanel(): void {
  panelOpen.value = false;
  focusPanelOpener();
}

function closePanelOnEscape(event: KeyboardEvent): void {
  if (event.key === "Escape") closePanel();
}

watch(panelOpen, (open) => {
  if (open) document.addEventListener("keydown", closePanelOnEscape);
  else document.removeEventListener("keydown", closePanelOnEscape);
});
useOutsideClose(contextBox, panelOpen, () => { panelOpen.value = false; });
// No breakdown any more (another chat, the setting off): nothing to show.
watch(() => props.breakdown, (breakdown) => {
  if (!breakdown) panelOpen.value = false;
});
onBeforeUnmount(() => {
  resizes?.disconnect();
  document.removeEventListener("keydown", closePanelOnEscape);
});

const ringStyle = computed(() => ({ "--fill": `${props.contextPercent ?? 0}%` }));

const menuAt = ref<{ x: number; y: number } | null>(null);
const more = useTemplateRef<InstanceType<typeof ActionButton>>("more");
const moreButton = (): HTMLElement | null => (more.value?.$el as HTMLElement | undefined) ?? null;

/** The pills that did not fit, as menu entries. */
const movedPills = computed<MenuItem[]>(() => {
  if (!compact.value) return [];
  const moved: MenuItem[] = [];
  if (props.breakdown) {
    moved.push({ id: "context", label: props.contextPercent === null ? "Prompt costs" : `Context ${props.contextPercent}%` });
  }
  if (props.chatId && stackMenu.value) moved.push({ id: "memory", label: `Memory ${stackMenu.value.summary}`.trim() });
  return moved;
});

const items = computed<MenuItem[]>(() => [
  ...movedPills.value,
  { id: "export", label: "Export Markdown" },
  ...(auth.hasPermission("chat.share") ? [{ id: "share", label: "Share chat" }] : []),
  { id: "summarize", label: "Summarize", disabled: props.locked },
  { id: "clear", label: "Clear", disabled: props.locked },
]);

// A press on the "..." button while the menu is open closes it: the button keeps
// its pointerdown from the menu, which would close it first and let the click reopen it.
function toggleMenu(): void {
  if (menuAt.value) {
    void closeMenu();
    return;
  }
  const box = moreButton()?.getBoundingClientRect();
  menuAt.value = { x: (box?.right ?? MENU_WIDTH) - MENU_WIDTH, y: (box?.bottom ?? 0) + 4 };
}

/** Esc, a press outside or Tab: focus goes back to the button. */
async function closeMenu(): Promise<void> {
  menuAt.value = null;
  await nextTick();
  moreButton()?.focus();
}

function choose(id: string): void {
  menuAt.value = null; // a choice opens a dialog, which takes focus
  if (id === "context") panelOpen.value = true;
  else if (id === "memory") stackMenu.value?.show();
  else if (id === "export") emit("export");
  else if (id === "share" && auth.hasPermission("chat.share")) emit("share");
  else if (id === "summarize") emit("summarize");
  else if (id === "clear") emit("clear");
}
</script>

<template>
  <header ref="headerRow" class="chat-header">
    <button ref="menuButton" type="button" class="menu" title="Chats" aria-label="Chats" aria-controls="chat-history" :aria-expanded="drawerOpen ?? false" @click="emit('menu')">
      <svg class="line-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
    </button>
    <div class="heading">
      <h1 class="title" :title="title">{{ title }}</h1>
      <EntryAgentTag />
    </div>
    <div v-if="contextPercent !== null || breakdown" ref="contextBox" class="context-box">
      <component
        :is="breakdown ? 'button' : 'span'"
        v-show="!compact"
        :type="breakdown ? 'button' : undefined"
        :class="['context', { high: contextPercent !== null && contextPercent >= 50 }]"
        :aria-expanded="breakdown ? panelOpen : undefined"
        :aria-haspopup="breakdown ? 'dialog' : undefined"
        :title="contextTitle"
        @click="breakdown && (panelOpen = !panelOpen)"
      >
        <template v-if="contextPercent !== null">
          <span class="meter" :style="ringStyle" role="progressbar" aria-label="Context used" :aria-valuenow="contextPercent" aria-valuemin="0" aria-valuemax="100" />
          <span class="word">Context</span>
          {{ contextPercent }}%
        </template>
        <template v-else>Prompt costs</template>
      </component>
      <PanelDrawer :open="!!breakdown && panelOpen" title="Context window" @close="closePanel">
        <ContextPanel
          v-if="breakdown"
          :tokens="breakdown.tokens"
          :window="breakdown.window"
          :parts="breakdown.parts"
          :exact="breakdown.exact"
          :agent-usage="breakdown.agentUsage"
          :agent-label="breakdown.agentLabel"
          :accuracy="accuracy"
          @update:accuracy="(value) => emit('update:accuracy', value)"
        />
      </PanelDrawer>
    </div>
    <StackMenu v-if="chatId && hasMessages" ref="stackMenu" :chat-id="chatId" :locked="locked" :hide-button="compact" @dismissed="moreButton()?.focus()" />
    <ActionButton
      v-if="hasMessages"
      ref="more"
      icon="more"
      icon-only
      quiet
      class="more"
      title="More chat actions"
      aria-haspopup="menu"
      :aria-expanded="menuAt !== null"
      @pointerdown.stop
      @click.stop="toggleMenu"
    >
      More
    </ActionButton>
    <PopupMenu v-if="menuAt" :items="items" :x="menuAt.x" :y="menuAt.y" label="Chat actions" @select="choose" @close="closeMenu" />
    <div class="busy-edge"><ThinkingBar v-if="busy" class="busy-bar" /></div>
  </header>
</template>

<style scoped>
/* Not positioned: the context and memory drawers cover the whole chat, not this row. */
.chat-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  column-gap: 8px;
  min-height: 56px;
  padding: 0 16px;
  border-bottom: 1px solid var(--border);
}
/* Over the bottom border, out of the flow: appearing moves nothing. */
.busy-edge {
  position: relative;
  flex-basis: 100%;
  height: 0;
}
.busy-edge .busy-bar {
  position: absolute;
  right: -16px;
  bottom: -2px;
  left: -16px;
  width: auto;
  height: 3px;
  margin: 0;
}
.menu {
  display: grid;
  flex: none;
  place-items: center;
  width: 40px;
  height: 40px;
  margin-inline-start: -8px;
  padding: 0;
  border: none;
  border-radius: var(--radius-md);
  cursor: pointer;
  color: var(--muted);
  background: transparent;
}
.menu:hover { color: var(--text); background: var(--surface); }
/* Wide: the title and the agent tag are items of the header row itself, the tag after the pills. */
.heading { display: contents; }
.chat-header :deep(.agent-tag) { order: 1; }
.chat-header :deep(.more) { order: 2; }
.busy-edge { order: 3; }
.title {
  flex: 1;
  min-width: 0;
  margin: 0;
  overflow: hidden;
  font-size: 1rem;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.context {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 28px;
  min-height: 28px;
  padding: 0 8px;
  border: none;
  border-radius: var(--radius-full);
  background: var(--bg);
  color: var(--muted);
  font: inherit;
  font-size: 0.75rem;
  font-weight: 600;
  white-space: nowrap;
}
/* The ring and the percent are enough to see; the word stays for screen readers. */
.context .word { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
button.context { cursor: pointer; }
button.context:hover,
button.context[aria-expanded="true"] { background: var(--surface); color: var(--text); }
.context.high { color: var(--danger); }
/* A ring that fills with the share of the context in use. */
.meter {
  width: 12px;
  height: 12px;
  flex: none;
  border-radius: var(--radius-full);
  background: conic-gradient(var(--accent) var(--fill), var(--border) 0);
  mask: radial-gradient(closest-side, transparent 55%, #000 58%);
}
.high .meter { background: conic-gradient(var(--danger) var(--fill), var(--border) 0); }
/* Drawn like the menu button across the row: bare, grey, a 20px glyph. */
.chat-header :deep(.more) { justify-content: center; width: 40px; height: 40px; margin-inline-end: -8px; padding: 0; border: none; background: transparent; }
.chat-header :deep(.more:hover), .chat-header :deep(.more[aria-expanded="true"]) { color: var(--text); background: var(--surface); }
.chat-header :deep(.more .icon) { width: 20px; height: 20px; stroke-width: 2.4; }
@media (max-width: 767px) {
  .chat-header { column-gap: 4px; }
  .menu, .chat-header :deep(.more) { width: 44px; height: 44px; }
  /* Left of ⋮; the touch area is taller than the pill. */
  .chat-header :deep(.agent-tag) { position: relative; max-width: 40%; }
  .chat-header :deep(.agent-tag)::after { content: ""; position: absolute; inset: -8px 0; }
}
</style>

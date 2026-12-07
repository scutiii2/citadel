<script setup lang="ts">
// The header's usage ring: it shows the fuller of the account's token limits and opens the numbers.
// Not a modal: it closes on Esc, a press outside or a page change. The panel is always in the page and slides in and out.
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";
import { ProgressRing } from "@citadel/ui";
import { resetText, useUsageLimitsStore } from "../stores/usageLimits";
import UsageResets from "./UsageResets.vue";
import { useAuthStore } from "../../../stores/auth";
import { useOutsideClose } from "../../../composables/useOutsideClose";

const props = defineProps<{
  /** The account may open the Usage page. */
  detailsLink?: boolean;
  /** `header`: ring and percent opening a popover under it. `tab`: a bottom-bar button opening a sheet above the bar. */
  variant?: "header" | "tab";
}>();
const isTab = computed(() => props.variant === "tab");

const ALMOST = 90;
const store = useUsageLimitsStore();
const auth = useAuthStore();
const route = useRoute();
const open = ref(false);
const root = ref<HTMLElement | null>(null);
const trigger = ref<HTMLButtonElement | null>(null);
const panelId = useId();

const percent = computed(() => Math.max(0, ...store.windows.map((w) => w.percent)));
const almost = computed(() => percent.value >= ALMOST);
const hasResets = computed(() => (store.usage?.resets?.length ?? 0) > 0);
const label = computed(() => {
  if (!store.windows.length) return "Usage limits: none set, free resets available";
  const parts = store.windows.map((w) => `${w.title.toLowerCase()} ${w.percent}%`);
  return `Usage limits: ${parts.join(", ")}${almost.value ? ", almost used up" : ""}`;
});

// One overlay at a time: opening this announces itself, and any other overlay (the chats drawer) closes on it.
function toggle(): void {
  open.value = !open.value;
  if (open.value) {
    window.dispatchEvent(new CustomEvent("ember:overlay", { detail: "usage" }));
    void store.load();
  }
}
function onOverlay(event: Event): void {
  if ((event as CustomEvent).detail !== "usage") open.value = false;
}

function close(refocus = false): void {
  open.value = false;
  if (refocus) trigger.value?.focus();
}

/** Escape closes the panel, except from a question inside it, which answers the key itself. */
function onEscape(event: KeyboardEvent): void {
  if ((event.target as Element).closest("dialog")) return;
  event.preventDefault();
  event.stopPropagation();
  close(true);
}

onMounted(() => {
  void store.load();
  window.addEventListener("ember:overlay", onOverlay);
});
onBeforeUnmount(() => window.removeEventListener("ember:overlay", onOverlay));
watch(() => auth.account?.id, () => {
  close();
  void store.load();
});
watch(() => route.fullPath, () => {
  close();
  void store.load();
});
useOutsideClose(root, open, () => close());
</script>

<template>
  <div v-if="isTab || store.windows.length || hasResets" ref="root" class="usage-meter" :class="{ tab: isTab, open }" @keydown.esc="onEscape">
    <button
      ref="trigger"
      type="button"
      class="meter"
      :title="label"
      :aria-label="label"
      :aria-expanded="open"
      :aria-controls="panelId"
      @click="toggle"
    >
      <ProgressRing :percent="percent" :danger="almost" />
      <span v-if="isTab" class="caption">Usage</span>
      <span v-else class="percent">{{ percent }}%</span>
    </button>
    <div v-if="isTab" class="scrim" aria-hidden="true" @click="close(true)" />

    <section :id="panelId" class="panel" aria-label="Usage limits" :inert="open ? undefined : true">
      <h2>Usage limits</h2>
      <div v-for="w in store.windows" :key="w.key" class="limit">
        <p class="head"><span>{{ w.title }}</span><span>{{ w.percent }}%</span></p>
        <div class="bar" role="progressbar" :aria-label="w.title" :aria-valuenow="w.percent" aria-valuemin="0" aria-valuemax="100">
          <span :class="{ full: w.percent >= ALMOST }" :style="{ width: `${w.percent}%` }" />
        </div>
        <p class="note">{{ w.window.used.toLocaleString() }} of {{ w.window.limit.toLocaleString() }} tokens</p>
        <p v-if="resetText(w)" class="note">{{ resetText(w) }}</p>
      </div>
      <p class="note">{{ store.windows.length ? "An administrator sets these limits." : "No limit is set." }}</p>
      <UsageResets />
      <RouterLink v-if="detailsLink" to="/usage" class="details" @click="close()">
        <span>Usage details</span>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
      </RouterLink>
    </section>
  </div>
</template>

<style scoped>
.usage-meter { position: relative; }
.meter {
  display: flex; align-items: center; gap: 8px; height: 40px; padding: 0 8px; border: none; border-radius: var(--radius-full);
  background: transparent; color: var(--text); font: inherit; font-size: 0.85rem; font-weight: 600; cursor: pointer;
  transition: background 0.15s, transform 0.1s;
}
.meter:hover, .meter[aria-expanded="true"] { background: var(--surface); }
.meter:active { transform: scale(0.96); }
.meter :deep(.ring) { width: 24px; height: 24px; }
.panel {
  position: absolute; z-index: 40; top: calc(100% + 8px); right: 0; display: grid; gap: 16px; width: 384px; max-width: calc(100vw - 16px);
  max-height: calc(100dvh - 80px); overflow-y: auto; padding: 16px; border: 1px solid var(--border); border-radius: var(--radius-lg);
  background: var(--surface); box-shadow: 0 8px 32px rgb(0 0 0 / 22%);
  opacity: 0; transform: translateY(-8px) scale(0.98); transform-origin: top right; pointer-events: none;
  transition: opacity 0.2s, transform 0.2s cubic-bezier(0.2, 0.8, 0.2, 1);
}
.open .panel { opacity: 1; transform: none; pointer-events: auto; }
h2 { margin: 0; font-size: 1rem; }
.panel :deep(.resets) { display: grid; gap: 8px; padding: 12px; border-radius: var(--radius-md); background: var(--bg); }
.panel :deep(.resets h3) { margin: 0; font-size: 0.88rem; }
.head { display: flex; justify-content: space-between; margin: 0 0 8px; font-size: 0.88rem; font-weight: 600; }
.bar { height: 8px; overflow: hidden; border-radius: var(--radius-full); background: var(--code-bg); }
.bar span { display: block; height: 100%; border-radius: var(--radius-full); background: var(--accent); }
.bar span.full { background: var(--danger); }
.note { margin: 4px 0 0; font-size: 0.75rem; color: var(--muted); }
.details { display: flex; align-items: center; justify-content: space-between; min-height: 40px; padding: 0 12px; border-radius: var(--radius-md); color: var(--text); font-size: 0.88rem; font-weight: 600; text-decoration: none; }
.details:hover { background: var(--bg); }
.details svg { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }

/* Tab variant: a bottom-bar button whose sheet rises above the bar. */
.tab .meter { flex-direction: column; justify-content: center; gap: 2px; width: 100%; height: 100%; padding: 0; border-radius: 0; background: transparent; color: var(--muted); font-size: 0.7rem; font-weight: 500; }
.tab .meter[aria-expanded="true"] { color: var(--accent); }
.tab .meter :deep(.ring) { transition: transform 0.2s cubic-bezier(0.2, 0.8, 0.2, 1); }
.tab .meter:hover, .tab .meter:focus-visible { background: transparent; color: var(--text); }
.tab .meter[aria-expanded="true"]:hover { color: var(--accent); }
.tab .meter:hover :deep(.ring), .tab .meter:focus-visible :deep(.ring) { transform: translateY(-2px) scale(1.12); }
.tab .meter:active { transform: scale(0.92); }
.tab .scrim { position: fixed; inset: 0 0 var(--rail-height); z-index: 39; background: rgb(0 0 0 / 40%); opacity: 0; pointer-events: none; transition: opacity 0.2s; }
.tab.open .scrim { opacity: 1; pointer-events: auto; }
.tab .panel { position: fixed; top: auto; right: 0; bottom: var(--rail-height); left: 0; width: auto; max-width: none; max-height: 70dvh; border-width: 1px 0 0; border-radius: var(--radius-lg) var(--radius-lg) 0 0; transform: translateY(24px); transform-origin: bottom; }
.tab.open .panel { transform: none; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>

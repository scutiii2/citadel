<script setup lang="ts">
import { THEME_LABELS, useTheme } from "@citadel/ui";
import { computed, ref, watch } from "vue";
import { RouterLink } from "vue-router";
import ThemeIcon from "../layout/ThemeIcon.vue";
import AuthArt from "./AuthArt.vue";
import EmberTitle from "./EmberTitle.vue";

// Shell shared by the login / register / connect / verify pages: artwork beside the form on wide
// screens, a compact artwork above it on narrow ones. Nothing scrolls. While `working` the form
// folds away and a status line cycles through `steps`; the form stays mounted, so a failure unfolds it again.
const props = defineProps<{ title: string; subtitle?: string; working?: boolean; steps?: string[] }>();

const { theme, next, cycle } = useTheme();
const step = ref(0);
let timer: ReturnType<typeof setInterval> | undefined;
watch(
  () => props.working,
  (on) => {
    clearInterval(timer);
    step.value = 0;
    if (on) timer = setInterval(() => (step.value = Math.min(step.value + 1, (props.steps?.length ?? 1) - 1)), 1100);
  },
);
const status = computed(() => props.steps?.[step.value] ?? "Working on it");
</script>

<template>
  <section class="auth-page">
    <button type="button" class="theme" :title="`Theme: ${THEME_LABELS[theme]}`" :aria-label="`Theme: ${THEME_LABELS[theme]}. Switch to ${THEME_LABELS[next()]}`" @click="cycle">
      <ThemeIcon :theme="theme" />
    </button>
    <div class="stage" :class="{ working }">
      <div class="side">
        <p class="brand"><EmberTitle /></p>
        <div class="art-wrap"><AuthArt /></div>
      </div>
      <div class="card">
        <div class="fold" :class="{ closed: working }" :inert="working">
          <div class="fold-inner">
            <Transition name="text" mode="out-in"><h1 :key="title">{{ title }}</h1></Transition>
            <Transition name="text" mode="out-in"><p v-if="subtitle" :key="subtitle" class="subtitle">{{ subtitle }}</p></Transition>
            <slot />
            <footer v-if="$slots.footer" class="footer"><slot name="footer" /></footer>
          </div>
        </div>
        <Transition name="status">
          <div v-if="working" class="status" role="status">
            <span class="loader" aria-hidden="true"><i></i><i></i><i></i></span>
            <strong>{{ status }}</strong>
            <span class="hint">This only takes a moment.</span>
          </div>
        </Transition>
      </div>
    </div>
    <nav class="legal" aria-label="Legal and help">
      <RouterLink to="/privacy">Privacy policy</RouterLink>
      <RouterLink to="/cookies">Cookie policy</RouterLink>
      <RouterLink to="/terms">Terms</RouterLink>
      <RouterLink to="/help">Help</RouterLink>
    </nav>
  </section>
</template>

<style scoped>
.auth-page {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  display: grid;
  grid-template-rows: minmax(0, 1fr) auto;
  place-items: center;
  padding: 16px;
  font-size: 16px;
}
.legal { display: flex; flex-wrap: wrap; justify-content: center; gap: 0 16px; padding-top: 16px; }
.legal a { padding: 8px 0; font-size: 12px; color: var(--muted); text-decoration: none; }
.legal a:hover { color: var(--text); text-decoration: underline; }
.theme {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: none;
  border-radius: var(--radius-md);
  cursor: pointer;
  color: var(--muted);
  background: none;
}
.theme:hover { color: var(--text); background: var(--surface); }
.theme :deep(svg) { fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.stage {
  display: grid;
  grid-template-columns: minmax(0, 512px) minmax(0, 512px);
  align-items: center;
  gap: clamp(16px, 6vw, 64px);
  width: 100%;
  max-width: 1024px;
  max-height: 100%;
}
.side { order: 2; display: flex; flex-direction: column; align-items: flex-end; gap: 8px; width: 100%; }
/* Above the artwork, whose floating shapes overflow its box. */
.brand { position: relative; z-index: 1; display: flex; align-items: center; margin: 0; font: 600 64px/1 "Palatino Linotype", Palatino, "Book Antiqua", Georgia, serif; letter-spacing: 0.01em; color: var(--text); }
.art-wrap { aspect-ratio: 6 / 5; width: 100%; }
.card {
  order: 1;
  position: relative;
  width: 100%;
  --gap: 16px;
  padding: 32px;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  background: var(--surface);
}
/* Fold: the grid row animates 1fr -> 0fr, so the form keeps its state and collapses smoothly. */
.fold {
  display: grid;
  grid-template-rows: 1fr;
  opacity: 1;
  transition: grid-template-rows 0.4s ease, opacity 0.25s ease;
}
.fold.closed { grid-template-rows: 0fr; opacity: 0; }
.fold-inner { min-height: 0; overflow: hidden; margin: -4px; padding: 4px; }
h1 { margin: 0 0 4px; font-size: 32px; }
.subtitle { margin: 0 0 16px; color: var(--muted); }
.footer { margin-top: 16px; color: var(--muted); text-align: center; }

.status {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 16px 0;
  text-align: center;
}
.status .hint { color: var(--muted); }
.loader { display: flex; gap: 8px; margin-bottom: 8px; }
.loader i {
  width: 16px;
  height: 16px;
  border-radius: var(--radius-full);
  background: var(--accent);
  animation: auth-bounce 0.9s ease-in-out infinite;
}
.loader i:nth-child(2) { animation-delay: 0.15s; }
.loader i:nth-child(3) { animation-delay: 0.3s; }
@keyframes auth-bounce { 0%, 80%, 100% { transform: translateY(0); opacity: 0.45; } 40% { transform: translateY(-8px); opacity: 1; } }
.text-enter-active, .text-leave-active { transition: opacity 0.12s ease, transform 0.12s ease; }
.text-enter-from, .text-leave-to { opacity: 0; transform: translateY(4px); }
.status-enter-active { transition: opacity 0.3s ease 0.25s, transform 0.3s ease 0.25s; }
.status-leave-active { position: absolute; inset: 0; transition: opacity 0.15s ease; }
.status-enter-from { opacity: 0; transform: translateY(8px); }
.status-leave-to { opacity: 0; }
.working .art-wrap { animation: auth-pulse 1.6s ease-in-out infinite; }
@keyframes auth-pulse { 50% { transform: scale(1.04); } }

/* Form styling for whatever the page slots in. */
.card :deep(form) { display: flex; flex-direction: column; gap: var(--gap); }
.card :deep(label) { display: flex; flex-direction: column; gap: 4px; font-weight: 600; }
.card :deep(.password-field label) { font-size: 16px; }
.card :deep(input) {
  padding: 8px 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  font-weight: normal;
  background: var(--bg);
}
.card :deep(input:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; }
/* The password field sets its own padding: match the other fields, so the typed text lines up. */
.card :deep(.password-field .password-control input) { padding-inline-start: 16px; }
.card :deep(.primary) {
  margin-top: 16px; /* on top of the form gap, so the main button stands apart from the last field */
  padding: 8px 16px;
  border: none;
  border-radius: var(--radius-full);
  cursor: pointer;
  font-weight: 600;
  color: var(--accent-contrast);
  background: var(--accent);
}
.card :deep(.primary:disabled) { cursor: not-allowed; opacity: 0.5; }
.card :deep(.primary[aria-busy="true"]) { opacity: 1; }
.card :deep(.link-button) { padding: 0; border: none; cursor: pointer; color: var(--accent); background: none; text-decoration: underline; }
.card :deep(.error) { margin: 0; color: var(--danger); }
.card :deep(.notice) { margin: 0; color: var(--muted); }

/* Portrait: the title sits above the card and the artwork becomes a faint background behind it. */
@media (max-width: 767px) {
  .auth-page { padding: 8px; }
  .stage { position: relative; z-index: 1; grid-template-columns: minmax(0, 512px); justify-content: center; gap: 4px; }
  .side { display: contents; }
  .brand { order: 0; justify-content: center; margin-bottom: clamp(8px, 2.5dvh, 16px); }
  .art-wrap { position: absolute; inset: 16px; z-index: 0; aspect-ratio: auto; opacity: 0.4; pointer-events: none; }
  /* Translucent so the artwork shows through softly. */
  .card { --gap: 8px; padding: 16px; background: color-mix(in srgb, var(--surface) 78%, transparent); backdrop-filter: blur(2px); }
  .subtitle { margin-bottom: 8px; }
  .footer { margin-top: 8px; }
}
/* Short landscape screens (phones on their side): drop the title and artwork so the form always fits unscrolled. */
@media (max-height: 560px) and (min-width: 768px) {
  .side { display: none; }
  .stage { grid-template-columns: minmax(0, 512px); justify-content: center; }
}
</style>

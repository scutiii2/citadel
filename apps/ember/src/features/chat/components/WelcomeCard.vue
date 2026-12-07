<script setup lang="ts">
import { computed } from "vue";
import { EMBER_MARK_PATH, EMBER_MARK_VIEWBOX } from "../../../components/emberMark";
import { STARTERS, greetingFor, whenLabel } from "../utils/welcome";

/** The screen of a chat with no messages. It never scrolls: as the room gets
 * shorter it drops the recent chats, then the saved prompts and card lines,
 * then the mark, then the cards. */
const props = defineProps<{
  name?: string;
  prompts?: { id: string; name: string; body: string }[];
  recent?: { id: string; title: string; updatedAt: number }[];
}>();
const emit = defineEmits<{ starter: [text: string]; open: [id: string] }>();

const greeting = computed(() => greetingFor(new Date(), props.name));
const when = (at: number): string => whenLabel(at, new Date());
</script>

<template>
  <div class="welcome-room">
    <div class="welcome">
      <div class="hero">
        <svg class="flame" :viewBox="EMBER_MARK_VIEWBOX" aria-hidden="true"><path :d="EMBER_MARK_PATH" /></svg>
        <h2>{{ greeting }}</h2>
        <p>What are we working on? Ask anything, or start with one of these.</p>
      </div>
      <div class="starts">
        <button v-for="s in STARTERS" :key="s.title" type="button" class="start" @click="emit('starter', s.prompt)">
          <span class="icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path :d="s.icon" /></svg></span>
          <b>{{ s.title }}</b>
          <span class="line">{{ s.line }}</span>
        </button>
      </div>
      <div v-if="prompts?.length" class="saved">
        <span class="label">Saved prompts</span>
        <button v-for="p in prompts.slice(0, 4)" :key="p.id" type="button" class="chip" @click="emit('starter', p.body)">#{{ p.name }}</button>
      </div>
      <div v-if="recent?.length" class="recent">
        <span class="label">Pick up where you left off</span>
        <button v-for="c in recent.slice(0, 2)" :key="c.id" type="button" class="again" @click="emit('open', c.id)">
          <b>{{ c.title }}</b>
          <span>{{ when(c.updatedAt) }}</span>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.welcome-room { flex: 1; min-height: 0; overflow: hidden; container-type: size; }
.welcome {
  display: flex; flex-direction: column; justify-content: safe center; gap: 32px; box-sizing: border-box;
  height: 100%; padding: 32px 16px;
}
.hero { display: flex; flex-direction: column; align-items: center; gap: 8px; text-align: center; }
.hero p { margin: 0; color: var(--muted); }
.flame { width: auto; height: 64px; margin-bottom: 8px; fill: var(--accent); }
h2 { margin: 0; font-size: 2rem; line-height: 1.2; letter-spacing: -0.01em; }
.starts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
/* Cards stretched across a wide screen read as banners, so the starters keep a narrow column under the greeting. */
.starts, .saved, .recent { width: 100%; max-width: 640px; margin-inline: auto; }
button { font: inherit; color: var(--text); cursor: pointer; }
button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.start {
  display: flex; flex-direction: column; align-items: flex-start; gap: 4px; padding: 16px; border: 1px solid var(--border);
  border-radius: var(--radius-lg); background: var(--bg); text-align: start; transition: background 0.15s, border-color 0.15s, transform 0.1s;
}
.start:hover { border-color: var(--muted); background: var(--surface); }
.start:active { transform: scale(0.98); }
.line { color: var(--muted); font-size: 0.88rem; }
.icon { display: grid; place-items: center; width: 32px; height: 32px; margin-bottom: 8px; border-radius: var(--radius-md); background: var(--surface); color: var(--accent); }
.icon svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.saved { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.label { flex-basis: 100%; color: var(--muted); font-size: 0.75rem; font-weight: 600; }
.chip { height: 32px; padding: 0 16px; border: none; border-radius: var(--radius-full); background: var(--surface); font-size: 0.88rem; }
.recent { display: flex; flex-direction: column; gap: 4px; }
.recent .label { flex-basis: auto; margin-bottom: 4px; }
.again { display: flex; justify-content: space-between; align-items: center; gap: 16px; min-height: 40px; padding: 0 16px; border: none; border-radius: var(--radius-md); background: transparent; text-align: start; }
.again:hover { background: var(--surface); }
.again b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.again span { flex: none; color: var(--muted); font-size: 0.75rem; }
@media (max-width: 767px) {
  .welcome { gap: 16px; padding-block: 16px; }
  h2 { font-size: 1.5rem; }
  .starts { gap: 8px; }
  .line { display: none; }
}
@container (max-height: 720px) {
  .recent { display: none; }
  .welcome { gap: 24px; padding-block: 16px; }
  .flame { height: 48px; margin-bottom: 0; }
  h2 { font-size: 1.5rem; }
}
@container (max-height: 560px) {
  .saved, .line { display: none; }
  .welcome { gap: 16px; padding-block: 8px; }
}
@container (max-height: 400px) {
  .flame, .hero p, .icon { display: none; }
  .start { padding: 8px 16px; }
}
@container (max-height: 240px) {
  .starts { display: none; }
}
</style>

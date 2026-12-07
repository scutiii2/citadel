<script setup lang="ts">
import { computed, ref } from "vue";
import { RouterLink } from "vue-router";
import { formatUtc } from "../../utils/time";
import { chatPath } from "../chat/composables/useChatRoute";
import { useChatStore } from "../chat/stores/chat";
import type { SkillRun } from "./api/SkillsClient";

/** Each time an agent followed a skill: whether it worked, why not, and the chat it happened in. */
const props = defineProps<{ runs: SkillRun[]; recorded: number }>();

const filters = ["all", "success", "failure"] as const;
const filter = ref<(typeof filters)[number]>("all");
const shown = computed(() => props.runs.filter(run => filter.value === "all" || run.outcome === filter.value));
const total = (outcome: SkillRun["outcome"]) => props.runs.filter(run => run.outcome === outcome).length;
const label = (value: (typeof filters)[number]) =>
  value === "all" ? "All" : `${value === "success" ? "Worked" : "Failed"} ${total(value)}`;

const chat = useChatStore();
const titles = computed(() => new Map(chat.sortedConversations.map(item => [item.id, item.title])));
</script>

<template>
  <div class="run-log">
    <div class="filters" role="group" aria-label="Run filters">
      <button v-for="value in filters" :key="value" type="button" :aria-pressed="filter === value" @click="filter = value">{{ label(value) }}</button>
    </div>
    <ul>
      <li v-for="(run, index) in shown" :key="run.at + index" :class="{ failed: run.outcome === 'failure' }">
        <span class="dot" aria-hidden="true">{{ run.outcome === "failure" ? "×" : "✓" }}</span>
        <div>
          <strong>{{ run.outcome === "failure" ? "Failed" : "Worked" }}</strong>
          <time :datetime="run.at">{{ formatUtc(run.at) }}</time>
          <p v-if="run.reason">{{ run.reason }}</p>
        </div>
        <RouterLink v-if="run.chat_id" :to="chatPath(run.chat_id)">{{ titles.get(run.chat_id) ?? "Open chat" }} ›</RouterLink>
      </li>
    </ul>
    <p v-if="!shown.length" class="muted">No runs here yet.</p>
    <p v-if="recorded > runs.length" class="muted">Only the newest runs since the log began are listed.</p>
  </div>
</template>

<style scoped>
.run-log { display: grid; gap: 8px; }
.filters { display: flex; flex-wrap: wrap; gap: 8px; }
.filters button { min-height: 32px; padding: 0 16px; border: 1px solid var(--border); border-radius: var(--radius-full); background: none; color: var(--muted); font: inherit; font-size: 14px; cursor: pointer; }
.filters button[aria-pressed="true"] { border-color: var(--accent); color: var(--accent); }
ul { margin: 0; padding: 0; list-style: none; }
li { display: flex; align-items: flex-start; gap: 16px; padding: 8px 0; border-bottom: 1px solid var(--border); font-size: 14px; }
li > div { flex: 1; min-width: 0; }
strong { margin-inline-end: 8px; }
time { color: var(--muted); font-size: 12px; }
li p { margin: 4px 0 0; color: var(--muted); overflow-wrap: anywhere; }
.dot { display: grid; flex: none; place-items: center; width: 24px; height: 24px; border-radius: var(--radius-full); background: var(--surface); color: var(--accent); }
.failed .dot, .failed strong { color: var(--status-failed); }
a { max-width: 40%; overflow: hidden; color: var(--muted); font-size: 12px; white-space: nowrap; text-overflow: ellipsis; text-decoration: none; }
a:hover { color: var(--accent); }
.muted { margin: 0; color: var(--muted); font-size: 12px; }
@media (max-width: 767px) {
  .filters button { min-height: 44px; }
  li { flex-wrap: wrap; column-gap: 8px; row-gap: 0; }
  a { display: flex; align-items: center; width: 100%; max-width: 100%; min-height: 44px; padding-inline-start: 32px; }
}
</style>

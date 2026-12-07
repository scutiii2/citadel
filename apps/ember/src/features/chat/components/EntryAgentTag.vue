<script setup lang="ts">
import { storeToRefs } from "pinia";
import { computed, onMounted } from "vue";
import { useEntryAgentStore } from "../stores/entryAgent";

const store = useEntryAgentStore();
const { entry, available, loading, loadError } = storeToRefs(store);

onMounted(() => void store.refresh());

/** Who the chat talks to, as a pill: the name and whether it answers. A press checks again. */
const up = computed(() => !!entry.value && available.value !== false);
const status = computed(() => {
  if (loading.value) return "Checking the agent";
  if (!entry.value) return loadError.value || "No agent is running";
  return `Talking to ${entry.value.label}, ${up.value ? "available" : "unavailable"}`;
});
</script>

<template>
  <button type="button" class="agent-tag" :class="{ down: !up && !loading }" :title="`${status}. Press to check again.`" :aria-label="`${status}. Check again`" :disabled="loading" @click="store.refresh()">
    <span class="name">{{ entry?.label ?? "No agent" }}</span>
    <svg viewBox="0 0 24 24" aria-hidden="true" :class="loading ? 'spin' : up ? 'ok' : 'off'">
      <path :d="loading ? 'M20 12a8 8 0 1 1-2.34-5.66' : up ? 'M5 12.5l4.5 4.5L19 7' : 'M7 7l10 10M17 7 7 17'" />
    </svg>
  </button>
</template>

<style scoped>
.agent-tag {
  display: inline-flex; flex: none; align-items: center; gap: 4px; max-width: 100%; height: 28px; min-height: 28px; padding: 0 8px;
  border: none; border-radius: var(--radius-full); background: var(--bg); color: var(--text); font: inherit; font-size: 0.75rem; font-weight: 600; cursor: pointer;
}
.agent-tag:hover:not(:disabled) { background: var(--surface); }
.agent-tag:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.agent-tag:disabled { cursor: progress; }
.name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
svg { flex: none; width: 12px; height: 12px; fill: none; stroke: currentColor; stroke-width: 3; stroke-linecap: round; stroke-linejoin: round; }
.ok { stroke: var(--success, #10b981); }
.off { stroke: var(--danger); }
.spin { animation: spin 0.8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>

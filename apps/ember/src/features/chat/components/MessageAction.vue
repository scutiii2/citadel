<script setup lang="ts">
/** One small icon button in the row under a message: redo it (`retry`) or continue it in a new chat (`fork`). */
defineProps<{ icon: "retry" | "fork" }>();
</script>

<template>
  <button type="button" class="action">
    <svg v-if="icon === 'retry'" viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
      <path d="M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
    </svg>
    <svg v-else viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
      <circle cx="7" cy="6" r="2" fill="none" stroke="currentColor" stroke-width="1.8" />
      <circle cx="7" cy="18" r="2" fill="none" stroke="currentColor" stroke-width="1.8" />
      <circle cx="17" cy="8" r="2" fill="none" stroke="currentColor" stroke-width="1.8" />
      <path d="M7 8v8M17 10c0 4-10 2-10 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
    </svg>
  </button>
</template>

<style scoped>
.action {
  display: inline-flex;
  align-items: center;
  padding: 2px 6px;
  border: none;
  border-radius: var(--radius-sm);
  cursor: pointer;
  color: var(--muted);
  background: transparent;
}
.action:hover {
  color: var(--text);
  background: var(--surface);
}
</style>

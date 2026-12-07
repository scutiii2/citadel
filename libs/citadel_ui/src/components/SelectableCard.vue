<script setup lang="ts">
defineOptions({ inheritAttrs: false });
</script>

<template>
  <div class="selectable-card">
    <button type="button" class="card-body" v-bind="$attrs"><slot /></button>
    <div v-if="$slots.actions" class="card-actions"><slot name="actions" /></div>
    <!-- Controls of their own below the body: buttons cannot sit inside the body button. -->
    <div v-if="$slots.footer" class="card-footer"><slot name="footer" /></div>
  </div>
</template>

<style scoped>
.selectable-card { position: relative; min-width: 0; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--card-background, var(--surface)); }
.selectable-card:hover { border-color: color-mix(in srgb, var(--muted) 55%, var(--border)); }
.card-body { display: grid; gap: 10px; width: 100%; min-height: 132px; padding: 14px; border: 0; border-radius: var(--radius-lg); background: transparent; color: var(--text); font: inherit; text-align: start; cursor: pointer; overflow-wrap: anywhere; }
.card-body:disabled { cursor: default; }
.card-footer { padding: 0 14px 14px; }
.card-actions { position: absolute; inset-block-start: 4px; inset-inline-end: 4px; }
.card-body:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>

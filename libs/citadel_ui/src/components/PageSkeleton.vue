<script setup lang="ts">
// Placeholder shown while a page's code or first data is loading, so the screen can change at once.
// A header bar and a few blocks in the page's own spacing, with a soft shimmer. Decorative: one status line names it.
</script>

<template>
  <div class="page-skeleton" role="status" aria-busy="true" aria-label="Loading">
    <div class="bar title" />
    <div class="bar line" />
    <div class="grid">
      <div v-for="n in 6" :key="n" class="bar card" />
    </div>
  </div>
</template>

<style scoped>
.page-skeleton { display: flex; flex-direction: column; gap: 16px; flex: 1; min-height: 0; padding: 16px; overflow: hidden; }
.bar { position: relative; overflow: hidden; border-radius: var(--radius-md); background: var(--surface); }
.bar::after { content: ""; position: absolute; inset: 0; background: linear-gradient(90deg, transparent, color-mix(in srgb, var(--text) 8%, transparent), transparent); transform: translateX(-100%); animation: skeleton-shimmer 1.4s ease-in-out infinite; }
.title { width: 40%; max-width: 280px; height: 32px; }
.line { width: 60%; max-width: 440px; height: 16px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 16px; }
.card { height: 128px; border-radius: var(--radius-lg); }
@keyframes skeleton-shimmer { to { transform: translateX(100%); } }
</style>

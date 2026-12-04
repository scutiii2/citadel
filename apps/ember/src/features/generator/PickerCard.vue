<script setup lang="ts">
import EmberLogo from "../../components/layout/EmberLogo.vue";

defineProps<{ color: string; name?: string; rank?: number }>();
</script>

<template>
  <div class="picker-card" :class="{ face: name !== undefined }" :style="{ '--entry-color': color }">
    <div v-if="name !== undefined" class="card-face">
      <span v-if="rank !== undefined" class="card-rank">#{{ rank }}</span>
      <EmberLogo class="card-face-mark" />
      <span class="card-label">{{ name }}</span>
      <span class="card-rule" />
    </div>
    <div v-else class="card-back">
      <EmberLogo class="card-medallion" />
      <span class="card-stamp" /><span class="card-stamp" />
    </div>
  </div>
</template>

<style scoped>
.picker-card { container-type: inline-size; position: relative; display: grid; place-items: center; width: 100%; aspect-ratio: 5 / 7; overflow: hidden; border: 1px solid var(--entry-color); border-radius: var(--radius-md); color: var(--entry-color); background: var(--picker-coal); backface-visibility: hidden; }
.picker-card::before { content: ""; position: absolute; z-index: 1; inset: 5%; border: 1px solid color-mix(in srgb, currentColor 45%, transparent); border-radius: var(--radius-sm); pointer-events: none; }
.picker-card :deep(.flame), .picker-card :deep(.orbit) { animation: none; }
.card-back { display: grid; place-items: center; width: 100%; height: 100%; background: repeating-radial-gradient(ellipse at center, transparent 0 8%, color-mix(in srgb, var(--entry-color) 21%, transparent) 8.4% 8.8%, transparent 9.2% 12%); clip-path: inset(6% round var(--radius-sm)); }
.card-medallion { width: 60%; padding: 6%; border: 1px solid currentColor; border-radius: var(--radius-full); background: var(--picker-coal); color: inherit; }
.card-stamp { position: absolute; top: 12%; left: 13%; width: 4%; aspect-ratio: 1; border: 1px solid currentColor; rotate: 45deg; }
.card-stamp:last-child { inset: auto 13% 12% auto; }
.face { background: var(--entry-color); color: var(--picker-ink); border-color: color-mix(in srgb, var(--entry-color) 76%, currentColor); }
.card-face { display: grid; justify-items: center; align-content: center; gap: 5cqw; width: 100%; min-width: 0; height: 100%; padding: 13cqw 9cqw; }
.card-face-mark { width: 25cqw; color: inherit; }
.card-rank { position: absolute; inset: 8% auto auto 9%; font: 700 clamp(2px, 9cqw, .68rem)/1 var(--mono); color: var(--entry-color); background: var(--picker-ink); padding: 3cqw 5cqw; border-radius: var(--radius-sm); }
.card-label { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; overflow-wrap: anywhere; text-align: center; text-wrap: balance; font: 700 clamp(3px, 17cqw, 1.18rem)/1.08 Georgia, serif; }
.card-rule { width: 30%; height: 1px; background: currentColor; opacity: .55; }
</style>

<script setup lang="ts">
// Placeholder illustration for the auth pages: a flame inside floating chat bubbles. Decorative only.
// Colours come from the theme tokens; swap the SVG for final artwork without touching AuthCard.
</script>

<template>
  <svg class="art" viewBox="0 0 360 300" aria-hidden="true" focusable="false">
    <circle class="halo" cx="180" cy="150" r="118" />
    <circle class="ring" cx="180" cy="150" r="96" />
    <g class="bubble b1">
      <rect x="22" y="44" width="136" height="54" rx="16" />
      <rect class="line" x="38" y="62" width="82" height="7" rx="3.5" />
      <rect class="line" x="38" y="76" width="54" height="7" rx="3.5" />
    </g>
    <g class="bubble b2 mine">
      <rect x="206" y="112" width="132" height="50" rx="16" />
      <rect class="line" x="222" y="129" width="84" height="7" rx="3.5" />
      <rect class="line" x="222" y="143" width="44" height="7" rx="3.5" />
    </g>
    <g class="bubble b3">
      <rect x="40" y="198" width="120" height="48" rx="16" />
      <rect class="line" x="56" y="214" width="72" height="7" rx="3.5" />
    </g>
    <g class="flame">
      <path d="M180 92c6 22 28 34 28 62a28 28 0 0 1-56 0c0-14 7-22 13-31 3 9 9 13 12 13-2-16-1-30 3-44z" />
      <path class="core" d="M180 134c3 11 14 17 14 30a14 14 0 0 1-28 0c0-8 4-12 7-17 2 5 5 7 7 7z" />
    </g>
    <circle class="spark s1" cx="268" cy="62" r="5" />
    <circle class="spark s2" cx="310" cy="214" r="4" />
    <circle class="spark s3" cx="96" cy="150" r="3.5" />
    <path class="spark s4" d="M300 52l4 9 9 4-9 4-4 9-4-9-9-4 9-4z" />
  </svg>
</template>

<style scoped>
.art {
  display: block;
  width: 100%;
  height: 100%;
  max-height: 100%;
  overflow: visible;
}
.halo { fill: color-mix(in srgb, var(--accent) 10%, var(--bg)); }
.ring { fill: none; stroke: color-mix(in srgb, var(--accent) 35%, var(--bg)); stroke-width: 1.5; stroke-dasharray: 3 9; transform-origin: 180px 150px; animation: art-spin 40s linear infinite; }
.bubble rect:first-child { fill: var(--surface); stroke: var(--border); stroke-width: 1.5; }
.bubble.mine rect:first-child { fill: color-mix(in srgb, var(--accent) 18%, var(--surface)); stroke: color-mix(in srgb, var(--accent) 45%, var(--border)); }
.line { fill: var(--muted); opacity: 0.45; }
.bubble { animation: art-float 6s ease-in-out infinite; }
.b2 { animation-delay: -2s; }
.b3 { animation-delay: -4s; }
.flame { fill: var(--accent); transform-origin: 180px 190px; animation: art-flicker 2.4s ease-in-out infinite; }
.flame .core { fill: color-mix(in srgb, var(--accent-contrast) 70%, var(--accent)); opacity: 0.85; }
.spark { fill: var(--accent); opacity: 0.7; animation: art-twinkle 3s ease-in-out infinite; }
.s2 { animation-delay: -1s; }
.s3 { animation-delay: -2s; }
.s4 { animation-delay: -1.5s; }
@keyframes art-float { 50% { transform: translateY(-8px); } }
@keyframes art-flicker { 50% { transform: scale(1.04, 1.08) rotate(-1.5deg); } }
@keyframes art-twinkle { 50% { opacity: 0.2; } }
@keyframes art-spin { to { transform: rotate(360deg); } }
</style>

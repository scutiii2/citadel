<script setup lang="ts">
// The Ember mark: the "e" of the wordmark with a flame burning on top of it. Drawn in the accent colour.
// The letter is Palatino Bold outlined as a path, so the mark never depends on an installed font.
</script>

<template>
  <svg class="ember-logo" viewBox="0 -14 100 134" aria-hidden="true">
    <g transform="translate(7.5 -12) scale(.85)"><path
      class="flame"
      d="M14 72C10 56 14 40 22 30C24 36 27 42 31 46C42 38 52 26 58 4C60 22 64 38 72 46C75 40 78 34 84 28C90 44 92 60 86 72Z"
    /></g>
    <path class="letter" d="M78.2 76.0Q78.2 77.1 78.1 79.4L77.4 80.3Q68.8 82.7 54.4 82.7Q51.9 82.7 46.7 82.8Q41.5 82.9 38.9 82.9Q39.3 92.5 44.8 98.8Q50.7 105.6 60.1 105.6Q66.4 105.6 75.1 101.2L76.6 103.2L73.7 109.7Q64.2 115.8 52.9 115.8Q38.1 115.8 30.0 107.4Q21.8 99.1 21.8 83.6Q21.8 65.3 30.5 58.5Q42.6 49.2 53.4 49.2Q65.2 49.2 71.6 56.0Q78.2 62.9 78.2 76.0ZM61.1 74.3Q61.1 56.6 50.0 56.6Q38.4 56.6 38.4 74.2V75.6Q42.2 76.2 51.9 76.2Q57.0 76.2 61.0 75.6Q61.1 74.7 61.1 74.3Z" />
  </svg>
</template>

<style scoped>
.ember-logo {
  display: block;
  color: var(--accent);
}
.flame {
  fill: currentColor;
  transform-origin: 50px 72px;
  animation: logo-flicker 2.6s ease-in-out infinite;
}
.letter { fill: currentColor; }
@keyframes logo-flicker {
  0%, 100% { transform: scale(1); }
  30% { transform: scale(1.04, 1.07); }
  60% { transform: scale(0.98, 1.02); }
}
</style>

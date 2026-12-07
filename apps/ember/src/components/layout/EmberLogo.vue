<script setup lang="ts">
// The Ember mark: the "e" of the title with its flame, the same outline as the auth title (`emberMark.ts`).
// Drawn in the accent colour, static. Size it with width or height; the shape keeps its proportions.
import { EMBER_MARK_PATH, EMBER_MARK_VIEWBOX } from "../emberMark";
</script>

<template>
  <svg class="ember-logo" :viewBox="EMBER_MARK_VIEWBOX" aria-hidden="true"><path :d="EMBER_MARK_PATH" /></svg>
</template>

<style scoped>
.ember-logo { display: block; color: var(--accent); fill: currentColor; }
</style>

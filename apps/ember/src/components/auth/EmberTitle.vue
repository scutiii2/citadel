<script setup lang="ts">
import { EMBER_MARK_PATH, EMBER_MARK_VIEWBOX } from "../emberMark";
// The "Ember" title as plain text in the surrounding font. Only the middle "e" is different: it stays in the text
// but invisible, so it keeps its width, and an SVG of an "e" with a flame on top sits exactly over it.
// The mark is one outline: the title font's "e" (Palatino Bold) merged with a flame built from circles, then stretched
// upright. The flame is a circle minus two big circles (one tall peak) merged with the same circle minus two small
// circles (two small tips). It wraps the top of the "e" and leaves the letter's counter open.
// It is sized in em from the text's x-height, so it follows the font size.
</script>

<template>
  <span class="ember-title" role="img" aria-label="Ember">
    <span aria-hidden="true">Emb</span><span class="slot" aria-hidden="true">e<svg class="mark" :viewBox="EMBER_MARK_VIEWBOX" preserveAspectRatio="xMidYMax meet"><path :d="EMBER_MARK_PATH" /></svg></span><span aria-hidden="true">r</span>
  </span>
</template>

<style scoped>
.ember-title { display: inline-block; padding-top: 0.6em; line-height: 1; }
/* The real "e" keeps its place and width but never shows. */
.slot { position: relative; visibility: hidden; }
.mark {
  position: absolute;
  left: 50%;
  bottom: 0.28em;
  width: 0.482em;
  height: 0.845em;
  transform: translateX(-50%);
  visibility: visible;
  overflow: visible;
  fill: var(--accent);
}
</style>

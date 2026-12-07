<script setup lang="ts">
// The "Ember" title as plain text in the surrounding font. Only the middle "e" is different: it stays in the text
// but invisible, so it keeps its width, and an SVG of an "e" with a flame on top sits exactly over it.
// The mark is one outline: the title font's "e" (Palatino Bold) merged with a flame built from circles, then stretched
// upright. The flame is a circle minus two big circles (one tall peak) merged with the same circle minus two small
// circles (two small tips). It wraps the top of the "e" and leaves the letter's counter open.
// It is sized in em from the text's x-height, so it follows the font size.
</script>

<template>
  <span class="ember-title" role="img" aria-label="Ember">
    <span aria-hidden="true">Emb</span><span class="slot" aria-hidden="true">e<svg class="mark" viewBox="63.5 48 340.8 597" preserveAspectRatio="xMidYMax meet"><path d="M64.0 380.0C60.4 318.5 75.7 257.4 108.0 205.0C109.8 226.7 121.7 246.3 140.0 258.0C201.8 207.4 247.9 140.4 272.8 64.7C274.3 59.1 276.0 53.5 278.0 48.0C276.4 53.6 274.7 59.2 272.8 64.7C255.0 135.4 284.3 210.4 347.0 250.0C365.8 238.2 376.5 217.1 375.0 195.0C402.5 252.5 410.9 317.3 399.0 380.0C401.6 423.4 394.4 456.2 371.6 468.4L369.8 470.6Q349.2 476.2 322.1 479.1C320.7 479.4 319.4 479.6 318.0 479.8L317.6 479.6Q290.4 482.2 256.8 482.2Q244.2 482.2 218.7 482.7Q197.8 483.1 185.4 483.2L180.5 488.2Q183.7 532.3 209.6 561.7Q238.4 595.0 284.6 595.0Q315.6 595.0 358.2 573.6L366.0 583.0L351.8 615.0Q304.6 645.0 249.4 645.0Q176.7 645.0 136.5 604.0Q119.5 586.7 109.7 563.2C84.7 508.3 64.0 468.5 64.0 380.0ZM289.4 441.2Q289.4 354.0 235.2 354.0Q178.0 354.0 178.0 440.6V447.7Q196.7 450.6 244.5 450.6Q269.4 450.6 289.1 447.7Q289.4 443.1 289.4 441.2Z" /></svg></span><span aria-hidden="true">r</span>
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

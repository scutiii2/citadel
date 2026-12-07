<script setup lang="ts">
import { computed } from "vue";

/** A new color floods the drawer. A press anywhere copies it; the parent then clears `color`. */
const props = defineProps<{ color: string; copied: boolean }>();
const emit = defineEmits<{ press: [] }>();

const channels = computed(() => [1, 3, 5].map(at => parseInt(props.color.slice(at, at + 2), 16)));
/** Black or white text, whichever reads on the color. */
const ink = computed(() => {
  const [red = 0, green = 0, blue = 0] = channels.value;
  return red * 299 + green * 587 + blue * 114 > 128000 ? "#111" : "#fff";
});
</script>

<template>
  <Transition name="celebration">
    <button
      v-if="color" :key="color" type="button" class="color-flood" :aria-label="'Copy ' + color"
      :style="{ '--chosen-color': color, '--ink': ink }" @click="emit('press')"
    >
      <span class="flood-burst" aria-hidden="true"><i v-for="n in 16" :key="n" :style="{ '--n': n }" /></span>
      <strong class="flood-hex"><span v-for="(letter, n) in color" :key="n" :style="{ '--n': n }">{{ letter }}</span></strong>
      <code class="flood-rgb">rgb({{ channels.join(", ") }})</code>
      <span class="flood-note">{{ copied ? "Copied. Press to close" : "Press anywhere on the color to copy" }}</span>
    </button>
  </Transition>
</template>

<style scoped>
.color-flood { position: absolute; z-index: 1; inset: 0; display: grid; place-content: center; justify-items: center; gap: 8px; width: 100%; height: 100%; margin: 0; padding: 16px; overflow: hidden; border: 0; border-radius: var(--radius-xl); background: var(--chosen-color); color: var(--ink); font: inherit; cursor: pointer; clip-path: circle(150% at 50% 32%); forced-color-adjust: none; }
.color-flood:focus-visible { outline-offset: -8px; }
.celebration-leave-active { pointer-events: none; }
.celebration-enter-active, .celebration-leave-active { transition: clip-path 420ms cubic-bezier(.4, 0, .2, 1); }
.celebration-enter-from, .celebration-leave-to { clip-path: circle(0 at 50% 32%); }
.flood-hex { display: flex; font-family: var(--mono); font-size: 64px; line-height: 1; }
.flood-hex span { animation: flood-pop 380ms cubic-bezier(.2, 1.6, .4, 1) calc(160ms + var(--n) * 40ms) backwards; }
.flood-rgb { font-size: 16px; }
.flood-note { margin-top: 16px; font-size: 12px; }
.flood-burst { position: absolute; inset: 0; display: grid; place-items: center; }
.flood-burst i { grid-area: 1 / 1; width: 8px; height: 8px; border-radius: var(--radius-full); background: currentColor; opacity: 0; animation: flood-spark 800ms ease-out 200ms; }
.flood-burst i:nth-child(even) { width: 16px; height: 4px; }
@keyframes flood-pop { from { opacity: 0; transform: translateY(32px) scale(.4); } }
@keyframes flood-spark {
  from { opacity: 1; transform: rotate(calc(var(--n) * 22.5deg)) translateX(64px); }
  to { opacity: 0; transform: rotate(calc(var(--n) * 22.5deg)) translateX(256px) scale(.4); }
}
@media (max-width: 420px) { .flood-hex { font-size: 48px; } }
</style>

<script setup lang="ts">
import { computed } from "vue";

/** Half-star rating: 1 to 10 (0.5 to 5 stars) or null (unrated); a readonly average may be fractional.
 * One slider for keyboard and screen readers: arrows step half a star, Home and End go to the ends,
 * Delete or Backspace clear. Pointer and touch pick a half of a star. */
const props = withDefaults(defineProps<{ modelValue: number | null; readonly?: boolean; label?: string }>(), {
  readonly: false,
  label: "Rating",
});
const emit = defineEmits<{ "update:modelValue": [value: number | null] }>();

const valueText = computed(() => (props.modelValue === null ? "Not rated" : `${Math.round(props.modelValue * 5) / 10} of 5 stars`));
/** How much of star `index` (0 to 4) is filled, in percent. */
const filled = (index: number) => Math.min(100, Math.max(0, ((props.modelValue ?? 0) - index * 2) * 50));

function set(value: number | null): void {
  if (!props.readonly) emit("update:modelValue", value);
}

function onKey(event: KeyboardEvent): void {
  if (props.readonly) return;
  const current = Math.round(props.modelValue ?? 0);
  const steps: Record<string, number | null> = {
    ArrowLeft: Math.max(1, current - 1), ArrowDown: Math.max(1, current - 1),
    ArrowRight: Math.min(10, current + 1), ArrowUp: Math.min(10, current + 1),
    Home: 1, End: 10, Delete: null, Backspace: null,
  };
  if (!(event.key in steps)) return;
  event.preventDefault();
  set(steps[event.key]);
}
</script>

<template>
  <div
    class="rating"
    :class="{ readonly }"
    :role="readonly ? 'img' : 'slider'"
    :tabindex="readonly ? undefined : 0"
    :aria-label="readonly ? `${label}: ${valueText}` : label"
    :aria-valuemin="readonly ? undefined : 0"
    :aria-valuemax="readonly ? undefined : 10"
    :aria-valuenow="readonly ? undefined : (modelValue ?? 0)"
    :aria-valuetext="readonly ? undefined : valueText"
    @keydown="onKey"
  >
    <span v-for="(_, index) in 5" :key="index" class="star">
      <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <path d="M12 2l3.1 6.3 6.9 1-5 4.9 1.2 6.8-6.2-3.2L5.8 21 7 14.2 2 9.3l6.9-1z" />
      </svg>
      <span class="fill" :style="{ width: `${filled(index)}%` }">
        <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
          <path d="M12 2l3.1 6.3 6.9 1-5 4.9 1.2 6.8-6.2-3.2L5.8 21 7 14.2 2 9.3l6.9-1z" />
        </svg>
      </span>
      <template v-if="!readonly">
        <span class="half low" @click="set(index * 2 + 1)" />
        <span class="half high" @click="set(index * 2 + 2)" />
      </template>
    </span>
  </div>
</template>

<style scoped>
.rating { display: inline-flex; width: fit-content; border-radius: var(--radius-md); }
.rating:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.star { position: relative; display: block; width: 28px; height: 28px; }
svg { display: block; width: 28px; height: 28px; fill: none; stroke: var(--muted); stroke-width: 1.5; }
.fill { position: absolute; inset: 0 auto 0 0; overflow: hidden; }
.fill svg { fill: var(--accent); stroke: var(--accent); }
.half { position: absolute; top: 0; bottom: 0; width: 50%; cursor: pointer; }
.low { left: 0; }
.high { right: 0; }
@media (pointer: coarse) {
  .rating:not(.readonly) .star { width: 36px; height: 44px; }
  .rating:not(.readonly) svg { width: 36px; height: 44px; }
}
</style>

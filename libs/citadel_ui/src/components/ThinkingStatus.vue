<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";

/** A "still working" line: the slot (an avatar) beside phrases that take turns. The phrases are
 * decoration, so a screen reader gets one steady `label` instead of every change. Show it only
 * while the wait lasts. */
const props = withDefaults(
  defineProps<{ phrases: readonly string[]; label?: string; every?: number }>(),
  { label: "Working on it", every: 2500 },
);

const index = ref(0);
let timer: ReturnType<typeof setInterval> | undefined;

onMounted(() => {
  timer = setInterval(() => (index.value = (index.value + 1) % props.phrases.length), props.every);
});
onBeforeUnmount(() => clearInterval(timer));
</script>

<template>
  <div class="thinking-status">
    <slot />
    <span class="phrase" aria-hidden="true">
      <Transition name="phrase" mode="out-in">
        <span :key="index">{{ phrases[index] }} …</span>
      </Transition>
    </span>
    <span class="label">{{ label }}</span>
  </div>
</template>

<style scoped>
.thinking-status {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.phrase {
  min-width: 0;
  overflow: hidden;
  color: var(--muted);
  white-space: nowrap;
  text-overflow: ellipsis;
}
.phrase > span {
  display: inline-block;
}
.label {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
.phrase-enter-active,
.phrase-leave-active {
  transition: opacity 0.25s ease, transform 0.25s ease;
}
.phrase-enter-from {
  opacity: 0;
  transform: translateY(6px);
}
.phrase-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}
</style>

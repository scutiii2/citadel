<script setup lang="ts">
// A non-modal drawer inside the nearest positioned ancestor (the content panel), sliding in from the right.
// The owner closes it on Escape or an outside press; the scrim and the X ask it to.
import { nextTick, ref, useId, watch } from "vue";

const props = defineProps<{ open: boolean; title: string }>();
const emit = defineEmits<{ close: [] }>();
const titleId = useId();
const closeButton = ref<HTMLButtonElement | null>(null);

watch(() => props.open, async (open) => {
  if (!open) return;
  await nextTick();
  closeButton.value?.focus({ preventScroll: true });
});
</script>

<template>
  <Transition name="panel-drawer">
    <div v-if="open" class="panel-drawer">
      <div class="scrim" aria-hidden="true" @click="emit('close')" />
      <section class="sheet" :aria-labelledby="titleId">
        <header>
          <h2 :id="titleId">{{ title }}</h2>
          <button ref="closeButton" type="button" class="close" :aria-label="`Close ${title}`" @click="emit('close')">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M6 18 18 6" /></svg>
          </button>
        </header>
        <div class="body"><slot /></div>
      </section>
    </div>
  </Transition>
</template>

<style scoped>
.panel-drawer { position: absolute; inset: 0; z-index: 40; text-align: start; white-space: normal; }
.scrim { position: absolute; inset: 0; background: rgb(0 0 0 / 40%); }
.sheet {
  position: absolute; inset: 0 0 0 auto; display: flex; flex-direction: column; box-sizing: border-box; width: 384px; max-width: 92%;
  border-left: 1px solid var(--border); border-radius: var(--radius-lg) 0 0 var(--radius-lg); background: var(--surface); color: var(--text);
}
header { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin: 0 16px; padding: 12px 0; border-bottom: 1px solid var(--border); }
h2 { margin: 0; font-size: 1rem; }
.close {
  display: grid; place-items: center; flex: none; width: 40px; height: 40px; margin-inline-end: -8px; padding: 0; border: none;
  border-radius: var(--radius-md); background: transparent; color: var(--muted); cursor: pointer;
}
.close:hover { background: var(--bg); color: var(--text); }
.close:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.close svg { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; }
.body { flex: 1; min-height: 0; padding: 16px; overflow: auto; scrollbar-gutter: stable; overscroll-behavior: contain; }
.panel-drawer-enter-active, .panel-drawer-leave-active { transition: opacity 0.3s; }
.panel-drawer-enter-active .sheet, .panel-drawer-leave-active .sheet { transition: transform 0.3s cubic-bezier(0.2, 0.8, 0.2, 1); }
.panel-drawer-enter-from, .panel-drawer-leave-to { opacity: 0; }
.panel-drawer-enter-from .sheet, .panel-drawer-leave-to .sheet { transform: translateX(100%); }
</style>

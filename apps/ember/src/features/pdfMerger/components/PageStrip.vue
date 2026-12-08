<script setup lang="ts">
// Every output page in order. Press a page to read it, hold it to move it, lock it to keep its place.
import { computed, shallowRef } from "vue";
import { useReorder } from "../../../composables/useReorder";
import { plural } from "../../../utils/format";
import type { PageItem } from "../lib/segments";
import { useFilesStore } from "../stores/files";
import { usePlanStore } from "../stores/plan";
import PageThumb from "./PageThumb.vue";
import PagePreview from "./PagePreview.vue";
import { useHoldReorder } from "@citadel/ui";
import "@citadel/ui/holdReorder.css";

const files = useFilesStore();
const plan = usePlanStore();
const reading = shallowRef<PageItem | null>(null);
const move = (from: number, to: number): void => plan.movePage(from, to);
const read = (index: number): void => { reading.value = plan.pages[index] ?? null; };
const { shown, pulling, heldKey, start } = useHoldReorder({ items: () => plan.pages, key: (item) => item.key, move, press: read });
const { onKey } = useReorder({ move, count: () => plan.pages.length, keys: { back: "ArrowLeft", forward: "ArrowRight" } });
const infoById = computed(() => new Map(files.sources.map((s) => [s.info.file_id, s.info])));

function label(fileId: string, page: number): string {
  const info = infoById.value.get(fileId);
  if (!info) return "";
  const name = info.name.replace(/\.[^.]+$/, "");
  return info.kind === "image" ? name : `${name} p${page + 1}`;
}

/** Enter and Space read the page itself, not the lock button inside it. */
function readByKey(index: number, event: KeyboardEvent): void {
  if (event.target !== event.currentTarget) return;
  event.preventDefault();
  read(index);
}
</script>

<template>
  <section v-if="plan.pages.length" class="panel">
    <div class="panel-head">
      <h2>Page order <span class="muted small">{{ plural(plan.pages.length, "page") }}</span></h2>
      <button type="button" class="regen" :disabled="!plan.canRegenerate" title="Follow the source files order. Locked pages stay." @click="plan.regenerate()">
        <svg class="line-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M4 12a8 8 0 0 1 14-5.3L20 9M20 4v5h-5M20 12a8 8 0 0 1-14 5.3L4 15M4 20v-5h5" /></svg>
        Regenerate
      </button>
    </div>
    <p class="page-hint">Press a page to read it. Hold and drag to move it. A locked page keeps its place when you regenerate.</p>
    <TransitionGroup tag="ol" name="hold" class="strip hold-list" :class="{ reordering: heldKey }" aria-label="Pages. Press Alt and an arrow key to move a page.">
      <li
        v-for="(item, index) in shown"
        :key="item.key"
        tabindex="0"
        :class="{ pulling: pulling === index, grabbed: heldKey === item.key, locked: plan.locked.has(item.key) }"
        @pointerdown="start($event, index)"
        @dragstart.prevent
        @contextmenu.prevent
        @keydown="onKey(index, $event)"
        @keydown.enter="readByKey(index, $event)"
        @keydown.space="readByKey(index, $event)"
      >
        <PageThumb :item="item" :kind="infoById.get(item.fileId)?.kind ?? 'pdf'" :label="label(item.fileId, item.page)" />
        <button
          type="button" class="lock" :aria-pressed="plan.locked.has(item.key)" :aria-label="`Lock ${label(item.fileId, item.page)} in place`"
          :title="plan.locked.has(item.key) ? 'Unlock' : 'Lock in place'" @click="plan.toggleLock(item.key)"
        >
          <svg class="line-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
            <path d="M6 11h12v9H6z" />
            <path :d="plan.locked.has(item.key) ? 'M8 11V8a4 4 0 0 1 8 0v3' : 'M8 11V8a4 4 0 0 1 7.5-2'" />
          </svg>
        </button>
      </li>
    </TransitionGroup>
    <PagePreview
      v-if="reading" :key="reading.key" :item="reading" :kind="infoById.get(reading.fileId)?.kind ?? 'pdf'"
      :label="label(reading.fileId, reading.page)" @close="reading = null"
    />
  </section>
</template>

<style scoped>
.strip > li { position: relative; cursor: pointer; }
.lock { position: absolute; top: 8px; right: 8px; display: grid; place-items: center; width: 32px; height: 32px; padding: 0; border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--bg); color: var(--muted); cursor: pointer; }
.lock::after { content: ""; position: absolute; inset: -6px; }
.lock:hover { color: var(--text); }
.lock:active { transform: scale(0.95); }
.lock[aria-pressed="true"] { border-color: var(--accent); background: var(--accent); color: var(--accent-contrast); }
.strip > li.locked :deep(.paper) { border-color: var(--accent); }
.regen { display: inline-flex; align-items: center; gap: 8px; min-height: 32px; padding: 0 16px; border: 1px solid var(--border); border-radius: var(--radius-full); background: transparent; color: var(--text); font: inherit; font-size: 14px; cursor: pointer; }
.regen:hover:not(:disabled) { background: var(--surface); }
@media (max-width: 767px) { .regen { min-height: 44px; } }
</style>

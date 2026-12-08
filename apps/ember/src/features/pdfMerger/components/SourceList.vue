<script setup lang="ts">
// Source files, one compact row each: hold to reorder, type page numbers to filter.
import { ref } from "vue";
import { ConfirmModal, CopyButton, useHoldReorder } from "@citadel/ui";
import "@citadel/ui/holdReorder.css";
import { useReorder } from "../../../composables/useReorder";
import { plural } from "../../../utils/format";
import type { Fit } from "../api/pdfMergerTypes";
import { useFilesStore, type SourceState } from "../stores/files";

const files = useFilesStore();
const move = (from: number, to: number): void => files.moveSource(from, to);
const { shown, pulling, heldKey, start } = useHoldReorder({ items: () => files.sources, key: (s) => s.info.file_id, move });
const { onKey } = useReorder({ move, count: () => files.sources.length, keys: { back: "ArrowUp", forward: "ArrowDown" } });

/** The range being typed; its error waits until the field is left. */
const editing = ref("");
const invalid = (source: SourceState): boolean => !!source.rangeError && editing.value !== source.info.file_id;
const removing = ref<SourceState | null>(null);
const busy = ref(false);
async function confirmRemove(): Promise<void> {
  if (!removing.value || busy.value) return;
  busy.value = true;
  try { await files.remove(removing.value.info.file_id); removing.value = null; } finally { busy.value = false; }
}

function setFit(source: SourceState, event: Event): void {
  files.setFit(source.info.file_id, ((event.target as HTMLSelectElement).value || null) as Fit | null);
}
</script>

<template>
  <section v-if="files.sources.length" class="panel">
    <h2>Source files <span class="muted small">{{ files.sources.length }}</span></h2>
    <p class="page-hint">Hold a file to move it. Type page numbers to keep only those.</p>
    <TransitionGroup tag="ol" name="hold" class="files hold-list" :class="{ reordering: heldKey }" aria-label="Source files. Press Alt and an arrow key to move a file.">
      <li
        v-for="(source, index) in shown"
        :key="source.info.file_id"
        tabindex="0"
        :class="{ pulling: pulling === index, grabbed: heldKey === source.info.file_id }"
        @pointerdown="start($event, index)"
        @contextmenu.prevent
        @keydown="onKey(index, $event)"
      >
        <div class="line">
          <svg class="line-icon grip" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01" /></svg>
          <span class="name" :title="source.info.name">{{ source.info.name }}</span>
          <button type="button" class="mini" :aria-label="`Rotate ${source.info.name}`" :title="`Rotate (now ${source.rotate}°)`" @click="files.rotate(source.info.file_id)">
            <svg class="line-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.3-5.7M20 4v5h-5" /></svg>
          </button>
          <CopyButton :text="source.info.file_id" label="Copy file ID for chat" />
          <button type="button" class="mini remove" :aria-label="`Remove ${source.info.name}`" title="Remove file" @click="removing = source">
            <svg class="line-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5" /></svg>
          </button>
        </div>
        <div class="line filter">
          <input
            v-if="source.info.kind === 'pdf'" class="pages-field" :value="source.range" placeholder="all"
            :aria-label="`Pages to keep from ${source.info.name}`" :aria-invalid="invalid(source)"
            :aria-describedby="invalid(source) ? `range-error-${source.info.file_id}` : undefined"
            @focus="editing = source.info.file_id" @blur="editing = ''"
            @input="files.setRange(source.info.file_id, ($event.target as HTMLInputElement).value)"
          />
          <select v-else class="pages-field" :value="source.fit ?? ''" :aria-label="`Image fit for ${source.info.name}`" @change="setFit(source, $event)">
            <option value="">Default fit</option>
            <option value="fit">Fit page</option>
            <option value="fill">Fill page</option>
            <option value="original">Original size</option>
          </select>
          <span class="muted small">{{ source.info.kind === "pdf" ? `${source.pages.length} of ${plural(source.info.pages, "page")}` : "image" }}<template v-if="source.rotate"> · {{ source.rotate }}°</template></span>
        </div>
        <p v-if="invalid(source)" :id="`range-error-${source.info.file_id}`" class="error small" role="alert">{{ source.rangeError }}</p>
      </li>
    </TransitionGroup>
    <Teleport to="body"><ConfirmModal :open="removing !== null" title="Remove source file?" :message="`Remove ${removing?.info.name ?? 'this file'} from your files and merge plan?`" confirm-label="Remove" danger :busy="busy" @close="!busy && (removing = null)" @confirm="confirmRemove" /></Teleport>
  </section>
</template>

<style scoped>
.files { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.files > li { min-width: 0; padding: 8px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--bg); cursor: grab; }
.line { display: flex; align-items: center; gap: 4px; min-width: 0; }
.grip { flex: none; color: var(--muted); }
.name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; }
.mini { display: grid; place-items: center; flex: none; width: 32px; height: 32px; padding: 0; border: 0; border-radius: var(--radius-full); background: transparent; color: var(--muted); cursor: pointer; }
.mini:hover { background: var(--surface); color: var(--text); }
.mini.remove:hover { color: var(--danger); }
.mini:active { transform: scale(0.95); }
.filter { gap: 8px; margin-top: 4px; }
.pages-field { flex: 0 1 128px; min-width: 0; height: 32px; padding: 0 8px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface); color: var(--text); font: inherit; font-size: 14px; }
.pages-field[aria-invalid="true"] { border-color: var(--danger); }
.error { margin: 4px 0 0; color: var(--danger); font-size: 12px; }
@media (max-width: 767px) { .mini { width: 44px; height: 44px; } .pages-field { height: 44px; font-size: 16px; } }
</style>

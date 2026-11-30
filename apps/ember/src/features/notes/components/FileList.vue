<script setup lang="ts">
import { SelectableCard } from "@citadel/ui";
import { computed } from "vue";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import { formatUtc } from "../../../utils/time";
import type { BrainFileRow, SearchHit } from "../api/BrainClient";

const props = defineProps<{
  rows: (BrainFileRow | SearchHit)[];
  pinned: ReadonlySet<string>;
  isSearch: boolean;
  searchBusy: boolean;
  searchError: string;
}>();

defineEmits<{ select: [id: string]; pin: [id: string]; clearSearch: [] }>();

const groups = computed(() => [
  { title: "Pinned", rows: props.rows.filter((row) => props.pinned.has(row.id)) },
  { title: "Other notes", rows: props.rows.filter((row) => !props.pinned.has(row.id)) },
].filter((group) => group.rows.length));
</script>

<template>
  <div class="file-board">
    <span v-if="isSearch" class="sr-only">Search results</span>
    <p v-if="searchBusy" class="muted search-message" role="status">Searching …</p>
    <p v-if="searchError" class="error search-message" role="alert">{{ searchError }}</p>
    <StateMessage v-if="!groups.length && !searchBusy && !searchError" kind="empty" :title="isSearch ? 'No files match your search.' : 'No files here yet.'">
      <template v-if="isSearch" #action>
        <button type="button" class="pill-btn ghost" @click="$emit('clearSearch')">Clear search</button>
      </template>
    </StateMessage>
    <section v-for="group in groups" :key="group.title" class="file-group" :aria-label="group.title">
      <h3>{{ group.title }}</h3>
      <ul class="file-grid" aria-label="Files">
        <li v-for="row in group.rows" :key="row.id" :class="row.folder && 'tone-' + row.folder.charCodeAt(0) % 3">
          <SelectableCard :data-file-id="row.id" :aria-label="'Open ' + row.title" @click="$emit('select', row.id)">
            <strong class="file-title">{{ row.title }}</strong>
            <span v-if="('snippet' in row && row.snippet) || row.preview" class="excerpt">{{ ('snippet' in row && row.snippet) || row.preview }}</span>
            <span v-if="row.folder || row.tags.length || row.source !== 'manual' || row.agent_editable || row.edited" class="labels">
              <span v-if="row.folder" class="status-badge folder">{{ row.folder }}</span>
              <span v-for="tag in row.tags" :key="tag" class="status-badge">{{ tag }}</span>
              <span v-if="row.source === 'automatic'" class="status-badge agent-mark">
                <svg class="line-icon" viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M8 2l6.5 11.5h-13zM8 6.5v3M8 11.5v.5" /></svg>Agent file
              </span>
              <span v-else-if="row.source === 'shared'" class="status-badge">Shared by {{ row.shared_from || "another account" }}</span>
              <span v-if="row.agent_editable && row.source !== 'automatic'" class="status-badge">Agents can edit</span>
              <span v-if="row.edited" class="status-badge">Edited</span>
            </span>
            <span class="muted file-date">{{ formatUtc(row.updated_at) }}</span>
            <template #actions>
              <button :id="'note-pin-' + row.id" type="button" class="admin-icon pin" :aria-label="'Pin ' + row.title"
                :aria-pressed="pinned.has(row.id)" :title="pinned.has(row.id) ? 'Unpin note' : 'Pin note'" @click="$emit('pin', row.id)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m15 3 6 6-3 1-4 5v3l-2 1-7-7 1-2h3l5-4zM8 16l-5 5" /></svg>
              </button>
            </template>
          </SelectableCard>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.file-board { max-width: 1120px; margin-inline: auto; }
.file-group + .file-group { margin-top: 24px; }
.file-group h3 { margin: 0 0 10px 2px; color: var(--muted); font-size: .85em; }
.file-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 216px), 1fr)); align-items: start; gap: 12px; padding: 0; margin: 0; list-style: none; }
.file-grid li { min-width: 0; }
.tone-0 { --card-background: color-mix(in srgb, var(--accent) 7%, var(--bg)); }
.tone-1 { --card-background: color-mix(in srgb, var(--context-agents) 8%, var(--bg)); }
.tone-2 { --card-background: color-mix(in srgb, var(--context-builtin-tools) 8%, var(--bg)); }
.file-title { padding-inline-end: 37px; font-weight: 650; }
.excerpt { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 4; line-clamp: 4; overflow: clip; font-size: .87em; white-space: pre-line; }
.labels { display: flex; flex-wrap: wrap; gap: 5px; }
.labels .status-badge { max-width: 100%; background: var(--bg); }
.labels .folder { color: var(--text); }
.agent-mark { display: inline-flex; align-items: center; gap: 4px; }
.agent-mark svg { flex: none; color: var(--warning); }
.file-date, .search-message { font-size: .8em; }
.search-message { margin: 0 0 12px; }
.pin[aria-pressed="true"] { color: var(--accent); }
.pin[aria-pressed="true"] svg { fill: color-mix(in srgb, currentColor 20%, transparent); }
@media (max-width: 767px) {
  .file-grid { grid-template-columns: repeat(auto-fill, minmax(min(100%, 142px), 1fr)); gap: 9px; }
  .file-title { margin-top: 32px; padding-inline-end: 0; }
}
</style>

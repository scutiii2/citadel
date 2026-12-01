<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { splitAttachments } from "../../../utils/content/attachments";
import { plural } from "../../../utils/format";
import type { QueuedMessage } from "../stores/messageQueue";

// The messages waiting above the message box. canEdit: the box is empty, so a message can go back into it.
const props = defineProps<{ items: QueuedMessage[]; paused: boolean; busy: boolean; canEdit: boolean }>();
const emit = defineEmits<{ edit: [item: QueuedMessage]; remove: [id: number]; sendNow: [] }>();

const rows = computed(() => props.items.map((item) => {
  const { text, attachments } = splitAttachments(item.question);
  return { item, text, files: attachments.length };
}));
const list = ref<HTMLOListElement | null>(null);

/** Focus moves to the row that took the removed one's place. */
async function remove(id: number, index: number): Promise<void> {
  emit("remove", id);
  await nextTick();
  const buttons = list.value?.querySelectorAll<HTMLButtonElement>("button.remove");
  buttons?.[Math.min(index, buttons.length - 1)]?.focus();
}
</script>

<template>
  <section class="queued" aria-label="Queued messages">
    <div class="head">
      <p role="status">{{ plural(items.length, "message") }} queued{{ paused ? " · paused" : "" }}</p>
      <button v-if="paused" type="button" class="pill-btn ghost send-now"
        :title="busy ? 'Sends after the current answer' : 'Send the oldest queued message'" @click="emit('sendNow')">
        {{ busy ? "Resume" : "Send now" }}
      </button>
    </div>
    <ol ref="list">
      <li v-for="(row, index) in rows" :key="row.item.id">
        <span class="text" :title="row.text">{{ row.text }}</span>
        <small v-if="row.files">{{ plural(row.files, "file") }}</small>
        <button type="button" class="pill-btn ghost edit" :disabled="!canEdit"
          :title="canEdit ? 'Move back to the message box' : 'Clear the message box to edit this message'"
          :aria-label="`Edit queued message ${index + 1}`" @click="emit('edit', row.item)">Edit</button>
        <button type="button" class="pill-btn ghost remove" :aria-label="`Remove queued message ${index + 1}`"
          @click="remove(row.item.id, index)">Remove</button>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.queued {
  margin-bottom: 6px;
  padding: 6px 8px 6px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--surface);
  font-size: 0.85em;
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.head p {
  margin: 0;
  color: var(--muted);
}
ol {
  max-height: min(180px, 25dvh);
  margin: 0;
  padding: 0;
  overflow-y: auto; scrollbar-gutter: stable;
  list-style: none;
}
li {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 3px 0;
}
.text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
small {
  flex: none;
  color: var(--muted);
}
.pill-btn {
  flex: none;
  padding: 2px 10px;
}
@media (max-width: 767px) {
  .pill-btn { min-width: 44px; min-height: 44px; }
}
</style>

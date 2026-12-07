<script setup lang="ts">
import { computed, nextTick, ref, useId, watch } from "vue";
import MarkdownContent from "../../../components/content/MarkdownContent.vue";
import { joinNote, splitNote, type NoteItemKind } from "../noteContent";
import CharacterCount from "../../../components/ui/status/CharacterCount.vue";
import TagInput from "../../../components/ui/forms/TagInput.vue";
import { ToggleSwitch } from "@citadel/ui";
import { shortDate } from "../../../utils/time";
import { growOnResize, growToContent } from "../../../utils/browser/autoGrow";
import { FILE_TAG_MAX, FILE_TAGS_MAX, FILE_TITLE_MAX, normalizeTag, type BrainFile } from "../api/BrainClient";

/** Displays the saved note or edits the draft owned by the Notes page. */
const props = defineProps<{
  /** The saved file's details; null for a file not saved yet. */
  file: Pick<BrainFile, "source" | "last_editor" | "warning" | "shared_from"> | null;
  updatedAt?: string;
  reading?: boolean;
  /** Tags the account already uses, most used first. */
  knownTags: { tag: string; count: number }[];
  /** The live limit for one file's text. */
  maxChars: number;
  disabled: boolean;
}>();

const title = defineModel<string>("title", { required: true });
const body = defineModel<string>("body", { required: true });
const tags = defineModel<string[]>("tags", { required: true });
const tagText = defineModel<string>("tagText", { required: true });
const agentEditable = defineModel<boolean>("agentEditable", { required: true });

const uid = useId();
const titleField = ref<HTMLInputElement | null>(null);
const bodyField = ref<HTMLTextAreaElement | null>(null);
const tagField = ref<InstanceType<typeof TagInput> | null>(null);

// Grow the text within the editor scroller, including after a viewport resize.
watch([body, bodyField], async () => {
  await nextTick();
  if (bodyField.value) growToContent(bodyField.value);
});
growOnResize(bodyField);

const preview = ref(false);
const content = computed(() => splitNote(body.value));
const text = computed({
  get: () => content.value.text,
  set: (value: string) => { body.value = joinNote({ ...content.value, text: value }); },
});
const canAddItem = computed(() => joinNote({ ...content.value, checklist: [...content.value.checklist, { text: "", checked: false }] }).length <= props.maxChars);
const itemKinds = [
  { key: "checklist", label: "Checklist", add: "Checklist item", type: "checkbox" },
  { key: "choices", label: "Choose one", add: "Choice", type: "radio" },
] as const;

async function format(before: string, after = ""): Promise<void> {
  const field = bodyField.value;
  if (!field) return;
  const { selectionStart: start, selectionEnd: end } = field;
  const prefix = before === "- " && start > 0 && text.value[start - 1] !== "\n" ? "\n" + before : before;
  const next = text.value.slice(0, start) + prefix + text.value.slice(start, end) + after + text.value.slice(end);
  if (body.value.length + next.length - text.value.length > props.maxChars) return;
  text.value = next;
  await nextTick();
  field.focus();
  field.setSelectionRange(start + prefix.length, end + prefix.length);
}

function editItems(kind: NoteItemKind, index: number, change: "add" | "remove" | "check" | "text", value = ""): void {
  const note = splitNote(body.value);
  const items = note[kind];
  const item = items[index];
  if (change === "add") items.push({ text: "", checked: false });
  else if (change === "remove") items.splice(index, 1);
  else if (item && change === "text") item.text = value;
  else if (item && kind === "checklist") item.checked = !item.checked;
  else if (item) items.forEach((choice, i) => { choice.checked = i === index; });
  body.value = joinNote(note);
}

function textChanged(event: Event, kind: NoteItemKind, index: number): void {
  editItems(kind, index, "text", (event.target as HTMLInputElement).value);
}
const agentHint = computed(() => (props.file?.source === "automatic" || agentEditable.value ? "Agents can edit" : "Agents can read"));

defineExpose({
  /** A tag still in the box is part of the file: add it before saving. */
  commitTags: () => tagField.value?.commit(),
  focusTitle: () => titleField.value?.focus(),
});
</script>

<template>
  <div class="file-editor">
    <p v-if="file?.source === 'automatic'" class="notice warn" role="note" data-test="agent-warning">
      <svg class="line-icon" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M8 2l6.5 11.5h-13zM8 6.5v3M8 11.5v.5" /></svg>
      {{ file.warning || "Written by an agent. Editing it may break the agent that uses it." }}
    </p>
    <p v-else-if="file?.source === 'shared'" class="notice" role="note" data-test="shared-note">
      {{ file.shared_from ? `Shared by ${file.shared_from}.` : "Shared with you." }} This is your own copy; you can edit it.
    </p>
    <p v-else-if="file?.last_editor === 'agent'" class="notice" role="note">
      An agent last changed this file. Saving your own changes removes this mark.
    </p>
    <template v-if="reading">
      <div class="reader-heading">
        <h2 class="record-document-title">{{ title }}</h2>
        <p v-if="updatedAt" class="muted">Edited {{ shortDate(updatedAt) }}</p>
      </div>
      <MarkdownContent v-if="text" class="reader-text" :text="text" />
      <template v-for="group in itemKinds" :key="group.key">
        <ul v-if="content[group.key].length" class="reader-items" :aria-label="group.label">
          <li v-for="(item, index) in content[group.key]" :key="index">
            <span class="reader-mark" :class="[group.key, { checked: item.checked }]" aria-hidden="true">{{ item.checked ? (group.key === 'checklist' ? '✓' : '•') : '' }}</span>
            <span><span class="sr-only">{{ item.checked ? (group.key === 'checklist' ? 'Completed: ' : 'Selected: ') : (group.key === 'checklist' ? 'Incomplete: ' : 'Unselected: ') }}</span>{{ item.text }}</span>
          </li>
        </ul>
      </template>
      <div class="reader-meta">
        <span v-for="tag in tags" :key="tag" class="status-badge">{{ tag }}</span>
        <span class="muted">{{ agentHint }}</span>
      </div>
    </template>
    <template v-else>
      <label class="title-field">
        <span class="sr-only">Title</span>
        <input ref="titleField" v-model="title" type="text" class="record-document-title" :maxlength="FILE_TITLE_MAX" aria-label="Title" :aria-describedby="`${uid}-title-count`" placeholder="Untitled note" :autofocus="!file" :disabled="disabled" />
        <CharacterCount :id="`${uid}-title-count`" class="count" :class="{ 'sr-only': title.length < FILE_TITLE_MAX * .9 }" :length="title.length" :max="FILE_TITLE_MAX" />
      </label>
      <div class="body-field">
        <div class="format-tools formatting" role="group" aria-label="Text formatting">
          <button type="button" class="admin-icon" aria-label="Bold" title="Bold" :disabled="disabled || preview" @click="format('**', '**')"><strong>B</strong></button>
          <button type="button" class="admin-icon" aria-label="Italic" title="Italic" :disabled="disabled || preview" @click="format('*', '*')"><em>I</em></button>
          <button type="button" class="admin-icon" aria-label="Bulleted list" title="Bulleted list" :disabled="disabled || preview" @click="format('- ')">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01" /></svg>
          </button>
          <button type="button" class="chip editor-action preview-toggle" :aria-pressed="preview" @click="preview = !preview">Preview</button>
        </div>
        <div class="editor-content">
          <MarkdownContent v-if="preview && text" class="text-preview" :text="text" />
          <p v-else-if="preview" class="muted text-preview">Add text to see the formatted preview.</p>
          <textarea v-else ref="bodyField" v-model="text" rows="4" placeholder="Write a note…" :maxlength="Math.max(0, maxChars - (body.length - text.length))" aria-label="File text" :aria-describedby="`${uid}-body-count`" :disabled="disabled" />
          <CharacterCount :id="`${uid}-body-count`" class="count" :class="{ 'sr-only': body.length < maxChars * .9 }" :length="body.length" :max="maxChars" />
          <template v-for="group in itemKinds" :key="group.key">
            <fieldset v-if="content[group.key].length" class="note-items" :disabled="disabled">
              <legend>{{ group.label }}</legend>
              <div v-for="(item, index) in content[group.key]" :key="index" class="note-item">
                <label class="item-check">
                  <input :type="group.type" :name="uid + group.key" :checked="item.checked"
                    :aria-label="item.text || group.add + ' ' + (index + 1)" @change="editItems(group.key, index, 'check')" />
                </label>
                <input type="text" :aria-label="group.add + ' ' + (index + 1)" :value="item.text"
                  :maxlength="Math.max(item.text.length, maxChars - body.length + item.text.length)" @input="textChanged($event, group.key, index)" />
                <button type="button" class="admin-icon" :aria-label="'Remove ' + group.add.toLowerCase() + ' ' + (index + 1)"
                  @click="editItems(group.key, index, 'remove')">×</button>
              </div>
            </fieldset>
          </template>
        </div>
        <div class="format-tools insert-tools">
          <button type="button" class="chip editor-action" :disabled="disabled || !canAddItem" @click="editItems('checklist', 0, 'add')">
            {{ content.checklist.length ? '+ Checklist item' : '+ Checklist' }}
          </button>
          <button type="button" class="chip editor-action" :disabled="disabled || !canAddItem" @click="editItems('choices', 0, 'add')">
            {{ content.choices.length ? '+ Choice' : '+ Single choice' }}
          </button>
        </div>
      </div>
      <div class="tools">
        <details class="tag-tools">
          <summary>
            <span class="setting-label">
              <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 13l-7 7L3 10V3h7l10 10zM7.5 7.5h.01" /></svg>
              Tags
            </span>
            <span class="summary-hint">{{ tags.join(", ") || "Add tags" }}</span>
            <span class="setting-chevron" aria-hidden="true">›</span>
          </summary>
          <div class="field">
            <TagInput ref="tagField" v-model="tags" v-model:text="tagText" :known="knownTags" :normalize="normalizeTag" :max="FILE_TAGS_MAX" :max-length="FILE_TAG_MAX" :disabled="disabled" />
          </div>
        </details>
        <details class="agent-tools">
          <summary>
            <span class="setting-label">
              <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-4m-3-12a4 4 0 0 1 0 8m-3-4a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z" /></svg>
              Agent access
            </span>
            <span class="summary-hint">{{ agentHint }}</span>
            <span class="setting-chevron" aria-hidden="true">›</span>
          </summary>
          <div class="field">
            <p class="muted hint">Agents can read every file here. Do not store passwords, keys or other private data.</p>
            <p v-if="file?.source === 'automatic'" class="muted hint">An agent wrote this file, so agents can edit it.</p>
            <ToggleSwitch v-else-if="file" :checked="agentEditable" :disabled="disabled" @change="agentEditable = ($event.target as HTMLInputElement).checked">
              Let agents edit this file
            </ToggleSwitch>
          </div>
        </details>
      </div>
    </template>
  </div>
</template>

<style scoped>
.file-editor { display: flex; flex-direction: column; min-width: 0; gap: 16px; padding-block: 12px 0; }
.title-field, .body-field { display: flex; flex-direction: column; min-width: 0; gap: 10px; }
.title-field input { width: 100%; padding: 0; border: 0; border-radius: var(--radius-sm); background: transparent; }
.reader-heading p { margin: 6px 0 0; font-size: .85em; }
.reader-text { overflow-wrap: anywhere; }
.reader-items { display: grid; gap: 10px; padding: 0; margin: 0; list-style: none; }
.reader-items li { display: flex; align-items: baseline; gap: 10px; overflow-wrap: anywhere; }
.reader-mark { display: inline-grid; place-items: center; flex: none; inline-size: 1.1rem; block-size: 1.1rem; border: 1px solid var(--muted); border-radius: var(--radius-sm); line-height: 1; }
.reader-mark.choices { border-radius: var(--radius-full); }
.reader-mark.checked { color: var(--accent-contrast); border-color: var(--accent); background: var(--accent); }
.reader-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding-block-start: 12px; border-top: 1px solid var(--border); font-size: .85em; overflow-wrap: anywhere; }
.body-field { gap: 0; border: 1px solid var(--border); border-radius: var(--radius-lg); }
.editor-content { display: grid; align-content: start; gap: 8px; min-width: 0; min-height: 164px; padding: 12px; }
.body-field textarea { display: block; width: 100%; min-height: 96px; padding: 0; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text); font: inherit; font-size: max(1em, 16px); line-height: 1.6; resize: none; overflow: hidden; }
.body-field:has(textarea:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; }
.body-field textarea:focus-visible { outline: none; }
.count { align-self: flex-end; }
.editor-content .count { justify-self: end; }
.notice { display: flex; align-items: flex-start; gap: 8px; margin: 0; padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius-md); font-size: .85em; }
.notice.warn { border-color: var(--warning); background: color-mix(in srgb, var(--warning) 12%, var(--bg)); }
.notice.warn .line-icon { flex-shrink: 0; margin-top: 2px; color: var(--warning); }
.tools { border: 1px solid var(--border); border-radius: var(--radius-lg); }
.tools > details + details { border-top: 1px solid var(--border); }
summary { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 8px; min-height: 44px; padding: 8px 12px; cursor: pointer; list-style: none; }
summary::-webkit-details-marker { display: none; }
.setting-label { display: inline-flex; align-items: center; gap: 8px; }
.setting-label svg { width: 15px; height: 15px; }
.setting-chevron, .summary-hint { color: var(--muted); }
.summary-hint { font-size: .9em; text-align: end; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tools details[open] .setting-chevron { transform: rotate(90deg); }
.tools details[open] > summary { color: var(--accent); }
.field { display: flex; flex-direction: column; gap: 12px; padding: 0 12px 12px; }
.format-tools { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; padding: 4px 8px; }
.formatting { border-bottom: 1px solid var(--border); }
.insert-tools { border-top: 1px solid var(--border); }
.format-tools .editor-action { border-color: transparent; background: transparent; }
.format-tools button:hover:not(:disabled), .format-tools button[aria-pressed="true"] { background: var(--surface); }
.preview-toggle { margin-inline-start: auto; }
.text-preview { min-height: 96px; margin: 0; overflow-wrap: anywhere; }
.note-items { min-width: 0; margin: 0; padding: 0; border: 0; }
.note-items legend { color: var(--muted); font-size: .9em; }
.note-item { display: flex; align-items: center; gap: 8px; margin-block: 4px; }
.note-item input[type="text"] { flex: 1; min-width: 0; padding: 6px; border: 1px solid transparent; border-radius: var(--radius-sm); font-size: max(1em, 16px); }
.note-item input[type="text"]:hover { border-color: var(--border); }
.item-check { display: grid; flex: none; place-items: center; cursor: pointer; }
.item-check input { margin: 0; accent-color: var(--accent); } /* accent-color tints the radios */
.hint { margin: 0; font-size: .85em; }
@media (pointer: coarse), (max-width: 767px) {
  .format-tools button, .note-item button, .item-check { min-width: 44px; min-height: 44px; }
}
</style>

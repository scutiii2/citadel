<script setup lang="ts">
import { nextTick, ref, useId } from "vue";

/** A draft list of short text values: one field each, with Add and Remove. Blank rows stay while editing, so the
 * parent drops them when it saves. Typing or pasting "a, b" into a field makes one row per value. */
const props = defineProps<{
  modelValue: string[];
  label: string;
  addLabel: string;
  /** Shown while the list is empty, to say what an empty list means. */
  emptyText?: string;
  placeholder?: string;
  disabled?: boolean;
}>();
const emit = defineEmits<{ "update:modelValue": [values: string[]] }>();

const heading = useId();
const root = ref<HTMLElement | null>(null);

function change(index: number, removed: number, added: string[]): void {
  const next = [...props.modelValue];
  next.splice(index, removed, ...added);
  emit("update:modelValue", next);
}

/** Focus the field now at `index`, else the last one, else the Add button: focus never falls back to the page. */
async function focusRow(index: number): Promise<void> {
  await nextTick();
  const fields = root.value?.querySelectorAll("input") ?? [];
  const target = fields[Math.min(index, fields.length - 1)] ?? root.value?.querySelector<HTMLButtonElement>(".add");
  target?.focus();
}

function add(index = props.modelValue.length): void {
  if (props.disabled) return;
  change(index, 0, [""]);
  void focusRow(index);
}

function remove(index: number): void {
  if (props.disabled) return;
  change(index, 1, []);
  void focusRow(index);
}

function edit(index: number, event: Event): void {
  change(index, 1, [(event.target as HTMLInputElement).value]);
}

function split(index: number, event: Event): void {
  const value = (event.target as HTMLInputElement).value;
  if (value.includes(",")) change(index, 1, value.split(",").map((part) => part.trim()).filter(Boolean));
}
</script>

<template>
  <div ref="root" class="list-input" role="group" :aria-labelledby="heading">
    <span :id="heading" class="heading">{{ label }}</span>
    <p v-if="!modelValue.length && emptyText" class="empty">{{ emptyText }}</p>
    <ul v-if="modelValue.length">
      <li v-for="(value, index) in modelValue" :key="index">
        <!-- Enter adds the next row instead of submitting the surrounding form. -->
        <input :value="value" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" :aria-label="`${label} ${index + 1}`"
          :placeholder="placeholder" :disabled="disabled" @input="edit(index, $event)" @change="split(index, $event)"
          @keydown.enter.prevent="add(index + 1)" />
        <button type="button" class="remove" title="Remove" :aria-label="`Remove ${value || 'empty entry'} from ${label}`" :disabled="disabled" @click="remove(index)">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
        </button>
      </li>
    </ul>
    <button type="button" class="add" :disabled="disabled" @click="add()">＋ {{ addLabel }}</button>
  </div>
</template>

<style scoped>
.list-input { display: grid; gap: 6px; min-width: 0; font-size: 0.9em; }
.heading, .empty { color: var(--muted); }
.empty { margin: 0; font-size: 0.9em; }
ul { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; }
li { display: flex; align-items: center; gap: 6px; }
input { flex: 1; width: 100%; min-width: 0; box-sizing: border-box; padding: 6px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); font: inherit; font-family: var(--mono); }
button { font: inherit; cursor: pointer; background: transparent; }
button:disabled, input:disabled { opacity: 0.5; cursor: default; }
.remove { display: grid; place-items: center; flex-shrink: 0; width: 32px; height: 32px; padding: 0; border: 1px solid var(--danger); border-radius: var(--radius-md); color: var(--danger); }
.add { justify-self: start; padding: 4px 12px; border: 1px solid var(--border); border-radius: var(--radius-full); color: var(--text); font-size: 0.95em; }
svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; }
:is(button, input):focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
@media (pointer: coarse) { .remove { width: 44px; height: 44px; } }
</style>

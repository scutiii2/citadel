<script setup lang="ts">
import { useId } from "vue";

defineOptions({ inheritAttrs: false });
defineProps<{ label: string; id?: string; disabled?: boolean }>();
const model = defineModel<string>({ default: "" });
const inputId = useId();
// Two-way so a page can ask for a repeat password only while the text is hidden.
const visible = defineModel<boolean>("visible", { default: false });
</script>

<template>
  <div class="password-field">
    <div v-if="$slots.help" class="label-row"><label :for="id ?? inputId">{{ label }}</label><slot name="help" /></div>
    <label v-else :for="id ?? inputId">{{ label }}</label>
    <div class="password-control">
      <input v-bind="$attrs" :id="id ?? inputId" v-model="model" :type="visible ? 'text' : 'password'" :disabled="disabled" />
      <button
        type="button"
        aria-label="Show password"
        :title="visible ? 'Hide password' : 'Show password'"
        :aria-pressed="visible"
        :aria-controls="id ?? inputId"
        :disabled="disabled"
        @mousedown.prevent
        @click="visible = !visible"
      >
        <!-- The eye shows what a press does: open to show the text, struck through to hide it. -->
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z" />
          <path v-if="visible" d="M4 4l16 16" />
        </svg>
      </button>
    </div>
  </div>
</template>

<style scoped>
.password-field { display: grid; gap: 4px; min-width: 0; }
.label-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 28px; }
.label-row :slotted(.admin-icon) { min-width: 28px; min-height: 28px; width: 28px; height: 28px; }
.password-field label { font-size: 0.9em; font-weight: 600; }
.password-control { position: relative; min-width: 0; }
.password-field .password-control input {
  width: 100%;
  min-width: 0;
  min-height: 44px;
  padding: 8px 48px 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  font-weight: normal;
  color: var(--text);
  background: var(--bg);
}
.password-field .password-control input:focus-visible {
  outline: 2px solid var(--accent); outline-offset: 2px;
}
.password-control button {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  display: grid;
  place-items: center;
  width: 44px;
  padding: 0;
  border: none;
  border-radius: var(--radius-md);
  color: var(--muted);
  background: transparent;
  cursor: pointer;
}
.password-control svg { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.password-control button:hover:not(:disabled) { color: var(--accent); }
.password-control button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.password-control button:disabled { opacity: 0.5; cursor: default; }
</style>

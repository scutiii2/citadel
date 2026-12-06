<script setup lang="ts">
/** Which files to generate: one switch per format. At least one stays on. */
import { ToggleSwitch } from "@citadel/ui";
import { RESUME_FORMATS, type ResumeFormat } from "./resumeData";

const formats = defineModel<ResumeFormat[]>({ required: true });

function toggle(id: ResumeFormat, on: boolean): void {
  const next = on ? RESUME_FORMATS.map((f) => f.id).filter((f) => f === id || formats.value.includes(f)) : formats.value.filter((f) => f !== id);
  if (next.length) formats.value = next;
}
</script>

<template>
  <fieldset class="r-formats">
    <legend>Files to generate</legend>
    <ToggleSwitch v-for="f in RESUME_FORMATS" :key="f.id" small :checked="formats.includes(f.id)"
                  :disabled="formats.length === 1 && formats.includes(f.id)" :aria-label="f.label"
                  @change="toggle(f.id, ($event.target as HTMLInputElement).checked)">{{ f.label }}</ToggleSwitch>
  </fieldset>
</template>

<style scoped>
.r-formats { display: flex; flex-wrap: wrap; gap: 8px 18px; margin: 0; padding: 0; border: 0; min-width: 0; }
.r-formats legend { padding: 0; margin-bottom: 8px; font-size: .92rem; font-weight: 650; }
</style>

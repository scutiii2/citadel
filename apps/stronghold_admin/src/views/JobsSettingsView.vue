<script setup lang="ts">
import { ActionMessage, PasswordInput } from "@citadel/ui";
import { computed, onMounted, ref } from "vue";
import { jobsSettingsClient } from "../api/JobsSettingsClient";
import SettingsPanel from "../components/admin/SettingsPanel.vue";
import { errorMessage } from "../utils/errors";

/** Stronghold Admin settings for the Jobs page: the JSearch API key (write-only) and the monthly request budget. */
const keySet = ref(false);
const savedLimit = ref(150);
const limit = ref("150");
const used = ref(0);
const key = ref("");
const loading = ref(true);
const busy = ref<"" | "save" | "test">("");
const error = ref("");
const notice = ref("");
const search = ref("");
const panel = ref<InstanceType<typeof SettingsPanel>>();
const dirty = computed(() => key.value.trim() !== "" || Number(limit.value) !== savedLimit.value);

async function run(kind: "" | "save" | "test", work: () => Promise<void>) {
  if (busy.value) return;
  error.value = notice.value = "";
  busy.value = kind;
  try {
    await work();
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    busy.value = "";
  }
}

onMounted(async () => {
  try {
    const settings = await jobsSettingsClient.get();
    keySet.value = settings.key_set;
    savedLimit.value = settings.limit;
    limit.value = String(settings.limit);
    used.value = settings.used;
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    loading.value = false;
  }
});

function save() {
  if (!dirty.value) return;
  void panel.value?.keepFocus(() => run("save", async () => {
    const changes: { key?: string; limit?: number } = {};
    if (key.value.trim() !== "") changes.key = key.value.trim();
    if (Number(limit.value) !== savedLimit.value) changes.limit = Number(limit.value);
    const result = await jobsSettingsClient.save(changes);
    keySet.value = result.key_set;
    savedLimit.value = result.limit;
    limit.value = String(result.limit);
    used.value = result.used;
    key.value = "";
    notice.value = "Saved. Stronghold uses it at once.";
  }));
}

/** Checks the saved key; an unsaved draft is never stored by testing. */
function test() {
  void run("test", async () => {
    const result = await jobsSettingsClient.test();
    if (result.ok) notice.value = `Test OK: ${result.count ?? 0} jobs found.`;
    else error.value = result.message ?? "Test failed.";
  });
}

function discard() {
  key.value = "";
  limit.value = String(savedLimit.value);
  error.value = notice.value = "";
}
</script>

<template>
  <SettingsPanel ref="panel" v-model:search="search" title="Jobs" heading="Jobs settings" label="jobs settings" :dirty="dirty" :saving="busy === 'save'" @save="save" @discard="discard">
    <template #help>
      <p>The JSearch API key is optional. With it, the Jobs page searches Philippine job listings through JSearch. Without it, searches answer "JSearch is not configured". The key is write-only: Stronghold only says whether one is saved.</p>
    </template>
    <p v-if="loading" class="note muted" role="status">Loading…</p>
    <form v-else class="form" data-test="form" @submit.prevent="save">
      <ActionMessage v-if="error" kind="error" :text="error" />
      <p v-if="notice" class="muted" role="status" data-test="notice">{{ notice }}</p>
      <section v-show="panel?.matches('JSearch API key', 'Monthly request budget', 'Used this month')" class="group">
        <PasswordInput v-model="key" label="JSearch API key" autocomplete="off" data-test="jsearch-key" :disabled="!!busy" />
        <p class="status" :class="keySet ? 'ok' : 'muted'" data-test="key-status">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path :d="keySet ? 'm8.5 12.5 2.5 2.5 4.5-5' : 'M8 12h8'" /></svg>
          {{ keySet ? "Key saved" : "No key" }}
        </p>
        <div class="field">
          <label for="budget">Monthly request budget</label>
          <input id="budget" v-model="limit" type="number" min="0" :disabled="busy === 'save'" data-test="budget" />
          <p class="muted">Used this month: {{ used }}</p>
        </div>
        <div class="actions">
          <button type="button" data-test="test-key" :disabled="!!busy || !keySet || dirty" :aria-busy="busy === 'test'" @click="test">Test key</button>
        </div>
      </section>
    </form>
  </SettingsPanel>
</template>

<style scoped>
.note { padding: 12px 16px 0; }
.muted { color: var(--muted); }
.form { display: grid; gap: 12px; padding: 20px 16px; }
.form p { margin: 0; }
.group { display: grid; gap: 12px; }
.field { display: grid; gap: 6px; }
.status { display: flex; align-items: center; gap: 8px; }
.status.ok { color: var(--success); }
.status svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 2; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; }
.actions button { min-height: 36px; padding: 6px 16px; border: 1px solid var(--border); border-radius: var(--radius-full); font: inherit; color: var(--text); background: transparent; cursor: pointer; }
.actions button:disabled { opacity: 0.5; cursor: default; }
.actions button[aria-busy="true"] { cursor: progress; }
input[type=number] { min-height: 44px; width: 140px; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); font: inherit; }
input[type=number]:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>

<script setup lang="ts">
import { ActionMessage, ConfirmModal, PasswordInput } from "@citadel/ui";
import { computed, onMounted, ref } from "vue";
import { watchSettingsClient } from "../api/WatchSettingsClient";
import SettingsPanel from "../components/admin/SettingsPanel.vue";
import { errorMessage } from "../utils/errors";

/** The TMDB API token for the Watched page. Write-only: Stronghold only says whether one is saved. */
const ATTRIBUTION = "This product uses the TMDB API but is not endorsed or certified by TMDB.";

const tokenSet = ref(false);
const token = ref("");
const loading = ref(true);
const busy = ref<"" | "save" | "test" | "remove">("");
const error = ref("");
const notice = ref("");
const search = ref("");
const removing = ref(false);
const panel = ref<InstanceType<typeof SettingsPanel>>();
const dirty = computed(() => token.value.trim() !== "");

async function run(kind: "" | "save" | "test" | "remove", work: () => Promise<void>) {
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
    tokenSet.value = (await watchSettingsClient.get()).token_set;
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    loading.value = false;
  }
});

function save() {
  if (!dirty.value) return;
  void panel.value?.keepFocus(() => run("save", async () => {
    tokenSet.value = (await watchSettingsClient.save(token.value.trim())).token_set;
    token.value = "";
    notice.value = "Saved. Stronghold uses it at once.";
  }));
}

/** Checks the saved token; an unsaved draft is never stored by testing. */
function test() {
  void run("test", async () => {
    const result = await watchSettingsClient.test();
    if (result.ok) notice.value = result.message;
    else error.value = result.message;
  });
}

async function remove() {
  await run("remove", async () => {
    tokenSet.value = (await watchSettingsClient.save("")).token_set;
    notice.value = "Token removed.";
  });
  removing.value = false;
}
</script>

<template>
  <SettingsPanel ref="panel" v-model:search="search" title="Watched" heading="Watched settings" label="watch settings"
    :dirty="dirty" :saving="busy === 'save'" @save="save" @discard="token = ''">
    <template #help>
      <p>The TMDB read access token is optional. With it, the Watched page takes title search, episode lists and recommendations from TMDB. Without it, they come from Cinemeta, which needs no login but is unofficial.</p>
    </template>
    <p v-if="loading" class="note muted" role="status">Loading…</p>
    <form v-else class="form" data-test="form" @submit.prevent="save">
      <ActionMessage v-if="error" kind="error" :text="error" />
      <p v-if="notice" class="muted" role="status" data-test="notice">{{ notice }}</p>
      <section v-show="panel?.matches('TMDB API token')" class="group">
        <PasswordInput v-model="token" label="TMDB API read access token" autocomplete="off" data-test="tmdb-token" :disabled="!!busy" />
        <p class="status" :class="tokenSet ? 'ok' : 'muted'" data-test="token-status">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path :d="tokenSet ? 'm8.5 12.5 2.5 2.5 4.5-5' : 'M8 12h8'" /></svg>
          {{ tokenSet ? "Token saved" : "No token" }}
        </p>
        <div class="actions">
          <button type="button" data-test="test-token" :disabled="!!busy || !tokenSet || dirty" :aria-busy="busy === 'test'" @click="test">Test saved token</button>
          <button type="button" class="danger" data-test="remove-token" :disabled="!!busy || !tokenSet" @click="removing = true">Remove token</button>
        </div>
        <p class="muted">{{ ATTRIBUTION }}</p>
      </section>
    </form>
    <ConfirmModal :open="removing" title="Remove the TMDB token?" message="New searches then use Cinemeta. Titles added from TMDB lose episode lists and suggestions until a token is saved."
      confirm-label="Remove token" danger :busy="busy === 'remove'" @confirm="remove" @close="removing = false" />
  </SettingsPanel>
</template>

<style scoped>
.note { padding: 12px 16px 0; }
.muted { color: var(--muted); }
.form, .group { display: grid; gap: 12px; }
.form { padding: 20px 16px; }
.form p { margin: 0; }
.status { display: flex; align-items: center; gap: 8px; }
.status.ok { color: var(--success); }
.status svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 2; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; }
.actions button { min-height: 36px; padding: 6px 16px; border: 1px solid var(--border); border-radius: var(--radius-full); font: inherit; color: var(--text); background: transparent; cursor: pointer; }
.actions button.danger { border-color: var(--danger); color: var(--danger); }
.actions button:disabled { opacity: 0.5; cursor: default; }
.actions button[aria-busy="true"] { cursor: progress; }
</style>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, useId } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { ConfirmModal, CopyButton, PageLayout, PanelHelp, RangeSlider, RecordDrawer, SelectableCard, ToggleSwitch } from "@citadel/ui";
import "@citadel/ui/infoPage.css";
import { McpServerClient } from "../../api/tools/McpServerClient";
import SearchField from "../../components/ui/lists/SearchField.vue";
import StateMessage from "../../components/ui/status/StateMessage.vue";
import { checked } from "../../utils/browser/dom";
import { errorMessage } from "../../utils/errors";
import { matchesWords } from "../../utils/search";

const groups = [
  { id: "credentials", title: "Passwords & PINs", tools: [
    { id: "password", label: "Password", description: "Create a random string for a sign-in or account.", icon: "M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4", tone: "warm" },
    { id: "passphrase", label: "Passphrase", description: "Use a string of words that’s easier to type.", icon: "M4 5h16M4 10h12M4 15h16M4 20h8", tone: "violet" },
    { id: "pin", label: "PIN", description: "Create a numeric code for a device or keypad.", icon: "M5 6h.01M12 6h.01M19 6h.01M5 12h.01M12 12h.01M19 12h.01M5 18h.01M12 18h.01M19 18h.01", tone: "blue" },
  ] },
  { id: "one-time-codes", title: "One-time codes", tools: [
    { id: "totp-secret", label: "TOTP secret", description: "Create the setup key for an authenticator.", icon: "M12 22s7-3 7-9V5l-7-3-7 3v8c0 6 7 9 7 9zM9 12l2 2 4-4", tone: "blue" },
    { id: "totp", label: "TOTP code", description: "Get a time-based code from an existing secret.", icon: "M12 7v5l3 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z", tone: "violet" },
  ] },
] as const;
type Tool = (typeof groups)[number]["tools"][number];
type Tab = Tool["id"];
type Category = (typeof groups)[number]["id"];
const categories = groups.map(group => group.id);

interface Result {
  value: string;
  detail: string;
  bits: number | null;
  remaining: number | null;
}

const TOOLS: Record<Tab, { tool: string; field: string }> = {
  password: { tool: "tool_gen_generatePassword", field: "password" },
  passphrase: { tool: "tool_gen_generatePassphrase", field: "passphrase" },
  pin: { tool: "tool_gen_generatePin", field: "pin" },
  "totp-secret": { tool: "tool_gen_generateTotpSecret", field: "secret" },
  totp: { tool: "tool_gen_getTotpCode", field: "code" },
};
const FULL_BITS = 128;
const server = new McpServerClient();
const formId = useId();
const options = reactive({
  password: { length: 20, use_upper: true, use_lower: true, use_digits: true, use_symbols: true, exclude_ambiguous: false },
  passphrase: { words: 6, separator: "-", capitalize: false, add_number: false },
  pin: { length: 6 },
  totpSecret: { issuer: "", account: "" },
  totp: { secret: "", digits: 6, period: 30 },
});
const query = ref("");
const search = ref<InstanceType<typeof SearchField>>();
const filtersOpen = ref(false);
const selectedCategories = ref<Category[]>([...categories]);
const hasFilters = computed(() => selectedCategories.value.length !== categories.length);
const shownGroups = computed(() => groups.filter(group => selectedCategories.value.includes(group.id)).map(group => ({
  title: group.title,
  tools: group.tools.filter(tool => matchesWords(query.value, tool.label, tool.description, group.title)),
})).filter(group => group.tools.length));
const selected = ref<Tool>();
const tab = computed(() => selected.value?.id);
const summary = computed(() => ({
  password: `${options.password.length} characters`,
  passphrase: `${options.passphrase.words} words`,
  pin: `${options.pin.length} digits`,
  "totp-secret": "Base32 setup key",
  totp: `${options.totp.digits} digits · ${options.totp.period}-second period`,
}));
const result = ref<Result>();
const busy = ref(false);
const error = ref("");
const revealed = ref(false);
let sequence = 0;
let refreshTimer: ReturnType<typeof setTimeout> | undefined;

const generateLabel = computed(() => {
  if (!selected.value) return "Generate";
  if (tab.value === "totp") return "Generate code";
  const noun = tab.value === "pin" ? "PIN" : tab.value === "totp-secret" ? "TOTP secret" : selected.value.label.toLowerCase();
  return (result.value ? "Regenerate " : "Generate ") + noun;
});
const strength = computed(() => Math.min(FULL_BITS, Math.max(0, Math.round(result.value?.bits ?? 0))));
const characterTypes = computed(() => {
  const settings = options.password;
  return settings.use_upper || settings.use_lower || settings.use_digits || settings.use_symbols;
});
const blocked = computed(() => {
  if (tab.value === "password" && !characterTypes.value) return "Choose at least one kind of character.";
  if (tab.value === "totp" && !options.totp.secret.trim()) return "Enter the secret first.";
  return "";
});
const displayValue = computed(() => {
  const value = result.value?.value ?? "";
  if (!revealed.value) return "•".repeat(Math.min(value.length, 32));
  return tab.value === "totp" ? value.replace(/(\d{3})(?=\d)/g, "$1 ") : value;
});

function clearSearch(): void {
  query.value = "";
  search.value?.$el.querySelector("input")?.focus();
}

function toggleCategory(category: Category): void {
  const selected = selectedCategories.value;
  selectedCategories.value = selected.includes(category)
    ? selected.filter(item => item !== category)
    : [...selected, category];
}

function resetCategories(): void {
  selectedCategories.value = [...categories];
}

function clearSearchAndFilters(): void {
  resetCategories();
  clearSearch();
}

function argsFor(which: Tab): Record<string, unknown> {
  switch (which) {
    case "password": return { ...options.password };
    case "passphrase": return { ...options.passphrase };
    case "pin": return { ...options.pin };
    case "totp-secret": return { ...options.totpSecret };
    case "totp": return { ...options.totp };
  }
}

function generate(): void {
  if (!tab.value || blocked.value || busy.value) return;
  revealed.value = false;
  void run(tab.value, argsFor(tab.value));
}

function stopPending(): void {
  sequence++;
  clearTimeout(refreshTimer);
  refreshTimer = undefined;
}

async function run(which: Tab, args: Record<string, unknown>): Promise<void> {
  stopPending();
  const mine = sequence;
  busy.value = true;
  error.value = "";
  try {
    const { tool, field } = TOOLS[which];
    const outcome = await server.runTool(tool, args);
    if (mine !== sequence) return;
    const data = outcome.structured;
    const value = data?.[field];
    if (outcome.isError || !data || typeof value !== "string") {
      error.value = outcome.text || "The generator returned no value.";
      return;
    }
    const bits = typeof data.entropy_bits === "number" ? data.entropy_bits : null;
    const remaining = typeof data.seconds_remaining === "number" ? data.seconds_remaining : null;
    result.value = { value, detail: typeof data.message === "string" ? data.message : "", bits, remaining };
    if (which === "totp" && remaining !== null) {
      // Refresh with submitted options while edits remain a draft.
      refreshTimer = setTimeout(() => void run(which, args), remaining * 1000 + 250);
    }
  } catch (err) {
    if (mine === sequence) error.value = errorMessage(err);
  } finally {
    if (mine === sequence) busy.value = false;
  }
}

function closeDrawer(): void {
  stopPending();
  selected.value = undefined;
  result.value = undefined;
  revealed.value = false;
  busy.value = false;
  error.value = "";
  options.totp.secret = "";
}

const leaving = ref<"drawer" | "page">();
let resolveLeave: ((leave: boolean) => void) | undefined;

function requestClose(): void {
  if (leaving.value) return;
  if (result.value) leaving.value = "drawer";
  else closeDrawer();
}

function answerLeave(leave: boolean): void {
  if (leave && leaving.value === "drawer") closeDrawer();
  leaving.value = undefined;
  resolveLeave?.(leave);
  resolveLeave = undefined;
}

onBeforeRouteLeave(() => {
  if (!result.value) return true;
  if (leaving.value === "page") resolveLeave?.(false);
  leaving.value = "page";
  return new Promise<boolean>(resolve => { resolveLeave = resolve; });
});

onBeforeUnmount(() => {
  stopPending();
  resolveLeave?.(false);
});
</script>

<template>
  <PageLayout title="Generator" class="generator info-content" wide fill>
    <template #actions>
      <div class="brain-actions">
        <PanelHelp title="Generator">Search or filter generators by category. Generated values clear when you close the tool.</PanelHelp>
        <button type="button" class="admin-icon brain-filter-button" :class="{ 'has-filters': hasFilters }"
          aria-label="Generator category filters" title="Generator category filters"
          :aria-expanded="filtersOpen" aria-controls="generator-filters" @click="filtersOpen = !filtersOpen">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M7 12h10m-7 6h4" /></svg>
        </button>
        <SearchField ref="search" v-model="query" class="board-search" label="Search generators" placeholder="Search…" />
      </div>
    </template>
    <div class="board">
      <div v-show="filtersOpen" id="generator-filters" class="brain-filters" role="group" aria-label="Generator categories">
        <button v-for="group in groups" :key="group.id" type="button" class="chip"
          :aria-pressed="selectedCategories.includes(group.id)" @click="toggleCategory(group.id)">{{ group.title }}</button>
        <button type="button" class="pill-btn ghost" :disabled="!hasFilters" @click="resetCategories">Reset</button>
      </div>
      <div class="board-inner">
        <section v-for="group in shownGroups" :key="group.title" class="tool-group" :aria-label="group.title">
          <h2>{{ group.title }}</h2>
          <ul class="tool-grid">
            <li v-for="tool in group.tools" :key="tool.id" :data-tone="tool.tone">
              <SelectableCard :aria-label="'Open ' + tool.label" @click="selected = tool">
                <svg class="line-icon tool-icon" viewBox="0 0 24 24" aria-hidden="true"><path :d="tool.icon" /></svg>
                <strong>{{ tool.label }}</strong>
                <span class="tool-description">{{ tool.description }}</span>
                <span class="tool-meta">{{ summary[tool.id] }}</span>
              </SelectableCard>
            </li>
          </ul>
        </section>
        <StateMessage v-if="!shownGroups.length" kind="empty" :title="hasFilters ? 'No generators match your filters' : 'No generators match your search'">
          {{ hasFilters ? 'Change the selected categories or clear your filters.' : 'Try a name such as Password or TOTP.' }}
          <template #action>
            <button v-if="hasFilters" type="button" class="pill-btn" @click="clearSearchAndFilters">{{ query.trim() ? 'Clear search and filters' : 'Clear filters' }}</button>
            <button v-else type="button" class="pill-btn" @click="clearSearch">Clear search</button>
          </template>
        </StateMessage>
      </div>
    </div>

    <RecordDrawer :open="!!selected" :title="selected?.label ?? 'Generator'" :note="blocked" @close="requestClose">
      <p class="drawer-intro">{{ selected?.description }}</p>
      <section class="output-card" aria-label="Generated value">
        <h3>Generated value</h3>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <template v-if="result">
          <code class="output-value" :class="{ code: tab === 'totp' }" data-testid="generated-value">{{ displayValue }}</code>
          <div class="output-actions">
            <button type="button" class="pill-btn" :aria-pressed="revealed" aria-label="Reveal generated value" @click="revealed = !revealed">{{ revealed ? "Hide" : "Reveal" }}</button>
            <CopyButton :key="result.value" :text="result.value" label="Copy value" />
          </div>
          <div v-if="result.bits !== null" class="strength" role="meter" aria-label="Strength" :aria-valuenow="strength" aria-valuemin="0" :aria-valuemax="FULL_BITS" :aria-valuetext="Math.round(result.bits) + ' bits'">
            <span class="strength-track"><span :style="{ width: strength / FULL_BITS * 100 + '%' }" /></span>
            <span>{{ Math.round(result.bits) }} bits</span>
          </div>
          <p v-if="result.remaining !== null" class="result-meta">Changes in about {{ result.remaining }} s.</p>
          <p v-if="result.detail" class="result-meta">{{ result.detail }}</p>
        </template>
        <p v-else-if="!error" class="result-meta">{{ busy ? 'Generating…' : 'Your generated value will appear here.' }}</p>
      </section>
      <span class="sr-only" role="status">{{ busy ? 'Generating…' : result && !error ? 'Generated value ready.' : '' }}</span>
      <form v-if="selected" :id="formId" class="options-body" @submit.prevent="generate">
        <h3>Options</h3>
        <template v-if="tab === 'password'">
          <label class="field">Length: {{ options.password.length }}
            <RangeSlider v-model="options.password.length" :min="8" :max="128" />
          </label>
          <ToggleSwitch small :checked="options.password.use_upper" @change="options.password.use_upper = checked($event)">Uppercase A-Z</ToggleSwitch>
          <ToggleSwitch small :checked="options.password.use_lower" @change="options.password.use_lower = checked($event)">Lowercase a-z</ToggleSwitch>
          <ToggleSwitch small :checked="options.password.use_digits" @change="options.password.use_digits = checked($event)">Digits 0-9</ToggleSwitch>
          <ToggleSwitch small :checked="options.password.use_symbols" @change="options.password.use_symbols = checked($event)">Symbols</ToggleSwitch>
          <ToggleSwitch small :checked="options.password.exclude_ambiguous" @change="options.password.exclude_ambiguous = checked($event)">Leave out look-alikes (I l 1 O 0 o)</ToggleSwitch>
        </template>
        <template v-else-if="tab === 'passphrase'">
          <label class="field">Words: {{ options.passphrase.words }}
            <RangeSlider v-model="options.passphrase.words" :min="3" :max="12" />
          </label>
          <label class="field">Separator
            <input v-model="options.passphrase.separator" type="text" maxlength="3" aria-label="Separator" />
          </label>
          <ToggleSwitch small :checked="options.passphrase.capitalize" @change="options.passphrase.capitalize = checked($event)">Capitalise each word</ToggleSwitch>
          <ToggleSwitch small :checked="options.passphrase.add_number" @change="options.passphrase.add_number = checked($event)">Add a digit</ToggleSwitch>
        </template>
        <template v-else-if="tab === 'pin'">
          <label class="field">Digits: {{ options.pin.length }}
            <RangeSlider v-model="options.pin.length" :min="4" :max="12" />
          </label>
        </template>
        <template v-else-if="tab === 'totp-secret'">
          <label class="field">Issuer (optional)
            <input v-model="options.totpSecret.issuer" type="text" />
          </label>
          <label class="field">Account (optional)
            <input v-model="options.totpSecret.account" type="text" />
          </label>
        </template>
        <template v-else>
          <label class="field">Secret
            <input v-model="options.totp.secret" type="password" autocomplete="off" spellcheck="false" autofocus />
          </label>
          <label class="field">Digits
            <select v-model.number="options.totp.digits">
              <option :value="6">6</option>
              <option :value="7">7</option>
              <option :value="8">8</option>
            </select>
          </label>
          <label class="field">Period (seconds)
            <input v-model.number="options.totp.period" type="number" min="15" max="120" />
          </label>
        </template>
      </form>
      <p class="storage-note">Copy your value before closing. Generated values aren’t saved.</p>
      <template #footer>
        <button
          type="submit" :form="formId" class="pill-btn primary generate" :autofocus="tab !== 'totp'"
          :disabled="busy || !!blocked" :aria-busy="busy"
        >{{ generateLabel }}</button>
      </template>
    </RecordDrawer>
    <ConfirmModal
      :open="!!leaving" title="Discard the generated value?"
      :message="leaving === 'page' ? 'Leaving this page clears the generated value. Copy it first if you still need it.' : 'Closing this drawer clears the generated value. Copy it first if you still need it.'"
      :confirm-label="leaving === 'page' ? 'Discard and leave' : 'Discard value'" danger
      @confirm="answerLeave(true)" @close="answerLeave(false)"
    />
  </PageLayout>
</template>

<style scoped>
.generator :deep(.page-head) { flex-flow: row nowrap; align-items: center; gap: 12px; margin-bottom: 12px; padding-bottom: 12px; border-bottom: 1px solid var(--border); }
.generator :deep(.page-actions) { flex: 1; min-width: 0; }
.generator :deep(.page-title) { margin-bottom: 0; }
.board-search { flex: 0 1 280px; }
.board { flex: 1; min-height: 0; padding: 4px 7px 24px; overflow-y: auto; scrollbar-gutter: stable; overscroll-behavior: contain; }
.board-inner { width: 100%; max-width: 1120px; margin-inline: auto; }

.tool-group + .tool-group { margin-top: 26px; }
.tool-group h2 { margin: 0 0 10px; font-size: .92rem; font-weight: 650; }
.tool-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 224px), 1fr)); gap: 12px; margin: 0; padding: 0; list-style: none; }
.tool-grid li { min-width: 0; }
.tool-grid :deep(.selectable-card) { height: 100%; }
.tool-grid :deep(.card-body) { grid-template-rows: auto auto 1fr auto; gap: 7px; min-height: 144px; height: 100%; }
[data-tone="warm"], .output-card { --card-background: color-mix(in srgb, var(--accent) 8%, var(--surface)); }
[data-tone="blue"] { --card-background: color-mix(in srgb, var(--context-builtin-tools) 9%, var(--surface)); }
[data-tone="violet"] { --card-background: color-mix(in srgb, var(--context-agents) 10%, var(--surface)); }
.tool-icon { width: 21px; height: 21px; margin-bottom: 2px; }
.tool-description, .drawer-intro { font-size: .86rem; line-height: 1.45; }
.tool-meta { justify-self: start; margin-top: 5px; padding: 3px 8px; border-radius: var(--radius-full); background: var(--bg); color: var(--text); font-size: .73rem; }
.drawer-intro { margin: 0 0 12px; color: var(--muted); }
.output-card { display: grid; gap: 12px; padding: 16px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--card-background); }
.output-card h3, .options-body h3 { margin: 0; font-size: .9rem; }
.output-value { display: block; overflow-wrap: anywhere; white-space: pre-wrap; font: 500 1.05rem/1.6 var(--mono); }
.output-value.code { font-size: 1.4rem; letter-spacing: .08em; }
.result-meta, .storage-note { margin: 0; color: var(--muted); font-size: .82rem; overflow-wrap: anywhere; }
.strength { display: flex; align-items: center; gap: 10px; color: var(--muted); font-size: .8rem; }
.strength-track { flex: 1; height: 4px; border-radius: var(--radius-full); background: var(--border); overflow: hidden; }
.strength-track span { display: block; height: 100%; background: var(--accent); }
.output-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.output-actions :deep(button.copy) { gap: 6px; min-height: 36px; padding: 6px 10px; }
.output-actions :deep(button.copy.idle)::after { content: "Copy"; }
.options-body { display: grid; gap: 10px; margin-top: 20px; }
.storage-note { margin-top: 12px; }
.field { display: grid; gap: 7px; font-size: .85rem; }
.field input:not([type=range]), .field select { width: 100%; min-width: 0; }
.options-body :deep(.toggle) { display: flex; flex-direction: row-reverse; justify-content: space-between; gap: 10px; min-height: 34px; }
.error { margin: 0; font-size: .85rem; overflow-wrap: anywhere; }
.generate { min-height: 44px; }
@media (max-width: 767px) {
  .generator :deep(.page-column) { padding: 12px 12px 32px; }
  .generator :deep(.page-head) { gap: 6px; }
  .generator :deep(.page-head-copy) { flex: none; }
  .board { padding-inline: 3px; }
  .board-search { flex: 1 1 280px; }
  .tool-grid { grid-template-columns: repeat(auto-fill, minmax(min(100%, 144px), 1fr)); }
  .field input:not([type=range]), .field select { font-size: max(1em, 16px); }
}
@media (pointer: coarse), (max-width: 767px) {
  .options-body :deep(.toggle), .field input:not([type=range]), .field select, .output-actions :deep(button) { min-height: 44px; }
  .output-actions :deep(button) { min-width: 44px; }
}
</style>

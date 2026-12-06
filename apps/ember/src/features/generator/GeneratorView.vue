<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, useId } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { ConfirmModal, copyText, CopyButton, PageLayout, PanelHelp, RangeSlider, RecordDrawer, SelectableCard, ToggleSwitch } from "@citadel/ui";
import "@citadel/ui/infoPage.css";
import { McpServerClient } from "../../api/tools/McpServerClient";
import SearchField from "../../components/ui/lists/SearchField.vue";
import StateMessage from "../../components/ui/status/StateMessage.vue";
import { checked } from "../../utils/browser/dom";
import { readStored, writeStored } from "../../utils/browser/storage";
import { errorMessage } from "../../utils/errors";
import { matchesWords } from "../../utils/search";
import AtsResumeDrawer from "./AtsResumeDrawer.vue";
import PickerDrawer from "./PickerDrawer.vue";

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
  { id: "random", title: "Random tools", tools: [
    { id: "picker", label: "Picker", description: "Draw random entries from a list, with optional weights.", icon: "M12 3v4m0 10v4M3 12h4m10 0h4M5.6 5.6l2.8 2.8m7.2 7.2 2.8 2.8m0-12.8-2.8 2.8m-7.2 7.2-2.8 2.8", tone: "warm" },
    { id: "color", label: "Color", description: "Pick a random color from the spectrum wheel.", icon: "M12 3a9 9 0 1 0 9 9c0 1.5-1 2-2 2h-2a2 2 0 0 0-2 2c0 1 1 1.5 1 2.5 0 1.5-1.5 2.5-4 2.5M7 11h.01M10 7h.01M15 7h.01M18 10h.01", tone: "violet" },
  ] },
  { id: "documents", title: "Documents", tools: [
    { id: "ats-resume", label: "ATS resume", description: "Fill a form and render a DOCX or PDF that applicant tracking systems read reliably.", icon: "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z", tone: "blue" },
  ] },
] as const;
type Tool = (typeof groups)[number]["tools"][number];
type Tab = Exclude<Tool["id"], "picker">;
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
  color: { tool: "tool_gen_generateColor", field: "color" },
  "ats-resume": { tool: "tool_gen_atsResume", field: "resume" },
};
const FULL_BITS = 128;
const AUTO_COPY_COLOR_KEY = "ember.generator.color.autoCopy";
const COLOR_CELEBRATION_MS = 3000;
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
let pickerOpener: HTMLElement | undefined;
const tab = computed(() => selected.value?.id === "picker" ? undefined : selected.value?.id);
const summary = computed(() => ({
  password: `${options.password.length} characters`,
  passphrase: `${options.passphrase.words} words`,
  pin: `${options.pin.length} digits`,
  "totp-secret": "Base32 setup key",
  totp: `${options.totp.digits} digits · ${options.totp.period}-second period`,
  color: "Hex color",
  picker: "One or more rounds",
  "ats-resume": "",
}) as Record<Tool["id"], string>);
const result = ref<Result>();
const busy = ref(false);
const error = ref("");
const revealed = ref(false);
const colorMarker = ref<HTMLElement>();
const colorShade = ref<HTMLElement>();
const colorPosition = ref("");
const colorBrightness = ref(1);
const colorHistory = ref<string[]>([]);
const colorHistoryText = computed(() => colorHistory.value.join("\n"));
const autoCopyColor = ref(readStored(AUTO_COPY_COLOR_KEY) === "true");
const colorCopyStatus = ref("");
const celebratedColor = ref("");
let celebrationTimer: ReturnType<typeof setTimeout> | undefined;
let colorAnimations: Animation[] = [];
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
  if (tab.value === "color") return result.value?.value ?? "#000000";
  if (!revealed.value) return "•".repeat(Math.min(value.length, 32));
  return tab.value === "totp" ? value.replace(/(\d{3})(?=\d)/g, "$1 ") : value;
});

function clearSearch(): void {
  query.value = "";
  search.value?.$el.querySelector("input")?.focus();
}

function openTool(tool: Tool, event: MouseEvent): void {
  if (tool.id === "picker" && event.currentTarget instanceof HTMLElement) pickerOpener = event.currentTarget;
  selected.value = tool;
}

async function closePicker(): Promise<void> {
  const opener = pickerOpener;
  pickerOpener = undefined;
  closeDrawer();
  await nextTick();
  if (opener?.isConnected) opener.focus({ preventScroll: true });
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
    case "color": return {};
    case "ats-resume": throw new Error("ATS resume does not use argsFor");
  }
}

function generate(): void {
  if (!tab.value || blocked.value || busy.value) return;
  revealed.value = false;
  if (tab.value === "color") {
    clearColorCelebration();
    colorCopyStatus.value = "";
  }
  void run(tab.value, argsFor(tab.value));
}

function setAutoCopyColor(event: Event): void {
  autoCopyColor.value = checked(event);
  writeStored(AUTO_COPY_COLOR_KEY, String(autoCopyColor.value));
}

function clearColorCelebration(): void {
  clearTimeout(celebrationTimer);
  celebratedColor.value = "";
}

function recordColor(value: string, runSequence: number): void {
  colorHistory.value.push(value);
  celebratedColor.value = value;
  celebrationTimer = setTimeout(clearColorCelebration, COLOR_CELEBRATION_MS);
  if (autoCopyColor.value) {
    void copyText(value).then(copied => {
      if (runSequence !== sequence) return;
      colorCopyStatus.value = copied
        ? "Hex color copied."
        : "Automatic copy failed. Use Copy hex color to try again.";
    });
  }
}

function stopPending(): void {
  sequence++;
  clearTimeout(refreshTimer);
  refreshTimer = undefined;
  stopColorMotion();
}

function wheelPosition(hue: number, saturation: number): string {
  // CSS conic gradients measure clockwise from the top.
  const angle = hue * Math.PI / 180;
  const radius = saturation * 50;
  return `translate(${Math.sin(angle) * radius}%, ${-Math.cos(angle) * radius}%)`;
}

function stopColorMotion(): void {
  colorAnimations.forEach(animation => animation.cancel());
  colorAnimations = [];
}

function previewColor(): void {
  const marker = colorMarker.value;
  const shade = colorShade.value;
  if (!marker?.animate || !shade?.animate) return;
  const start = colorPosition.value || wheelPosition(0, 0);
  const steps = Array.from({ length: 5 }, () => wheelPosition(Math.random() * 360, Math.sqrt(Math.random())));
  const opacity = 1 - colorBrightness.value;
  // Drift slightly toward mid-brightness, even when starting from black or white.
  const drift = opacity < 0.5 ? 0.08 : -0.08;
  colorAnimations = [
    marker.animate([start, ...steps, start].map(transform => ({ transform })), { duration: 1800, iterations: Infinity }),
    shade.animate(
      [opacity, opacity + drift, opacity].map(value => ({ opacity: value, easing: "ease-in-out" })),
      { duration: 2400, iterations: Infinity },
    ),
  ];
}

async function settleColor(transform: string, brightness: number): Promise<void> {
  const marker = colorMarker.value;
  const shade = colorShade.value;
  if (!marker || !shade || !colorAnimations.length) return;
  const fromTransform = getComputedStyle(marker).transform;
  const fromOpacity = Number(getComputedStyle(shade).opacity);
  stopColorMotion();
  colorAnimations = [
    marker.animate([{ transform: fromTransform }, { transform }], { duration: 700, easing: "ease-out", fill: "forwards" }),
    shade.animate([{ opacity: fromOpacity }, { opacity: 1 - brightness }], { duration: 1000, easing: "ease-in-out", fill: "forwards" }),
  ];
  await Promise.allSettled(colorAnimations.map(animation => animation.finished));
}

async function run(which: Tab, args: Record<string, unknown>): Promise<void> {
  stopPending();
  const mine = sequence;
  busy.value = true;
  error.value = "";
  try {
    const started = performance.now();
    if (which === "color") previewColor();
    const { tool, field } = TOOLS[which];
    const outcome = await server.runTool(tool, args);
    if (mine !== sequence) return;
    const data = outcome.structured;
    const value = data?.[field];
    if (outcome.isError || !data || typeof value !== "string") {
      error.value = outcome.text || "The generator returned no value.";
      return;
    }
    if (which === "color") {
      const { hue, saturation, brightness } = data;
      if (!/^#[0-9a-f]{6}$/i.test(value)
        || typeof hue !== "number" || !(hue >= 0 && hue < 360)
        || typeof saturation !== "number" || !(saturation >= 0 && saturation <= 1)
        || typeof brightness !== "number" || !(brightness >= 0 && brightness <= 1)) {
        error.value = "The generator returned an invalid color.";
        return;
      }
      const target = wheelPosition(hue, saturation);
      const previewTime = 420 - (performance.now() - started);
      if (colorAnimations.length && previewTime > 0) {
        await new Promise(resolve => setTimeout(resolve, previewTime));
      }
      if (mine !== sequence) return;
      await settleColor(target, brightness);
      if (mine !== sequence) return;
      colorPosition.value = target;
      colorBrightness.value = brightness;
      await nextTick();
      if (mine !== sequence) return;
      stopColorMotion();
    }
    const bits = typeof data.entropy_bits === "number" ? data.entropy_bits : null;
    const remaining = typeof data.seconds_remaining === "number" ? data.seconds_remaining : null;
    result.value = { value, detail: typeof data.message === "string" ? data.message : "", bits, remaining };
    if (which === "color") recordColor(value, mine);
    if (which === "totp" && remaining !== null) {
      // Refresh with submitted options while edits remain a draft.
      refreshTimer = setTimeout(() => void run(which, args), remaining * 1000 + 250);
    }
  } catch (err) {
    if (mine === sequence) error.value = errorMessage(err);
  } finally {
    if (mine === sequence && colorAnimations.length) {
      await settleColor(colorPosition.value || wheelPosition(0, 0), colorBrightness.value);
    }
    if (mine === sequence) {
      stopColorMotion();
      busy.value = false;
    }
  }
}

function closeDrawer(): void {
  stopPending();
  clearColorCelebration();
  selected.value = undefined;
  result.value = undefined;
  revealed.value = false;
  busy.value = false;
  error.value = "";
  options.totp.secret = "";
  colorPosition.value = "";
  colorBrightness.value = 1;
  colorHistory.value = [];
  colorCopyStatus.value = "";
}

const leaving = ref<"drawer" | "page">();
const hasValues = computed(() => tab.value === "color" ? colorHistory.value.length > 0 : !!result.value);
let resolveLeave: ((leave: boolean) => void) | undefined;

function requestClose(): void {
  if (leaving.value) return;
  if (hasValues.value) leaving.value = "drawer";
  else closeDrawer();
}

function answerLeave(leave: boolean): void {
  if (leave && leaving.value === "drawer") closeDrawer();
  leaving.value = undefined;
  resolveLeave?.(leave);
  resolveLeave = undefined;
}

onBeforeRouteLeave(() => {
  if (!hasValues.value) return true;
  if (leaving.value === "page") resolveLeave?.(false);
  leaving.value = "page";
  return new Promise<boolean>(resolve => { resolveLeave = resolve; });
});

onBeforeUnmount(() => {
  stopPending();
  clearColorCelebration();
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
              <SelectableCard :aria-label="'Open ' + tool.label" @click="openTool(tool, $event)">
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

    <PickerDrawer v-if="selected?.id === 'picker'" @close="closePicker" />
    <AtsResumeDrawer v-if="selected?.id === 'ats-resume'" @close="requestClose" />
    <RecordDrawer v-else-if="!!selected" :open="true" :title="selected?.label ?? 'Generator'" :note="blocked" @close="requestClose">
      <p class="drawer-intro">{{ selected?.description }}</p>
      <section class="output-card" aria-label="Generated value">
        <h3>{{ tab === 'color' ? 'Spectrum wheel' : 'Generated value' }}</h3>
        <div v-if="tab === 'color'" class="color-wheel" aria-hidden="true">
          <div ref="colorShade" class="color-shade" :style="{ opacity: 1 - colorBrightness }" />
          <div ref="colorMarker" class="color-marker" :class="{ visible: busy || colorPosition }"
            :style="{ transform: colorPosition || undefined }"><span /></div>
        </div>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <div v-if="tab === 'color'" class="output-actions color-result">
          <span class="color-swatch" :style="{ backgroundColor: displayValue }" aria-hidden="true" />
          <code class="output-value" data-testid="generated-value">{{ displayValue }}</code>
          <CopyButton :key="result?.value" :text="displayValue" :disabled="!result" label="Copy hex color" />
        </div>
        <template v-else-if="result">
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
      <span class="sr-only" role="status">{{ busy ? 'Generating…' : result && !error ? (tab === 'color' ? 'Generated color ' + result.value : 'Generated value ready.') : '' }}</span>
      <section v-if="tab === 'color' && colorHistory.length" class="color-history" aria-label="Chosen colors">
        <div class="color-history-header">
          <h3>Chosen colors</h3>
          <div class="output-actions">
            <CopyButton :text="colorHistoryText" label="Copy all colors" />
          </div>
        </div>
        <p class="result-meta" :class="{ 'sr-only': !colorCopyStatus }" role="status">{{ colorCopyStatus }}</p>
        <ol class="color-history-list">
          <li v-for="(color, index) in colorHistory" :key="index">
            <span class="color-swatch" :style="{ backgroundColor: color }" aria-hidden="true" />
            <code>{{ color }}</code>
          </li>
        </ol>
      </section>
      <Transition name="celebration">
        <div v-if="celebratedColor" class="color-celebration" aria-hidden="true">
          <div class="color-celebration-card" :style="{ '--chosen-color': celebratedColor }">
            <div class="celebration-swatch"><span /></div>
            <strong>Color picked</strong>
            <code>{{ celebratedColor }}</code>
          </div>
        </div>
      </Transition>
      <form v-if="selected" v-show="tab !== 'color'" :id="formId" class="options-body" @submit.prevent="generate">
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
        <template v-else-if="tab === 'totp'">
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
      <p v-if="tab !== 'color'" class="storage-note">Copy your value before closing. Generated values aren’t saved.</p>
      <template #footer>
        <div v-if="tab === 'color'" class="color-auto-copy">
          <ToggleSwitch small :checked="autoCopyColor" @change="setAutoCopyColor">Copy each color automatically</ToggleSwitch>
        </div>
        <button
          type="submit" :form="formId" class="pill-btn primary generate" :autofocus="tab !== 'totp'"
          :disabled="busy || !!blocked" :aria-busy="busy"
        >{{ generateLabel }}</button>
      </template>
    </RecordDrawer>
    <ConfirmModal
      :open="!!leaving" :title="tab === 'color' ? 'Discard chosen colors?' : 'Discard the generated value?'"
      :message="tab === 'color'
        ? 'Your list of chosen colors will be cleared. Copy it first if you want to keep it.'
        : leaving === 'page'
          ? 'Leaving this page clears the generated value. Copy it first if you still need it.'
          : 'Closing this drawer clears the generated value. Copy it first if you still need it.'"
      :confirm-label="leaving === 'page' ? 'Discard and leave' : tab === 'color' ? 'Discard colors' : 'Discard value'" danger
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
.color-wheel {
  position: relative;
  pointer-events: none;
  justify-self: center;
  width: min(100%, 320px);
  aspect-ratio: 1;
  margin: 8px;
  border-radius: var(--radius-full);
  background:
    radial-gradient(circle closest-side, white, transparent),
    conic-gradient(in srgb, red, yellow, lime, cyan, blue, magenta, red);
  forced-color-adjust: none;
}
.color-shade { position: absolute; inset: 0; border-radius: var(--radius-full); background: black; }
.color-marker { position: absolute; inset: 0; display: grid; place-items: center; visibility: hidden; }
.color-marker.visible { visibility: visible; }
.color-marker span { width: 20px; height: 20px; border: 2px solid white; border-radius: var(--radius-full); outline: 2px solid black; }
.color-result { justify-content: center; }
.color-result :deep(button.copy) { min-height: 44px; min-width: 44px; }
.color-swatch { width: 24px; height: 24px; border: 1px solid var(--border); border-radius: var(--radius-md); forced-color-adjust: none; }
.color-history { display: grid; gap: 8px; margin-top: 16px; }
.color-history-header { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between; }
.color-history-header h3 { margin: 0; font-size: .9rem; }
.color-history-header :deep(button.copy) { min-height: 44px; min-width: 44px; }
.color-history-header :deep(button.copy.idle)::after { content: "Copy all"; }
.color-history-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 128px), 1fr)); gap: 8px; margin: 0; padding: 0; list-style: none; }
.color-history-list li { display: flex; align-items: center; gap: 8px; padding: 8px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface); }
.color-auto-copy { margin-inline-end: auto; }
.color-auto-copy :deep(.toggle) { min-height: 44px; }
.color-celebration { position: absolute; z-index: 1; inset: 0; display: grid; place-items: center; padding: 16px; pointer-events: none; }
.color-celebration-card { display: grid; justify-items: center; gap: 6px; width: min(100%, 244px); padding: 28px 16px 20px; border: 1px solid var(--border); border-radius: var(--radius-xl); background: var(--surface); color: var(--text); }
.celebration-swatch { position: relative; width: 72px; height: 72px; margin-bottom: 12px; }
.celebration-swatch span { display: block; width: 100%; height: 100%; border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--chosen-color); forced-color-adjust: none; }
.celebration-swatch::before, .celebration-swatch::after { content: ""; position: absolute; inset: 0; border: 2px solid var(--chosen-color); border-radius: var(--radius-full); opacity: 0; animation: color-ripple 850ms ease-out; }
.celebration-swatch::after { animation-delay: 180ms; }
.celebration-enter-active, .celebration-leave-active { transition: opacity 220ms ease; }
.celebration-enter-active .color-celebration-card, .celebration-leave-active .color-celebration-card { transition: transform 220ms ease; }
.celebration-enter-from, .celebration-leave-to { opacity: 0; }
.celebration-enter-from .color-celebration-card, .celebration-leave-to .color-celebration-card { transform: translateY(8px) scale(.96); }
@keyframes color-ripple {
  from { opacity: .45; transform: scale(1); }
  to { opacity: 0; transform: scale(1.45); }
}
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

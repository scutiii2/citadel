<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, useId, useTemplateRef, watch } from "vue";
import { onBeforeRouteLeave, useRoute, useRouter } from "vue-router";
import { ConfirmModal, copyText, CopyButton, PageLayout, PanelHelp, RecordDrawer, SelectableCard, ToggleSwitch } from "@citadel/ui";
import "@citadel/ui/infoPage.css";
import { McpServerClient } from "../../api/tools/McpServerClient";
import SearchField from "../../components/ui/lists/SearchField.vue";
import StateMessage from "../../components/ui/status/StateMessage.vue";
import { checked } from "../../utils/browser/dom";
import { readStored, writeStored } from "../../utils/browser/storage";
import { errorMessage } from "../../utils/errors";
import { matchesWords } from "../../utils/search";
import AtsResumeDrawer from "./AtsResumeDrawer.vue";
import PdfMergerDrawer from "../pdfMerger/PdfMergerDrawer.vue";
import ColorFlood from "./ColorFlood.vue";
import PickerDrawer from "./PickerDrawer.vue";
import SecretOptions from "./SecretOptions.vue";
import SecretValue from "./SecretValue.vue";
import { defaultSecretOptions, isBoxPress, isSecretTool, shownValue, type SecretResult } from "./secretTools";
import { useDecodeText } from "./useDecodeText";
import "./panel.css";

const groups = [
  { id: "credentials", title: "Passwords & PINs", tools: [
    { id: "password", label: "Password", description: "A random string for a sign-in or account.", icon: "M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4" },
    { id: "passphrase", label: "Passphrase", description: "Words that are easier to type.", icon: "M4 5h16M4 10h12M4 15h16M4 20h8" },
    { id: "pin", label: "PIN", description: "A numeric code for a device or keypad.", icon: "M5 6h.01M12 6h.01M19 6h.01M5 12h.01M12 12h.01M19 12h.01M5 18h.01M12 18h.01M19 18h.01" },
  ] },
  { id: "one-time-codes", title: "One-time codes", tools: [
    { id: "totp-secret", label: "TOTP secret", description: "The setup key for an authenticator.", icon: "M12 22s7-3 7-9V5l-7-3-7 3v8c0 6 7 9 7 9zM9 12l2 2 4-4" },
    { id: "totp", label: "TOTP code", description: "A time-based code from an existing secret.", icon: "M12 7v5l3 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z" },
  ] },
  { id: "random", title: "Random tools", tools: [
    { id: "picker", label: "Picker", description: "Draw random entries from a list.", icon: "M12 3v4m0 10v4M3 12h4m10 0h4M5.6 5.6l2.8 2.8m7.2 7.2 2.8 2.8m0-12.8-2.8 2.8m-7.2 7.2-2.8 2.8" },
    { id: "color", label: "Color", description: "A random color from the spectrum wheel.", icon: "M12 3a9 9 0 1 0 9 9c0 1.5-1 2-2 2h-2a2 2 0 0 0-2 2c0 1 1 1.5 1 2.5 0 1.5-1.5 2.5-4 2.5M7 11h.01M10 7h.01M15 7h.01M18 10h.01" },
  ] },
  { id: "documents", title: "Documents", tools: [
    { id: "ats-resume", label: "ATS resume", description: "A DOCX or PDF that applicant tracking systems read.", icon: "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" },
    { id: "pdf-merger", label: "PDF merger", description: "Combine PDFs and images into one file.", icon: "m8 6 4-4 4 4M12 2v10.3a4 4 0 0 1-1.172 2.872L4 22m16 0-5-5" },
  ] },
] as const;
type Tool = (typeof groups)[number]["tools"][number];
/** Tools that run one generator call in the shared drawer or the ATS drawer. */
type Tab = Exclude<Tool["id"], "picker" | "pdf-merger">;
type Category = (typeof groups)[number]["id"];

const TOOLS: Record<Tab, { tool: string; field: string }> = {
  password: { tool: "tool_gen_generatePassword", field: "password" },
  passphrase: { tool: "tool_gen_generatePassphrase", field: "passphrase" },
  pin: { tool: "tool_gen_generatePin", field: "pin" },
  "totp-secret": { tool: "tool_gen_generateTotpSecret", field: "secret" },
  totp: { tool: "tool_gen_getTotpCode", field: "code" },
  color: { tool: "tool_gen_generateColor", field: "color" },
  "ats-resume": { tool: "tool_gen_atsResume", field: "resume" },
};
const AUTO_COPY_COLOR_KEY = "ember.generator.color.autoCopy";
/** One switch for every generator; the key keeps its first name. */
const SKIP_ANIMATION_KEY = "ember.generator.color.skipAnimation";
const COLOR_CELEBRATION_MS = 3000;
const server = new McpServerClient();
const formId = useId();
const options = reactive(defaultSecretOptions());
const query = ref("");
const search = ref<InstanceType<typeof SearchField>>();
/** Empty means every category. */
const selectedCategories = ref<Category[]>([]);
const hasFilters = computed(() => selectedCategories.value.length > 0);
const shownGroups = computed(() => groups.filter(group => !hasFilters.value || selectedCategories.value.includes(group.id)).map(group => ({
  title: group.title,
  tools: group.tools.filter(tool => matchesWords(query.value, tool.label, tool.description, group.title)),
})).filter(group => group.tools.length));
const selected = ref<Tool>();
let pickerOpener: HTMLElement | undefined;
const tab = computed(() => {
  const id = selected.value?.id;
  return id === "picker" || id === "pdf-merger" ? undefined : id;
});
const summary = computed(() => ({
  password: `${options.password.length} characters`,
  passphrase: `${options.passphrase.words} words`,
  pin: `${options.pin.length} digits`,
  "totp-secret": "Base32 setup key",
  totp: `${options.totp.digits} digits · ${options.totp.period}-second period`,
  color: "Hex color",
  picker: "One or more rounds",
  "ats-resume": "DOCX or PDF",
  "pdf-merger": "PDFs and images",
}) as Record<Tool["id"], string>);
const result = ref<SecretResult>();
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
const skipAnimation = ref(readStored(SKIP_ANIMATION_KEY) === "true");
const secretTool = computed(() => (isSecretTool(tab.value) ? tab.value : undefined));
const { idle, decoding, sealed, spin, decode, stop: stopDecoding } = useDecodeText(secretTool, computed(() => !result.value), skipAnimation);
const generateButton = useTemplateRef<HTMLButtonElement>("generateButton");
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
const characterTypes = computed(() => {
  const settings = options.password;
  return settings.use_upper || settings.use_lower || settings.use_digits || settings.use_symbols;
});
const blocked = computed(() => {
  if (tab.value === "password" && !characterTypes.value) return "Choose at least one kind of character.";
  if (tab.value === "totp" && !options.totp.secret.trim()) return "Enter the secret first.";
  return "";
});
function clearSearch(): void {
  query.value = "";
  search.value?.$el.querySelector("input")?.focus();
}

function openTool(tool: Tool, event: MouseEvent): void {
  if ((tool.id === "picker" || tool.id === "pdf-merger") && event.currentTarget instanceof HTMLElement) pickerOpener = event.currentTarget;
  selected.value = tool;
}

/** The picker and the PDF merger close at once, then focus returns to their card. */
async function closePicker(): Promise<void> {
  const opener = pickerOpener;
  pickerOpener = undefined;
  closeDrawer();
  await nextTick();
  if (opener?.isConnected) opener.focus({ preventScroll: true });
}

// Old PDF merger links arrive as ?tool=pdf-merger.
const route = useRoute();
const router = useRouter();
watch(() => route.query.tool, (id) => {
  if (id !== "pdf-merger") return;
  selected.value = groups.flatMap((group): readonly Tool[] => group.tools).find((tool) => tool.id === id);
  void router.replace({ query: {} });
}, { immediate: true });

function toggleCategory(category: Category): void {
  const selected = selectedCategories.value;
  selectedCategories.value = selected.includes(category)
    ? selected.filter(item => item !== category)
    : [...selected, category];
}

function resetCategories(): void {
  selectedCategories.value = [];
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
  stopDecoding();
  const which = tab.value;
  if (!skipAnimation.value && isSecretTool(which)) {
    // The last value gives the shape; the first press uses the idle length.
    spin(which, result.value ? shownValue(which, result.value.value, false) : "•".repeat(idle.value.length));
  }
  void run(which, argsFor(which), true);
}

/** The empty box leaves once a value exists, so focus moves to the footer button first. */
function generateFromBox(): void {
  generateButton.value?.focus();
  generate();
}

function pressColorBox(event: Event): void {
  if (!busy.value && isBoxPress(event)) generateFromBox();
}

function toggleReveal(): void {
  stopDecoding();
  revealed.value = !revealed.value;
}

function setSkipAnimation(event: Event): void {
  skipAnimation.value = checked(event);
  writeStored(SKIP_ANIMATION_KEY, String(skipAnimation.value));
}

/** Press on the flood: copy the color, then let it shrink away. */
async function copyFlood(): Promise<void> {
  const value = celebratedColor.value;
  clearColorCelebration();
  generateButton.value?.focus();
  colorCopyStatus.value = (await copyText(value)) ? "Hex color copied." : "Copy failed. Use Copy hex color to try again.";
}

async function copyPick(color: string): Promise<void> {
  colorCopyStatus.value = (await copyText(color)) ? `${color} copied.` : "Copy failed. Try again.";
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
  if (!skipAnimation.value) {
    celebratedColor.value = value;
    celebrationTimer = setTimeout(clearColorCelebration, COLOR_CELEBRATION_MS);
  }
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

/** `animate` is true for a press on Generate; the timed TOTP refresh stays quiet. */
async function run(which: Tab, args: Record<string, unknown>, animate = false): Promise<void> {
  stopPending();
  const mine = sequence;
  busy.value = true;
  error.value = "";
  try {
    const started = performance.now();
    if (which === "color" && !skipAnimation.value) previewColor();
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
    result.value = { value, bits, remaining };
    if (which === "color") recordColor(value, mine);
    else if (animate && !skipAnimation.value && isSecretTool(which)) decode(which, shownValue(which, value, false));
    if (which === "totp" && remaining !== null) {
      // Refresh with submitted options while edits remain a draft.
      refreshTimer = setTimeout(() => void run(which, args), remaining * 1000 + 250);
    }
  } catch (err) {
    if (mine === sequence) error.value = errorMessage(err);
  } finally {
    if (mine === sequence && error.value) stopDecoding();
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
  stopDecoding();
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
      <PanelHelp title="Generator">Search or filter generators by category. Generated values clear when you close the tool.</PanelHelp>
      <SearchField ref="search" v-model="query" class="board-search" label="Search generators" placeholder="Search generators…" />
    </template>
    <div class="board">
      <div id="generator-filters" class="brain-filters" role="group" aria-label="Generator categories">
        <button v-for="group in groups" :key="group.id" type="button" class="chip"
          :aria-pressed="selectedCategories.includes(group.id)" @click="toggleCategory(group.id)">{{ group.title }}</button>
        <button type="button" class="filter-reset" :class="{ idle: !hasFilters }" @click="resetCategories">
          <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>Reset
        </button>
      </div>
      <div class="board-inner">
        <section v-for="group in shownGroups" :key="group.title" class="tool-group" :aria-label="group.title">
          <h2>{{ group.title }}</h2>
          <ul class="tool-grid">
            <li v-for="tool in group.tools" :key="tool.id">
              <SelectableCard :aria-label="'Open ' + tool.label" @click="openTool(tool, $event)">
                <span class="tool-icon" :class="{ dots: tool.id === 'pin' }"><svg viewBox="0 0 24 24" aria-hidden="true"><path :d="tool.icon" /></svg></span>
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

    <PickerDrawer v-if="selected?.id === 'picker'" :skip="skipAnimation" @skip="setSkipAnimation" @close="closePicker" />
    <PdfMergerDrawer v-if="selected?.id === 'pdf-merger'" @close="closePicker" />
    <AtsResumeDrawer v-if="selected?.id === 'ats-resume'" @close="requestClose" :skip="skipAnimation" @skip="setSkipAnimation" />
    <RecordDrawer v-else-if="!!tab" card :open="true" :title="selected?.label ?? 'Generator'" :note="blocked" @close="requestClose">
      <div v-if="secretTool" class="gen-wrap">
        <div class="gen">
          <SecretValue
            :tool="secretTool" :result="result" :revealed="revealed" :blocked="blocked" :busy="busy" :error="error"
            :period="options.totp.period" :still="skipAnimation" :idle="idle" :decoding="decoding" :sealed="sealed"
            @reveal="toggleReveal" @start="generateFromBox"
          />
          <form :id="formId" class="gen-options" @submit.prevent="generate">
            <SecretOptions :tool="secretTool" :options="options" />
          </form>
        </div>
      </div>
      <div v-else-if="tab === 'color'" class="gen-wrap">
        <div class="gen">
          <section class="gen-hero gen-side" :class="{ pressable: !busy }" aria-label="Generated value" @click="pressColorBox">
            <div class="color-wheel" :class="{ idle: !result && !busy && !skipAnimation }" aria-hidden="true">
              <div ref="colorShade" class="color-shade" :style="{ opacity: 1 - colorBrightness }" />
              <div ref="colorMarker" class="color-marker" :class="{ visible: busy || colorPosition }" :style="{ transform: colorPosition || undefined }"><span /></div>
            </div>
            <p v-if="error" class="error" role="alert">{{ error }}</p>
            <div class="gen-side-text">
              <div class="gen-hex">
                <span class="gen-chip" :class="{ none: !result }" :style="result ? { backgroundColor: result.value } : undefined" aria-hidden="true" />
                <code class="gen-value" data-testid="generated-value" :data-value="result?.value">{{ result?.value ?? "#------" }}</code>
              </div>
              <div v-if="result" class="gen-actions"><CopyButton :key="result.value" :text="result.value" label="Copy hex color" /></div>
              <button v-else type="button" class="gen-start" :disabled="busy" @click="generateFromBox">Press here to generate.</button>
            </div>
          </section>
          <form :id="formId" class="gen-options" @submit.prevent="generate">
            <section class="gen-box gen-picks" aria-label="Chosen colors">
              <div class="gen-row">
                <span>Chosen colors <small v-if="colorHistory.length">{{ colorHistory.length }}</small></span>
                <p class="gen-hint" :class="{ 'sr-only': !colorCopyStatus }" role="status">{{ colorCopyStatus }}</p>
                <CopyButton v-if="colorHistory.length" :text="colorHistoryText" label="Copy all colors" />
              </div>
              <ol v-if="colorHistory.length" class="gen-swatches">
                <li v-for="(color, index) in colorHistory" :key="index">
                  <button type="button" :aria-label="'Copy ' + color" @click="copyPick(color)"><span class="gen-chip" :style="{ backgroundColor: color }" aria-hidden="true" /><code>{{ color }}</code></button>
                </li>
              </ol>
              <p v-else class="gen-hint">Colors you generate collect here.</p>
            </section>
            <div class="gen-box gen-plain">
              <ToggleSwitch small :checked="autoCopyColor" @change="setAutoCopyColor">Copy each color automatically</ToggleSwitch>
              <ToggleSwitch small :checked="skipAnimation" @change="setSkipAnimation">Skip animation</ToggleSwitch>
            </div>
          </form>
        </div>
      </div>
      <ColorFlood :color="celebratedColor" :copied="autoCopyColor" @press="copyFlood" />
      <template #footer>
        <ToggleSwitch v-if="secretTool" small :checked="skipAnimation" @change="setSkipAnimation">Skip animation</ToggleSwitch>
        <p v-if="!blocked" class="gen-unsaved" :class="{ tight: secretTool }">Not saved. Copy {{ tab === 'color' ? 'your colors' : 'it' }} before you close.</p>
        <button
          ref="generateButton" type="submit" :form="formId" class="pill-btn primary generate" :autofocus="tab !== 'totp'"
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
.generator :deep(.page-head) { flex-flow: row nowrap; align-items: center; margin-bottom: 16px; padding-bottom: 0; border-bottom: 0; }
.generator :deep(.page-head-copy) { position: absolute; width: 1px; height: 1px; overflow: clip; clip-path: inset(50%); white-space: nowrap; }
.generator :deep(.page-actions) { flex: 1; flex-wrap: nowrap; gap: 16px; min-width: 0; }
.board-search { flex: 1; min-width: 0; min-height: 40px; border-radius: var(--radius-full); }
.board { flex: 1; min-height: 0; padding: 4px 7px 24px; overflow-y: auto; scrollbar-gutter: stable; overscroll-behavior: contain; }
.board-inner { width: 100%; }
/* Reset keeps its space while idle, so nothing moves when it appears. */
.filter-reset { display: inline-flex; align-items: center; gap: 8px; min-height: 36px; padding: 0 16px; border: 0; border-radius: var(--radius-full); background: none; color: var(--accent); font: inherit; font-size: 14px; font-weight: 600; cursor: pointer; }
.filter-reset svg { width: 16px; height: 16px; }
.filter-reset.idle { visibility: hidden; }

.tool-group + .tool-group { margin-top: 24px; }
.tool-group h2 { margin: 0 0 8px; color: var(--muted); font-size: 14px; }
.tool-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 256px), 1fr)); gap: 16px; margin: 0; padding: 0; list-style: none; }
.tool-grid li { display: grid; min-width: 0; }
.tool-grid li > :deep(.selectable-card) { --card-background: var(--bg); display: flex; flex-direction: column; transition: border-color .15s, transform .15s; }
.tool-grid li > :deep(.selectable-card:hover) { border-color: var(--accent); transform: translateY(-2px); }
.tool-grid :deep(.card-body) { display: flex; flex: 1; flex-direction: column; align-items: flex-start; gap: 4px; min-height: 160px; padding: 16px; }
.tool-icon { display: grid; place-items: center; width: 32px; height: 32px; margin-bottom: 8px; border-radius: var(--radius-md); background: var(--surface); color: var(--accent); }
.tool-icon svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.tool-icon.dots svg { stroke-width: 3.5; }
.tool-description { color: var(--muted); font-size: 14px; }
.tool-meta { margin-top: auto; padding-top: 16px; color: var(--muted); font-size: 12px; }

.generate { min-height: 44px; white-space: nowrap; }
@media (max-width: 767px) {
  .generator :deep(.page-column) { padding: 12px 12px 32px; }
  .generator :deep(.page-head) { margin-bottom: 8px; }
  .generator :deep(.page-actions) { gap: 4px; }
  .board { padding-inline: 3px; }
  #generator-filters { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }
  #generator-filters > * { flex: none; }
  .filter-reset { position: sticky; inset-inline-end: 0; background: var(--bg); }
  .tool-grid { grid-template-columns: 1fr; gap: 8px; }
  /* One compact row per tool: icon, then name over its line. */
  .tool-grid :deep(.card-body) { display: grid; grid-template-columns: auto 1fr; align-items: center; column-gap: 16px; min-height: 64px; }
  .tool-icon { grid-row: span 2; margin: 0; }
  .tool-meta { display: none; }
  .generate { flex: 1; }
}
</style>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { ConfirmModal, CopyButton, PanelHelp, RecordDrawer, ToggleSwitch } from "@citadel/ui";
import { McpServerClient } from "../../api/tools/McpServerClient";
import { checked } from "../../utils/browser/dom";
import { errorMessage } from "../../utils/errors";
import EmberLogo from "../../components/layout/EmberLogo.vue";
import PickerCard from "./PickerCard.vue";
import { MAX_PICKER_ITEMS, MAX_PICKER_ITEM_LENGTH, MAX_PICKER_ROUNDS, MAX_PICKER_WEIGHT, pickerCsv, pickerLines, pickerPreset } from "./pickerInput";
import { movePickerCard, pausePicker, PICKER_ANIMALS, pickerColor, racePicker } from "./pickerMotion";
import { isBoxPress } from "./secretTools";

const props = defineProps<{ skip: boolean }>();
const emit = defineEmits<{ close: []; skip: [event: Event] }>();
const STYLES = [{ id: "wheel", label: "Wheel" }, { id: "cards", label: "Cards" }, { id: "race", label: "Race" }] as const;
/** Up to this many racers each keep their own lane and a name at the finish. */
const LANES = 7;
/** Past this many slices the wheel names are too small to read, so none are drawn. */
const MAX_LABELS = 48;
const server = new McpServerClient();
const formId = useId();
const list = ref("");
const adding = ref("");
const addInput = ref<HTMLInputElement>();
const csvInput = ref<HTMLInputElement>();
const pool = computed(() => pickerLines(list.value));
/** The entry whose weight is open for editing; -1 for none. */
const edited = ref(-1);
const clearing = ref(false);
const rounds = ref<number | string>(1);
const eliminations = ref(true);
const weights = ref<(number | string)[]>([]);
const style = ref<(typeof STYLES)[number]["id"]>("wheel");
const mode = computed(() => Number(rounds.value) > 1 && style.value === "wheel" ? "cards" : style.value);
const multiRace = computed(() => mode.value === "race" && Number(rounds.value) > 1);
const removing = computed(() => multiRace.value || eliminations.value);
const latest = ref<{ mode: typeof mode.value; weights: number[]; entries: string[] }>();
const stageMode = computed(() => phase.value ? latest.value?.mode ?? mode.value : mode.value);
const visualRun = computed(() => latest.value?.mode === stageMode.value ? latest.value : undefined);
const stageEntries = computed(() => visualRun.value?.entries ?? pool.value.slice(0, MAX_PICKER_ITEMS));
const importing = ref(false);
const phase = ref<"preview" | "settle">();
const busy = computed(() => !!phase.value || importing.value);
const error = ref("");
/** The last draw, with each entry's color as it was drawn: later edits do not repaint it. */
const chosen = ref<{ name: string; color: string }[]>([]);
const done = computed(() => !phase.value && chosen.value.length > 0);
const flood = ref(false);
const stage = ref<HTMLElement>();
const wheel = ref<HTMLElement>();
const wheelAngle = ref(0);
const winnerIndex = ref(-1);
const racePositions = ref<number[]>([]);
const raceFinishers = ref<number[]>([]);
const dealt = ref<number[]>([]);
const revealFrom = ref(Infinity);
const deck = ref([0, 1, 2, 3, 4]);
const progress = ref("");
const idle = computed(() => !props.skip && !phase.value && visualRun.value === undefined);
const dealCount = computed(() => Math.max(1, dealt.value.length, Math.min(MAX_PICKER_ROUNDS, Math.floor(Number(rounds.value)) || 1)));
const dealLayout = computed(() => {
  const count = dealCount.value;
  const columns = count <= 4 ? count : Math.ceil(Math.sqrt(count * 1.6));
  return { "--cols": columns, "--rows": Math.ceil(count / columns), "--gap": count > 16 ? "2px" : "8px" };
});
const pickLabel = computed(() => Number(rounds.value) > 1 ? `Pick ${rounds.value}` : "Pick one");
let wheelMotion: Animation | undefined;
let active = true;

watch(pool, (next, previous) => {
  const oldWeights = new Map<string, (number | string)[]>();
  for (let index = Math.min(previous.length, MAX_PICKER_ITEMS) - 1; index >= 0; index--) {
    const item = previous[index];
    const values = oldWeights.get(item) ?? [];
    values.push(weights.value[index] ?? 1);
    oldWeights.set(item, values);
  }
  weights.value = next.slice(0, MAX_PICKER_ITEMS).map(item => oldWeights.get(item)?.pop() ?? 1);
}, { flush: "sync" });

watch([pool, weights], () => resetStage(), { deep: true });

const blocked = computed(() => {
  if (!pool.value.length) return "Add at least one entry.";
  if (pool.value.length > MAX_PICKER_ITEMS) return `Use at most ${MAX_PICKER_ITEMS} entries.`;
  if (pool.value.some(item => [...item].length > MAX_PICKER_ITEM_LENGTH)) return `Use at most ${MAX_PICKER_ITEM_LENGTH} characters per entry.`;
  if (typeof rounds.value !== "number" || !Number.isInteger(rounds.value) || rounds.value < 1 || rounds.value > MAX_PICKER_ROUNDS) {
    return `Choose 1 to ${MAX_PICKER_ROUNDS} rounds.`;
  }
  if (removing.value && rounds.value > pool.value.length) return multiRace.value ? "Rounds cannot exceed the number of racers." : "Choose fewer rounds or turn off elimination.";
  if (weights.value.some(weight => typeof weight !== "number" || !Number.isInteger(weight) || weight < 1 || weight > MAX_PICKER_WEIGHT)) {
    return `Use whole-number weights from 1 to ${MAX_PICKER_WEIGHT}.`;
  }
  return "";
});

function resetStage(): void {
  latest.value = undefined;
  wheelAngle.value = 0;
  winnerIndex.value = -1;
  racePositions.value = [];
  raceFinishers.value = [];
  dealt.value = [];
  revealFrom.value = Infinity;
}

function replaceList(entries: string): void {
  list.value = entries;
  edited.value = -1;
  error.value = "";
}

function addEntries(text = adding.value): void {
  const lines = pickerLines(text);
  if (!lines.length) return;
  replaceList([...pool.value, ...lines].join("\n"));
  adding.value = "";
}

/** A pasted list becomes one entry per line; a single line pastes as usual. */
function pasteEntries(event: ClipboardEvent): void {
  const text = event.clipboardData?.getData("text") ?? "";
  if (!/[\r\n]/.test(text)) return;
  event.preventDefault();
  addEntries(text);
}

async function removeEntry(index: number): Promise<void> {
  replaceList(pool.value.filter((_, at) => at !== index).join("\n"));
  await nextTick();
  addInput.value?.focus();
}

function clearList(): void {
  clearing.value = false;
  replaceList("");
}

function stepRounds(by: number): void {
  rounds.value = Math.min(MAX_PICKER_ROUNDS, Math.max(1, (Number(rounds.value) || 1) + by));
}

function setStyle(next: (typeof STYLES)[number]["id"]): void {
  style.value = next;
  resetStage();
}

const segments = computed(() => {
  const values = visualRun.value?.weights ?? weights.value.map(value => Number(value) > 0 ? Number(value) : 1);
  const total = values.reduce((sum, weight) => sum + weight, 0);
  let end = 0;
  return values.map(weight => {
    const start = end;
    end += weight / total * 360;
    return { start, end };
  });
});
const wheelFill = computed(() => segments.value.length > 1
  ? `conic-gradient(${segments.value.map(({ start, end }, index, all) => `${pickerColor(index, all.length)} ${start}deg ${end}deg`).join(", ")})`
  : segments.value.length ? pickerColor(0, 1) : "var(--border)");
const wheelLabels = computed(() => {
  return segments.value.map(({ start, end }, index) => {
    const middle = (start + end) / 2;
    const angle = middle * Math.PI / 180;
    return { text: stageEntries.value[index], style: { left: `${50 + Math.sin(angle) * 33}%`, top: `${50 - Math.cos(angle) * 33}%`, rotate: `${middle + 90}deg`, "--label-size": `${(end - start) * .43}cqw` } };
  });
});

function loadPreset(event: Event): void {
  const control = event.target as HTMLSelectElement;
  const preset = control.value;
  if (preset === "alphabet" || preset === "countries") replaceList(pickerPreset(preset));
  control.value = "";
}

async function importCsv(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || busy.value) return;
  importing.value = true;
  error.value = "";
  try {
    if (file.size > 1024 * 1024) throw new Error("Choose a CSV file under 1 MB.");
    const entries = pickerCsv(await file.text());
    if (active) replaceList(entries.join("\n"));
  } catch (err) {
    if (active) error.value = errorMessage(err);
  } finally {
    importing.value = false;
  }
}

function stopWheel(): void {
  wheelMotion?.cancel();
  wheelMotion = undefined;
}

async function settleWheel(index: number): Promise<void> {
  const { start, end } = segments.value[index];
  const target = 360 - (start + end) / 2;
  const time = Number(wheelMotion?.currentTime ?? 0);
  const current = Math.min(time / 700, 4) * 360;
  stopWheel();
  const arrival = current + 2160 + (target - current % 360 + 360) % 360;
  wheelAngle.value = target;
  wheelMotion = wheel.value?.animate?.(
    [{ transform: `rotate(${current}deg)` }, { transform: `rotate(${arrival}deg)` }],
    { duration: 5800, easing: "cubic-bezier(.11,.38,.30,1)", fill: "forwards" },
  );
  await wheelMotion?.finished.catch(() => undefined);
  stopWheel();
}

/** Shuffle the deck: the bottom card slides out to one side and goes back on top. */
async function shuffleDeck(): Promise<void> {
  if (!stage.value?.animate) {
    await pausePicker(450);
    return;
  }
  for (const side of [-1, 1, -1, 1, -1, 1, -1, 1]) {
    const bottom = stage.value?.querySelector<HTMLElement>(".picker-back");
    if (!active || phase.value !== "preview" || !bottom) return;
    const out = `translate(${side * 72}%, -8px) rotate(${side * 16}deg)`;
    await movePickerCard(bottom, [getComputedStyle(bottom).transform, out], 120, "ease-out");
    deck.value = [...deck.value.slice(1), deck.value[0]];
    await nextTick();
    await movePickerCard(bottom, [out, getComputedStyle(bottom).transform], 120, "ease-in");
  }
}

/** Deal face down from the deck, then turn the cards over from the last rank. */
async function settleCards(indices: number[]): Promise<void> {
  const count = indices.length;
  const animated = !!stage.value?.animate;
  const from = stage.value?.querySelector<HTMLElement>(".picker-back:last-child")?.getBoundingClientRect();
  for (const index of indices) {
    if (!active) return;
    dealt.value.push(index);
    await nextTick();
    const card = stage.value?.querySelectorAll<HTMLElement>(".deal-slot .picker-card")[dealt.value.length - 1];
    if (card && from && animated) {
      const end = card.getBoundingClientRect();
      const x = from.left + (from.width - end.width) / 2 - end.left;
      const y = from.top + (from.height - end.height) / 2 - end.top;
      // One card lifts off the deck; several fly to their places.
      const start = count === 1 ? "translateY(-16px) rotate(-8deg)" : `translate(${x}px, ${y}px) rotate(-8deg)`;
      await movePickerCard(card, [start, "none"], count === 1 ? 360 : Math.max(65, Math.min(320, 2600 / count)));
    }
    progress.value = `Dealt ${dealt.value.length} of ${count}`;
  }
  if (count > 1 && animated) {
    progress.value = `${count} cards face-down`;
    await pausePicker(600);
  }
  for (let rank = count - 1; rank >= 0; rank--) {
    if (!active) return;
    const card = stage.value?.querySelectorAll<HTMLElement>(".deal-slot .picker-card")[rank];
    const half = Math.max(50, Math.min(200, 1800 / count));
    if (card && animated) await movePickerCard(card, ["rotateY(0deg)", "rotateY(90deg)"], half, "ease-in");
    revealFrom.value = rank;
    progress.value = count === 1 ? "Card revealed" : `#${rank + 1} · ${stageEntries.value[indices[rank]]}`;
    await nextTick();
    if (card && animated) await movePickerCard(card, ["rotateY(-90deg)", "rotateY(0deg)"], half, "ease-out");
    if (count > 1 && animated) await pausePicker(Math.max(90, Math.min(350, 2800 / count)));
  }
}

async function settleRace(indices: number[]): Promise<void> {
  const racers = [...(stage.value?.querySelectorAll<HTMLElement>(".picker-runner") ?? [])];
  const positions: number[] = [];
  await racePicker(racers, indices, rank => {
    raceFinishers.value.push(indices[rank]);
    progress.value = `${raceFinishers.value.length} of ${indices.length} finished…`;
  }, positions);
  racePositions.value = positions;
  await nextTick();
  racers.forEach(racer => racer.getAnimations?.().forEach(animation => animation.cancel()));
}

/** Skip animation: show where the draw ends. */
function showOutcome(run: NonNullable<typeof latest.value>, indices: number[]): void {
  if (run.mode === "wheel") {
    const { start, end } = segments.value[indices[0]];
    wheelAngle.value = 360 - (start + end) / 2;
    winnerIndex.value = indices[0];
  } else if (run.mode === "cards") {
    dealt.value = [...indices];
    revealFrom.value = 0;
  } else {
    racePositions.value = run.entries.map((_, index) => indices.includes(index) ? 100 : 70);
    raceFinishers.value = [...indices];
  }
}

async function draw(): Promise<void> {
  if (blocked.value || busy.value) return;
  const entries = pool.value;
  const count = Number(rounds.value);
  const remove = removing.value;
  const animate = !props.skip;
  const run = { mode: mode.value, weights: weights.value.map(Number), entries } as const;
  resetStage();
  latest.value = run;
  phase.value = "preview";
  flood.value = false;
  edited.value = -1;
  chosen.value = [];
  error.value = "";
  progress.value = "";
  try {
    const pending = server.runTool("tool_gen_pickItems", { pool: entries, rounds: count, eliminations: remove, weights: run.weights });
    const preview = nextTick().then(() => {
      if (!active || !animate) return;
      if (run.mode === "wheel") {
        wheelMotion = wheel.value?.animate?.([{ transform: "rotate(0deg)" }, { transform: "rotate(360deg)" }],
          { duration: 700, iterations: 4, fill: "forwards" });
      }
      return run.mode === "cards" ? shuffleDeck() : pausePicker(450);
    });
    const [outcome] = await Promise.all([pending, preview]);
    if (!active) return;
    if (outcome.isError) throw new Error(outcome.text || "The picker could not draw these entries.");
    const { chosen: values, indices } = outcome.structured ?? {};
    if (!Array.isArray(values) || !Array.isArray(indices) || values.length !== count || indices.length !== count
      || indices.some((index, round) => !Number.isInteger(index) || index < 0 || index >= entries.length || entries[index] !== values[round])
      || (remove && new Set(indices).size !== indices.length)) {
      throw new Error("The picker returned invalid results.");
    }
    phase.value = "settle";
    if (!animate) showOutcome(run, indices);
    else if (run.mode === "wheel") {
      await settleWheel(indices[0]);
      winnerIndex.value = indices[0];
    } else if (run.mode === "cards") await settleCards(indices);
    else await settleRace(indices);
    if (animate) await pausePicker(900); // let the stage show the result before the flood covers it
    if (!active) return;
    chosen.value = indices.map((index, round) => ({ name: values[round], color: pickerColor(index, entries.length) }));
    flood.value = animate;
  } catch (err) {
    if (active) error.value = errorMessage(err);
    stage.value?.getAnimations?.({ subtree: true }).forEach(animation => animation.cancel());
  } finally {
    stopWheel();
    phase.value = undefined;
  }
}

function pressBox(event: Event): void {
  if (isBoxPress(event)) void draw();
}

const leaving = ref<"drawer" | "page">();
let resolveLeave: ((leave: boolean) => void) | undefined;

function requestClose(): void {
  if (leaving.value) return;
  if (chosen.value.length) leaving.value = "drawer";
  else emit("close");
}

function finishClose(leave: boolean): void {
  if (leave && leaving.value === "drawer") emit("close");
  leaving.value = undefined;
  resolveLeave?.(leave);
  resolveLeave = undefined;
}

onBeforeRouteLeave(() => {
  if (!chosen.value.length) return true;
  resolveLeave?.(false);
  leaving.value = "page";
  return new Promise<boolean>(resolve => { resolveLeave = resolve; });
});

onBeforeUnmount(() => {
  active = false;
  stopWheel();
  stage.value?.getAnimations?.({ subtree: true }).forEach(animation => animation.cancel());
  resolveLeave?.(false);
});
</script>

<template>
  <RecordDrawer card open title="Picker" :note="blocked" @close="requestClose">
    <template #help>
      <PanelHelp title="Picker">Draw one entry per round. Press an entry to change its weight or remove it; a higher weight makes it more likely. Paste a list to add many at once. Duplicate entries each get their own chance.</PanelHelp>
    </template>
    <div class="gen-wrap picker">
      <div class="gen">
        <section ref="stage" class="gen-hero picker-hero" :class="[stageMode, { pressable: !busy && !blocked, sealed: done && !skip }]" aria-label="Picker results" @click="pressBox">
          <div class="picker-visual" :class="phase" aria-hidden="true">
            <div v-if="stageMode === 'wheel'" class="picker-wheel-box" :class="{ spinning: phase }">
              <i v-for="n in 24" :key="n" class="picker-bulb" :style="{ '--n': n }" />
              <div class="picker-pointer" />
              <div ref="wheel" class="picker-wheel" :class="{ idle }" :style="{ background: wheelFill, transform: `rotate(${wheelAngle}deg)` }">
                <span v-for="(label, index) in (wheelLabels.length > MAX_LABELS ? [] : wheelLabels)" :key="index" class="wheel-label" :class="{ winner: winnerIndex === index }" :style="label.style">{{ label.text }}</span>
              </div>
              <span class="picker-hub"><EmberLogo /></span>
            </div>
            <div v-else-if="stageMode === 'race'" class="picker-race" :class="{ dense: stageEntries.length > LANES }">
              <div v-for="(entry, index) in stageEntries" :key="index" class="picker-lane" :class="{ winner: raceFinishers.includes(index) }"
                :style="{ '--row': stageEntries.length === 1 ? .5 : index / (stageEntries.length - 1) }">
                <div class="picker-runner" :style="{ transform: `translateX(${racePositions[index] ?? 0}%)` }">
                  <span class="picker-animal" :class="{ idle }" :style="{ '--n': index % LANES }">{{ PICKER_ANIMALS[index % PICKER_ANIMALS.length] }}</span>
                </div>
                <span class="runner-label" :style="{ background: pickerColor(index, stageEntries.length) }">{{ entry }}</span>
              </div>
            </div>
            <div v-else class="picker-table" :class="{ single: dealCount === 1 }">
              <div class="picker-deck" :class="{ idle }">
                <div v-for="(card, layer) in deck" :key="card" class="picker-back" :style="{ '--layer': layer }"><PickerCard :color="pickerColor(card, 9)" /></div>
              </div>
              <div class="picker-dealt" :style="dealLayout">
                <div class="picker-slots">
                  <div v-for="slot in dealCount" :key="slot" class="deal-slot">
                    <PickerCard v-if="dealt[slot - 1] !== undefined" :color="pickerColor(dealt[slot - 1], stageEntries.length)"
                      :name="slot - 1 >= revealFrom ? stageEntries[dealt[slot - 1]] : undefined" :rank="dealCount > 1 ? slot : undefined" />
                  </div>
                </div>
              </div>
            </div>
          </div>
          <div class="picker-side">
            <div class="picker-modes" role="group" aria-label="Animation">
              <button v-for="item in STYLES" :key="item.id" type="button" :aria-pressed="mode === item.id"
                :disabled="busy || (item.id === 'wheel' && Number(rounds) > 1)" @click="setStyle(item.id)">{{ item.label }}</button>
            </div>
            <div class="picker-result">
              <p v-if="error" class="error" role="alert">{{ error }}</p>
              <div class="picker-values" role="status">
                <code v-if="done && chosen.length === 1" class="gen-value" :class="{ long: chosen[0].name.length > 10 }" data-value>{{ chosen[0].name }}</code>
                <ol v-else-if="done" class="picker-chosen" role="list" tabindex="0" aria-label="Chosen entries" data-value>
                  <li v-for="(item, index) in chosen" :key="index" :style="{ background: item.color }">{{ index + 1 }} {{ item.name }}</li>
                </ol>
                <p v-else-if="phase || importing" class="gen-hint">{{ importing ? 'Reading CSV…' : progress || 'Picking…' }}</p>
              </div>
              <div v-if="done" class="gen-actions"><CopyButton :text="chosen.map(item => item.name).join('\n')" label="Copy chosen entries" /></div>
              <template v-else-if="!busy && !error">
                <code class="gen-value gen-idle picker-mystery" :class="{ still: skip }" aria-hidden="true"><span v-for="n in 5" :key="n" :style="{ '--n': n }">?</span></code>
                <button type="button" class="gen-start" :disabled="!!blocked" @click="draw">{{ blocked ? "Nothing to pick yet." : "Press here to pick." }}</button>
              </template>
            </div>
          </div>
        </section>

        <form :id="formId" class="gen-options" novalidate @submit.prevent="draw">
          <section class="gen-box picker-entries" aria-label="Entries">
            <div class="gen-row">
              <template v-if="pool[edited] === undefined">
                <span>Entries <small>{{ pool.length }}</small></span>
                <span class="picker-tools">
                  <input ref="csvInput" type="file" accept=".csv,text/csv" aria-label="CSV file" hidden @change="importCsv" />
                  <button type="button" :disabled="busy" @click="csvInput?.click()">Import CSV</button>
                  <select aria-label="Replace entries with a preset" :disabled="busy" @change="loadPreset">
                    <option value="">Presets</option>
                    <option value="alphabet">Alphabet</option>
                    <option value="countries">Countries and territories</option>
                  </select>
                  <button v-if="pool.length" type="button" :disabled="busy" @click="clearing = true">Clear</button>
                </span>
              </template>
              <template v-else>
                <span class="picker-editing"><i :style="{ background: pickerColor(edited, pool.length) }" aria-hidden="true" />{{ pool[edited] }}</span>
                <span class="picker-tools">
                  <label class="picker-weight">Weight
                    <input v-model.number="weights[edited]" class="gen-custom" :aria-label="'Weight for ' + pool[edited] + ', entry ' + (edited + 1)" type="number" min="1" :max="MAX_PICKER_WEIGHT" step="1" inputmode="numeric" />
                  </label>
                  <button type="button" class="picker-remove" @click="removeEntry(edited)">Remove</button>
                  <button type="button" @click="edited = -1">Done</button>
                </span>
              </template>
            </div>
            <div class="picker-chips">
              <button v-for="(item, index) in pool.slice(0, MAX_PICKER_ITEMS)" :key="index" type="button" class="picker-chip" :disabled="busy" :aria-pressed="edited === index"
                :style="{ '--chip': pickerColor(index, pool.length) }" @click="edited = edited === index ? -1 : index">
                {{ item }}<small v-if="Number(weights[index]) > 1">×{{ weights[index] }}</small>
              </button>
              <input ref="addInput" v-model="adding" class="picker-add" aria-label="Add an entry" placeholder="+ Add, then Enter" :disabled="busy"
                @keydown.enter.prevent="addEntries()" @paste="pasteEntries" @blur="addEntries()" />
            </div>
          </section>
          <div class="gen-box gen-plain picker-settings">
            <div class="gen-row">
              <span>Rounds</span>
              <span class="gen-step">
                <button type="button" aria-label="Fewer rounds" :disabled="busy || Number(rounds) <= 1" @click="stepRounds(-1)">−</button>
                <input v-model.number="rounds" class="gen-custom" aria-label="Rounds" type="number" min="1" :max="MAX_PICKER_ROUNDS" step="1" inputmode="numeric" :disabled="busy" />
                <button type="button" aria-label="More rounds" :disabled="busy || Number(rounds) >= MAX_PICKER_ROUNDS" @click="stepRounds(1)">+</button>
              </span>
            </div>
            <ToggleSwitch small :disabled="multiRace || busy" :checked="removing" @change="eliminations = checked($event)">Remove winners</ToggleSwitch>
          </div>
        </form>
      </div>
    </div>
    <Transition name="celebration">
      <button v-if="flood && chosen.length" type="button" class="picker-flood" :style="{ '--chosen': chosen[0].color }" aria-label="Close the winner" @click="flood = false">
        <span class="picker-confetti" aria-hidden="true"><i v-for="n in 48" :key="n" :style="{ '--n': n, left: (n * 37) % 100 + '%', background: `var(--picker-color-${n % 8})` }" /></span>
        <span class="flood-title">{{ chosen.length === 1 ? "The winner is" : "Winners" }}</span>
        <strong v-if="chosen.length === 1" class="flood-name">{{ chosen[0].name }}</strong>
        <span v-else class="flood-list">
          <b v-for="(item, index) in chosen.slice(0, 10)" :key="index">{{ index + 1 }}. {{ item.name }}</b>
          <span v-if="chosen.length > 10">and {{ chosen.length - 10 }} more</span>
        </span>
        <span class="flood-note">Press anywhere to close</span>
      </button>
    </Transition>
    <template #footer>
      <ToggleSwitch small :checked="skip" @change="emit('skip', $event)">Skip animation</ToggleSwitch>
      <p v-if="!blocked" class="gen-unsaved tight">Not saved. Copy the result before you close.</p>
      <button type="submit" :form="formId" class="pill-btn primary generate" autofocus :disabled="!!blocked || busy" :aria-busy="!!phase">{{ pickLabel }}</button>
    </template>
  </RecordDrawer>
  <ConfirmModal :open="clearing" title="Clear all entries?" message="The list and its weights will be removed."
    confirm-label="Clear entries" danger @confirm="clearList" @close="clearing = false" />
  <ConfirmModal :open="!!leaving" title="Discard chosen entries?" message="Your draw will be cleared. Copy the results first if you want to keep them."
    :confirm-label="leaving === 'page' ? 'Discard and leave' : 'Discard draw'" danger @confirm="finishClose(true)" @close="finishClose(false)" />
</template>

<style scoped>
/* The pick panel keeps one size in every mode, before, during and after a pick. */
.picker-hero { height: 288px; overflow: clip; grid-template-columns: 256px minmax(0, 1fr); align-items: center; align-content: center; column-gap: 24px; padding: 16px; }
.picker-visual { justify-self: stretch; display: grid; grid-template-columns: minmax(0, 1fr); place-items: center; height: 256px; min-width: 0; }
.picker-side { display: grid; justify-items: center; align-content: center; gap: 24px; min-width: 0; }
.picker-modes { display: flex; gap: 4px; padding: 4px; border-radius: var(--radius-full); background: var(--bg); }
.picker-modes button { min-height: 32px; padding: 0 16px; border: 0; border-radius: var(--radius-full); background: none; color: var(--muted); font: 600 12px var(--sans); cursor: pointer; }
.picker-modes button[aria-pressed="true"] { background: var(--accent); color: var(--accent-contrast); }
.picker-modes button:disabled { opacity: .4; cursor: default; }
.picker-result { display: grid; justify-items: center; align-content: center; gap: 8px; height: 96px; max-width: 100%; overflow: hidden; overflow-wrap: anywhere; }
.picker-result .error { margin: 0; }
.picker-values { min-width: 0; max-width: 100%; }
.picker-values:empty { display: none; }
.picker-chosen { display: flex; flex-wrap: wrap; justify-content: center; gap: 4px; max-height: 56px; margin: 0; padding: 0; overflow-y: auto; list-style: none; scrollbar-width: thin; }
.picker-chosen li { padding: 0 8px; border-radius: var(--radius-full); color: var(--picker-ink); font-weight: 700; line-height: 24px; }

/* Cards and the race need the width: pills above, stage, result below. */
.picker-hero:is(.cards, .race) { grid-template-columns: minmax(0, 1fr); row-gap: 8px; padding-block: 8px; }
:is(.cards, .race) .picker-side { display: contents; }
:is(.cards, .race) .picker-modes { grid-row: 1; justify-self: center; }
:is(.cards, .race) .picker-visual { grid-row: 2; height: 160px; }
:is(.cards, .race) .picker-result { grid-row: 3; justify-self: center; display: flex; justify-content: center; align-items: center; gap: 16px; height: 44px; }
:is(.cards, .race) .picker-mystery { display: none; }
:is(.cards, .race) .picker-result .gen-value { font-size: 20px; line-height: 32px; }
:is(.cards, .race) .picker-chosen { max-height: 44px; }

/* Wheel: a rim of bulbs that chase while it spins. */
.picker-wheel-box { --size: 256px; position: relative; display: grid; place-items: center; width: var(--size); height: var(--size); padding: 16px; border-radius: var(--radius-full); background: var(--picker-coal); }
.picker-bulb { position: absolute; inset: 0; margin: auto; width: 6px; height: 6px; border-radius: var(--radius-full); background: var(--picker-color-3); transform: rotate(calc(var(--n) * 15deg)) translateY(calc(var(--size) / -2 + 8px)); animation: picker-blink 1200ms steps(1) infinite; animation-delay: calc(mod(var(--n), 2) * 600ms); }
.spinning .picker-bulb { animation-duration: 400ms; animation-delay: calc(mod(var(--n), 4) * 100ms); }
.picker-wheel { container-type: inline-size; position: relative; width: 100%; height: 100%; border-radius: var(--radius-full); }
.picker-wheel.idle { animation: gen-turn 12s linear infinite; }
.wheel-label { position: absolute; max-width: 32%; overflow: hidden; color: var(--picker-ink); font-size: clamp(1px, var(--label-size), 7cqw); font-weight: 800; line-height: 1.2; white-space: nowrap; text-overflow: ellipsis; translate: -50% -50%; }
.wheel-label.winner { text-decoration: underline; text-underline-offset: 2px; }
.picker-hub { position: absolute; display: grid; place-items: center; width: 56px; height: 56px; border: 4px solid var(--picker-coal); border-radius: var(--radius-full); background: var(--bg); color: var(--accent); }
.picker-hub :deep(svg) { width: 32px; height: 32px; }
.picker-pointer { position: absolute; z-index: 1; top: 0; left: 50%; width: 32px; height: 40px; background: var(--accent); clip-path: polygon(0 0, 100% 0, 50% 100%); translate: -50% -4px; }
.spinning .picker-pointer { transform-origin: top; animation: picker-tick 160ms linear infinite alternate; }

/* Cards: a deck to shuffle and the places the picked cards are dealt to. PickerCard sizes from its wrapper. */
.picker-table { --card: 88px; display: grid; grid-template-columns: var(--card) minmax(0, 1fr); align-items: center; gap: 32px; width: 100%; height: 100%; perspective: 650px; }
.picker-deck { display: grid; width: var(--card); }
.picker-back { grid-area: 1 / 1; width: var(--card); transform: translate(calc((var(--layer) - 2) * -4px), calc((var(--layer) - 2) * -2px)) rotate(calc((var(--layer) - 2) * 3deg)); }
.picker-deck.idle .picker-back:last-child { animation: picker-bob 1600ms ease-in-out infinite; }
.picker-dealt { container-type: size; align-self: stretch; display: grid; place-items: center; min-width: 0; }
.picker-slots { --width: min(var(--card), (100cqh - var(--gap) * (var(--rows) - 1)) / var(--rows) * 5 / 7, (100cqw - var(--gap) * (var(--cols) - 1)) / var(--cols)); display: grid; grid-template-columns: repeat(var(--cols), var(--width)); gap: var(--gap); }
.deal-slot { aspect-ratio: 5 / 7; min-width: 0; }
.deal-slot:empty { border: 1px dashed var(--border); border-radius: var(--radius-md); }
.picker-table.single { grid-template-columns: minmax(0, 1fr); place-items: center; }
.picker-table.single > * { grid-area: 1 / 1; }
.picker-table.single .picker-dealt { justify-self: stretch; z-index: 1; }
.picker-table.single .deal-slot:empty { border: 0; }

/* Race. */
.picker-race { position: relative; width: 100%; height: 147px; text-align: left; }
.picker-lane { position: absolute; top: calc((100% - 21px) * var(--row)); right: 0; left: 0; height: 21px; border-bottom: 2px dashed var(--border); }
.picker-runner { position: absolute; inset: 0 128px 0 0; }
.picker-animal { display: inline-block; font-size: 16px; line-height: 19px; scale: -1 1; }
.picker-animal.idle { animation: picker-bob 1600ms ease-in-out infinite; animation-delay: calc(var(--n) * 120ms); }
.runner-label { position: absolute; top: 0; right: 0; width: 96px; padding: 0 8px; overflow: hidden; border-radius: var(--radius-full); color: var(--picker-ink); font-size: 12px; font-weight: 700; line-height: 19px; text-align: center; text-overflow: ellipsis; white-space: nowrap; }
.picker-lane.winner { z-index: 1; }
.picker-lane.winner .runner-label { outline: 2px solid var(--text); }
/* Crowded race: lanes overlap, so only the winners are named. */
.dense .picker-lane { border-bottom-width: 0; }
.dense .picker-lane:not(.winner) .runner-label { display: none; }

/* Entries: one chip per entry, in the color of its slice. */
.picker-entries small { color: var(--muted); }
.picker-entries .gen-row > span:first-child, .picker-tools > button { white-space: nowrap; }
.picker-tools { display: flex; align-items: center; gap: 8px; min-width: 0; }
.picker-tools > button, .picker-tools > select { min-height: 32px; padding: 0 16px; border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--surface); color: var(--text); font: 600 12px var(--sans); cursor: pointer; }
.picker-tools > select { max-width: 128px; }
.picker-tools > :disabled { opacity: .4; cursor: default; }
.picker-tools > .picker-remove { color: var(--danger); }
.picker-weight { display: flex; align-items: center; gap: 8px; font-size: 12px; }
.picker-editing { display: flex; align-items: center; gap: 8px; min-width: 0; overflow: hidden; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.picker-editing i { flex: none; width: 16px; height: 16px; border-radius: var(--radius-full); }
.picker-chips { display: flex; flex-wrap: wrap; align-content: start; gap: 8px; height: 72px; padding: 2px; overflow-y: auto; scrollbar-width: thin; }
.picker-chip { max-width: 100%; height: 32px; padding: 0 16px; overflow: hidden; border: 2px solid transparent; border-radius: var(--radius-full); background: var(--chip); color: var(--picker-ink); font: 700 12px var(--sans); text-overflow: ellipsis; white-space: nowrap; cursor: pointer; }
.picker-chip small { margin-left: 4px; color: inherit; }
.picker-chip[aria-pressed="true"] { border-color: var(--text); }
.picker-add { flex: 1 1 128px; min-width: 128px; height: 32px; padding: 0 16px; border: 1px dashed var(--muted); border-radius: var(--radius-full); background: none; color: var(--text); font: 12px var(--sans); }
.picker-settings { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 32px; align-items: center; }
.picker .gen-step button { background: var(--surface); }

/* The winner floods the drawer, like a new color does. */
.picker-flood { position: absolute; z-index: 2; inset: 0; display: grid; place-content: center; justify-items: center; gap: 16px; width: 100%; height: 100%; margin: 0; padding: 16px; overflow: hidden; border: 0; border-radius: var(--radius-xl); background: var(--chosen); color: var(--picker-ink); font: inherit; cursor: pointer; clip-path: circle(150% at 50% 32%); }
.celebration-leave-active { pointer-events: none; }
.celebration-enter-active, .celebration-leave-active { transition: clip-path 420ms cubic-bezier(.4, 0, .2, 1); }
.celebration-enter-from, .celebration-leave-to { clip-path: circle(0 at 50% 32%); }
.flood-title { font-size: 16px; font-weight: 700; }
.flood-name { max-width: 100%; overflow-wrap: anywhere; font: 800 64px/1.1 var(--sans); animation: picker-pop 480ms cubic-bezier(.2, 1.6, .4, 1) 200ms backwards; }
.flood-list { display: grid; justify-items: center; gap: 4px; max-width: 100%; overflow-wrap: anywhere; font-size: 20px; }
.flood-note { font-size: 12px; }
.picker-confetti { position: absolute; inset: 0; pointer-events: none; }
.picker-confetti i { position: absolute; top: -16px; width: 8px; height: 16px; filter: brightness(.7); animation: picker-fall 2400ms linear infinite; animation-delay: calc(var(--n) * -170ms); }

@keyframes picker-bob { 50% { translate: 0 -8px; } }
@keyframes picker-blink { 50% { opacity: .2; } }
@keyframes picker-tick { to { rotate: 12deg; } }
@keyframes picker-pop { from { opacity: 0; scale: .4; translate: 0 32px; } }
@keyframes picker-fall { to { top: 100%; rotate: 540deg; } }

@container (max-width: 799px) {
  .picker .gen-box { padding-block: 8px; }
  .picker, .picker .gen, .picker .gen-options { gap: 8px; }
}
/* Full screen: the stage on the left, entries and settings on the right. */
@container (min-width: 800px) {
  .picker-hero, .picker-hero:is(.cards, .race) { height: 100%; grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr) auto; justify-items: center; row-gap: 16px; }
  .picker-side { display: contents; }
  .picker-modes { grid-row: 1; }
  .picker-visual, :is(.cards, .race) .picker-visual { grid-row: 2; height: max(256px, min(448px, 100dvh - 432px)); }
  .picker-result, :is(.cards, .race) .picker-result { grid-row: 3; height: 96px; }
  .picker-wheel-box { --size: max(256px, min(448px, 100dvh - 432px)); }
  .picker-table { --card: 160px; gap: 64px; }
  .picker-race { height: 100%; }
  .picker-lane { height: 32px; top: calc((100% - 32px) * var(--row)); }
  .picker-animal { font-size: 32px; line-height: 30px; }
  .runner-label { top: 6px; }
  .picker .gen-options { grid-template-rows: minmax(0, 1fr) auto; align-content: stretch; }
  .picker-entries { grid-template-rows: auto minmax(0, 1fr); }
  .picker-chips { contain: size; height: auto; min-height: 256px; }
  .picker-settings { grid-template-columns: minmax(0, 1fr); gap: 8px; }
}
/* Phone. */
@container (max-width: 420px) {
  .picker-hero, .picker-hero:is(.cards, .race) { height: 244px; grid-template-columns: minmax(0, 1fr); row-gap: 8px; padding: 8px; }
  .picker-side { display: contents; }
  .picker-modes { grid-row: 1; justify-self: center; padding: 2px; }
  .picker-modes button { min-height: 44px; }
  .picker-visual, :is(.cards, .race) .picker-visual { grid-row: 2; height: 118px; }
  .picker-result, :is(.cards, .race) .picker-result { grid-row: 3; justify-self: center; display: flex; justify-content: center; align-items: center; gap: 8px; height: 44px; }
  .picker-mystery { display: none; }
  .picker-wheel-box { --size: 118px; padding: 12px; }
  .picker-hub { width: 32px; height: 32px; }
  .picker-hub :deep(svg) { width: 16px; height: 16px; }
  .picker-pointer { width: 24px; height: 28px; }
  .picker-table { --card: 72px; gap: 16px; }
  .picker-race { height: 112px; }
  .picker-lane { height: 16px; top: calc((100% - 16px) * var(--row)); }
  .picker-animal, .runner-label { line-height: 14px; }
  .picker-chips { height: 48px; }
  .picker-settings { grid-template-columns: minmax(0, 1fr); gap: 0; }
  .picker-entries .gen-row { flex-wrap: wrap; }
  .picker-tools > button, .picker-tools > select { min-height: 44px; padding: 0 8px; }
}
</style>

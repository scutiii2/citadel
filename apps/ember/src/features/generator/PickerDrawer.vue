<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { ConfirmModal, CopyButton, PanelHelp, RecordDrawer, ToggleSwitch } from "@citadel/ui";
import { McpServerClient } from "../../api/tools/McpServerClient";
import { checked } from "../../utils/browser/dom";
import { errorMessage } from "../../utils/errors";
import PickerCard from "./PickerCard.vue";
import { MAX_PICKER_ITEMS, MAX_PICKER_ITEM_LENGTH, MAX_PICKER_ROUNDS, MAX_PICKER_WEIGHT, pickerCsv, pickerLines, pickerPreset } from "./pickerInput";
import { movePickerCard, pausePicker, PICKER_ANIMALS, pickerColor, racePicker } from "./pickerMotion";

const emit = defineEmits<{ close: [] }>();
const server = new McpServerClient();
const formId = useId();
const fileId = useId();
const resultsId = useId();
const list = ref("");
const draftList = ref<string>();
const listEditor = ref<HTMLTextAreaElement>();
const editListButton = ref<HTMLButtonElement>();
const csvInput = ref<HTMLInputElement>();
const pool = computed(() => pickerLines(list.value));
const rounds = ref<number | string>(1);
const eliminations = ref(true);
const weights = ref<(number | string)[]>([]);
const style = ref<"wheel" | "cards" | "race">("wheel");
const mode = computed(() => Number(rounds.value) > 1 && style.value === "wheel" ? "cards" : style.value);
const multiRace = computed(() => mode.value === "race" && Number(rounds.value) > 1);
const removing = computed(() => multiRace.value || eliminations.value);
const latest = ref<{ mode: typeof mode.value; weights: number[]; entries: string[] }>();
const stageMode = computed(() => phase.value ? latest.value?.mode ?? mode.value : mode.value);
const visualRun = computed(() => latest.value?.mode === stageMode.value ? latest.value : undefined);
const stageEntries = computed(() => visualRun.value?.entries ?? pool.value.slice(0, MAX_PICKER_ITEMS));
const importing = ref(false);
const phase = ref<"preview" | "settle">();
const error = ref("");
const chosen = ref<string[]>([]);
const stage = ref<HTMLElement>();
const wheel = ref<HTMLElement>();
const wheelAngle = ref(0);
const winnerIndex = ref(-1);
const racePositions = ref<number[]>([]);
const raceFinishers = ref<number[]>([]);
const dealt = ref<number[]>([]);
const revealFrom = ref(Infinity);
const cardLead = ref<number>();
const deckOrder = ref<number[]>([]);
const progress = ref("");
const deck = computed(() => {
  const naturalOrder = stageEntries.value.map((_, index) => index);
  const order = deckOrder.value.length === naturalOrder.length ? deckOrder.value : naturalOrder;
  const available = order.filter(index => !removing.value || !dealt.value.includes(index));
  const lead = cardLead.value;
  if (lead === undefined) return available.slice(0, 5).reverse();
  const leadingCards = available.filter(index => index !== lead).slice(0, 4);
  leadingCards.splice(dealCount.value === 1 ? 2 : 0, 0, lead);
  return leadingCards.reverse();
});
const dealCount = computed(() => Math.max(1, dealt.value.length, Math.min(MAX_PICKER_ROUNDS, Math.floor(Number(rounds.value)) || 1)));
const dealLayout = computed(() => {
  const count = dealCount.value;
  const columns = count <= 4 ? count : Math.ceil(Math.sqrt(count * 1.6));
  const rows = Math.ceil(count / columns);
  const gap = count > 16 ? 3 : 8;
  return { "--deal-cols": columns, "--deal-gap": `${gap}px`, "--deal-width": `${Math.min(114, (240 - gap * (rows - 1)) / rows * 5 / 7)}px` };
});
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

watch([pool, weights], () => {
  latest.value = undefined;
  wheelAngle.value = 0;
  winnerIndex.value = -1;
  racePositions.value = [];
  raceFinishers.value = [];
  dealt.value = [];
  deckOrder.value = [];
  revealFrom.value = Infinity;
}, { deep: true });

const blocked = computed(() => {
  if (draftList.value !== undefined) return "Apply or cancel your list edits first.";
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

async function editList(): Promise<void> {
  draftList.value = list.value;
  await nextTick();
  listEditor.value?.focus();
}

async function finishListEdit(apply: boolean): Promise<void> {
  if (apply && draftList.value !== undefined) {
    list.value = draftList.value;
    error.value = "";
  }
  draftList.value = undefined;
  await nextTick();
  editListButton.value?.focus();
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
  if (preset === "alphabet" || preset === "countries") list.value = pickerPreset(preset);
  control.value = "";
  error.value = "";
}

async function importCsv(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || importing.value || phase.value || draftList.value !== undefined) return;
  importing.value = true;
  error.value = "";
  try {
    if (file.size > 1024 * 1024) throw new Error("Choose a CSV file under 1 MB.");
    const entries = pickerCsv(await file.text());
    if (active) list.value = entries.join("\n");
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

async function settleCards(indices: number[]): Promise<void> {
  const count = indices.length;
  const animated = !!stage.value?.animate;
  for (const index of indices) {
    if (!active) return;
    cardLead.value = index;
    await nextTick();
    const source = stage.value?.querySelector<HTMLElement>(".picker-deck .picker-card[data-lead]");
    const start = source?.getBoundingClientRect();
    dealt.value.push(index);
    cardLead.value = undefined;
    await nextTick();
    const card = stage.value?.querySelectorAll<HTMLElement>(".deal-slot .picker-card")[dealt.value.length - 1];
    if (card && start && animated) {
      const end = card.getBoundingClientRect();
      const x = start.left + (start.width - end.width) / 2 - end.left;
      const y = start.top + (start.height - end.height) / 2 - end.top;
      const transforms = count === 1 ? ["translateY(-82px) rotate(-4deg)", "rotate(0deg)"]
        : [`translate(${x}px, ${y}px) rotate(-8deg)`, `translate(${x * .45}px, ${y * .45 - 15}px) rotate(4deg)`, "rotate(0deg)"];
      if (count === 1) transforms.unshift("rotate(0deg)");
      await movePickerCard(card, transforms, count === 1 ? 620 : Math.max(65, Math.min(245, 2600 / count)));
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

async function previewShuffle(): Promise<void> {
  if (!stage.value?.animate || deckOrder.value.length < 2) {
    await pausePicker(450);
    return;
  }
  for (const side of [-1, 1, 1, -1, 1]) {
    const back = stage.value?.querySelector<HTMLElement>(".picker-deck .picker-card");
    if (!active || phase.value !== "preview" || !back) return;
    const index = deck.value[0];
    const distance = Math.min(83, (stage.value?.clientWidth ?? 0) * .15);
    const outside = `translate(${side * distance}px, -10px) rotate(${side * 21}deg)`;
    await movePickerCard(back, [getComputedStyle(back).transform, outside], 145, "ease-out");
    deckOrder.value = [index, ...deckOrder.value.filter(entry => entry !== index)];
    await nextTick();
    await movePickerCard(back, [outside, "rotate(0deg)"], 155);
  }
}

async function draw(): Promise<void> {
  if (blocked.value || phase.value || importing.value) return;
  const entries = pool.value;
  const count = Number(rounds.value);
  const remove = removing.value;
  const run = { mode: mode.value, weights: weights.value.map(Number), entries } as const;
  latest.value = run;
  phase.value = "preview";
  error.value = "";
  wheelAngle.value = 0;
  winnerIndex.value = -1;
  racePositions.value = [];
  raceFinishers.value = [];
  dealt.value = [];
  deckOrder.value = entries.map((_, index) => index);
  revealFrom.value = Infinity;
  progress.value = "";
  try {
    const pending = server.runTool("tool_gen_pickItems", { pool: entries, rounds: count, eliminations: remove, weights: run.weights });
    const preview = nextTick().then(() => {
      if (!active) return;
      stage.value?.scrollIntoView?.({ block: "nearest" });
      if (run.mode === "wheel") {
        wheelMotion = wheel.value?.animate?.([{ transform: "rotate(0deg)" }, { transform: "rotate(360deg)" }],
          { duration: 700, iterations: 4, fill: "forwards" });
      }
      if (run.mode === "cards") return previewShuffle();
      return pausePicker(450);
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
    if (run.mode === "wheel") {
      await settleWheel(indices[0]);
      winnerIndex.value = indices[0];
    }
    if (run.mode === "cards") await settleCards(indices);
    if (run.mode === "race") {
      const racers = [...(stage.value?.querySelectorAll<HTMLElement>(".picker-runner") ?? [])];
      const positions: number[] = [];
      await racePicker(racers, indices, rank => {
        raceFinishers.value.push(indices[rank]);
        progress.value = `${raceFinishers.value.length} of ${count} finished…`;
      }, positions);
      racePositions.value = positions;
      await nextTick();
      racers.forEach(racer => racer.getAnimations?.().forEach(animation => animation.cancel()));
    }
    if (active) chosen.value = values;
  } catch (err) {
    if (active) error.value = errorMessage(err);
    stage.value?.getAnimations?.({ subtree: true }).forEach(animation => animation.cancel());
  } finally {
    stopWheel();
    phase.value = undefined;
  }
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
  <RecordDrawer open title="Picker" :note="blocked" @close="requestClose">
    <template #help>
      <PanelHelp title="Picker">Draw one entry per round. Higher weights make an entry more likely to be picked. Duplicate entries each get their own chance.</PanelHelp>
    </template>
    <div class="picker-layout">
      <div class="picker-draw">
      <h3 class="picker-heading">Draw</h3>
      <section ref="stage" class="picker-stage" aria-label="Picker results">
        <fieldset class="picker-modes" aria-label="Animation" :disabled="!!phase || importing">
          <button v-if="Number(rounds) <= 1" type="button" class="pill-btn" :aria-pressed="mode === 'wheel'" autofocus @click="style = 'wheel'">Wheel</button>
          <button type="button" class="pill-btn" :aria-pressed="mode === 'cards'" @click="style = 'cards'">Card shuffle</button>
          <button type="button" class="pill-btn" :aria-pressed="mode === 'race'" @click="style = 'race'">Animal race</button>
        </fieldset>
        <div class="picker-visual" :class="[stageMode, phase]" aria-hidden="true">
          <div v-if="stageMode === 'wheel'" class="picker-wheel-box">
            <div class="picker-pointer" />
            <div ref="wheel" class="picker-wheel" :style="{ background: wheelFill, transform: `rotate(${wheelAngle}deg)` }">
              <span v-for="(label, index) in wheelLabels" :key="index" class="wheel-label" :class="{ winner: winnerIndex === index }" :style="label.style" :title="label.text">{{ label.text }}</span>
              <span class="wheel-hub" />
            </div>
          </div>
          <div v-else-if="stageMode === 'race'" class="picker-race">
            <div class="course-labels"><span>Start</span><span>Finish</span></div>
            <div class="race-course" :style="{ '--count': stageEntries.length }" :class="{ dense: stageEntries.length > 9 }">
              <div v-for="(entry, index) in stageEntries" :key="index" class="picker-runner" :class="{ winner: raceFinishers.includes(index) }"
                :style="{ '--row': stageEntries.length === 1 ? .5 : index / (stageEntries.length - 1), '--finish': (racePositions[index] ?? 0) + '%' }">
                <span class="runner-avatar">
                  <span class="runner-label" :title="entry">{{ entry }}</span>
                  <span class="picker-animal">{{ PICKER_ANIMALS[index % PICKER_ANIMALS.length] }}</span>
                </span>
              </div>
            </div>
          </div>
          <div v-else class="picker-table" :class="{ single: dealCount === 1 }">
            <div class="picker-deck">
              <PickerCard v-for="(entry, index) in deck" :key="entry" :color="pickerColor(entry, stageEntries.length)"
                :data-lead="cardLead === entry ? '' : undefined" :style="{ '--layer': index - deck.length + 1, zIndex: index + 1 }" />
            </div>
            <div class="picker-dealt" :style="dealLayout">
              <div v-for="slot in dealCount" :key="slot" class="deal-slot">
                <PickerCard v-if="dealt[slot - 1] !== undefined" :color="pickerColor(dealt[slot - 1], stageEntries.length)"
                  :name="slot - 1 >= revealFrom ? stageEntries[dealt[slot - 1]] : undefined" :rank="dealCount > 1 ? slot : undefined" />
              </div>
            </div>
          </div>
        </div>
        <div class="picker-result">
          <div v-if="chosen.length && !phase" class="picker-result-heading">
            <h4 :id="resultsId">{{ chosen.length === 1 ? 'Chosen entry' : 'Chosen entries' }}</h4>
            <CopyButton :text="chosen.join('\n')" label="Copy chosen entries" />
          </div>
          <p v-if="importing" class="picker-note" role="status">Reading CSV…</p>
          <p v-if="error" class="picker-error" role="alert">{{ error }}</p>
          <div class="picker-result-values" role="status">
            <p v-if="phase" class="picker-note">{{ progress || 'Picking…' }}</p>
            <ol v-else-if="chosen.length" role="list" tabindex="0" :aria-labelledby="resultsId">
              <li v-for="(value, index) in chosen" :key="index"><span>{{ value }}</span></li>
            </ol>
            <p v-else-if="!error" class="picker-note">Results appear here after the draw.</p>
          </div>
        </div>
      </section>
      </div>
      <form :id="formId" class="picker-settings" novalidate @submit.prevent="draw">
        <fieldset :disabled="!!phase || importing">
          <section class="picker-config" aria-label="Configuration">
            <h3 class="picker-heading">Configuration</h3>
            <label class="picker-field picker-rounds">Rounds
              <input v-model.number="rounds" type="number" min="1" :max="MAX_PICKER_ROUNDS" step="1" inputmode="numeric" />
            </label>
            <div class="picker-elimination"><ToggleSwitch small :disabled="multiRace" :checked="removing" @change="eliminations = checked($event)">Remove winners</ToggleSwitch></div>
            <p v-if="multiRace" class="picker-note">Each racer can finish once.</p>
          </section>
          <section class="picker-entries" aria-label="Entries">
            <div class="picker-entry-heading">
              <h3>Entries <span class="picker-note">{{ pool.length }} {{ pool.length === 1 ? 'entry' : 'entries' }}</span></h3>
              <button ref="editListButton" type="button" class="picker-control" :aria-expanded="draftList !== undefined" :aria-controls="draftList !== undefined ? formId + '-editor' : undefined" @click="draftList === undefined ? editList() : finishListEdit(false)">Edit list</button>
            </div>
            <div v-if="draftList === undefined" class="picker-options">
              <input :id="fileId" ref="csvInput" type="file" accept=".csv,text/csv" aria-label="CSV file" hidden @change="importCsv" />
              <button type="button" class="picker-control picker-upload" @click="csvInput?.click()">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 16V4m-4 4 4-4 4 4M5 16v4h14v-4" /></svg>
                Import CSV
              </button>
              <select class="picker-control" aria-label="Replace entries with a preset" @change="loadPreset">
                <option value="">Presets</option>
                <option value="alphabet">Alphabet</option>
                <option value="countries">Countries and territories</option>
              </select>
            </div>
            <div v-if="draftList !== undefined" :id="formId + '-editor'" class="picker-editor">
              <label class="picker-field">One entry per line
                <textarea ref="listEditor" v-model="draftList" rows="6" maxlength="200500" :aria-describedby="formId + '-input-help'" />
              </label>
              <p :id="formId + '-input-help'" class="picker-note">Paste or type your entries.</p>
              <div class="picker-editor-actions">
                <button type="button" class="picker-control" @click="finishListEdit(false)">Cancel</button>
                <button type="button" class="pill-btn primary" @click="finishListEdit(true)">Apply list</button>
              </div>
            </div>
            <div v-if="draftList === undefined && pool.length && pool.length <= MAX_PICKER_ITEMS" class="picker-entry-list">
              <div class="picker-weight picker-weight-head" aria-hidden="true"><span /><span>Entry</span><span>Weight</span></div>
              <div class="picker-weights">
                <label v-for="(item, index) in pool" :key="index" class="picker-weight">
                  <i aria-hidden="true" :style="{ background: pickerColor(index, pool.length) }" />
                  <span>{{ item }}</span>
                  <input v-model.number="weights[index]" :aria-label="'Weight for ' + item + ', entry ' + (index + 1)" type="number" min="1" :max="MAX_PICKER_WEIGHT" step="1" inputmode="numeric" />
                </label>
              </div>
            </div>
            <p v-else-if="!pool.length && draftList === undefined" class="picker-note picker-empty">Add entries to start a draw.</p>
          </section>
        </fieldset>
      </form>
    </div>
    <template #footer>
      <button type="submit" :form="formId" class="pill-btn primary" :disabled="!!blocked || !!phase || importing" :aria-busy="!!phase">Pick {{ Number(rounds) === 1 ? 'entry' : 'entries' }}</button>
    </template>
  </RecordDrawer>
  <ConfirmModal :open="!!leaving" title="Discard chosen entries?" message="Your draw will be cleared. Copy the results first if you want to keep them."
    :confirm-label="leaving === 'page' ? 'Discard and leave' : 'Discard draw'" danger @confirm="finishClose(true)" @close="finishClose(false)" />
</template>

<style scoped>
.picker-layout { display: grid; gap: 24px; max-width: 1120px; margin-inline: auto; }
.picker-draw { container-type: inline-size; display: grid; gap: 10px; min-width: 0; }
.picker-layout fieldset { min-width: 0; padding: 0; margin: 0; border: 0; }
.picker-settings fieldset { display: grid; grid-template-columns: minmax(0, .8fr) minmax(0, 1.2fr); gap: 24px 34px; align-items: start; }
.picker-config, .picker-entries { display: grid; gap: 10px; min-width: 0; }
.picker-layout h3 { margin: 0; font-size: 1.12rem; font-weight: 680; }
.picker-layout .picker-heading, .picker-entry-heading { min-height: 44px; align-content: center; }
.picker-entry-heading { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.picker-entries h3 span { margin-inline-start: 6px; font-weight: 400; }
.picker-field { display: grid; gap: 6px; min-width: 0; font-size: .9rem; }
.picker-rounds { grid-template-columns: minmax(0, 1fr) 5rem; align-items: center; min-height: 52px; border-block-start: 1px solid var(--border); }
.picker-elimination { border-block: 1px solid var(--border); padding-block: 8px; min-height: 49px; display: flex; align-items: center; }
.picker-elimination :deep(.toggle.small) { --w: 39px; --h: 23px; width: 100%; min-height: 44px; flex-direction: row-reverse; justify-content: space-between; }
.picker-field :is(input, textarea, select), .picker-weight input { width: 100%; min-width: 0; min-height: 44px; }
.picker-options { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.picker-options select { flex: 1 1 120px; min-width: min(100%, 120px); max-width: min(100%, 190px); }
.picker-control, .picker-result :deep(.copy) { display: inline-flex; align-items: center; justify-content: center; gap: 7px; min-height: 44px; padding-inline: 12px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); font: 600 .84rem/1.3 var(--sans); }
button.picker-control, select.picker-control { cursor: pointer; }
.picker-control:hover:not(:disabled), .picker-result :deep(.copy:hover) { background: var(--surface); border-color: var(--muted); }
.picker-control:disabled { color: var(--muted); cursor: not-allowed; }
.picker-upload svg { width: 17px; height: 17px; flex: none; fill: none; stroke: currentColor; stroke-width: 1.65; stroke-linecap: round; stroke-linejoin: round; }
.picker-editor { display: grid; gap: 8px; padding: 14px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--surface); }
.picker-editor textarea { min-height: 132px; padding: 10px 12px; resize: vertical; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); caret-color: var(--accent); font: .93rem/1.55 var(--sans); overflow-y: auto; scrollbar-gutter: stable; }
.picker-editor textarea:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.picker-editor-actions { display: flex; justify-content: end; flex-wrap: wrap; gap: 8px; }
.picker-editor-actions .primary { min-height: 44px; }
.picker-note, .picker-error { margin: 0; overflow-wrap: anywhere; font-size: .88rem; }
.picker-note { color: var(--muted); }
.picker-error { color: var(--danger); }
.picker-entry-list, .picker-empty { border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg); }
.picker-empty { padding: 12px; }
.picker-weight { display: grid; grid-template-columns: 9px minmax(0, 1fr) 76px; align-items: center; gap: 11px; min-height: 50px; padding: 3px 12px; overflow-wrap: anywhere; font-size: .9rem; }
.picker-weights .picker-weight { border-block-start: 1px solid var(--border); }
.picker-weight-head { min-height: 35px; border-radius: var(--radius-lg) var(--radius-lg) 0 0; background: var(--surface); color: var(--muted); font-size: .78rem; }
.picker-weight-head span:last-child { text-align: center; }
.picker-weight input { width: 64px; justify-self: center; text-align: center; font-variant-numeric: tabular-nums; background: var(--surface); }
.picker-weight i { width: 9px; aspect-ratio: 1; border-radius: var(--radius-full); }
.picker-stage { display: grid; grid-template-columns: minmax(0, 1fr); min-width: 0; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--surface); }
.picker-layout .picker-modes { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 6px; padding: 8px; border-block-end: 1px solid var(--border); border-radius: var(--radius-lg) var(--radius-lg) 0 0; background: var(--bg); }
.picker-modes button { min-height: 44px; border: 1px solid transparent; border-radius: var(--radius-md); background: transparent; font-weight: 610; }
.picker-modes button:hover:not(:disabled) { background: var(--surface); }
.picker-modes [aria-pressed=true] { color: var(--accent); border-color: var(--accent); background: color-mix(in srgb, var(--accent) 10%, var(--bg)); }
.picker-visual { position: relative; display: grid; place-items: center; min-width: 0; min-height: 320px; padding: 24px 16px; overflow: clip; }
.picker-wheel-box { position: relative; width: min(100%, 272px); aspect-ratio: 1; padding: 7px; border-radius: var(--radius-full); border: 1px solid var(--border); background: var(--bg); }
.picker-wheel { container-type: inline-size; position: relative; display: grid; place-items: center; width: 100%; height: 100%; border-radius: var(--radius-full); }
.wheel-hub { width: 30%; aspect-ratio: 1; border-radius: var(--radius-full); border: 1px solid var(--border); background: var(--surface); }
.wheel-label { position: absolute; max-width: 28%; overflow: hidden; color: var(--picker-ink); font-size: clamp(1px, var(--label-size), .82rem); font-weight: 690; line-height: 1; white-space: nowrap; text-overflow: ellipsis; translate: -50% -50%; }
.wheel-label.winner { text-decoration: underline; text-underline-offset: 2px; }
.picker-pointer { position: absolute; z-index: 1; top: -5px; left: 50%; width: 23px; height: 24px; background: var(--accent); clip-path: polygon(0 0, 100% 0, 50% 100%); translate: -50% 0; }
.picker-race { --start-inset: clamp(32px, 7%, 48px); --finish-inset: clamp(24px, 5%, 38px); width: 100%; }
.course-labels { display: flex; justify-content: space-between; padding-inline: calc(var(--start-inset) - 12px) calc(var(--finish-inset) - 13px); margin-bottom: 6px; color: var(--muted); font-size: .75rem; }
.race-course { position: relative; height: clamp(90px, calc(18px + var(--count) * 45px), 266px); overflow: clip; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); }
.race-course::before, .race-course::after { content: ""; position: absolute; inset-block: 0; border-inline-start: 2px dashed var(--muted); }
.race-course::before { left: var(--start-inset); }
.race-course::after { right: var(--finish-inset); border-color: var(--accent); }
.picker-runner { position: absolute; top: calc(4px + (100% - 45px) * var(--row)); left: var(--start-inset); width: calc(100% - var(--start-inset) - var(--finish-inset)); height: 38px; transform: translateX(var(--finish)); }
.runner-avatar { position: absolute; left: 0; translate: -50% 0; display: grid; justify-items: center; gap: 1px; line-height: 1; }
.runner-label { max-width: 70px; padding: 2px 4px; border-radius: var(--radius-sm); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; color: var(--text); background: var(--bg); font-size: .73rem; }
.picker-animal { font-size: 1.55rem; transform: scaleX(-1); }
.dense .runner-label { font-size: .62rem; }
.dense .picker-animal { font-size: 1.12rem; }
.picker-runner.winner { z-index: 1; }
.picker-runner.winner .runner-label { color: var(--accent-contrast); background: var(--accent); }
.preview .picker-animal { animation: picker-ready .45s ease-in-out 4 alternate; }
@keyframes picker-ready { to { translate: 0 -4px; } }
.picker-table { display: grid; grid-template-columns: minmax(50px, 20%) minmax(0, 1fr); align-items: center; gap: clamp(8px, 3vw, 28px); width: min(100%, 750px); }
.picker-table.single { grid-template-columns: 1fr; width: min(100%, 416px); }
.picker-table.single > * { grid-area: 1 / 1; }
.picker-deck { display: grid; place-items: center; min-width: 0; min-height: 207px; perspective: 650px; }
.picker-deck .picker-card { grid-area: 1 / 1; width: min(90%, 114px); transform: translate(calc(var(--layer) * -7px), calc(var(--layer) * 4px)) rotate(calc(var(--layer) * 4deg)); }
.picker-dealt { display: grid; grid-template-columns: repeat(var(--deal-cols), minmax(0, var(--deal-width))); justify-content: center; gap: var(--deal-gap); min-width: 0; pointer-events: none; }
.picker-table.single .picker-dealt { z-index: 6; }
.deal-slot { display: grid; align-items: center; aspect-ratio: 5 / 7; min-width: 0; perspective: 650px; }
.picker-table:not(.single) .deal-slot:empty { border: 1px dashed var(--border); border-radius: var(--radius-md); }
.picker-result { display: grid; align-content: start; gap: 8px; min-height: 70px; min-width: 0; padding: 12px 16px; border-block-start: 1px solid var(--border); border-radius: 0 0 var(--radius-lg) var(--radius-lg); background: var(--bg); overflow-wrap: anywhere; }
.picker-result-heading { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.picker-result-values { min-width: 0; }
.picker-result h4 { margin: 0; color: var(--muted); font-size: .84rem; font-weight: 650; }
.picker-result ol { display: flex; flex-wrap: wrap; gap: 5px 7px; max-block-size: 116px; padding: 1px 5px 1px 1px; margin: 0; overflow-y: auto; scrollbar-gutter: stable; list-style: none; counter-reset: picker-rank; }
.picker-result li { counter-increment: picker-rank; display: flex; align-items: baseline; gap: 5px; min-width: 0; padding: 3px 8px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface); font-size: .88rem; font-weight: 620; }
.picker-result li span { min-width: 0; }
.picker-result li::before { content: counter(picker-rank) "."; flex: none; color: var(--muted); font-size: .78rem; }
.picker-result :deep(.copy) { flex: none; }
.picker-result :deep(.copy.idle::after) { content: "Copy"; }
.picker-result :deep(.copy.failed) { color: var(--danger); }
@container (min-width: 700px) {
  .picker-stage { grid-template-columns: minmax(0, 1fr) minmax(220px, 26%); }
  .picker-result { border-block-start: 0; border-inline-start: 1px solid var(--border); border-radius: 0 0 var(--radius-lg) 0; }
  .picker-result ol { display: grid; max-block-size: 240px; }
}
@media (max-width: 640px) {
  .picker-settings fieldset { grid-template-columns: minmax(0, 1fr); }
  .picker-visual { min-height: 270px; padding: 18px 8px; }
  .picker-wheel-box { width: min(100%, 230px); }
  .runner-label { max-width: 60px; }
}
</style>

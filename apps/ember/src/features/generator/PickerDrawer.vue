<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { ConfirmModal, CopyButton, PanelHelp, RecordDrawer, ToggleSwitch } from "@citadel/ui";
import { McpServerClient } from "../../api/tools/McpServerClient";
import { checked } from "../../utils/browser/dom";
import { errorMessage } from "../../utils/errors";
import { MAX_PICKER_ITEMS, MAX_PICKER_ITEM_LENGTH, MAX_PICKER_ROUNDS, MAX_PICKER_WEIGHT, pickerCsv, pickerLines, pickerPreset } from "./pickerInput";

const emit = defineEmits<{ close: [] }>();
const server = new McpServerClient();
const formId = useId();
const fileId = useId();
const list = ref("");
const pool = computed(() => pickerLines(list.value));
const rounds = ref<number | string>(1);
const eliminations = ref(true);
const weights = ref<(number | string)[]>([]);
const style = ref<"wheel" | "cards" | "race">("wheel");
const mode = computed(() => Number(rounds.value) > 1 ? "gacha" : style.value);
const latest = ref<{ mode: typeof mode.value; weights: number[]; entries: string[] }>();
const stageMode = computed(() => latest.value?.mode ?? mode.value);
const importing = ref(false);
const phase = ref<"preview" | "settle">();
const error = ref("");
const chosen = ref<string[]>([]);
const stage = ref<HTMLElement>();
const wheel = ref<HTMLElement>();
const wheelAngle = ref(0);
const raceWinner = ref(-1);
const animals = ["🐇", "🐢", "🦊"];
const wheelColors = ["var(--accent)", "var(--context-agents)", "var(--context-builtin-tools)", "var(--muted)"];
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

const blocked = computed(() => {
  if (!pool.value.length) return "Add at least one entry.";
  if (pool.value.length > MAX_PICKER_ITEMS) return `Use at most ${MAX_PICKER_ITEMS} entries.`;
  if (pool.value.some(item => [...item].length > MAX_PICKER_ITEM_LENGTH)) return `Use at most ${MAX_PICKER_ITEM_LENGTH} characters per entry.`;
  if (typeof rounds.value !== "number" || !Number.isInteger(rounds.value) || rounds.value < 1 || rounds.value > MAX_PICKER_ROUNDS) {
    return `Choose 1 to ${MAX_PICKER_ROUNDS} rounds.`;
  }
  if (eliminations.value && rounds.value > pool.value.length) return "Choose fewer rounds or turn off elimination.";
  if (weights.value.some(weight => typeof weight !== "number" || !Number.isInteger(weight) || weight < 1 || weight > MAX_PICKER_WEIGHT)) {
    return `Use whole-number weights from 1 to ${MAX_PICKER_WEIGHT}.`;
  }
  return "";
});

const segments = computed(() => {
  const values = latest.value?.weights ?? weights.value.slice(0, MAX_PICKER_ITEMS).map(value => Number(value) > 0 ? Number(value) : 1);
  const total = values.reduce((sum, weight) => sum + weight, 0);
  let end = 0;
  return values.map(weight => {
    const start = end;
    end += weight / total * 360;
    return { start, end };
  });
});
const wheelFill = computed(() => segments.value.length > 1
  ? `conic-gradient(${segments.value.map(({ start, end }, index, all) => {
    const color = index === all.length - 1 && index % wheelColors.length === 0 ? 1 : index % wheelColors.length;
    return `${wheelColors[color]} ${start}deg ${end}deg`;
  }).join(", ")})`
  : segments.value.length ? "var(--accent)" : "var(--border)");
const wheelLabels = computed(() => {
  if (segments.value.length > 8) return [];
  const entries = latest.value?.entries ?? pool.value;
  return segments.value.flatMap(({ start, end }, index) => {
    if (end - start < 32) return [];
    const angle = (start + end) * Math.PI / 360;
    return [{ text: entries[index], left: `${50 + Math.sin(angle) * 34}%`, top: `${50 - Math.cos(angle) * 34}%` }];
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
  if (!file || importing.value || phase.value) return;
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

function pause(ms: number): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, ms));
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
  const arrival = (Math.floor(current / 360) + 2) * 360 + target;
  wheelAngle.value = target;
  wheelMotion = wheel.value?.animate?.(
    [{ transform: `rotate(${current}deg)` }, { transform: `rotate(${arrival}deg)` }],
    { duration: 850, easing: "cubic-bezier(.15,.65,.14,1)", fill: "forwards" },
  );
  await wheelMotion?.finished.catch(() => undefined);
  stopWheel();
}

async function draw(): Promise<void> {
  if (blocked.value || phase.value || importing.value) return;
  const entries = pool.value;
  const count = Number(rounds.value);
  const remove = eliminations.value;
  const run = { mode: mode.value, weights: weights.value.map(Number), entries } as const;
  latest.value = run;
  phase.value = "preview";
  error.value = "";
  wheelAngle.value = 0;
  raceWinner.value = -1;
  try {
    const pending = server.runTool("tool_gen_pickItems", { pool: entries, rounds: count, eliminations: remove, weights: run.weights });
    const preview = nextTick().then(() => {
      if (!active) return;
      stage.value?.scrollIntoView?.({ block: "nearest" });
      if (run.mode === "wheel") {
        wheelMotion = wheel.value?.animate?.([{ transform: "rotate(0deg)" }, { transform: "rotate(360deg)" }],
          { duration: 700, iterations: 4, fill: "forwards" });
      }
      return pause(450);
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
    if (run.mode === "wheel") await settleWheel(indices[0]);
    if (run.mode === "cards") await pause(340);
    if (run.mode === "race") {
      raceWinner.value = indices[0] % animals.length;
      await pause(720);
    }
    if (active) chosen.value = values;
  } catch (err) {
    if (active) error.value = errorMessage(err);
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
  resolveLeave?.(false);
});
</script>

<template>
  <RecordDrawer open title="Picker" :note="blocked" @close="requestClose">
    <template #help>
      <PanelHelp title="Picker">Draw one entry per round. Higher weights make an entry more likely to be picked. Duplicate entries each get their own chance.</PanelHelp>
    </template>
    <div class="picker-layout">
      <form :id="formId" novalidate @submit.prevent="draw">
        <fieldset :disabled="!!phase || importing">
          <label class="picker-field">Entries
            <textarea v-model="list" rows="7" maxlength="200500" :aria-describedby="formId + '-input-help'" autofocus />
          </label>
          <p :id="formId + '-input-help'" class="picker-note">One entry per line. Each nonblank CSV cell becomes an entry.</p>
          <div class="picker-options">
            <label class="picker-field" :for="fileId">Import CSV
              <input :id="fileId" type="file" accept=".csv,text/csv" @change="importCsv" />
            </label>
            <label class="picker-field">Replace entries with a preset
              <select @change="loadPreset">
                <option value="">Choose preset</option>
                <option value="alphabet">Alphabet</option>
                <option value="countries">Countries and territories</option>
              </select>
            </label>
          </div>
          <div class="picker-options">
            <label class="picker-field">Rounds
              <input v-model.number="rounds" type="number" min="1" :max="MAX_PICKER_ROUNDS" step="1" inputmode="numeric" />
            </label>
            <label class="picker-field">Animation
              <select v-if="mode !== 'gacha'" v-model="style">
                <option value="wheel">Wheel</option>
                <option value="cards">Card shuffle</option>
                <option value="race">Animal race</option>
              </select>
              <input v-else value="Gacha reveal" readonly />
            </label>
          </div>
          <p class="picker-note">One entry is chosen in each round.</p>
          <ToggleSwitch :checked="eliminations" @change="eliminations = checked($event)">Remove chosen entries within this draw</ToggleSwitch>
          <details v-if="pool.length && pool.length <= MAX_PICKER_ITEMS">
            <summary>Entry weights</summary>
            <div class="picker-weights">
              <label v-for="(item, index) in pool" :key="index" class="picker-weight">
                <span>{{ index + 1 }}. {{ item }}</span>
                <input v-model.number="weights[index]" type="number" min="1" :max="MAX_PICKER_WEIGHT" step="1" inputmode="numeric" />
              </label>
            </div>
          </details>
        </fieldset>
      </form>

      <section ref="stage" class="picker-stage" aria-label="Picker results">
        <div class="picker-visual" :class="[stageMode, phase, { finished: raceWinner >= 0 }]" aria-hidden="true">
          <template v-if="stageMode === 'wheel'">
            <div class="picker-pointer" />
            <div ref="wheel" class="picker-wheel" :style="{ background: wheelFill, transform: `rotate(${wheelAngle}deg)` }">
              <span v-for="(label, index) in wheelLabels" :key="index" class="wheel-label" :style="{ left: label.left, top: label.top }">{{ label.text }}</span>
              <span class="wheel-hub" />
            </div>
          </template>
          <template v-else-if="stageMode === 'race'">
            <div v-for="(animal, index) in animals" :key="animal" class="race-track" :class="{ winner: raceWinner === index }">
              <span :style="{ '--lane': index }">{{ animal }}</span>
            </div>
          </template>
          <template v-else>
            <div v-for="offset in [-1, 1, 0]" :key="offset" class="picker-card" :style="{ '--card': offset }">
              <span v-if="stageMode === 'cards' && !offset && !phase && !error && chosen.length" class="card-label">{{ chosen[0] }}</span>
              <span v-else>✧</span>
            </div>
          </template>
        </div>
        <p v-if="importing" class="picker-note" role="status">Reading CSV…</p>
        <p v-if="error" class="picker-error" role="alert">{{ error }}</p>
        <div class="picker-result" role="status" :aria-busy="!!phase">
          <p v-if="phase" class="picker-note">Picking…</p>
          <template v-else-if="chosen.length">
            <h3>{{ chosen.length === 1 ? 'Chosen entry' : 'Chosen entries' }}</h3>
            <ol :class="{ 'gacha-results': stageMode === 'gacha' }">
              <li v-for="(value, index) in chosen" :key="index" :style="{ '--reveal-delay': Math.min(index, 12) * 45 + 'ms' }">{{ value }}</li>
            </ol>
          </template>
          <p v-else-if="!error" class="picker-note">Results appear here after the draw.</p>
        </div>
        <CopyButton v-if="chosen.length && !phase" :text="chosen.join('\n')" label="Copy chosen entries" />
      </section>
    </div>
    <template #footer>
      <button type="submit" :form="formId" class="pill-btn primary" :disabled="!!blocked || !!phase || importing" :aria-busy="!!phase">Pick {{ Number(rounds) === 1 ? 'entry' : 'entries' }}</button>
    </template>
  </RecordDrawer>
  <ConfirmModal :open="!!leaving" title="Discard chosen entries?" message="Your draw will be cleared. Copy the results first if you want to keep them."
    :confirm-label="leaving === 'page' ? 'Discard and leave' : 'Discard draw'" danger @confirm="finishClose(true)" @close="finishClose(false)" />
</template>

<style scoped>
.picker-layout { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr)); align-items: start; gap: 24px; max-width: 960px; margin: auto; }
.picker-layout fieldset { display: grid; gap: 12px; min-width: 0; padding: 0; margin: 0; border: 0; }
.picker-field { display: grid; gap: 6px; min-width: 0; font-size: .9rem; }
.picker-field :is(input, textarea, select), .picker-weight input { width: 100%; min-width: 0; min-height: 44px; }
.picker-field textarea { resize: vertical; }
.picker-options { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 155px), 1fr)); gap: 12px; }
.picker-note, .picker-error { margin: 0; overflow-wrap: anywhere; font-size: .88rem; }
.picker-note { color: var(--muted); }
.picker-error { color: var(--danger); }
.picker-layout summary { display: list-item; padding-block: 10px; cursor: pointer; }
.picker-weights { display: grid; gap: 6px; }
.picker-weight { display: grid; grid-template-columns: minmax(0, 1fr) 5rem; align-items: center; gap: 8px; overflow-wrap: anywhere; }
.picker-stage { display: grid; justify-items: start; gap: 12px; min-width: 0; padding: 16px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--surface); }
.picker-visual { position: relative; display: grid; place-items: center; width: 100%; height: 224px; overflow: hidden; border-radius: var(--radius-md); background: var(--bg); }
.picker-wheel { position: relative; display: grid; place-items: center; width: min(100%, 176px); aspect-ratio: 1; border-radius: var(--radius-full); }
.wheel-hub { width: 20px; aspect-ratio: 1; border-radius: var(--radius-full); background: var(--surface); }
.wheel-label { position: absolute; max-width: 6ch; overflow: hidden; padding-inline: 3px; border-radius: var(--radius-sm); background: var(--surface); color: var(--text); font-size: .68rem; white-space: nowrap; text-overflow: ellipsis; transform: translate(-50%, -50%); }
.picker-pointer { position: absolute; z-index: 1; top: 14px; left: 50%; width: 0; height: 0; border: 9px solid transparent; border-top: 20px solid var(--text); transform: translateX(-50%); }
.picker-visual.race { align-content: center; gap: 12px; padding-inline: 12px; }
.race-track { position: relative; width: 100%; height: 36px; border-bottom: 1px solid var(--border); border-inline-end: 2px dashed var(--muted); }
.race-track span { display: block; font-size: 1.4rem; transform: translateX(4px) scaleX(-1); transform-origin: 12px center; }
.preview .race-track span { animation: race-ready .5s ease-in-out calc(var(--lane) * 85ms) 5 alternate both; }
.finished .race-track span { --finish: calc(75% - var(--lane) * 20px); animation: race-finish .7s cubic-bezier(.2,.55,.3,1) both; }
.finished .race-track.winner span { --finish: calc(100% - 23px); }
@keyframes race-ready { to { transform: translateX(13px) scaleX(-1); } }
@keyframes race-finish { from { transform: translateX(9px) scaleX(-1); } to { transform: translateX(var(--finish)) scaleX(-1); } }
.picker-card { position: absolute; display: grid; place-items: center; width: 58px; height: 84px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface); color: var(--accent); font-size: 1.55rem; transform: translateX(calc(var(--card) * 36px)) rotate(calc(var(--card) * 13deg)); }
.preview.cards .picker-card { animation: picker-shuffle .55s ease-in-out calc(var(--card) * 70ms) 5 alternate both; }
.settle.cards .picker-card:last-child { animation: picker-turn .34s ease-out both; }
.card-label { display: -webkit-box; overflow: hidden; padding: 3px; color: var(--text); font-size: .73rem; text-align: center; overflow-wrap: anywhere; -webkit-box-orient: vertical; -webkit-line-clamp: 4; }
.gacha .picker-card { color: var(--context-agents); transform: translateX(calc(var(--card) * 68px)); }
.preview.gacha .picker-card { animation: picker-rise .62s ease-in-out calc(var(--card) * 115ms) 4 alternate both; }
.picker-result { min-width: 0; overflow-wrap: anywhere; }
.picker-result h3 { margin: 0 0 8px; font-size: .95rem; }
.picker-result ol { display: grid; gap: 6px; padding-inline-start: 1.5rem; margin: 0; }
.gacha-results li { padding: 5px 8px; border: 1px solid var(--border); border-radius: var(--radius-md); animation: picker-reveal .32s ease-out var(--reveal-delay) both; }
@keyframes picker-shuffle { 50% { transform: translateX(calc(var(--card) * 65px)) rotate(calc(var(--card) * -22deg)); } to { transform: translateX(calc(var(--card) * -30px)) rotate(calc(var(--card) * -12deg)); } }
@keyframes picker-rise { to { transform: translate(calc(var(--card) * 68px), -24px) rotateY(30deg); } }
@keyframes picker-turn { 50% { transform: translateY(-10px) rotateY(90deg); } }
@keyframes picker-reveal { from { opacity: 0; transform: translateY(7px); } }
</style>

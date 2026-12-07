<script setup lang="ts">
import { computed } from "vue";
import { CopyButton } from "@citadel/ui";
import { isBoxPress, isDigitTool, shownValue, strengthOf, type SecretResult, type SecretTool } from "./secretTools";
import type { Glyph } from "./useDecodeText";

/** The value box of a secret generator: waiting, decoding, then the value with its actions. */
const props = defineProps<{
  tool: SecretTool;
  result?: SecretResult;
  revealed: boolean;
  /** Why Generate is not possible, or empty. */
  blocked: string;
  busy: boolean;
  error: string;
  /** Seconds a TOTP code lasts, for its countdown bar. */
  period: number;
  still: boolean;
  idle: string[];
  decoding: Glyph[];
  sealed: boolean;
}>();
const emit = defineEmits<{ reveal: []; start: [] }>();

const FULL_BITS = 128;
/** A press on the free parts of the box generates, before and after a value exists. */
const pressable = computed(() => !props.busy && !props.blocked);
const pressBox = (event: Event): void => {
  if (pressable.value && isBoxPress(event)) emit("start");
};
const sized = computed(() => props.tool === "password" || props.tool === "passphrase" || props.tool === "pin");
const strength = computed(() => sized.value && props.result
  ? strengthOf(props.tool, props.result.value, props.result.bits ?? 0)
  : undefined);
const bits = computed(() => Math.min(FULL_BITS, Math.max(0, Math.round(props.result?.bits ?? 0))));
const digits = computed(() => isDigitTool(props.tool));
const shown = computed(() => shownValue(props.tool, props.result?.value ?? "", props.revealed));
/** Revealed passwords are coloured by kind, so look-alikes and symbols are easy to read out. */
const characters = computed(() => props.revealed && (props.tool === "password" || props.tool === "passphrase")
  ? [...(props.result?.value ?? "")].map(char => ({ char, kind: /\d/.test(char) ? "digit" : /[a-z]/i.test(char) ? "letter" : "symbol" }))
  : []);
</script>

<template>
  <section class="gen-hero" :class="{ sealed, pressable }" :data-tone="strength?.tone" aria-label="Generated value" @click="pressBox">
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <template v-if="result">
      <code class="gen-value" :class="{ long: result.value.length > 24, digits }" data-testid="generated-value" data-value>
        <template v-if="decoding.length"><span v-for="(glyph, i) in decoding" :key="glyph.done ? i : i + glyph.char" :class="{ spin: !glyph.done }" aria-hidden="true">{{ glyph.char }}</span></template>
        <template v-else-if="characters.length"><span v-for="(item, i) in characters" :key="i" :class="item.kind">{{ item.char }}</span></template>
        <template v-else>{{ shown }}</template>
      </code>
      <div class="gen-actions">
        <button type="button" class="pill-btn ghost" :aria-pressed="revealed" aria-label="Reveal generated value" @click="emit('reveal')">{{ revealed ? "Hide" : "Reveal" }}</button>
        <CopyButton :key="result.value" :text="result.value" label="Copy value" />
      </div>
    </template>
    <template v-else>
      <code class="gen-value" :class="{ digits, still, 'gen-idle': !decoding.length }" aria-hidden="true">
        <template v-if="decoding.length"><span v-for="(glyph, i) in decoding" :key="i + glyph.char" class="spin">{{ glyph.char }}</span></template>
        <template v-else><span v-for="(glyph, i) in idle" :key="i" :style="{ '--n': i }">{{ glyph }}</span></template>
      </code>
      <button type="button" class="gen-start" :disabled="busy || !!blocked" @click="emit('start')">{{ blocked || (busy ? "Generating…" : "Press here to generate.") }}</button>
    </template>

    <div v-if="sized" class="gen-strength" :data-tone="strength?.tone">
      <span
        class="gen-bars" :role="strength ? 'meter' : undefined" :aria-label="strength ? 'Strength' : undefined"
        :aria-valuemin="strength ? 0 : undefined" :aria-valuemax="strength ? FULL_BITS : undefined"
        :aria-valuenow="strength ? bits : undefined" :aria-valuetext="strength?.word"
      ><i v-for="n in 4" :key="n" :class="{ on: strength && n <= strength.level }" /></span>
      <span>{{ strength ? `${strength.word} · ${Math.round(result?.bits ?? 0)} bits` : "Strength" }}</span>
    </div>
    <div v-if="tool === 'totp' && result && result.remaining !== null" :key="result.value" class="gen-count">
      <span class="gen-time" aria-hidden="true"><i :style="{ '--from': result.remaining / period, animationDuration: result.remaining + 's' }" /></span>
      <span>New code in {{ result.remaining }} s</span>
    </div>
    <p v-if="tool === 'totp-secret' && result" class="gen-hint">Add this key to your authenticator app.</p>
  </section>
</template>

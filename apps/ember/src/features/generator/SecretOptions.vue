<script setup lang="ts">
import { computed } from "vue";
import { RangeSlider, ToggleSwitch } from "@citadel/ui";
import { checked } from "../../utils/browser/dom";
import { sizingFor, type SecretOptionValues, type SecretTool } from "./secretTools";

/** The option boxes of one secret generator. It edits the reactive `options` its parent owns. */
const props = defineProps<{ tool: SecretTool; options: SecretOptionValues }>();

const KINDS = [
  { key: "use_upper", sample: "ABC", name: "Uppercase" },
  { key: "use_lower", sample: "abc", name: "Lowercase" },
  { key: "use_digits", sample: "123", name: "Digits" },
  { key: "use_symbols", sample: "#$&", name: "Symbols" },
] as const;
const WORD_OPTIONS = [
  { key: "capitalize", sample: "Abc", name: "Capitalise" },
  { key: "add_number", sample: "+1", name: "Add a digit" },
] as const;
const SEPARATORS = [{ value: "-", name: "Hyphen" }, { value: ".", name: "Dot" }, { value: "_", name: "Underscore" }, { value: " ", name: "Space" }];

const sizing = computed(() => sizingFor(props.tool, props.options));
const resize = (n: number): void => {
  const current = sizing.value;
  current?.set(Math.min(current.max, Math.max(current.min, n)));
};
</script>

<template>
  <fieldset v-if="sizing" class="gen-box">
    <legend class="sr-only">{{ sizing.label }}</legend>
    <div class="gen-row">
      <span>{{ sizing.label }}</span>
      <span class="gen-step">
        <button type="button" :aria-label="'Fewer ' + sizing.label.toLowerCase()" @click="resize(sizing.value - 1)">−</button>
        <output>{{ sizing.value }}</output>
        <button type="button" :aria-label="'More ' + sizing.label.toLowerCase()" @click="resize(sizing.value + 1)">+</button>
      </span>
    </div>
    <RangeSlider :model-value="sizing.value" :min="sizing.min" :max="sizing.max" :aria-label="sizing.label" @update:model-value="resize(Number($event))" />
    <div class="gen-presets">
      <button v-for="n in sizing.presets" :key="n" type="button" :aria-pressed="sizing.value === n" @click="resize(n)">{{ n }}</button>
    </div>
  </fieldset>

  <template v-if="tool === 'password'">
    <fieldset class="gen-kinds">
      <legend class="sr-only">Characters</legend>
      <div v-for="kind in KINDS" :key="kind.key" class="gen-box gen-kind" :class="{ off: !options.password[kind.key] }">
        <code aria-hidden="true">{{ kind.sample }}</code>
        <ToggleSwitch small :checked="options.password[kind.key]" @change="options.password[kind.key] = checked($event)">{{ kind.name }}</ToggleSwitch>
      </div>
    </fieldset>
    <div class="gen-box gen-plain">
      <ToggleSwitch small :checked="options.password.exclude_ambiguous" @change="options.password.exclude_ambiguous = checked($event)">Leave out look-alikes (I l 1 O 0 o)</ToggleSwitch>
    </div>
  </template>

  <template v-else-if="tool === 'passphrase'">
    <fieldset class="gen-box">
      <legend class="sr-only">Separator</legend>
      <div class="gen-row"><span>Separator</span><input v-model="options.passphrase.separator" class="gen-custom" type="text" maxlength="3" aria-label="Separator" /></div>
      <div class="gen-presets">
        <button v-for="item in SEPARATORS" :key="item.name" type="button" :aria-pressed="options.passphrase.separator === item.value" @click="options.passphrase.separator = item.value">{{ item.name }}</button>
      </div>
    </fieldset>
    <div class="gen-kinds two">
      <div v-for="item in WORD_OPTIONS" :key="item.key" class="gen-box gen-kind" :class="{ off: !options.passphrase[item.key] }">
        <code aria-hidden="true">{{ item.sample }}</code>
        <ToggleSwitch small :checked="options.passphrase[item.key]" @change="options.passphrase[item.key] = checked($event)">{{ item.name }}</ToggleSwitch>
      </div>
    </div>
  </template>

  <template v-else-if="tool === 'totp-secret'">
    <label class="gen-box gen-field"><span class="gen-row">Issuer <small>optional</small></span><input v-model="options.totpSecret.issuer" type="text" placeholder="Where you sign in, such as GitHub" /></label>
    <label class="gen-box gen-field"><span class="gen-row">Account <small>optional</small></span><input v-model="options.totpSecret.account" type="text" placeholder="Your user name or email" /></label>
  </template>

  <template v-else-if="tool === 'totp'">
    <label class="gen-box gen-field"><span class="gen-row">Secret</span><input v-model="options.totp.secret" type="password" autocomplete="off" spellcheck="false" placeholder="Paste the Base32 key" autofocus /></label>
    <fieldset class="gen-box">
      <legend class="sr-only">Digits</legend>
      <div class="gen-row"><span>Digits</span></div>
      <div class="gen-presets">
        <button v-for="n in [6, 7, 8]" :key="n" type="button" :aria-pressed="options.totp.digits === n" @click="options.totp.digits = n">{{ n }}</button>
      </div>
    </fieldset>
    <fieldset class="gen-box">
      <legend class="sr-only">Period</legend>
      <div class="gen-row"><span>Period (seconds)</span><input v-model.number="options.totp.period" class="gen-custom" type="number" min="15" max="120" aria-label="Period (seconds)" /></div>
      <div class="gen-presets">
        <button v-for="n in [30, 60]" :key="n" type="button" :aria-pressed="options.totp.period === n" @click="options.totp.period = n">{{ n }}</button>
      </div>
    </fieldset>
  </template>
</template>

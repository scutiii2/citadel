<script setup lang="ts">
import { ActionMessage, ListInput } from "@citadel/ui";
import { computed, ref, watch } from "vue";
import type { AgentConfig, AgentFile, ProviderCatalog } from "../../api/AgentsAdminClient";
import { ToggleSwitch } from "@citadel/ui";
import FormTabs from "./FormTabs.vue";
import { SettingRow } from "@citadel/ui";
import AgentGatewayList, { type GatewayRow } from "./AgentGatewayList.vue";
import RouterPolicyForm from "./RouterPolicyForm.vue";
import ToolScopePicker from "./ToolScopePicker.vue";
import type { CapabilityInfo } from "../../api/CommandsClient";
import { routerPolicyDefaults, validateRouterPolicy } from "../../utils/routerPolicy";

/** Create or edit one agent file. The parent keeps `open`, saves on `save`
 * and handles confirmation; `preview` asks the parent for the assembled system
 * prompt of the draft. Fields the form does not show are carried over from
 * `initial` unchanged. */
const props = defineProps<{
  open: boolean;
  initial: AgentFile | null;
  providers: ProviderCatalog;
  capabilities: CapabilityInfo[];
  suggestedPort: number;
  busy: boolean;
  error: string;
  previewText: string;
  previewing: boolean;
  previewError: string;
}>();
const emit = defineEmits<{ save: [id: string, config: AgentConfig]; preview: [id: string, config: AgentConfig, caveman: boolean] }>();

const EFFORTS = ["off", "low", "medium", "high"];
const TIERS = ["light", "standard", "heavy", "extreme"];

const editing = computed(() => props.initial !== null);
const isRouter = computed(() => role.value === "router");
const decision = ref(routerPolicyDefaults());
const id = ref("");
const label = ref("");
const port = ref("");
const url = ref("");
const enabled = ref(true);
const entry = ref(false);
const role = ref<"orchestrator" | "router" | "specialist">("specialist");
const planTool = ref(true);
const skillLearning = ref(false);
const provider = ref("anthropic");
const minConfidence = ref("");
const gatewayRows = ref<GatewayRow[]>([{ key: 0, gateway: "", model: "" }]);
const gateway = computed({
  get: () => gatewayRows.value[0]?.gateway ?? "",
  set: (value: string) => { if (gatewayRows.value[0]) gatewayRows.value[0].gateway = value; },
});
const model = computed({
  get: () => gatewayRows.value[0]?.model ?? "",
  set: (value: string) => { if (gatewayRows.value[0]) gatewayRows.value[0].model = value; },
});
const effort = ref("off");
const minTier = ref("");
const maxTier = ref("");
const identity = ref("");
const temperature = ref("");
const maxTokens = ref("");
const maxToolRounds = ref("");
const maxTurnTokens = ref("");
const maxTurnSeconds = ref("");
const maxEffort = ref("");
const previewCaveman = ref(false);
const persona = ref("");
const instructions = ref("");
const focus = ref("");
const allow = ref<string[]>([]);
const deny = ref<string[]>([]);
const localError = ref("");

const isDecision = computed(() => provider.value === "decision");
const gateways = computed(() => props.providers[provider.value] ?? []);
// What a provider uses when the agent names no gateway (ai_agent: agent_spec._DEFAULT_GATEWAY).
const DEFAULT_GATEWAY: Record<string, string> = { anthropic: "claude", openai: "gpt", decision: "laya" };
/** The model each tier resolves to on the chosen gateway, and whether the range allows it. */
const tierPreview = computed(() => {
  const gatewayId = gateway.value || DEFAULT_GATEWAY[provider.value];
  const offered = gateways.value.find((g) => g.id === gatewayId)?.tiers ?? [];
  const low = minTier.value ? TIERS.indexOf(minTier.value) : 0;
  const high = maxTier.value ? TIERS.indexOf(maxTier.value) : TIERS.length - 1;
  return TIERS.map((tier, index) => ({
    tier,
    model: offered.find((t) => t.tier === tier)?.id ?? "",
    allowed: index >= low && index <= high,
  })).filter((row) => row.model);
});
const providerIds = computed(() => Object.keys(props.providers));
const hasGateways = computed(() => Object.entries(props.providers).some(([id, list]) => id !== "decision" && list.length));

const modelType = computed({
  get: () => isDecision.value ? "decision" : "chat",
  set: (value: string) => {
    if (value === "decision") provider.value = "decision";
    else if (isDecision.value) provider.value = providerIds.value.find((id) => id !== "decision" && props.providers[id]?.length) ?? "anthropic";
  },
});

/** The primary row chooses from every provider's gateways, so its choice also sets the provider. */
function pickGateway(next: string, id: string): void {
  if (next !== provider.value) provider.value = next;
  gateway.value = id;
}

type TabId = "general" | "model" | "limits" | "behaviour" | "prompt";
const tab = ref<TabId>("general");
const tabItems = computed(() => [
  { id: "general", label: "General", show: true },
  { id: "model", label: "Model", show: !isRouter.value },
  { id: "limits", label: "Run limits", show: !isDecision.value },
  { id: "behaviour", label: isRouter.value ? "Routing" : "Behaviour", show: true },
  { id: "prompt", label: "Prompt", show: !isRouter.value },
].filter((item) => item.show) as { id: TabId; label: string }[]);
// A tab that disappears (role or provider changed) hands back to General.
watch(tabItems, (items) => { if (!items.some((item) => item.id === tab.value)) tab.value = "general"; });
/** Open the tab that holds the field a failed check names, so the error is not about something hidden. */
function showErrorTab(): void {
  const message = localError.value;
  if (/^Port/.test(message)) tab.value = "general";
  else if (/tier|gateway|confidence|Temperature|effort/i.test(message)) tab.value = "model";
  else if (message) tab.value = isRouter.value ? "behaviour" : "limits";
}

/** What a decision agent asks when nothing else is chosen. */
const defaultRows = (): GatewayRow[] => isDecision.value
  ? [{ key: 0, gateway: "laya", model: "" }, { key: 1, gateway: "jev", model: "" }]
  : [{ key: 0, gateway: "", model: "" }];

const initialDraft = ref("");
function draftSignature(): string {
  return JSON.stringify([
    id.value, label.value, port.value, url.value, enabled.value, entry.value,
    role.value, planTool.value, skillLearning.value, provider.value, minConfidence.value,
    gatewayRows.value.map(({ gateway, model }) => [gateway, model]),
    effort.value, minTier.value, maxTier.value, identity.value, temperature.value,
    maxTokens.value, maxToolRounds.value, maxTurnTokens.value, maxTurnSeconds.value, maxEffort.value, persona.value,
    instructions.value, focus.value, globs(allow.value), globs(deny.value),
    decision.value,
  ]);
}
const modified = computed(() => initialDraft.value !== draftSignature());

watch(
  () => props.open,
  (isOpen) => {
    if (!isOpen) return;
    const a = props.initial;
    decision.value = routerPolicyDefaults(a?.decision);
    localError.value = "";
    tab.value = "general";
    id.value = a?.id ?? "";
    label.value = a?.label ?? "";
    port.value = String(a?.port ?? props.suggestedPort);
    url.value = a?.url ?? "";
    enabled.value = a?.enabled ?? true;
    entry.value = a?.entry ?? false;
    role.value = a?.role ?? "specialist";
    planTool.value = a?.plan_tool !== false;
    skillLearning.value = a?.skill_learning === true;
    provider.value = a?.llm?.provider ?? providerIds.value[0] ?? "anthropic";
    minConfidence.value = a?.llm?.min_confidence === undefined ? "" : String(a.llm.min_confidence);
    gatewayRows.value = isDecision.value && !a?.llm?.gateway ? defaultRows() : [
      { key: 0, gateway: a?.llm?.gateway ?? "", model: a?.llm?.model ?? "" },
      ...(a?.llm?.fallback_gateways ?? []).map((choice, index) => ({
        key: index + 1,
        gateway: typeof choice === "string" ? choice : choice.gateway,
        model: typeof choice === "string" ? "" : choice.model ?? "",
      })),
    ];
    effort.value = a?.llm?.reasoning_effort ?? "off";
    minTier.value = a?.llm?.min_tier ?? "";
    maxTier.value = a?.llm?.max_tier ?? "";
    identity.value = a?.identity ?? "";
    temperature.value = a?.llm?.temperature === undefined ? "" : String(a.llm.temperature);
    maxTokens.value = a?.llm?.max_tokens === undefined ? "" : String(a.llm.max_tokens);
    maxToolRounds.value = a?.llm?.max_tool_rounds === undefined ? "" : String(a.llm.max_tool_rounds);
    maxTurnTokens.value = a?.llm?.max_turn_tokens === undefined ? "" : String(a.llm.max_turn_tokens);
    maxTurnSeconds.value = a?.llm?.max_turn_seconds === undefined ? "" : String(a.llm.max_turn_seconds);
    maxEffort.value = a?.llm?.max_effort ?? "";
    previewCaveman.value = false;
    persona.value = a?.persona ?? "";
    instructions.value = a?.instructions ?? "";
    focus.value = a?.focus ?? "";
    allow.value = [...(a?.tools?.allow ?? [])];
    deny.value = [...(a?.tools?.deny ?? [])];
    initialDraft.value = draftSignature();
  },
  { immediate: true },
);

watch(role, (value) => {
  if (value === "router") provider.value = "decision";
}, { flush: "sync" });

// Synchronous so loading another agent can set its provider before hydrating
// that agent's own rows, without a queued watcher clearing the new draft.
watch(provider, () => {
  gatewayRows.value = defaultRows();
  if (isDecision.value) {
    entry.value = false;
    if (role.value === "orchestrator") role.value = "specialist";
  }
}, { flush: "sync" });

/** The globs to save: blank rows dropped, a row still holding "a, b" split. */
function globs(rows: string[]): string[] {
  return rows.flatMap((row) => row.split(",")).map((g) => g.trim()).filter(Boolean);
}

/** A blank box is "not set" (undefined); text that is not a number in range is null, with the reason in localError. */
function optionalNumber(text: string, name: string, low: number, high: number, whole: boolean): number | undefined | null {
  if (!text.trim()) return undefined;
  const value = Number(text);
  if (!Number.isFinite(value) || value < low || value > high || (whole && !Number.isInteger(value))) {
    localError.value = `${name} must be ${whole ? "a whole number" : "a number"} from ${low} to ${high}.`;
    return null;
  }
  return value;
}

/** The agent file the form describes, or null (with localError set) when a field is invalid. */
function buildConfig(): AgentConfig | null {
  localError.value = "";
  if (isRouter.value && (localError.value = validateRouterPolicy(decision.value))) return null;
  const portNumber = Number(port.value);
  if (!Number.isInteger(portNumber) || portNumber < 1 || portNumber > 65535) {
    localError.value = "Port must be a whole number from 1 to 65535.";
    return null;
  }
  if (minTier.value && maxTier.value && TIERS.indexOf(minTier.value) > TIERS.indexOf(maxTier.value)) {
    localError.value = "The weakest tier cannot be stronger than the strongest tier.";
    return null;
  }
  if (!isDecision.value) {
    const names = gatewayRows.value.map((row) => row.gateway || DEFAULT_GATEWAY[provider.value]);
    const chat = Object.entries(props.providers).filter(([id]) => id !== "decision").flatMap(([, list]) => list);
    if (!names.length || names.some((name, index) => !(index === 0 ? gateways.value : chat).some((g) => g.id === name))) {
      localError.value = "Choose an available gateway for each row; the primary must use this provider's protocol.";
      return null;
    }
    if (new Set(names).size !== names.length) {
      localError.value = "Each gateway can appear only once.";
      return null;
    }
  }
  const decisionNames = gatewayRows.value.map((row) => row.gateway || "laya");
  if (isDecision.value && new Set(decisionNames).size !== decisionNames.length) {
    localError.value = "Each gateway can appear only once.";
    return null;
  }
  const decisionList = () => ({
    gateway: decisionNames[0]!,
    ...(decisionNames.length > 1 ? { fallback_gateways: decisionNames.slice(1).map((gateway) => ({ gateway })) } : {}),
  });
  const { id: _id, error: _error, overridden: _overridden, ...kept } = props.initial ?? { id: "" };
  const llm: AgentConfig["llm"] = { ...(kept.llm ?? {}), provider: provider.value };
  const setOrDrop = (key: string, value: string): void => {
    if (value) llm[key] = value;
    else delete llm[key];
  };
  setOrDrop("gateway", gateway.value);
  setOrDrop("model", model.value.trim());
  const backups = gatewayRows.value.slice(1).map((row) => ({
    gateway: row.gateway || DEFAULT_GATEWAY[provider.value]!,
    ...(row.model.trim() ? { model: row.model.trim() } : {}),
  }));
  if (!isDecision.value && backups.length) llm.fallback_gateways = backups;
  else delete llm.fallback_gateways;
  const numbers = isDecision.value ? {} : {
    temperature: optionalNumber(temperature.value, "Temperature", 0, 2, false),
    max_tokens: optionalNumber(maxTokens.value, "Output tokens per model call", 1, 1_000_000, true),
    max_tool_rounds: optionalNumber(maxToolRounds.value, "Model/tool rounds", 1, 100, true),
    max_turn_tokens: optionalNumber(maxTurnTokens.value, "Total tokens per turn", 1, 100_000_000, true),
    max_turn_seconds: optionalNumber(maxTurnSeconds.value, "Time per turn", 0.001, 86_400, false),
  };
  if (Object.values(numbers).includes(null as never)) return null;
  const confidence = isDecision.value ? optionalNumber(minConfidence.value, "Minimum confidence", 0.0001, 1, false) : undefined;
  if (confidence === null) return null;
  if (isDecision.value) {
    // A decision agent has a model list and a confidence, not language model settings.
    for (const key of ["gateway", "model", "fallback_gateways", "strategy", "reasoning_effort", "max_tier", "min_tier", "max_effort", "temperature", "max_tokens", "max_tool_rounds", "max_turn_tokens", "max_turn_seconds"]) delete llm[key];
    Object.assign(llm, decisionList());
    if (confidence === undefined) delete llm.min_confidence;
    else llm.min_confidence = confidence;
  } else {
    delete llm.min_confidence;
    setOrDrop("reasoning_effort", effort.value === "off" ? "" : effort.value);
    setOrDrop("min_tier", minTier.value);
    setOrDrop("max_tier", maxTier.value);
    setOrDrop("max_effort", maxEffort.value);
    for (const [key, value] of Object.entries(numbers)) {
      if (value === undefined) delete llm[key];
      else llm[key] = value;
    }
  }
  const config: AgentConfig = {
    ...kept,
    label: label.value.trim(),
    port: portNumber,
    url: url.value.trim(),
    enabled: enabled.value,
    entry: entry.value,
    role: role.value,
    llm,
    identity: identity.value,
    persona: persona.value,
    instructions: instructions.value,
    focus: focus.value,
    tools: { allow: globs(allow.value), deny: globs(deny.value) },
  };
  // On is the default: leave the key out so existing agent files stay as they are.
  if (planTool.value) delete config.plan_tool;
  else config.plan_tool = false;
  // Off is the default: leave the key out. A decision agent has no tools, so it cannot learn skills.
  if (skillLearning.value && !isDecision.value) config.skill_learning = true;
  else delete config.skill_learning;
  if (isRouter.value) {
    config.decision = decision.value;
    config.entry = false;
    config.delegable = false;
    config.memory_recall = false;
    config.skill_recall = false;
    config.skill_learning = false;
    config.plan_tool = false;
    config.tools = { allow: [], deny: ["*"] };
    config.llm = { provider: "decision", ...decisionList(), ...(confidence === undefined ? {} : { min_confidence: confidence }) };
  } else {
    delete config.decision;
  }
  delete config.routing; // ai_agent rejects the retired routing option, also in files saved earlier
  for (const key of ["label", "url", "identity", "persona", "instructions", "focus"]) if (!config[key]) delete config[key];
  return config;
}

function submit(): void {
  if (props.busy) return;
  const config = buildConfig();
  if (config) emit("save", id.value.trim(), config);
  else showErrorTab();
}

function previewPrompt(): void {
  const config = buildConfig();
  if (!config) showErrorTab();
  if (config) emit("preview", id.value.trim() || "draft", config, previewCaveman.value);
}
</script>

<template>
    <form id="agent-editor" class="agent-form" @submit.prevent="submit">
      <FormTabs v-model="tab" :items="tabItems" prefix="agent" label="Agent settings" />
      <section v-show="tab === 'general'" id="agent-panel-general" class="pane" role="tabpanel" aria-labelledby="agent-tab-general">
      <div class="group">
      <h3>Identity</h3>
      <label class="field">
        <span>Id</span>
        <input v-model="id" data-test="id" type="text" required maxlength="63" pattern="[a-z0-9][a-z0-9\-]*" autocomplete="off" :disabled="editing" placeholder="data-analyst" />
        <small>Lowercase letters, digits and dashes. It names the file and cannot change later.</small>
      </label>
      <div class="grid">
        <label class="field"><span>Name</span><input v-model="label" data-test="label" type="text" maxlength="80" autocomplete="off" placeholder="Data analyst" /></label>
        <label class="field"><span>Port</span><input v-model="port" data-test="port" type="number" min="1" max="65535" required /></label>
      </div>
      </div>

      <div class="group">
      <h3>Connection</h3>
      <label class="field">
        <span>URL</span>
        <input v-model="url" data-test="url" type="text" autocomplete="off" placeholder="http://127.0.0.1:29606/mcp" />
        <small>Where ember and the other agents reach this agent. Leave empty to use this machine and the port above; set it for an agent behind another host or a proxy.</small>
      </label>

      </div>

      <div class="group">
      <h3>Role and switches</h3>
      <label class="field"><span>Role</span>
        <select v-model="role" data-test="role" :disabled="busy">
          <option value="orchestrator" :disabled="isDecision">Orchestrator</option>
          <option value="router">Router</option>
          <option value="specialist">Specialist</option>
        </select>
      </label>
      <div class="switches">
        <ToggleSwitch :checked="enabled" data-test="enabled" @change="enabled = ($event.target as HTMLInputElement).checked">Enabled</ToggleSwitch>
        <ToggleSwitch v-if="!isRouter" :checked="planTool" :disabled="isDecision" data-test="plan-tool" @change="planTool = ($event.target as HTMLInputElement).checked">Task checklist (can show a step-by-step plan; chats can also turn it off)</ToggleSwitch>
        <ToggleSwitch v-if="!isRouter" :checked="skillLearning" :disabled="isDecision" data-test="skill-learning" @change="skillLearning = ($event.target as HTMLInputElement).checked">Skill learning (after a task with 3 or more tool calls, suggest a reusable skill for you to approve)</ToggleSwitch>
        <ToggleSwitch v-if="!isRouter" :checked="entry" :disabled="isDecision" data-test="entry" @change="entry = ($event.target as HTMLInputElement).checked">Entry agent (receives every new question)</ToggleSwitch>
      </div>
      <p v-if="planTool && !isDecision" class="hint" data-test="plan-tool-cost">Task checklist costs about 200 input tokens on every model call of this agent, plus about 15-25 output tokens per item each time it updates the list. Turn it off for agents that only do short tasks.</p>
      <p v-if="entry" class="hint">Only one enabled agent can be the entry agent. To move it, unset it on the current one first.</p>
      </div>

      </section>

      <section v-show="tab === 'model'" id="agent-panel-model" class="pane" role="tabpanel" aria-labelledby="agent-tab-model">
      <template v-if="!isRouter">
        <div class="group">
        <h3>Model</h3>
        <div class="grid">
          <label class="field wide"><span>Model type</span>
            <select v-model="modelType" data-test="model-type" :disabled="busy">
              <option value="chat">Chat</option>
              <option value="decision">Decision</option>
            </select>
            <small>Chat models write replies and use tools. Decision models only pick an answer.</small>
          </label>
        </div>
        <div v-if="isDecision" class="grid">
          <label class="field"><span>Minimum confidence</span>
            <input v-model="minConfidence" data-test="min-confidence" type="text" inputmode="decimal" autocomplete="off" placeholder="Each model's own" :disabled="busy" />
            <small>Leave blank to use each model's own thresholds (Laya per model, Jev 0.9). Or enter a number above 0 and at most 1.</small>
          </label>
        </div>
        <p v-if="!isDecision && !hasGateways" class="muted" data-test="no-gateway">No gateway is set up yet. Add one under Connections, then pick it here.</p>
        <AgentGatewayList v-model="gatewayRows" :gateways="gateways" :catalog="providers" :provider="provider" :decision="isDecision"
          :default-gateway="DEFAULT_GATEWAY[provider] ?? ''" :busy="busy" @pick="pickGateway" />
        </div>
        <div v-if="!isDecision" class="group">
        <h3>Effort and tiers</h3>
        <div class="grid">
          <label class="field"><span>Reasoning effort</span>
            <select v-model="effort" data-test="effort"><option v-for="e in EFFORTS" :key="e" :value="e">{{ e }}</option></select>
          </label>
          <label class="field"><span>Weakest tier</span>
            <select v-model="minTier" data-test="min-tier"><option value="">No limit</option><option v-for="t in TIERS" :key="t" :value="t">{{ t }}</option></select>
          </label>
          <label class="field"><span>Strongest tier</span>
            <select v-model="maxTier" data-test="max-tier"><option value="">No limit</option><option v-for="t in TIERS" :key="t" :value="t">{{ t }}</option></select>
          </label>
        </div>
        <ul v-if="tierPreview.length" class="tier-preview" aria-label="Model tiers on this gateway" data-test="tier-preview">
          <li v-for="row in tierPreview" :key="row.tier" :class="{ off: !row.allowed }" :data-tier="row.tier">
            <span>{{ row.tier }}</span><code>{{ row.model }}</code><span class="where">{{ row.allowed ? "available" : "not available" }}</span>
          </li>
        </ul>
        <small>The orchestrator picks the lightest tier in this range that fits each task. Tier models are set per gateway in ai_agent's gateways directory.</small>
        </div>
        <div v-if="!isDecision" class="group">
        <h3>Sampling and delegation</h3>
        <div class="grid">
          <label class="field"><span>Temperature</span><input v-model="temperature" data-test="temperature" type="text" inputmode="decimal" autocomplete="off" placeholder="Model default" /></label>
          <label class="field"><span>Highest effort a delegating agent may request</span>
            <select v-model="maxEffort" data-test="max-effort"><option value="">No limit</option><option v-for="e in EFFORTS" :key="e" :value="e">{{ e }}</option></select>
          </label>
        </div>
        </div>
      </template>
      </section>

      <section v-show="tab === 'limits'" id="agent-panel-limits" class="pane" role="tabpanel" aria-labelledby="agent-tab-limits">
      <fieldset v-if="!isDecision" :disabled="busy" :aria-busy="busy" data-test="run-limits">
        <legend>Run limits</legend>
        <p class="hint">Limits apply to each turn this agent runs. Leave a field blank to use its default. Changes apply after Save.</p>
        <SettingRow setting-id="max-turn-tokens" label="Total tokens per turn"
          description="Counts input and output across this agent's model calls, including repeated history. Checked after each response, so usage can exceed the budget by one response."
          :modified="!!maxTurnTokens.trim()" @reset="maxTurnTokens = ''">
          <input v-model="maxTurnTokens" class="limit-input" aria-label="Total tokens per turn" data-test="max-turn-tokens" type="text" inputmode="numeric" autocomplete="off" placeholder="Default: 100,000" />
        </SettingRow>
        <SettingRow setting-id="max-turn-seconds" label="Time per turn (seconds)"
          description="Time budget for this agent's model and tool loop. An external tool already running may finish after the turn stops."
          :modified="!!maxTurnSeconds.trim()" @reset="maxTurnSeconds = ''">
          <input v-model="maxTurnSeconds" class="limit-input" aria-label="Time per turn (seconds)" data-test="max-turn-seconds" type="text" inputmode="decimal" autocomplete="off" placeholder="Default: 300" />
        </SettingRow>
        <SettingRow setting-id="max-tokens" label="Output tokens per model call"
          description="Maximum output for a single response, including thinking where the model counts it. Blank uses the gateway's configured limit."
          :modified="!!maxTokens.trim()" @reset="maxTokens = ''">
          <input v-model="maxTokens" class="limit-input" aria-label="Output tokens per model call" data-test="max-tokens" type="text" inputmode="numeric" autocomplete="off" placeholder="Gateway limit" />
        </SettingRow>
        <SettingRow setting-id="max-tool-rounds" label="Model/tool rounds"
          description="Maximum model calls in the tool loop. A round can request several tools; allow another round for the final answer. Blank uses the gateway's configured default."
          :modified="!!maxToolRounds.trim()" @reset="maxToolRounds = ''">
          <input v-model="maxToolRounds" class="limit-input" aria-label="Model/tool rounds" data-test="max-tool-rounds" type="text" inputmode="numeric" autocomplete="off" placeholder="Gateway default" />
        </SettingRow>
      </fieldset>
      </section>

      <section v-show="tab === 'behaviour'" id="agent-panel-behaviour" class="pane" role="tabpanel" aria-labelledby="agent-tab-behaviour">
      <AgentGatewayList v-if="isRouter" v-model="gatewayRows" :gateways="gateways" :catalog="providers" provider="decision" decision
        default-gateway="laya" :busy="busy" @pick="pickGateway" />
      <RouterPolicyForm v-if="isRouter" v-model="decision" :busy="busy" />
      <template v-if="!isRouter">
        <div class="group">
        <h3>Persona</h3>
        <label class="field"><span>Identity (replaces the shared identity line)</span><textarea v-model="identity" data-test="identity" rows="2" placeholder="Empty = the shared identity from Shared prompts" /></label>
        <label class="field"><span>Persona</span><textarea v-model="persona" data-test="persona" rows="3" /></label>
        <label class="field"><span>Instructions</span><textarea v-model="instructions" data-test="instructions" rows="8" placeholder="Empty = the shared default instructions" /></label>
        </div>
        <div class="group">
        <h3>Delegation</h3>
        <label class="field"><span>Focus</span><input v-model="focus" data-test="focus" type="text" autocomplete="off" placeholder="One line the entry agent uses to pick this specialist" /></label>
        </div>
        <div class="group">
        <h3>Tools</h3>
        <ToolScopePicker v-model="allow" :capabilities="capabilities" />
        <ListInput v-model="allow" data-test="allow" label="Allowed tools" add-label="Add allowed tool" empty-text="All tools" placeholder="e.g. calc_*" :disabled="busy" />
        <ListInput v-model="deny" data-test="deny" label="Denied tools" add-label="Add denied tool" empty-text="None" placeholder="e.g. convert_*" :disabled="busy" />
        </div>
      </template>

      </section>

      <section v-show="tab === 'prompt'" id="agent-panel-prompt" class="pane" role="tabpanel" aria-labelledby="agent-tab-prompt">
      <fieldset v-if="!isRouter" class="preview">
        <legend>Prompt preview</legend>
        <p class="hint">The system prompt the model receives, built from this form and the shared prompts.</p>
        <div class="row preview-bar">
          <ToggleSwitch :checked="previewCaveman" data-test="preview-caveman" @change="previewCaveman = ($event.target as HTMLInputElement).checked">Preview with the chat's caveman toggle on</ToggleSwitch>
          <button type="button" class="cancel" data-test="preview" :disabled="previewing" :aria-busy="previewing" @click="previewPrompt">Show prompt</button>
        </div>
        <ActionMessage v-if="previewError" kind="error" :text="previewError" data-test="preview-error" />
        <pre v-if="previewText" class="prompt-text" data-test="preview-text">{{ previewText }}</pre>
      </fieldset>
      </section>

      <ActionMessage v-if="localError || error" kind="error" :text="localError || error" data-test="form-error" />
      <span v-if="modified" class="unsaved" role="status" data-test="unsaved">● Unsaved changes</span>
    </form>
</template>

<style scoped>
.agent-form { display: grid; gap: 12px; }
.pane { display: grid; gap: 20px; min-width: 0; }
.group { display: grid; gap: 12px; min-width: 0; margin: 0; padding: 0; border: 0; }
.group + .group { padding-top: 20px; border-top: 1px solid var(--border); }
.group > h3, legend { margin: 0; padding: 0; color: var(--text); font-size: 0.95rem; font-weight: 650; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; }
.grid > .wide { grid-column: 1 / -1; }
.row { display: flex; flex-wrap: wrap; gap: 10px; }
.grow { flex: 1 1 160px; }
.port { flex: 0 0 110px; }
.field { display: grid; gap: 4px; min-width: 0; font-size: 0.9em; }
.field > span { color: var(--muted); }
.field small, .hint { color: var(--muted); font-size: 0.8em; }
.hint { margin: 0; }
input:not([type="checkbox"]), select, textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  color: var(--text);
  background: var(--bg);
  font: inherit;
}
textarea { resize: vertical; }
input.limit-input { width: 160px; max-width: 100%; }
input:disabled, select:disabled { opacity: 0.6; }
fieldset { display: grid; gap: 12px; min-width: 0; margin: 0; padding: 0; border: 0; }
legend { margin-bottom: 10px; }
.tier-preview { display: grid; margin: 0; padding: 0; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-md); list-style: none; font-size: 0.85em; }
.tier-preview li { display: grid; grid-template-columns: 70px minmax(0, 1fr) auto; gap: 10px; padding: 7px 12px; }
.tier-preview li + li { border-top: 1px solid var(--border); }
.tier-preview li.off { color: var(--muted); text-decoration: line-through; }
.tier-preview code { font-family: var(--mono); overflow-wrap: anywhere; }
.tier-preview .where { color: var(--muted); text-decoration: none; }
.switches { display: grid; overflow: hidden; border: 1px solid var(--border); border-radius: var(--radius-lg); }
.switches > * { padding: 10px 12px; }
.switches > * + * { border-top: 1px solid var(--border); }
.preview-bar { align-items: center; justify-content: space-between; }
.prompt-text { max-height: 280px; margin: 0; padding: 10px 12px; overflow: auto; scrollbar-gutter: stable; border-radius: var(--radius-md); background: var(--code-bg); color: var(--text); font-family: var(--mono); font-size: 0.8em; white-space: pre-wrap; overflow-wrap: anywhere; }
.unsaved { margin-right: auto; color: var(--muted); font-size: 0.8em; }
.unsaved::first-letter { color: var(--accent); }
.primary { padding: 6px 16px; border: none; border-radius: var(--radius-full); cursor: pointer; font: inherit; font-weight: 600; color: var(--accent-contrast); background: var(--accent); }
.primary:disabled, .cancel:disabled { opacity: 0.6; cursor: default; }
.error { margin: 0; color: var(--danger); }
:is(button, input, select, textarea):focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>

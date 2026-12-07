import { defineStore } from "pinia";
import { computed, ref, shallowRef, watch, type Ref } from "vue";
import { chatsClient, type ChatSearchHit } from "../api/ChatsClient";
import { settingsClient } from "../../../api/navigation/SettingsClient";
import { triageClient, type TriageForm } from "../api/TriageClient";
import type { CommandInfo } from "../../../api/tools/CommandsClient";
import { isApiStatus } from "../../../api/http";
import type {
  ActiveAgent,
  ApprovalDecision,
  ChatMessage,
  AgentUsage,
  ContextPart,
  Conversation,
  ElicitationAction,
  ElicitationValue,
  JsonSchema,
  PendingApproval,
  PendingElicitation,
  PendingQuestion,
  QuestionAnswer,
  ToolStep,
  TurnEvent,
  TurnNotice,
  TurnPlan,
} from "../../../api/types";
import {
  ServerConversationStorage,
  type ConversationStorage,
} from "../services/ConversationStorage";
import { clearCompletionNotifications, notifyCompletion } from "../composables/useCompletionNotify";
import { chimeIfAway } from "../composables/useNotify";
import { newId } from "../../../utils/browser/uuid";
import { SlashCommandRunner } from "../services/slashCommands";
import { watchTurn } from "../services/turnStream";
import { type ApprovalMode, DEFAULT_APPROVAL_MODE, isApprovalMode } from "../utils/approvalMode";
import { type ContextAccuracy, DEFAULT_CONTEXT_ACCURACY, isContextAccuracy } from "../utils/contextAccuracy";
import { splitAttachments } from "../../../utils/content/attachments";
import { errorMessage } from "../../../utils/errors";
import { parseServerTime } from "../../../utils/time";
import { toolTitle } from "../../../utils/tools/toolTitles";
import { triageAnswerText, triageQuestionText } from "../utils/triageMessage";
import { readStored, writeStored } from "../../../utils/browser/storage";
import { useAuthStore } from "../../../stores/auth";
import { createMessageQueues, MAX_QUEUED } from "./messageQueue";

const TITLE_MAX_CHARS = 60;
// While a chat other than the open one is still being answered, the list is
// re-read this often so its spinner clears when it finishes.
const BACKGROUND_POLL_MS = 5000;
// Search waits for a pause in typing; ember_api refuses shorter queries.
const SEARCH_DEBOUNCE_MS = 250;
const SEARCH_MIN_CHARS = 2;

function titleFrom(question: string): string {
  // What was typed, not the attached files' text.
  const { text, attachments } = splitAttachments(question);
  const oneLine = (text || attachments[0]?.filename || question).replace(/\s+/g, " ").trim();
  return oneLine.length > TITLE_MAX_CHARS ? `${oneLine.slice(0, TITLE_MAX_CHARS - 1)}…` : oneLine;
}

/** Key of a live step (or of what a delegated agent said for one): two agents
 * may reuse a step id, so the agent is part of it. */
export function stepKey(agentId: string | undefined, id: string): string {
  return `${agentId ?? ""}\t${id}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function cavemanKey(accountId: number): string {
  return `ember_web.caveman.${accountId}`;
}

function independentKey(accountId: number): string {
  return `ember_web.independent.${accountId}`;
}

function planKey(accountId: number): string {
  return `ember_web.plan.${accountId}`;
}

function planLeanKey(accountId: number): string {
  return `ember_web.planLean.${accountId}`;
}

function notificationsKey(accountId: number): string {
  return `ember_web.notifications.${accountId}`;
}

function chimeKey(accountId: number): string {
  return `ember_web.chime.${accountId}`;
}

function liveTokensKey(accountId: number): string {
  return `ember_web.liveTokens.${accountId}`;
}

function contextPanelKey(accountId: number): string {
  return `ember_web.contextPanel.${accountId}`;
}

function contextAccuracyKey(accountId: number): string {
  return `ember_web.contextAccuracy.${accountId}`;
}

function approvalModeKey(accountId: number): string {
  return `ember_web.approvalMode.${accountId}`;
}

// Before the picker this was an on/off switch.
function askBeforeToolsKey(accountId: number): string {
  return `ember_web.askBeforeTools.${accountId}`;
}

/** The saved mode; an account that only ever had the old switch keeps what it chose (on asks, off allows all). */
function readApprovalMode(accountId: number): ApprovalMode {
  const saved = readStored(approvalModeKey(accountId));
  if (isApprovalMode(saved)) return saved;
  return readStored(askBeforeToolsKey(accountId)) === "1" ? "ask" : DEFAULT_APPROVAL_MODE;
}

function allowedToolsKey(accountId: number): string {
  return `ember_web.allowedTools.${accountId}`;
}

// ember_api accepts at most this many allowed tools with a question.
const MAX_ALLOWED_TOOLS = 200;

/** The tools allowed for each chat ("Allow for this chat"), from storage.
 * Anything malformed is dropped rather than trusted. */
function readAllowedTools(accountId: number): Record<string, string[]> {
  try {
    const parsed: unknown = JSON.parse(readStored(allowedToolsKey(accountId)) ?? "{}");
    if (!isRecord(parsed)) return {};
    const result: Record<string, string[]> = {};
    for (const [chatId, tools] of Object.entries(parsed)) {
      if (Array.isArray(tools)) {
        const names = tools.filter((t): t is string => typeof t === "string").slice(0, MAX_ALLOWED_TOOLS);
        if (names.length) result[chatId] = names;
      }
    }
    return result;
  } catch {
    return {};
  }
}

type SaveOp = () => Promise<void>;

/** The account's chats and the live view of the open chat's answer.
 *
 * ember_api runs every turn itself: sending a question starts it there, and
 * this store only watches its events. So an answer keeps going, is saved and
 * counts toward the usage limits even if this page closes; reopening the chat
 * picks the stream back up.
 *
 * Renames and deletes change the screen first and are sent through one
 * queue, in order. A failed one stops the queue and shows `saveError`;
 * retrySave() resends it and everything behind it. */
export const useChatStore = defineStore("chat", () => {
  const auth = useAuthStore();
  const storage: ConversationStorage = new ServerConversationStorage();

  const conversations = ref<Conversation[]>([]);
  // null = a fresh chat; it's created in ember_api by its first question.
  const activeId = ref<string | null>(null);
  const listLoading = ref(false);
  // The account's chat list has been fetched (or failed) at least once, so a
  // chat id missing from it is really missing, not just not loaded yet.
  const listReady = ref(false);
  /** A question refused after being sent from outside the chat page: the page puts it back in its box. */
  const returned = ref<string | null>(null);
  const loadError = ref("");
  const saveError = ref("");
  const sendError = ref("");
  // Private extensions the latest answer could not use. Live only: not saved, not in a catch-up snapshot.
  const notices = ref<TurnNotice[]>([]);
  const chatLoading = ref(false);
  // Summarize / clear / command / branch in progress, and the chat it was started in.
  const workingEntry = shallowRef<{ label: string; chatId: string | null } | null>(null);
  // Only the chat it runs in shows it and waits for it; another chat stays free to use.
  const working = computed(() => (workingEntry.value && workingEntry.value.chatId === activeId.value ? workingEntry.value.label : ""));
  /** Marks `label` as running in the open chat; the returned function ends it (and no newer one). */
  function beginWorking(label: string): () => void {
    const entry = { label, chatId: activeId.value };
    workingEntry.value = entry;
    return () => {
      if (workingEntry.value !== entry) return;
      workingEntry.value = null;
      // Messages queued meanwhile go out now (sendNextQueued is hoisted; it pauses when another chat is open).
      if (entry.chatId !== null && queues.isWaiting(entry.chatId)) void sendNextQueued(entry.chatId);
    };
  }
  /** The chat something is running in and what it is, for the chat list; null when idle. */
  const workingChat = computed(() => workingEntry.value);

  const streaming = ref(""); // the open chat's answer, as it arrives
  const activity = ref(""); // its current tool step, if any
  // Tokens used so far by the running answer; an estimate until a model round ends.
  const liveUsage = ref<{ total: number; estimated: boolean } | null>(null);
  const liveSteps = ref<ToolStep[]>([]); // the tools it ran so far
  const livePlans = ref<TurnPlan[]>([]);
  const activeAgents = ref<ActiveAgent[]>([]); // delegated agents working on the answer, outermost first
  const agentText = ref<Record<string, string>>({}); // a delegated agent's streamed text, by stepKey(that agent, delegate step id)
  const liveStepIndex = new Map<string, number>(); // by stepKey: two agents may reuse a step id
  const starting = ref(false); // question sent, turn not confirmed yet
  let startingId: string | null = null; // the chat that question is in
  // Messages typed while an answer was being written.
  const queues = createMessageQueues();
  // "Terse replies": asks ai_agent for short answers. Remembered per account.
  const caveman = ref(false);
  // "Independent prompts": each question is sent without the chat's earlier messages. Remembered per account.
  const independent = ref(false);
  // "Task checklist": the agent may keep a step-by-step checklist for multi-step
  // tasks. On by default; remembered per account. "Lean updates" asks it to
  // change the list only when an item changes status (fewer tokens).
  const plan = ref(true);
  const planLean = ref(true);
  // How the agent asks before it runs a tool (see utils/approvalMode.ts): every tool waits for the
  // user's answer ("ask"), only tools that change something do ("auto"), or none does ("allow_all",
  // the default). Remembered per account. An administrator's requirement overrides it.
  const approvalMode = ref<ApprovalMode>(DEFAULT_APPROVAL_MODE);
  // Whether the agent asks about some tool at all (kept for what only needs the yes or no).
  const askBeforeTools = computed(() => approvalMode.value !== "allow_all");
  // The administrator requires approval for every tool: the checkbox is locked on,
  // nothing is pre-allowed and "allow for this chat" is not offered. ember_api
  // enforces it either way; this only keeps the page honest.
  const forceToolApproval = ref(false);
  // A short chime when an answer arrives while the page is out of sight. On
  // by default; remembered per account.
  const chime = ref(true);
  const browserNotifications = ref(false);
  // The running token count beside the activity line; on by default, per account.
  const liveTokens = ref(true);
  // The context breakdown panel; on by default, per account.
  const contextPanel = ref(true);
  // How the breakdown is counted: a quick estimate, or exact counts from the provider.
  const contextAccuracy = ref<ContextAccuracy>(DEFAULT_CONTEXT_ACCURACY);
  // The predicted next question, for the chat box's placeholder (Tab takes it).
  // A new request number makes a slower, older answer harmless.
  const suggestion = ref<string | null>(null);
  let suggestionRequest = 0;
  // When the running answer (or command) began, for the clock; null otherwise.
  const clockStart = ref<number | null>(null);
  // How the watched turn ended, from its final event: only an answer chimes.
  let turnOutcome: "answered" | "stopped" | "failed" | null = null;
  // Tools the user chose "Allow for this chat" for, by chat id: they run
  // without asking again. Remembered per account (in this browser).
  const allowedTools = ref<Record<string, string[]>>({});
  // The open chat's tool runs that wait for an answer, and the ones whose
  // answer was sent but not yet confirmed by the agent.
  const pendingApprovals = ref<PendingApproval[]>([]);
  const deciding = ref<string[]>([]);
  // Questions the agent asked that wait for the user's answer, and the ones
  // whose answer was sent but not yet confirmed by the agent.
  const pendingQuestions = ref<PendingQuestion[]>([]);
  const answeringQuestions = ref<string[]>([]);
  // Outside servers' questions that wait for the user, the ones whose answer is
  // on its way, and why an answer was refused (by elicitation id).
  const pendingElicitations = ref<PendingElicitation[]>([]);
  const answeringElicitations = ref<string[]>([]);
  const elicitationProblems = ref<Record<string, string>>({});
  // Slash commands (tools.view): the runner caches the command list and tool
  // schemas, so it's replaced per account.
  let commandRunner = new SlashCommandRunner();
  const commands = ref<CommandInfo[]>([]);

  // A message of the open chat to scroll to (set by opening a search result,
  // cleared by the message list once it has scrolled there).
  const jumpIndex = ref<number | null>(null);
  // Sidebar search: the query typed, and what ember_api found for it.
  const searchQuery = ref("");
  const searchHits = ref<ChatSearchHit[]>([]);
  const searching = ref(false);
  const searchError = ref("");
  const searchActive = computed(() => searchQuery.value.trim().length >= SEARCH_MIN_CHARS);
  let searchTimer: ReturnType<typeof setTimeout> | null = null;
  let searchSeq = 0;

  // Bumped on every account change: results of loads and saves started for
  // the previous account are ignored when they arrive.
  let generation = 0;
  // Bumped by forgetFolder: a chat list requested earlier is discarded when it arrives.
  let listSeq = 0;
  let pending: SaveOp[] = [];
  let saving = false;
  // The one live event stream (the open chat's); aborted on switching away.
  let watcher: AbortController | null = null;
  let pollTimer: ReturnType<typeof setTimeout> | null = null;

  const active = computed(() => conversations.value.find((c) => c.id === activeId.value) ?? null);
  const messages = computed<ChatMessage[]>(() => active.value?.messages ?? []);
  /** The open chat is being answered (or its question is on its way). */
  const busy = computed(() => starting.value || active.value?.running === true);
  /** The open chat's waiting messages, oldest first. */
  const queued = computed(() => queues.items(activeId.value));
  const queuePaused = computed(() => queues.isPaused(activeId.value));
  /** A new message of the open chat joins its queue: an answer is being written, or earlier
   * messages are still about to go out. */
  const queueing = computed(() => activeId.value !== null && (busy.value || working.value !== "" || queues.isWaiting(activeId.value)));
  /** Newest activity first, for the sidebar. */
  const sortedConversations = computed(() =>
    [...conversations.value].sort((a, b) => b.updatedAt - a.updatedAt),
  );
  /** How full the agent's context is, from the last answer that said so. */
  const lastContextAnswer = computed<ChatMessage | null>(() => {
    for (let i = messages.value.length - 1; i >= 0; i -= 1) {
      const m = messages.value[i]!;
      if (m.kind === "summary" || m.kind === "log_attachment") return null;
      if ((m.context_tokens && m.context_window) || m.agent_usage?.length) return m;
    }
    return null;
  });
  /** The figures the bar shows: the answer's own, or, when the router sent the question
   * straight to a specialist, those of the fullest agent that ran for it. */
  const contextSource = computed<ChatMessage | AgentUsage | null>(() => {
    const m = lastContextAnswer.value;
    if (!m || (m.context_tokens && m.context_window)) return m;
    const fill = (a: AgentUsage): number => a.context_tokens! / a.context_window!;
    const ran = (m.agent_usage ?? []).filter((a) => a.context_tokens && a.context_window);
    return ran.sort((a, b) => fill(b) - fill(a))[0] ?? null;
  });
  const contextUsage = computed<{ tokens: number; window: number } | null>(() => {
    const s = contextSource.value;
    return s?.context_tokens && s.context_window ? { tokens: s.context_tokens, window: s.context_window } : null;
  });
  /** The specialist those figures belong to; empty when they are the answering agent's own. */
  const contextAgent = computed(() => {
    const s = contextSource.value;
    if (!s || s === lastContextAnswer.value) return "";
    return (s as AgentUsage).agent_label || (s as AgentUsage).agent;
  });
  /** What filled that context, when the last answer says; empty otherwise. */
  const contextParts = computed<ContextPart[]>(() => contextSource.value?.context_breakdown ?? []);
  /** Whether those parts were counted by the model provider (true) or estimated. */
  const contextExact = computed(() => contextSource.value?.context_breakdown_exact === true);
  const contextAgentUsage = computed(() => lastContextAnswer.value?.agent_usage ?? []);

  function find(id: string): Conversation | undefined {
    return conversations.value.find((c) => c.id === id);
  }

  // --- saving renames / deletes ------------------------------------------------

  function enqueue(op: SaveOp): void {
    pending.push(op);
    void drain();
  }

  async function drain(): Promise<void> {
    if (saving || saveError.value) return;
    saving = true;
    const started = generation;
    try {
      while (pending.length && started === generation) {
        try {
          await pending[0]!();
          if (started === generation) pending.shift();
        } catch (err) {
          if (started === generation) saveError.value = errorMessage(err);
          return;
        }
      }
    } finally {
      saving = false;
    }
  }

  function retrySave(): void {
    saveError.value = "";
    void drain();
  }

  // --- loading --------------------------------------------------------------

  /** Re-reads the list, keeping loaded transcripts of chats that didn't
   * change. A chat whose answer finished in the background is re-fetched
   * when next opened. */
  /** Re-reads what the administrator requires; a failed read keeps what was known. */
  async function refreshSettings(): Promise<void> {
    const started = generation;
    try {
      const settings = await settingsClient.get();
      if (started === generation) forceToolApproval.value = settings.force_tool_approval === true;
    } catch {
      // not fatal: ember_api enforces the setting whatever this page shows
    }
  }

  async function loadList(): Promise<void> {
    const started = generation;
    const seq = listSeq;
    const accountId = auth.account?.id;
    if (accountId === undefined) return;
    listLoading.value = true;
    loadError.value = "";
    // This list was requested before something changed the server's state (a
    // folder deleted): it is thrown away and fetched again.
    let stale = false;
    try {
      const fresh = await storage.list();
      if (started !== generation) return;
      if (seq !== listSeq) {
        stale = true;
        return;
      }
      conversations.value = fresh.map((c) => {
        const known = find(c.id);
        const unchanged = known?.messagesLoaded && known.updatedAt === c.updatedAt && !known.running;
        // Folder and pin come from the server on every reload: changing them is
        // not activity, so `updatedAt` stays the same and the "unchanged" check
        // alone would keep a stale value.
        // While a save is outstanding the local values win: this list may have
        // been requested before the change and would write the old ones back.
        const keepLocal = known !== undefined && (pending.length > 0 || saving);
        const filing = keepLocal ? { folderId: known.folderId, pinned: known.pinned }
          : { folderId: c.folderId, pinned: c.pinned };
        if (c.id === activeId.value && known) return { ...known, title: c.title, running: known.running, ...filing };
        return unchanged ? { ...known, title: c.title, ...filing } : { ...c, ...filing };
      });
    } catch (err) {
      if (started === generation) loadError.value = errorMessage(err);
    } finally {
      if (started === generation) {
        listLoading.value = false;
        listReady.value = true;
      }
      scheduleBackgroundPoll();
      // Each folder delete bumps `listSeq` once and the new call captures the
      // new value, so this cannot loop.
      if (stale) void loadList();
    }
  }

  function scheduleBackgroundPoll(): void {
    if (pollTimer !== null) clearTimeout(pollTimer);
    pollTimer = null;
    const backgroundRunning = conversations.value.some((c) => c.running && c.id !== activeId.value);
    if (backgroundRunning) pollTimer = setTimeout(() => void loadList(), BACKGROUND_POLL_MS);
  }

  function clearSuggestion(): void {
    suggestionRequest += 1;
    suggestion.value = null;
  }

  /** Asks ember_api for chat `id`'s suggestion. Silent on any failure: it is
   * a nicety, and a stale answer (another chat opened, a question sent) is dropped. */
  async function fetchSuggestion(id: string): Promise<void> {
    clearSuggestion();
    if (!auth.promptSuggestions || activeId.value !== id) return;
    const request = suggestionRequest;
    try {
      const { text } = await chatsClient.suggestion(id);
      if (request === suggestionRequest && activeId.value === id) suggestion.value = text;
    } catch {
      // No suggestion; nothing to tell the user.
    }
  }

  watch(
    () => auth.promptSuggestions,
    (on) => {
      if (!on) clearSuggestion();
    },
  );

  /** Fetches a chat's transcript; watches its answer if one is running. */
  async function loadChat(id: string): Promise<void> {
    const started = generation;
    // Refreshing a chat already on screen stays silent: showing the loading
    // text would unmount the message list and reset its scroll position.
    const silent = find(id)?.messagesLoaded === true && id === activeId.value;
    if (!silent) chatLoading.value = true;
    loadError.value = "";
    try {
      const detail = await storage.detail(id);
      const conversation = find(id);
      if (started !== generation || !conversation) return;
      conversation.messages = detail.messages;
      conversation.messagesLoaded = true;
      conversation.running = detail.running;
      if (detail.running && id === activeId.value) follow(id, 0);
    } catch (err) {
      if (started === generation) loadError.value = errorMessage(err);
    } finally {
      if (started === generation) chatLoading.value = false;
    }
  }

  // Load the account's chats once it may chat; on logout, a user switch or
  // losing chat.use, drop them from memory and stop watching.
  watch(
    () => (auth.hasPermission("chat.use") ? (auth.account?.id ?? null) : null),
    (accountId) => {
      unfollow();
      clearCompletionNotifications();
      clearSuggestion();
      generation += 1;
      workingEntry.value = null;
      pending = [];
      saveError.value = "";
      loadError.value = "";
      sendError.value = "";
      notices.value = [];
      activeId.value = null;
      jumpIndex.value = null;
      conversations.value = [];
      queues.clear();
      listReady.value = false;
      setSearch("");
      caveman.value = accountId !== null && readStored(cavemanKey(accountId)) === "1";
      independent.value = accountId !== null && readStored(independentKey(accountId)) === "1";
      plan.value = accountId === null || readStored(planKey(accountId)) !== "0";
      planLean.value = accountId === null || readStored(planLeanKey(accountId)) !== "0";
      approvalMode.value = accountId !== null ? readApprovalMode(accountId) : DEFAULT_APPROVAL_MODE;
      chime.value = accountId === null || readStored(chimeKey(accountId)) !== "0";
      browserNotifications.value = accountId !== null && readStored(notificationsKey(accountId)) === "1";
      liveTokens.value = accountId === null || readStored(liveTokensKey(accountId)) !== "0";
      contextPanel.value = accountId === null || readStored(contextPanelKey(accountId)) !== "0";
      const savedAccuracy = accountId !== null ? readStored(contextAccuracyKey(accountId)) : null;
      contextAccuracy.value = isContextAccuracy(savedAccuracy) ? savedAccuracy : DEFAULT_CONTEXT_ACCURACY;
      allowedTools.value = accountId !== null ? readAllowedTools(accountId) : {};
      forceToolApproval.value = false;
      if (accountId !== null) void refreshSettings();
      commandRunner = new SlashCommandRunner();
      commands.value = [];
      if (accountId !== null) void loadList();
      else if (pollTimer !== null) clearTimeout(pollTimer);
    },
    { immediate: true },
  );

  // --- watching the open chat's answer ------------------------------------------

  function onEvent(event: TurnEvent): void {
    switch (event.type) {
      case "snapshot":
        streaming.value = event.text;
        activity.value = event.activity ? `${event.activity} ...` : "";
        liveSteps.value = event.steps ?? [];
        // Later step_end events (and a delegate's text) find their step by id.
        liveStepIndex.clear();
        liveSteps.value.forEach((step, index) => {
          if (step.id) liveStepIndex.set(stepKey(step.agent_id, step.id), index);
        });
        pendingApprovals.value = event.approvals ?? [];
        pendingQuestions.value = event.questions ?? [];
        pendingElicitations.value = event.elicitations ?? [];
        livePlans.value = event.plans ?? [];
        activeAgents.value = event.active_agents ?? [];
        agentText.value = {};
        break;
      case "token":
        streaming.value += event.text;
        break;
      case "plan_update":
        livePlans.value = livePlans.value.filter((p) => p.agent_id !== event.agent_id);
        if (event.items.length) livePlans.value.push({ agent_id: event.agent_id, agent_label: event.agent_label, items: event.items });
        break;
      case "token_reset":
        streaming.value = "";
        break;
      case "usage":
        liveUsage.value = { total: event.total_tokens, estimated: event.estimated };
        break;
      case "step_start":
        activity.value = `running ${event.label ?? toolTitle(event.tool)} ...`;
        liveStepIndex.set(stepKey(event.agent_id, event.id), liveSteps.value.length);
        liveSteps.value.push({
          id: event.id,
          ...(event.agent_id ? { agent_id: event.agent_id, agent_label: event.agent_label ?? "" } : {}),
          tool: event.tool,
          label: event.label ?? "",
          arguments: isRecord(event.arguments) ? event.arguments : {},
          ok: null,
          result: "",
        });
        break;
      case "approval_request":
        activity.value = "waiting for your approval ...";
        if (!pendingApprovals.value.some((a) => a.id === event.id)) {
          pendingApprovals.value.push({
            id: event.id,
            tool: event.tool,
            label: event.label ?? "",
            arguments: isRecord(event.arguments) ? event.arguments : {},
          });
        }
        break;
      case "approval_resolved":
        activity.value = "";
        dropApproval(event.id);
        break;
      case "question_request":
        activity.value = "waiting for your answer ...";
        if (!pendingQuestions.value.some((q) => q.id === event.id)) {
          pendingQuestions.value.push({ id: event.id, questions: event.questions });
        }
        break;
      case "notice":
        notices.value = event.notices;
        break;
      case "question_resolved":
        activity.value = "";
        dropQuestion(event.id);
        break;
      case "elicitation_request": {
        activity.value = "waiting for your answer ...";
        if (!pendingElicitations.value.some((e) => e.id === event.id)) {
          const { type: _type, sequence: _sequence, ...pending } = event;
          pendingElicitations.value.push(pending);
        }
        break;
      }
      case "elicitation_resolved":
        activity.value = "";
        dropElicitation(event.id);
        break;
      case "step_end": {
        activity.value = "";
        dropApproval(event.id);
        dropQuestion(event.id);
        const index = liveStepIndex.get(stepKey(event.agent_id, event.id));
        const step = index === undefined ? undefined : liveSteps.value[index];
        if (step) {
          step.ok = event.ok;
          step.result = event.result;
        }
        break;
      }
      case "agent_start":
        if (!activeAgents.value.some((a) => a.step_id === event.step_id && a.agent_id === event.agent_id)) {
          activeAgents.value = [
            ...activeAgents.value,
            { agent_id: event.agent_id, label: event.agent_label, since: event.at, step_id: event.step_id },
          ];
        }
        break;
      case "agent_end":
        activeAgents.value = activeAgents.value.filter(
          (a) => !(a.step_id === event.step_id && a.agent_id === event.agent_id),
        );
        break;
      case "agent_token":
        {
          const key = stepKey(event.agent_id, event.step_id);
          agentText.value = {
            ...agentText.value,
            [key]: event.reset ? "" : ((agentText.value[key] ?? "") + event.text).slice(-20_000),
          };
        }
        break;
      case "final":
        livePlans.value = [];
        activeAgents.value = [];
        agentText.value = {};
        turnOutcome = event.cancelled ? "stopped" : "answered";
        break;
      case "error":
        livePlans.value = [];
        activeAgents.value = [];
        agentText.value = {};
        turnOutcome = "failed";
        break;
      case "summarized":
        activity.value = "";
        break;
      case "summarizing":
        activity.value = "summarizing earlier messages ...";
        break;
      case "cancelling":
        activity.value = "stopping ...";
        break;
    }
  }

  function dropApproval(id: string): void {
    pendingApprovals.value = pendingApprovals.value.filter((a) => a.id !== id);
    deciding.value = deciding.value.filter((d) => d !== id);
  }

  function dropQuestion(id: string): void {
    pendingQuestions.value = pendingQuestions.value.filter((q) => q.id !== id);
    answeringQuestions.value = answeringQuestions.value.filter((a) => a !== id);
  }

  function dropElicitation(id: string): void {
    pendingElicitations.value = pendingElicitations.value.filter((e) => e.id !== id);
    answeringElicitations.value = answeringElicitations.value.filter((a) => a !== id);
    delete elicitationProblems.value[id];
  }

  function unfollow(): void {
    watcher?.abort();
    watcher = null;
    streaming.value = "";
    activity.value = "";
    liveUsage.value = null;
    clockStart.value = null;
    liveSteps.value = [];
    livePlans.value = [];
    activeAgents.value = [];
    agentText.value = {};
    liveStepIndex.clear();
    pendingApprovals.value = [];
    deciding.value = [];
    pendingQuestions.value = [];
    answeringQuestions.value = [];
    pendingElicitations.value = [];
    answeringElicitations.value = [];
    elicitationProblems.value = {};
  }

  /** Streams chat `id`'s running answer into `streaming` until it ends,
   * then reloads the chat (ember_api's saved copy is the real one). */
  function follow(id: string, after: number, startedAt: number = Date.now()): void {
    unfollow();
    turnOutcome = null;
    clockStart.value = startedAt;
    const controller = new AbortController();
    watcher = controller;
    const started = generation;
    void watchTurn(id, after, onEvent, controller.signal)
      .then(async (end) => {
        if (end === "aborted" || controller.signal.aborted || started !== generation) return;
        const answered = end === "done" && turnOutcome === "answered";
        if (answered && chime.value) chimeIfAway();
        if (answered) notifyCompletion(id, browserNotifications.value, () => {
          if (started === generation && auth.hasPermission("chat.use")) {
            window.location.assign(`/chat/${encodeURIComponent(id)}`);
          }
        });
        const conversation = find(id);
        if (conversation) conversation.running = false;
        if (watcher === controller) unfollow();
        // Only an answer lets the next queued message go out by itself.
        if (!answered) queues.pause(id);
        await loadChat(id);
        if (!answered || started !== generation) return;
        if (queues.isWaiting(id)) await sendNextQueued(id);
        else if (activeId.value === id) void fetchSuggestion(id);
      })
      .catch((err: unknown) => {
        if (started !== generation || controller.signal.aborted) return;
        queues.pause(id);
        if (watcher === controller) unfollow();
        loadError.value = `Lost the live answer: ${errorMessage(err)}. Reopen the chat to see it.`;
      })
      .finally(scheduleBackgroundPoll);
  }

  // --- sending --------------------------------------------------------------

  /** The parameter schema for a command's form (null: no form needed). */
  function commandSchema(command: CommandInfo): Promise<JsonSchema | null> {
    return commandRunner.schemaFor(command);
  }

  /** For the input's suggestions; quietly empty without tools.view or when
   * mcp_server is down (typing a command then shows the error). */
  async function loadCommands(): Promise<void> {
    if (!auth.hasPermission("tools.view")) return;
    const started = generation;
    try {
      const list = await commandRunner.list();
      if (started === generation) commands.value = list;
    } catch {
      if (started === generation) commands.value = [];
    }
  }


  /** "/..." runs an mcp_server tool directly (no AI); the call and its
   * result are added to the chat. */
  async function runCommand(text: string): Promise<void> {
    if (!auth.hasPermission("tools.execute")) {
      sendError.value = "Slash commands need the tools.execute permission.";
      return;
    }
    const stopWorking = beginWorking("Running command ...");
    const began = Date.now();
    clockStart.value = began;
    const started = generation;
    try {
      const result = await commandRunner.run(text);
      if (started !== generation) return;
      const seconds = Number(((Date.now() - began) / 1000).toFixed(1));
      await appendMessages(
        [
          { role: "user", kind: "command", content: text, at: new Date(began).toISOString() },
          { role: "assistant", kind: "command", content: result, duration_s: seconds, at: new Date().toISOString() },
        ],
        text,
      );
    } finally {
      stopWorking();
      if (started === generation) clockStart.value = null;
    }
  }

  /** Puts a typed question to the Triage Assistant directly, without the orchestrator. The
   * question shows in the chat at once and the answer follows it, like a command's result. Resolves
   * as soon as the question is in the chat (the form can close); it throws only when the question
   * cannot be taken. If the Assistant fails, the question is taken back out and `sendError` says why. */
  async function askTriage(form: TriageForm): Promise<void> {
    if (busy.value || chatLoading.value || working.value) throw new Error("Wait for the current answer to finish.");
    if (active.value?.messagesLoaded === false) throw new Error("This chat did not load, so nothing can be added to it.");
    sendError.value = "";
    notices.value = [];
    const stopWorking = beginWorking("Asking the Triage Assistant ...");
    const began = Date.now();
    clockStart.value = began;
    const started = generation;
    const conversation = conversationFor(form.question);
    const asked: ChatMessage = { role: "user", kind: "triage", content: triageQuestionText(form), at: new Date(began).toISOString() };
    conversation.messages.push(asked);
    void (async () => {
      try {
        const answer = await triageClient.ask(form);
        const seconds = Number(((Date.now() - began) / 1000).toFixed(1));
        const answered: ChatMessage = {
          role: "assistant", kind: "triage", content: triageAnswerText(answer), duration_s: seconds, at: new Date().toISOString(),
        };
        conversation.messages.push(answered);
        if (answer.notice && started === generation) {
          notices.value = [{ id: "usage-reset", label: "", error: "", message: answer.notice }];
        }
        conversation.updatedAt = Date.now();
        const { id, title } = conversation;
        enqueue(async () => {
          await chatsClient.append(id, title, [asked, answered]);
        });
      } catch (err) {
        const at = conversation.messages.indexOf(asked); // Vue's array methods find the raw object too
        if (at !== -1) conversation.messages.splice(at, 1);
        sendError.value = errorMessage(err);
      } finally {
        stopWorking();
        if (started === generation) clockStart.value = null;
      }
    })();
  }

  /** Asks the main agent. ember_api saves the question and runs the
   * turn; this page shows it arriving. A leading "/" runs a command instead.
   *
   * `truncateTo` (regenerate / retry): the index of the open chat's question
   * this one replaces. That message and everything after it are dropped; if
   * the question isn't accepted they come back.
   *
   * Resolves false when the question was not taken (refused, or nothing was
   * sent), so the caller can give the typed text back to the person. */
  async function send(question: string, options: { truncateTo?: number } = {}): Promise<boolean> {
    if (!question || busy.value || chatLoading.value || working.value) return false;
    // Its transcript failed to load: what's shown isn't the chat.
    if (active.value?.messagesLoaded === false) return false;
    const truncateTo = options.truncateTo;
    if (truncateTo !== undefined && !canReplaceFrom(truncateTo)) return false;
    sendError.value = "";
    notices.value = [];
    clearSuggestion();
    if (truncateTo === undefined && question.startsWith("/")) {
      await runCommand(question);
      return true;
    }
    // The administrator may have changed what is required since the page loaded.
    void refreshSettings();

    let conversation = active.value;
    const isNew = conversation === null;
    if (!conversation) {
      const now = Date.now();
      conversations.value.push({
        id: newId(),
        title: titleFrom(question),
        messages: [],
        messagesLoaded: true,
        createdAt: now,
        updatedAt: now,
      });
      conversation = conversations.value[conversations.value.length - 1]!; // the reactive copy
      activeId.value = conversation.id;
    }
    const id = conversation.id;
    const previous = conversation.messages;
    // ember_api stamps the saved question; this is what shows until then.
    const shown: ChatMessage = { role: "user", content: question, at: new Date().toISOString() };
    conversation.messages =
      truncateTo === undefined ? [...previous, shown] : [...previous.slice(0, truncateTo), shown];
    starting.value = true;
    startingId = id;
    const began = Date.now();
    clockStart.value = began;
    const started = generation;
    try {
      const turn = await chatsClient.startTurn(id, {
        question,
        caveman: caveman.value,
        ...(independent.value ? { independent: true } : {}),
        ...(plan.value ? {} : { plan: false }),
        ...(planLean.value ? {} : { plan_lean: false }),
        ...(contextPanel.value && contextAccuracy.value === "exact" ? { exact_context: true } : {}),
        can_ask: true,
        can_elicit: true,
        title: conversation.title,
        ...(truncateTo === undefined ? {} : { truncate_to: truncateTo }),
        ...(askBeforeTools.value || forceToolApproval.value
          ? {
              ask_before_tools: true,
              allowed_tools: forceToolApproval.value ? [] : (allowedTools.value[id] ?? []),
              // Auto; ember_api drops it while approval is required for everyone.
              ...(approvalMode.value === "auto" && !forceToolApproval.value ? { allow_read_only: true } : {}),
            }
          : {}),
      });
      if (started !== generation) return true;
      conversation.agentId = turn.chat.agent_id ?? undefined;
      conversation.running = true;
      conversation.updatedAt = parseServerTime(turn.chat.updated_at);
      if (activeId.value === id) follow(id, turn.sequence, began);
      return true;
    } catch (err) {
      if (started !== generation) return true; // another chat is open: nothing to give back here
      clockStart.value = null;
      // Not saved (limit reached, agent gone ...): take the question back.
      conversation.messages = previous;
      if (isNew) {
        conversations.value = conversations.value.filter((c) => c.id !== id);
        queues.drop(id);
        if (activeId.value === id) activeId.value = null;
      }
      sendError.value = errorMessage(err);
      return false;
    } finally {
      starting.value = false;
      startingId = null;
      // Another chat was opened meanwhile: nothing there waits for this answer.
      if (activeId.value !== null && activeId.value !== id) pauseIfIdle(activeId.value);
    }
  }

  // --- queued messages ------------------------------------------------------

  /** Puts a message at the back of the open chat's queue. False when it was not taken. */
  function queueMessage(question: string): boolean {
    const id = activeId.value;
    if (id === null || !question || !queueing.value) return false;
    if (queues.add(id, question)) return true;
    sendError.value = `The queue is full (${MAX_QUEUED} messages).`;
    return false;
  }

  function removeQueued(itemId: number): void {
    if (activeId.value !== null) queues.remove(activeId.value, itemId);
  }

  /** Sends chat `id`'s oldest queued message, never into another chat. */
  async function sendNextQueued(id: string): Promise<void> {
    if (activeId.value !== id) return queues.pause(id);
    if (busy.value) return; // another turn is running: its answer sends the next one
    const next = queues.takeNext(id);
    if (!next) return;
    const started = generation;
    const sent = await send(next.question);
    if (!sent && started === generation && find(id)) queues.putBack(id, next);
  }

  /** "Send now": unpauses the open chat's queue and, when it is idle, sends the oldest message. */
  async function sendQueuedNow(): Promise<void> {
    const id = activeId.value;
    if (id === null || (!busy.value && (chatLoading.value || working.value))) return;
    queues.resume(id);
    await sendNextQueued(id);
  }

  /** A queue only goes out on its own behind a running answer; a chat without one waits for the user. */
  function pauseIfIdle(id: string): void {
    if (startingId !== id && !find(id)?.running) queues.pause(id);
  }

  /** Index of the open chat's last typed question when the chat ends with
   * its answer (or its error) - the one Regenerate redoes. -1: none. */
  const regenerateIndex = computed(() => {
    const list = messages.value;
    const last = list[list.length - 1];
    if (!last || last.role !== "assistant" || last.kind) return -1;
    for (let i = list.length - 2; i >= 0; i -= 1) {
      const m = list[i]!;
      if (m.role === "user" && !m.kind) return i;
      if (m.kind !== "command") return -1; // a summary or log: nothing typed to redo
    }
    return -1;
  });
  /** Index of the open chat's last typed question when only its answers
   * follow it - the one Retry puts back in the message box. -1: none. */
  const retryIndex = computed(() => {
    const list = messages.value;
    let i = list.length - 1;
    while (i >= 0 && list[i]!.role === "assistant" && !list[i]!.kind) i -= 1;
    const m = list[i];
    return m && m.role === "user" && !m.kind ? i : -1;
  });
  /** A typed question of the open chat, as opposed to a summary, a raw log
   * or a slash command - the only messages that can be replaced. */
  function canReplaceFrom(index: number): boolean {
    const m = messages.value[index];
    return m !== undefined && m.role === "user" && !m.kind;
  }

  /** Asks the last question again: the answer to it is dropped and rewritten. */
  function regenerate(): Promise<boolean | void> {
    const index = regenerateIndex.value;
    const question = messages.value[index]?.content;
    if (index < 0 || !question) return Promise.resolve();
    return send(question, { truncateTo: index });
  }

  /** Copies the open chat up to and including answer `index` into a new
   * chat and opens it; the original stays as it is. */
  async function branchFrom(index: number): Promise<void> {
    const source = active.value;
    const answer = messages.value[index];
    if (!source || !answer || answer.role !== "assistant" || answer.kind) return;
    if (busy.value || working.value || chatLoading.value) return;
    // The index counts messages ember_api has: wait for unsent changes (a
    // slash command's result) to land first.
    if (pending.length > 0 || saving) {
      sendError.value = "Still saving your chats - try again in a moment.";
      return;
    }
    sendError.value = "";
    const stopWorking = beginWorking("Branching ...");
    const started = generation;
    try {
      const chat = await chatsClient.branch(source.id, index);
      if (started !== generation) return;
      conversations.value.push({
        id: chat.id,
        title: chat.title,
        messages: chat.messages,
        messagesLoaded: true,
        messageCount: chat.message_count,
        running: false,
        folderId: chat.folder_id ?? null,
        pinned: chat.pinned ?? false,
        agentId: chat.agent_id ?? undefined,
        createdAt: parseServerTime(chat.created_at),
        updatedAt: parseServerTime(chat.updated_at),
      });
      unfollow();
      jumpIndex.value = null;
      activeId.value = chat.id;
      scheduleBackgroundPoll();
    } catch (err) {
      if (started === generation) sendError.value = errorMessage(err);
    } finally {
      stopWorking();
    }
  }

  /** Opens a new chat with what came before the question at `index` (or the question the command result at
   * `index` belongs to) and returns that question's text for the message box; null when no chat was opened.
   * A branch can only end on an answer, so it ends on the last answer before the question. */
  async function forkBefore(index: number): Promise<string | null> {
    const list = messages.value;
    let question = index;
    while (question >= 0 && list[question]?.role !== "user") question -= 1;
    const text = list[question]?.content;
    if (!text) return null;
    let point = question - 1;
    while (point >= 0 && (list[point]!.role !== "assistant" || list[point]!.kind)) point -= 1;
    if (point < 0) {
      newChat();
      return text;
    }
    const source = activeId.value;
    await branchFrom(point);
    return activeId.value !== source ? text : null;
  }

  /** Asks ember_api to stop the open chat's answer; the stream then ends
   * with whatever had arrived. */
  async function stop(): Promise<void> {
    const conversation = active.value;
    if (!conversation?.running) return;
    // At once: an answer that finishes before the cancel arrives must not send the next message.
    queues.pause(conversation.id);
    try {
      await chatsClient.cancel(conversation.id);
    } catch (err) {
      sendError.value = errorMessage(err);
    }
  }

  // --- searching ------------------------------------------------------------

  /** Typing filters the sidebar to chats whose title or messages match; the
   * request waits for a pause in typing, and an answer that arrives after a
   * newer query was typed is dropped. */
  function setSearch(query: string): void {
    searchQuery.value = query;
    searchSeq += 1;
    if (searchTimer !== null) clearTimeout(searchTimer);
    searchTimer = null;
    searchError.value = "";
    const needle = query.trim();
    if (needle.length < SEARCH_MIN_CHARS) {
      searchHits.value = [];
      searching.value = false;
      return;
    }
    searching.value = true;
    const seq = searchSeq;
    const started = generation;
    searchTimer = setTimeout(async () => {
      try {
        const hits = await chatsClient.search(needle);
        if (seq === searchSeq && started === generation) searchHits.value = hits;
      } catch (err) {
        if (seq === searchSeq && started === generation) {
          searchHits.value = [];
          searchError.value = errorMessage(err);
        }
      } finally {
        if (seq === searchSeq && started === generation) searching.value = false;
      }
    }, SEARCH_DEBOUNCE_MS);
  }

  function clearSearch(): void {
    setSearch("");
  }

  // --- chat list actions ----------------------------------------------------

  function newChat(): void {
    unfollow();
    clearSuggestion();
    sendError.value = "";
    notices.value = [];
    jumpIndex.value = null;
    activeId.value = null;
    scheduleBackgroundPoll();
  }

  /** Opens chat `id`; `messageIndex` (a search result) asks the message list
   * to scroll to that message once the transcript is there. */
  async function selectChat(id: string, options: { messageIndex?: number } = {}): Promise<void> {
    const conversation = find(id);
    if (!conversation) return;
    jumpIndex.value = options.messageIndex ?? null;
    if (id === activeId.value) return;
    unfollow();
    clearSuggestion();
    sendError.value = "";
    notices.value = [];
    activeId.value = id;
    scheduleBackgroundPoll();
    if (conversation.messagesLoaded === false || conversation.running) await loadChat(id);
    pauseIfIdle(id);
    if (activeId.value === id && !find(id)?.running) void fetchSuggestion(id);
  }

  function dismissNotices(): void {
    notices.value = [];
  }

  function clearJump(): void {
    jumpIndex.value = null;
  }

  function deleteChat(id: string): void {
    deleteChats([id]);
  }

  /** Deletes several chats at once: the screen changes first, ember_api is
   * told one chat at a time, in order. */
  function deleteChats(ids: string[]): void {
    const doomed = new Set(ids);
    dropChats(doomed);
    for (const id of doomed) enqueue(() => storage.remove(id));
  }

  /** Removes chats from the screen only: leaves the active one, filters the
   * lists and forgets their allowed tools. */
  function dropChats(doomed: Set<string>): void {
    if (activeId.value !== null && doomed.has(activeId.value)) {
      unfollow();
      clearCompletionNotifications();
      clearSuggestion();
      jumpIndex.value = null;
      activeId.value = null;
    }
    conversations.value = conversations.value.filter((c) => !doomed.has(c.id));
    searchHits.value = searchHits.value.filter((h) => !doomed.has(h.id));
    for (const id of doomed) {
      clearAllowedTools(id);
      queues.drop(id);
    }
  }

  /** Whether chat `id` is in this account's list. */
  function hasChat(id: string): boolean {
    return find(id) !== undefined;
  }

  /** Saves `value` under the current account's `key`, if signed in. */
  function persist(key: (accountId: number) => string, value: string): void {
    const accountId = auth.account?.id;
    if (accountId !== undefined) writeStored(key(accountId), value);
  }

  function setFlag(target: Ref<boolean>, key: (accountId: number) => string, on: boolean): void {
    target.value = on;
    persist(key, on ? "1" : "0");
  }

  function setApprovalMode(mode: ApprovalMode): void {
    approvalMode.value = mode;
    persist(approvalModeKey, mode);
  }

  function setChime(on: boolean): void {
    setFlag(chime, chimeKey, on);
  }

  function setLiveTokens(on: boolean): void {
    setFlag(liveTokens, liveTokensKey, on);
  }

  function setContextPanel(on: boolean): void {
    setFlag(contextPanel, contextPanelKey, on);
  }

  function setContextAccuracy(mode: ContextAccuracy): void {
    contextAccuracy.value = mode;
    persist(contextAccuracyKey, mode);
  }

  function setBrowserNotifications(on: boolean): void {
    setFlag(browserNotifications, notificationsKey, on);
  }

  function persistAllowedTools(): void {
    const accountId = auth.account?.id;
    if (accountId !== undefined) writeStored(allowedToolsKey(accountId), JSON.stringify(allowedTools.value));
  }

  /** Stops asking about `tool` in chat `chatId`. */
  function allowTool(chatId: string, tool: string): void {
    const list = allowedTools.value[chatId] ?? [];
    if (list.includes(tool) || list.length >= MAX_ALLOWED_TOOLS) return;
    allowedTools.value = { ...allowedTools.value, [chatId]: [...list, tool] };
    persistAllowedTools();
  }

  /** Asks about every tool of chat `chatId` again (default: the open chat). */
  function clearAllowedTools(chatId: string | null = activeId.value): void {
    if (chatId === null || !(chatId in allowedTools.value)) return;
    const { [chatId]: _dropped, ...rest } = allowedTools.value;
    allowedTools.value = rest;
    persistAllowedTools();
  }

  /** Sends one answer for a step the running answer waits on. `inFlight` holds the
   * step while the request runs. A 404/409 means nothing waits any more (already
   * answered, maybe in another tab, or the answer ended), so the card is dropped. */
  async function resolveStep(
    inFlight: Ref<string[]>,
    drop: (id: string) => void,
    stepId: string,
    send: () => Promise<unknown>,
  ): Promise<void> {
    const started = generation;
    inFlight.value = [...inFlight.value, stepId];
    sendError.value = "";
    try {
      await send();
    } catch (err) {
      if (started !== generation) return;
      if (isApiStatus(err, 404, 409)) {
        drop(stepId);
      } else {
        inFlight.value = inFlight.value.filter((d) => d !== stepId);
        sendError.value = errorMessage(err);
      }
    }
  }

  /** Answers a tool the running answer waits to run. The card stays (its
   * buttons off) until the agent confirms with an approval_resolved event. */
  async function decideApproval(stepId: string, decision: ApprovalDecision): Promise<void> {
    const conversation = active.value;
    const approval = pendingApprovals.value.find((a) => a.id === stepId);
    if (!conversation || !approval || deciding.value.includes(stepId)) return;
    const chatId = conversation.id;
    await resolveStep(deciding, dropApproval, stepId, async () => {
      await chatsClient.decide(chatId, stepId, decision);
      // Only once ember_api accepted the answer does "always" become a rule.
      if (decision === "always" && !forceToolApproval.value) allowTool(chatId, approval.tool);
    });
  }

  /** Answers (or skips) the questions the running answer waits on. The card
   * stays (its buttons off) until the agent confirms with a question_resolved event. */
  async function sendQuestionAnswer(stepId: string, answers: QuestionAnswer[], skipped: boolean): Promise<void> {
    const conversation = active.value;
    const waiting = pendingQuestions.value.find((q) => q.id === stepId);
    if (!conversation || !waiting || answeringQuestions.value.includes(stepId)) return;
    await resolveStep(answeringQuestions, dropQuestion, stepId, () =>
      chatsClient.answerQuestion(conversation.id, stepId, { answers, skipped }),
    );
  }

  function answerQuestion(stepId: string, answers: QuestionAnswer[]): Promise<void> {
    return sendQuestionAnswer(stepId, answers, false);
  }

  function skipQuestion(stepId: string): Promise<void> {
    return sendQuestionAnswer(stepId, [], true);
  }

  /** Answers an outside server's question. The card stays (its buttons off) until the agent confirms
   * with an elicitation_resolved event; a refused answer keeps the card and shows why. */
  async function answerElicitation(id: string, action: ElicitationAction, content?: Record<string, ElicitationValue>): Promise<void> {
    const conversation = active.value;
    if (!conversation || !pendingElicitations.value.some((e) => e.id === id) || answeringElicitations.value.includes(id)) return;
    const started = generation;
    answeringElicitations.value = [...answeringElicitations.value, id];
    delete elicitationProblems.value[id];
    try {
      await chatsClient.answerElicitation(conversation.id, id, action, content);
    } catch (err) {
      if (started !== generation) return;
      if (isApiStatus(err, 404, 409)) return dropElicitation(id);
      answeringElicitations.value = answeringElicitations.value.filter((a) => a !== id);
      elicitationProblems.value[id] = errorMessage(err);
    }
  }

  function setPlan(on: boolean): void {
    setFlag(plan, planKey, on);
  }

  function setPlanLean(on: boolean): void {
    setFlag(planLean, planLeanKey, on);
  }

  function setCaveman(on: boolean): void {
    setFlag(caveman, cavemanKey, on);
  }

  function setIndependent(on: boolean): void {
    setFlag(independent, independentKey, on);
  }

  /** Blank titles are ignored; the chat keeps its old one. */
  function renameChat(id: string, title: string): void {
    const conversation = find(id);
    const trimmed = title.replace(/\s+/g, " ").trim().slice(0, 120);
    if (!conversation || !trimmed || trimmed === conversation.title) return;
    conversation.title = trimmed;
    // A result shows the new title; where the query sat in the old one is gone.
    searchHits.value = searchHits.value.map((h) => (h.id === id ? { ...h, title: trimmed, title_match: null } : h));
    enqueue(() => storage.rename(id, trimmed));
  }

  /** Files a chat in a folder (null: takes it out). The screen changes first;
   * ember_api is told through the same ordered queue as renames. */
  function setChatFolder(id: string, folderId: number | null): void {
    const conversation = find(id);
    if (!conversation || (conversation.folderId ?? null) === folderId) return;
    conversation.folderId = folderId;
    enqueue(() => storage.update(id, { folder_id: folderId }));
  }

  function setChatPinned(id: string, pinned: boolean): void {
    const conversation = find(id);
    if (!conversation || (conversation.pinned ?? false) === pinned) return;
    conversation.pinned = pinned;
    enqueue(() => storage.update(id, { pinned }));
  }

  /** A folder was deleted on the server, which deleted its chats: drop them
   * from the screen. Nothing is sent to ember_api; it already did it. */
  function forgetFolder(folderId: number): void {
    listSeq += 1;
    const doomed = new Set(conversations.value.filter((c) => c.folderId === folderId).map((c) => c.id));
    if (doomed.size === 0) return;
    dropChats(doomed);
  }

  function deleteAllChats(): void {
    unfollow();
    conversations.value = [];
    queues.clear();
    searchHits.value = [];
    activeId.value = null;
    allowedTools.value = {};
    persistAllowedTools();
    enqueue(() => storage.removeAll());
  }

  /** Runs summarize or clear on the open chat; both replace its messages
   * with what ember_api returns. */
  async function rewrite(label: string, call: (id: string) => Promise<{ messages: ChatMessage[] }>): Promise<void> {
    const conversation = active.value;
    if (!conversation || busy.value || working.value) return;
    sendError.value = "";
    const stopWorking = beginWorking(label);
    const started = generation;
    try {
      const chat = await call(conversation.id);
      if (started !== generation) return;
      conversation.messages = chat.messages;
      conversation.messagesLoaded = true;
      conversation.updatedAt = Date.now();
    } catch (err) {
      if (started === generation) sendError.value = errorMessage(err);
    } finally {
      stopWorking();
    }
  }

  /** Condenses the history into a summary the agent keeps as its memory. */
  function summarizeChat(): Promise<void> {
    clearSuggestion();
    return rewrite("Summarizing ...", (id) => chatsClient.summarize(id));
  }

  /** Starts the conversation afresh; old messages stay as a collapsed log. */
  function clearChat(): Promise<void> {
    clearSuggestion();
    return rewrite("Clearing ...", (id) => chatsClient.clear(id));
  }

  /** Adds messages ember_api didn't produce itself (slash commands). */
  /** The open chat, or a new one titled after `titleSeed` when none is open. */
  function conversationFor(titleSeed: string): Conversation {
    let conversation = active.value;
    if (!conversation) {
      const now = Date.now();
      conversations.value.push({
        id: newId(),
        title: titleFrom(titleSeed),
        messages: [],
        messagesLoaded: true,
        createdAt: now,
        updatedAt: now,
      });
      conversation = conversations.value[conversations.value.length - 1]!;
      activeId.value = conversation.id;
    }
    return conversation;
  }

  async function appendMessages(extra: ChatMessage[], titleSeed: string): Promise<void> {
    const conversation = conversationFor(titleSeed);
    conversation.messages.push(...extra);
    conversation.updatedAt = Date.now();
    const { id, title } = conversation;
    enqueue(async () => {
      await chatsClient.append(id, title, extra);
    });
  }

  return {
    livePlans,
    activeId,
    active,
    sortedConversations,
    messages,
    streaming,
    activity,
    liveUsage,
    activeAgents,
    agentText,
    liveSteps,
    commandSchema,
    askTriage,
    busy,
    working,
    workingChat,
    contextUsage,
    contextAgent,
    contextParts,
    contextExact,
    contextAgentUsage,
    listLoading,
    listReady,
    returned,
    chatLoading,
    loadError,
    saveError,
    sendError,
    notices,
    dismissNotices,
    send,
    regenerateIndex,
    retryIndex,
    regenerate,
    branchFrom,
    forkBefore,
    stop,
    newChat,
    selectChat,
    jumpIndex,
    clearJump,
    deleteChat,
    deleteChats,
    hasChat,
    forgetFolder,
    renameChat,
    setChatFolder,
    setChatPinned,
    searchQuery,
    searchActive,
    searchHits,
    searching,
    searchError,
    setSearch,
    clearSearch,
    caveman,
    independent,
    setCaveman,
    setIndependent,
    plan,
    setPlan,
    planLean,
    setPlanLean,
    approvalMode,
    askBeforeTools,
    forceToolApproval,
    refreshSettings,
    setApprovalMode,
    chime,
    browserNotifications,
    setBrowserNotifications,
    liveTokens,
    setLiveTokens,
    contextPanel,
    setContextPanel,
    contextAccuracy,
    setContextAccuracy,
    suggestion,
    clearSuggestion,
    setChime,
    clockStart,
    allowedTools,
    clearAllowedTools,
    pendingApprovals,
    deciding,
    decideApproval,
    pendingQuestions,
    answeringQuestions,
    answerQuestion,
    skipQuestion,
    pendingElicitations,
    answeringElicitations,
    elicitationProblems,
    answerElicitation,
    clearChat,
    summarizeChat,
    deleteAllChats,
    appendMessages,
    commands,
    loadCommands,
    retrySave,
    reload: loadList,
    queued,
    queuePaused,
    queueing,
    queueMessage,
    removeQueued,
    sendQueuedNow,
  };
});

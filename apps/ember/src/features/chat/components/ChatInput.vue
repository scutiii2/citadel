<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onDeactivated, ref, useId, watch } from "vue";
import { useOutsideClose } from "../../../composables/useOutsideClose";
import { useAuthStore } from "../../../stores/auth";
import { useToolConnectionsStore } from "../../../stores/toolConnections";
import type { CommandInfo } from "../../../api/tools/CommandsClient";
import { EXTENSION_SEPARATOR } from "../../../api/contracts/extensions";
import type { PromptTemplate } from "../api/TemplatesClient";
import type { JsonSchema } from "../../../api/types";
import { BUILTIN_COMMANDS } from "../utils/builtinCommands";
import { MAX_SCAN_PAGES, withAttachments } from "../../../utils/content/attachments";
import { paramSuggestions } from "../utils/commandParams";
import { appendToDraft, filterTemplates, preview, templateQuery } from "../utils/templates";
import { fieldsFromSchema, type ToolField } from "../../../utils/tools/toolSchema";
import ComposerImage from "./ComposerImage.vue";
import QueuedMessages from "./QueuedMessages.vue";
import { MAX_QUEUED, type QueuedMessage } from "../stores/messageQueue";
import TemplatePicker from "./TemplatePicker.vue";
import { growToContent } from "../../../utils/browser/autoGrow";
import { useDictation } from "../composables/useDictation";
import { useComposerAttachments } from "../composables/useComposerAttachments";
import type ListComposerInstance from "./ListComposer.vue";
import { hasComposerList } from "../utils/composerLists";

let listModule: Promise<typeof import("./ListComposer.vue")> | undefined;
const loadListComposer = () => listModule ??= import("./ListComposer.vue");
const ListComposer = defineAsyncComponent(loadListComposer);

// busy: a turn is running - Send becomes Stop. queueing: a sent message waits
// in the chat's queue (`queued`, `queuePaused`) instead of going out now.
// retrying: the box holds a retried question, which cannot wait there.
// commands: slash commands to suggest while "/..." is being typed (empty without tools.view).
// history: the questions asked in this chat, oldest first. ↑ in an empty box
// brings them back one at a time, ↓ goes forward again.
// templates: the account's saved prompts, for the picker button and for
// "#..." suggestions; the parent loads them when asked (templatesNeeded).
// schemaFor: a command's parameter schema, for "key=value" suggestions.
const props = withDefaults(
  defineProps<{
    busy: boolean;
    queueing?: boolean;
    queued?: QueuedMessage[];
    queuePaused?: boolean;
    retrying?: boolean;
    conversationId?: string | null;
    commands?: CommandInfo[];
    history?: string[];
    templates?: PromptTemplate[];
    schemaFor?: (command: CommandInfo) => Promise<JsonSchema | null>;
    templatesLoading?: boolean;
    templatesError?: string;
    suggestion?: string | null;
    independent?: boolean;
  }>(),
  { queued: () => [], commands: () => [], history: () => [], templates: () => [], templatesLoading: false, templatesError: "", suggestion: null, independent: false },
);
// suggestion: the predicted next question. It is the placeholder while the box
// is empty; Tab on the empty box takes it (suggestionUsed), and it can be edited.
// form: a command was picked from the suggestions; the chat may open its form.
// templatesNeeded: the picker or a "#" wants the saved prompts.
// manageTemplates: open the templates dialog; `draft` is the typed text to
// save as a new prompt ("" for none).
// triage: open the form for a typed question to the Triage Assistant.
const emit = defineEmits<{
  send: [question: string];
  stop: [];
  unqueue: [id: number];
  sendQueued: [];
  form: [command: CommandInfo];
  templatesNeeded: [];
  manageTemplates: [draft: string];
  suggestionUsed: [];
  triage: [];
  "update:independent": [value: boolean];
}>();

const draft = ref("");
const messageLabelId = useId();
// Everything that is not typing, dictating or sending sits behind the + button.
const plusOpen = ref(false);
const plusRoot = ref<HTMLElement | null>(null);
const plusButton = ref<HTMLButtonElement | null>(null);
useOutsideClose(plusRoot, plusOpen, () => { plusOpen.value = false; });
/** Esc closes the menu, unless a submenu inside already took the key. */
function closePlus(event: KeyboardEvent): void {
  if (event.defaultPrevented || !plusOpen.value) return;
  event.preventDefault();
  event.stopPropagation();
  plusOpen.value = false;
  plusButton.value?.focus();
}
/** Counts sends; non-zero while the paper plane is in the air (also its :key, so each send restarts it). */
const flights = ref(0);
// Browsing past questions: which one is shown (null = not browsing). It
// starts only from an empty box, so ↓ past the newest returns to empty.
const recallIndex = ref<number | null>(null);
const textarea = ref<HTMLTextAreaElement | null>(null);
const listEditor = ref<InstanceType<typeof ListComposerInstance> | null>(null);
const listMode = ref(false);
const initialListCaret = ref<number | undefined>(undefined);
watch(draft, async (value) => {
  if (value === "") {
    const wasEditing = document.activeElement?.closest(".list-composer") != null;
    listMode.value = false;
    if (wasEditing) void nextTick(() => textarea.value?.focus());
  } else if (!listMode.value && hasComposerList(value)) {
    // Keep the native field editable while the optional editor module loads.
    await loadListComposer();
    if (hasComposerList(draft.value)) {
      initialListCaret.value = textarea.value?.selectionStart;
      listMode.value = true;
    }
  }
});
const auth = useAuthStore();
const dictationBase = ref<string | null>(null);
let dictationCompleted = false;
const draftLocked = computed(() => dictationBase.value !== null);
function applyDictation(text: string): void {
  if (dictationBase.value === null) return;
  const base = dictationBase.value;
  draft.value = !text ? base : base ? `${base}\n${text}` : text;
  void nextTick(autoGrow);
}
function finishDictation(text: string): void {
  applyDictation(text);
  dictationCompleted = true;
  dictationBase.value = null;
  void nextTick(autoGrow);
}
function restoreDictationDraft(): void {
  if (dictationBase.value === null) return;
  draft.value = dictationBase.value;
  dictationBase.value = null;
  dictationAnnouncement.value = "Dictation cancelled. Original draft restored.";
  void nextTick(autoGrow);
}
const { state: dictationState, error: dictationError, supported: dictationSupported,
  requesting: requestingMic, liveStatus, liveMode, levels: dictationLevels, elapsedMs: dictationElapsed,
  toggle: toggleDictation, cancel: cancelDictation } = useDictation(finishDictation, undefined, {
    onStart: () => { dictationBase.value = draft.value; dictationCompleted = false; plusOpen.value = false; void nextTick(autoGrow); },
    onPartial: applyDictation,
    onCancel: restoreDictationDraft,
  });
const dictationActive = computed(() => draftLocked.value);
const toolConnections = useToolConnectionsStore();
const scribeUnavailable = computed(() => toolConnections.reason("scribe"));
const connectionNotice = ref("");

function startOrStopDictation(): void {
  if (scribeUnavailable.value && !dictationActive.value) {
    connectionNotice.value = scribeUnavailable.value;
    return;
  }
  connectionNotice.value = "";
  void toggleDictation();
}
const dictationTime = computed(() => {
  const seconds = Math.floor(dictationElapsed.value / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
});
const dictationAnnouncement = ref("");
watch(dictationState, (state, previous) => {
  if (state === "recording") dictationAnnouncement.value = `Recording started. Press Stop dictation to finish. Maximum 2 minutes 30 seconds.${liveStatus.value ? ` ${liveStatus.value}` : ""}`;
  else if (state === "transcribing") dictationAnnouncement.value = "Recording stopped. Transcribing…";
  else if (previous === "recording") dictationAnnouncement.value = "Recording cancelled.";
  else if (previous === "transcribing") dictationAnnouncement.value = state === "idle" && dictationCompleted ? "Dictation finished." : "Dictation stopped.";
});
watch(liveStatus, (status) => { if (status) dictationAnnouncement.value = `${dictationState.value === "recording" ? "Recording. " : ""}${status}`; });
watch(() => auth.account?.id, cancelDictation);
watch(() => props.conversationId, cancelDictation);
onDeactivated(cancelDictation);
watch(() => auth.hasPermission("files.upload"), (allowed) => { if (!allowed) cancelDictation(); });
const fileInput = ref<HTMLInputElement | null>(null);
const {
  attachments, reading, ready, dragging,
  removeAttachment, canRead, readWithOcr, restoreAttachments, showsPicture, onPick, onDragOver, onDragLeave, onDrop, onPaste,
} = useComposerAttachments();

// shortcut: counts one file; Legion shares the limit across a turn's PDFs and tells the model what it left out.
function pagesNote(pages: number, attached: boolean): string {
  const unit = pages === 1 ? "page" : "pages";
  if (!attached) return `${pages} ${unit} · available for PDF tools`;
  const count = pages > MAX_SCAN_PAGES ? `first ${MAX_SCAN_PAGES} of ${pages}` : `${pages}`;
  return `${count} ${unit} attached · available for PDF tools`;
}

const isCommand = computed(() => draft.value.trimStart().startsWith("/"));
const canSend = computed(
  () => !draftLocked.value && !reading.value && (draft.value.trim() !== "" || (ready.value.length > 0 && !isCommand.value)),
);
const placeholder = computed(() => {
  if (draft.value === "" && props.suggestion) return props.suggestion;
  return props.commands.length
    ? "Ask something, / for commands, # for saved prompts"
    : "Ask something, # for saved prompts";
});


const MAX_SUGGESTIONS = 8;
/** Slash commands are grouped, and the group headers are not counted. */
const MAX_SLASH_SUGGESTIONS = 12;
const BUILTIN_GROUP = "Built-in";

interface Suggestion {
  text: string;
  description: string;
  /** Set for a runnable command (not help): picking it offers its form. */
  command?: CommandInfo;
  /** Set for a saved prompt: picking it puts its text in the box. */
  template?: PromptTemplate;
  /** Set for a parameter ("key=" or "key=value"): picking it replaces the
   * word being typed, which starts here, instead of the whole box. */
  replaceFrom?: number;
  /** Set for a slash command: the header it is listed under. */
  group?: string;
}

/** The command being filled in ("/<capability> <command> " typed, parameters
 * after it) with its parameters; null until its schema has loaded. */
const typedCommand = computed(() => {
  const match = /^\/(\S+) (\S+) /.exec(draft.value);
  const command = match && props.commands.find((c) => c.capability === match[1] && c.name === match[2]);
  return command ? { command, prefix: match[0].length } : null;
});
const schemas = ref<Record<string, ToolField[]>>({});
watch(
  () => typedCommand.value?.command,
  async (command) => {
    if (!command || !props.schemaFor || command.tool_name in schemas.value) return;
    const schema = await props.schemaFor(command);
    schemas.value[command.tool_name] = schema ? fieldsFromSchema(schema) : [];
  },
  { immediate: true },
);
// Extensions changed: the same command may now have another schema.
watch(
  () => props.commands,
  () => (schemas.value = {}),
);
const paramContext = computed(() => {
  const typed = typedCommand.value;
  const fields = typed && schemas.value[typed.command.tool_name];
  return typed && fields?.length ? { fields, prefix: typed.prefix } : null;
});

/** Typing "#..." looks up saved prompts by name. */
const lookingUpTemplate = computed(() => templateQuery(draft.value) !== null);
watch(lookingUpTemplate, (on) => {
  if (on) emit("templatesNeeded");
});

/** Commands matching what's typed, while still on "/<capability> <command>"
 * (suggestions stop once parameters are being typed). */
const suggestions = computed<Suggestion[]>(() => {
  if (draftLocked.value) return [];
  const typed = draft.value;
  if (paramContext.value) {
    const { fields, prefix } = paramContext.value;
    return paramSuggestions(fields, typed.slice(prefix))
      .slice(0, MAX_SUGGESTIONS)
      .map((p) => ({ text: p.text, description: p.description, replaceFrom: prefix + p.start }));
  }
  const query = templateQuery(typed);
  if (query !== null) {
    return filterTemplates(props.templates, query)
      .slice(0, MAX_SUGGESTIONS)
      .map((t) => ({ text: t.name, description: preview(t.body, 60), template: t }));
  }
  if (!/^\/\S*( \S*)?$/.test(typed)) return [];
  const needle = typed.toLowerCase();
  // Grouped: the built-ins and /help first, then each capability's help and commands.
  const all: Suggestion[] = [
    // The built-ins work without any tools, so they are offered even before commands load.
    ...BUILTIN_COMMANDS.map((c) => ({ text: `/${c.name}`, description: c.description, group: BUILTIN_GROUP })),
    ...(props.commands.length ? [{ text: "/help", description: "Every capability and its commands", group: BUILTIN_GROUP }] : []),
  ];
  const byCapability = new Map<string, CommandInfo[]>();
  for (const c of props.commands) byCapability.set(c.capability, [...(byCapability.get(c.capability) ?? []), c]);
  for (const [cap, commands] of byCapability) {
    const group = commands.every((c) => c.tool_name.includes(EXTENSION_SEPARATOR)) ? `${cap} (extension)` : cap;
    all.push(
      { text: `/${cap} help`, description: `How to use ${cap}`, group },
      ...commands.map((c) => ({ text: `/${cap} ${c.name}`, description: c.description, command: c, group })),
    );
  }
  return all.filter((s) => s.text.toLowerCase().startsWith(needle) && s.text !== typed).slice(0, MAX_SLASH_SUGGESTIONS);
});

/** A header row goes above the first suggestion of each group. */
function startsGroup(index: number): boolean {
  const group = suggestions.value[index]?.group;
  return !!group && group !== suggestions.value[index - 1]?.group;
}
const highlighted = ref(0);
const list = ref<HTMLUListElement | null>(null);
watch(suggestions, () => (highlighted.value = 0));
// Keep the highlighted row visible when the arrows move it past the list's edge.
// The list is its own scroll box, so move its scrollTop directly instead of
// scrollIntoView, which also scrolls ancestors and is a no-op in some layouts.
watch(highlighted, () => {
  void nextTick(() => {
    const box = list.value;
    const row = box?.querySelector<HTMLElement>("li.active");
    if (!box || !row) return;
    // The first row of a group scrolls its header into view too.
    const header = row.previousElementSibling?.classList.contains("group") ? (row.previousElementSibling as HTMLElement) : null;
    const top = header ? header.offsetTop : row.offsetTop;
    const pad = top - box.scrollTop;
    if (pad < 0) box.scrollTop = top - 4;
    else if (pad + row.offsetHeight > box.clientHeight) box.scrollTop = row.offsetTop + row.offsetHeight - box.clientHeight + 4;
  });
});

function complete(suggestion: Suggestion): void {
  if (draftLocked.value) return;
  if (suggestion.replaceFrom !== undefined) {
    // "key=" stays open for its value; a finished "key=value" is followed by a space.
    draft.value = `${draft.value.slice(0, suggestion.replaceFrom)}${suggestion.text}${suggestion.text.endsWith("=") ? "" : " "}`;
    void nextTick(() => {
      focus();
      autoGrow();
    });
    return;
  }
  if (suggestion.template) {
    setDraft(suggestion.template.body);
    return;
  }
  draft.value = `${suggestion.text} `;
  void nextTick(() => {
    focus();
    autoGrow();
  });
  if (suggestion.command) emit("form", suggestion.command);
}

/** The command form was submitted or closed: its text replaces the draft. */
function setDraft(text: string): void {
  if (draftLocked.value) return;
  draft.value = text;
  void nextTick(() => {
    focus();
    autoGrow();
  });
}

function focus(): void {
  if (listMode.value && !draftLocked.value) listEditor.value?.focus();
  else textarea.value?.focus();
}

/** Adds text to the box: alone in an empty one, else on a new line. */
function insertText(text: string): void {
  setDraft(appendToDraft(draft.value, text));
}

/** Gives back a question that was not taken (ember_api refused it), as typed:
 * the text, and its files as ready attachments. Only into an empty box, so
 * whatever the person has typed since is never overwritten. */
function restore(question: string): void {
  if (draft.value.trim() !== "" || attachments.value.length > 0) return;
  setDraft(restoreAttachments(question));
}

/** Nothing typed or attached, so a question can be put back without overwriting anything. */
function isEmpty(): boolean {
  return !draftLocked.value && draft.value.trim() === "" && attachments.value.length === 0;
}

function clear(): void {
  if (draftLocked.value) return;
  draft.value = "";
  attachments.value = [];
  recallIndex.value = null;
  void nextTick(autoGrow);
}

// The chat view hands over files dragged anywhere on the chat, and shows `fileDragging`.
defineExpose({
  setDraft, focus, insertText, restore, isEmpty, clear,
  onFileDragOver: onDragOver, onFileDragLeave: onDragLeave, onFileDrop: onDrop, fileDragging: dragging,
});

/** ↑ and ↓ browse the questions asked before, ready to edit and resend.
 * Starts only from an empty box; once browsing, the arrows still move the
 * caret inside a multi-line question until it reaches the first or last line.
 * True when the key was used. */
function recall(event: KeyboardEvent): boolean {
  const entries = props.history;
  const up = event.key === "ArrowUp";
  const index = recallIndex.value;
  if (index === null) {
    if (!up || draft.value !== "" || entries.length === 0) return false;
    show(entries.length - 1);
  } else {
    const el = event.target as HTMLTextAreaElement;
    const caret = el.selectionStart ?? 0;
    const atEdge = listMode.value
      ? (listEditor.value?.atHistoryEdge(up) ?? false)
      : up ? !el.value.slice(0, caret).includes("\n") : !el.value.slice(el.selectionEnd ?? caret).includes("\n");
    if (!atEdge) return false;
    if (up) show(Math.max(0, index - 1));
    else if (index < entries.length - 1) show(index + 1);
    else {
      recallIndex.value = null;
      setDraft("");
    }
  }
  event.preventDefault();
  return true;
}

function show(index: number): void {
  recallIndex.value = index;
  setDraft(props.history[index] ?? "");
}

/** The user typed: whatever is in the box is theirs now, not a recalled question. */
function onInput(): void {
  recallIndex.value = null;
  autoGrow();
}

// A different chat (or a new question) is a different list.
watch(
  () => props.history.join("\u0000"),
  () => (recallIndex.value = null),
);

/** Grow with the content; CSS max-height caps it, then it scrolls. */
function autoGrow(): void {
  if ((listMode.value && !draftLocked.value) || !textarea.value) return;
  growToContent(textarea.value);
}

/** Why the typed message cannot wait in the queue; "" when it can. */
function queueRefusal(): string {
  if (isCommand.value) return "Slash commands can be sent after the answer.";
  if (props.retrying) return "A retried question can be sent after the answer.";
  if (props.queued.length >= MAX_QUEUED) return `The queue is full (${MAX_QUEUED} messages). Remove one or wait.`;
  return "";
}
const queueNote = ref("");
const queueAnnouncement = ref("");
watch([draft, () => props.queueing], () => (queueNote.value = ""));
const queueable = computed(() => canSend.value && !isCommand.value && !props.retrying);
const canEditQueued = computed(() => !draftLocked.value && draft.value.trim() === "" && attachments.value.length === 0);

function editQueued(item: QueuedMessage): void {
  if (!isEmpty()) return;
  restore(item.question);
  emit("unqueue", item.id);
}

function removeQueued(id: number): void {
  if (props.queued.length === 1) focus(); // the list goes away with its focused button
  emit("unqueue", id);
}

function submit(): void {
  if (!canSend.value || (props.busy && !props.queueing)) return;
  if (props.queueing) {
    queueNote.value = queueRefusal();
    if (queueNote.value) return;
    queueAnnouncement.value = `Message queued. ${props.queued.length + 1} waiting.`;
  }
  const typed = draft.value.trim();
  // Slash commands run a tool, not the agent: attachments wait for a question.
  const command = isCommand.value;
  const files = command ? [] : ready.value;
  emit("send", withAttachments(typed, files.map((a) => ({ filename: a.filename, chars: a.chars, truncated: a.truncated, text: a.text }))));
  if (!props.queueing) flights.value++;
  draft.value = "";
  recallIndex.value = null;
  if (!command) attachments.value = attachments.value.filter((a) => a.state !== "ready");
  void nextTick(autoGrow);
}

function caretAtEnd(): boolean {
  const box = textarea.value;
  return !box || (box.selectionStart === draft.value.length && box.selectionEnd === draft.value.length);
}

function enterCompletes(): boolean {
  if (lookingUpTemplate.value) return true;
  const picked = suggestions.value[highlighted.value];
  return !paramContext.value && !!picked && picked.text !== draft.value.trim();
}

/** Enter sends, Shift+Enter is a newline. isComposing: never send while an
 * IME (Japanese/Chinese input) is still composing a character. */
function onKeydown(event: KeyboardEvent): void {
  if (draftLocked.value) {
    if (event.key === "Escape") { event.preventDefault(); cancelDictation(); }
    else if (event.key === "Enter") event.preventDefault();
    return;
  }
  const open = suggestions.value.length > 0;
  // The predicted next question: Tab, Right Arrow or Enter on an empty box takes it.
  if (
    (event.key === "Tab" || event.key === "ArrowRight" || event.key === "Enter") &&
    !event.shiftKey &&
    !event.isComposing &&
    !open &&
    draft.value === "" &&
    props.suggestion
  ) {
    event.preventDefault();
    draft.value = props.suggestion;
    recallIndex.value = null;
    emit("suggestionUsed");
    void nextTick(() => {
      autoGrow();
      const end = draft.value.length;
      if (listMode.value) listEditor.value?.focusEnd();
      else textarea.value?.setSelectionRange(end, end);
    });
    return;
  }
  if (open && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
    event.preventDefault();
    const step = event.key === "ArrowDown" ? 1 : -1;
    highlighted.value = (highlighted.value + step + suggestions.value.length) % suggestions.value.length;
    return;
  }
  if (open && event.key === "Tab") {
    event.preventDefault();
    complete(suggestions.value[highlighted.value]!);
    return;
  }
  // Right Arrow at the end of the text completes too, like Tab; elsewhere it only moves the cursor.
  if (open && event.key === "ArrowRight" && !event.shiftKey && !event.isComposing && caretAtEnd()) {
    event.preventDefault();
    complete(suggestions.value[highlighted.value]!);
    return;
  }
  // A saved prompt is not something to send as typed: Enter inserts it. So does a command name that is not
  // written out yet; a written-out one, and any parameter, runs on Enter.
  if (open && event.key === "Enter" && !event.shiftKey && !event.isComposing && enterCompletes()) {
    event.preventDefault();
    complete(suggestions.value[highlighted.value]!);
    return;
  }
  if (!event.isComposing && (event.key === "ArrowUp" || event.key === "ArrowDown") && recall(event)) return;
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    submit();
  }
}
</script>

<template>
  <form class="composer" @submit.prevent="submit" @dragover="onDragOver" @dragleave="onDragLeave" @drop="onDrop">
    <div v-if="suggestions.length" class="suggestions">
      <ul ref="list" class="options" role="listbox" aria-label="Commands">
        <template v-for="(s, i) in suggestions" :key="s.text">
          <li v-if="startsGroup(i)" class="group" role="presentation">{{ s.group }}</li>
          <li
            role="option"
            :aria-selected="i === highlighted"
            :class="{ active: i === highlighted }"
            @mousedown.prevent="complete(s)"
          >
            <code>{{ s.text }}</code>
            <span>{{ s.description }}</span>
          </li>
        </template>
      </ul>
      <p v-if="lookingUpTemplate" class="hint" aria-hidden="true">Tab or Enter inserts the prompt</p>
      <p v-else-if="paramContext" class="hint" aria-hidden="true">Tab or → picks · Enter runs</p>
      <p v-else class="hint" aria-hidden="true">Tab, → or Enter picks (a command opens its form) · Enter again runs</p>
    </div>
    <p v-if="independent" class="independent-note" role="note">
      Independent prompts is on: each request and response is standalone and does not include the earlier messages of this chat.
    </p>
    <p v-if="draft === '' && suggestion && recallIndex === null" class="recall">Tab, → or Enter to use the suggestion</p>
    <p v-if="recallIndex !== null" class="recall" aria-live="polite">
      Earlier question {{ recallIndex + 1 }} of {{ history.length }} · ↑ older · ↓ newer
    </p>
    <QueuedMessages v-if="queued.length" :items="queued" :paused="queuePaused === true" :busy="busy" :can-edit="canEditQueued"
      @edit="editQueued" @remove="removeQueued" @send-now="emit('sendQueued')" />
    <span :id="messageLabelId" class="message-label">Message</span>
    <div :class="['box', { working: busy, dragging, 'draft-locked': draftLocked }]">
      <input ref="fileInput" type="file" multiple hidden @change="onPick" />
      <!-- Inside the box, above the text: what will be sent with it. -->
      <ul v-if="attachments.length" class="attachments">
        <li v-for="a in attachments" :key="a.id" :class="[a.state, { picture: showsPicture(a) }]" :title="a.error || a.filename">
          <ComposerImage v-if="showsPicture(a)" :name="a.filename" :file="a.picture" :file-id="a.imageId"
            :busy="a.state === 'reading'" @remove="removeAttachment(a.id)" />
          <span class="name">
            <template v-if="!showsPicture(a)">{{ a.state === "reading" ? `Reading ${a.filename} …` : a.state === "error" ? `${a.filename}: ${a.error}` : a.filename }}</template>
            <small v-if="a.state === 'ready' && a.truncated">(cut to {{ a.chars.toLocaleString() }} characters)</small>
            <small v-if="a.state === 'ready' && a.pages">({{ pagesNote(a.pages, a.read === "pages") }})</small>
            <small v-if="a.state === 'ready' && a.rows">({{ a.rows.toLocaleString() }} rows, {{ a.columns }} columns)</small>
            <small v-if="a.state === 'ready' && a.read === 'reader'">(read by Reader)</small>
            <small v-if="a.state === 'ready' && a.read === 'scribe'">(read by Scribe)</small>
            <small v-if="a.state === 'ready' && a.read === 'listen'">(will be transcribed)</small>
            <small v-if="a.ocr === 'error'">(OCR failed: {{ a.error }})</small>
            <small v-if="a.expired">(file expired: attach it again so tools can read it)</small>
          </span>
          <button v-if="canRead(a)" type="button" class="ocr" :disabled="a.ocr === 'reading'" @click="readWithOcr(a.id)">
            {{ a.ocr === "reading" ? "Sending to OCR …" : a.ocr === "error" ? "Retry OCR" : "Read with OCR" }}
          </button>
          <button v-if="!showsPicture(a)" type="button" :aria-label="`Remove ${a.filename}`" @click="removeAttachment(a.id)">×</button>
        </li>
      </ul>
      <!-- One line: the + menu, the text, then dictation and send. -->
      <div class="entry" :class="{ dictating: dictationActive }">
      <div ref="plusRoot" class="plus-wrap" @keydown.esc="closePlus">
        <button ref="plusButton" type="button" class="attach plus" aria-label="Attachments and chat options" title="Attachments and chat options"
          aria-haspopup="true" :aria-expanded="plusOpen" @click="plusOpen = !plusOpen">
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 5v14M5 12h14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" /></svg>
        </button>
        <div v-show="plusOpen" class="plus-panel" role="group" aria-label="Attachments and chat options">
        <button v-if="auth.hasPermission('files.upload')" type="button" class="attach" title="Attach files (text, code, PDF, Word, Excel)" @click="fileInput?.click(); plusOpen = false">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path
              d="M21 11.5l-8.6 8.6a5 5 0 0 1-7.1-7.1l8.6-8.6a3.3 3.3 0 0 1 4.7 4.7l-8.6 8.6a1.7 1.7 0 0 1-2.4-2.4l7.9-7.9"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
          <span class="row-label">Add files or photos</span>
        </button>
        <button type="button" class="attach" title="Ask a multiple choice or yes or no question" aria-label="Ask a multiple choice or yes or no question" @click="plusOpen = false; emit('triage')">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path
              d="M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.5 9.5a2.5 2.5 0 1 1 3.6 2.2c-.7.4-1.1.9-1.1 1.8M12 17h.01"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
          <span class="row-label">Ask a choice question</span>
        </button>
        <TemplatePicker
          :templates="templates"
          :loading="templatesLoading"
          :error="templatesError"
          :can-save="draft.trim() !== ''"
          @open="emit('templatesNeeded')"
          @pick="(template) => { insertText(template.body); plusOpen = false; }"
          @manage="plusOpen = false; emit('manageTemplates', '')"
          @save="plusOpen = false; emit('manageTemplates', draft.trim())"
        />
        <!-- The chat page's own controls (settings, tool approval). -->
        <slot name="tools" />
        <button type="button" class="attach independent" :class="{ on: independent }" :aria-pressed="independent"
          :title="independent ? 'Independent prompts on: the agent does not see earlier messages' : 'Independent prompts off: the agent sees the chat history'"
          aria-label="Independent prompts" @click="emit('update:independent', !independent)">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path d="M12 7v5l3 2M4.5 7.5A9 9 0 1 1 3 12M3 4v4h4M3 3l18 18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
          <span class="row-label">Independent prompts</span>
          <span v-if="independent" class="tick" aria-hidden="true">✓</span>
        </button>
        </div>
      </div>
      <ListComposer
        v-if="listMode && !draftLocked"
        ref="listEditor"
        v-model="draft"
        :aria-labelledby="messageLabelId"
        :initial-caret="initialListCaret"
        :placeholder="placeholder"
        @input="onInput"
        @keydown="onKeydown"
        @paste="onPaste"
      />
      <textarea
        v-else
        ref="textarea"
        :aria-labelledby="messageLabelId"
        v-model="draft"
        :readonly="draftLocked"
        :aria-readonly="draftLocked"
        rows="1"
        :placeholder="placeholder"
        @input="onInput"
        @keydown="onKeydown"
        @paste="draftLocked ? $event.preventDefault() : onPaste($event)"
      />
      <div class="tools" :class="{ dictating: dictationActive }">
        <div class="toolbox">
        <button v-if="dictationActive" type="button" class="attach more-tools" aria-label="Cancel dictation" @click="cancelDictation()">
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" /></svg>
        </button>
        <button v-if="auth.hasPermission('files.upload') && dictationSupported" type="button" class="attach dictation"
          :class="{ active: dictationActive, recording: dictationState === 'recording', ending: dictationState === 'recording' && dictationElapsed >= 140000 }"
          :aria-label="dictationState === 'recording' ? 'Stop dictation' : dictationState === 'transcribing' ? 'Transcribing…' : 'Dictate message'"
          :title="dictationState === 'recording' ? 'Stop dictation' : dictationState === 'transcribing' ? 'Transcribing…' : scribeUnavailable || 'Dictate message'"
          :aria-disabled="scribeUnavailable && !dictationActive ? true : undefined"
          :aria-pressed="dictationState === 'recording'" :aria-busy="requestingMic || dictationState === 'transcribing'"
          :disabled="requestingMic || dictationState === 'transcribing'" @click="startOrStopDictation">
          <template v-if="dictationState === 'recording'">
            <span class="dictation-waveform" aria-hidden="true">
              <span v-for="(level, index) in dictationLevels" :key="index" :style="{ height: `${2 + level * 22}px` }" />
            </span>
            <span class="dictation-timer" aria-hidden="true">{{ dictationTime }} / 2:30</span>
            <span class="dictation-stop-target" aria-hidden="true"><span class="dictation-stop" /></span>
            <span v-if="dictationElapsed >= 140000" class="sr-only">Less than 10 seconds remaining</span>
          </template>
          <span v-else-if="dictationState === 'transcribing'" class="dictation-transcribing">Transcribing…</span>
          <svg v-else viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" /></svg>
        </button>
        </div>
        <slot name="status" />
        <!-- Its room is held while messages can queue, so typing never moves Stop or resizes the box. -->
        <span v-if="busy && queueing" class="queue-slot">
          <button v-if="queueable" type="submit" class="queue" aria-label="Queue message" title="Queue message (Enter)">
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
              <path d="M4 6h12M4 12h12M4 18h7M18 15v6M15 18h6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
            </svg>
          </button>
        </span>
        <span class="send-slot">
          <button v-if="busy" type="button" class="round stop" title="Stop (Esc)" @click="emit('stop')">
            <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">
              <rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor" />
            </svg>
          </button>
          <button v-else type="submit" class="round send" :title="reading ? 'Reading attachments …' : queueing ? 'Queue message' : 'Send'" :disabled="!canSend">
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <path
                d="M12 19V5M5 12l7-7 7 7"
                fill="none"
                stroke="currentColor"
                stroke-width="2.4"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
            </svg>
          </button>
          <!-- Outlives the Send button, which turns into Stop the moment a turn starts. -->
          <svg v-if="flights" :key="flights" class="plane" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" @animationend="flights = 0">
            <path d="M22 2 2 9.5l7.5 3L12.5 22z" fill="currentColor" />
          </svg>
        </span>
      </div>
      </div>
    </div>
    <p v-if="dictationError || connectionNotice" class="dictation-error" role="alert">{{ dictationError || connectionNotice }}</p>
    <p class="dictation-status sr-only" role="status">{{ dictationAnnouncement }}</p>
    <p v-if="queueNote" class="queue-note" role="alert">{{ queueNote }}</p>
    <p class="queue-status sr-only" role="status">{{ queueAnnouncement }}</p>
    <p class="keys" :class="{ 'locked-hint': draftLocked }"><span v-if="draftLocked && liveMode" class="live-badge" :class="liveMode" data-testid="live-mode">{{ liveMode === 'live' ? 'Live' : liveMode === 'periodic' ? 'Updating every few seconds' : 'Transcribes on stop' }}</span> {{ draftLocked ? (liveStatus || 'Draft locked during dictation · Cancel to restore') : `Enter to ${queueing ? 'queue' : 'send'} · Shift+Enter for a new line or next list item` }}</p>
  </form>
</template>

<style scoped>
.draft-locked textarea { color: var(--muted); cursor: default; }
.keys.locked-hint { display: block; color: var(--muted); }
.live-badge { display: inline-block; padding: 0 8px; border-radius: var(--radius-full); box-shadow: inset 0 0 0 1px var(--border); font-weight: 600; color: var(--text); }
.live-badge.live { box-shadow: inset 0 0 0 1px var(--accent); color: var(--accent); }
.independent.on { color: var(--accent); }
.independent:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
button.dictation { width: 40px; min-width: 40px; height: 40px; }
button.dictation.active {
  height: auto;
  position: absolute;
  inset: 0 46px 0 46px;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 10px;
  width: auto;
  min-width: 0;
  padding: 0;
  border: none;
  border-radius: var(--radius-full);
  background: var(--surface);
  color: var(--accent);
  visibility: visible;
}
button.dictation.ending { color: var(--danger); }
.dictation-stop-target { display: grid; place-items: center; width: 44px; height: 44px; flex: none; border-radius: var(--radius-full); background: color-mix(in srgb, var(--danger) 10%, var(--surface)); }
.dictation-stop { width: 12px; height: 12px; border-radius: var(--radius-sm); background: var(--danger); }
.dictation-waveform { display: flex; flex: 1; min-width: 0; height: 24px; align-items: center; justify-content: space-between; gap: 2px; overflow: hidden; }
.dictation-waveform span { flex: 1; min-width: 1px; max-width: 3px; border-radius: var(--radius-full); background: currentColor; transition: height 80ms linear; }
.dictation-timer { flex: none; color: var(--text); font-size: 0.85em; font-variant-numeric: tabular-nums; white-space: nowrap; }
.ending .dictation-timer { color: var(--danger); font-weight: 600; }
.dictation-transcribing { color: var(--muted); font-size: 0.9em; }
.dictation:disabled { cursor: wait; }
.dictation:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.dictation-error { margin: 6px 0 0; font-size: 0.85em; overflow-wrap: anywhere; }
.dictation-error { color: var(--danger); }
.queue-note { margin: 6px 0 0; font-size: 0.85em; text-align: center; color: var(--warning); }
.queue-slot { display: grid; flex-shrink: 0; width: 34px; height: 34px; }
.queue { display: grid; place-items: center; padding: 0; border: 1px solid var(--border); border-radius: var(--radius-md); cursor: pointer; color: var(--text); background: transparent; }
.queue:hover { background: var(--bg); }
.queue:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.tools.dictating .toolbox,
.tools.dictating > :not(.toolbox):not(.send-slot) { display: none; }
.tools.dictating .more-tools { display: grid; width: 44px; min-height: 44px; visibility: visible; }
.tools.dictating { position: relative; }

.message-label { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0; }
.composer {
  position: relative;
  width: 100%;
  margin: 0 auto;
  padding: 8px 16px 16px;
}
.suggestions {
  position: absolute;
  right: 16px;
  bottom: calc(100% - 4px);
  left: 16px;
  z-index: 16; /* above the settings menu (15) that sits over the composer */
  display: flex;
  flex-direction: column;
  max-height: 280px;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--surface);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.15);
}
/* Only the options scroll; the key hint below stays put. */
.suggestions .options {
  position: relative; /* offsetParent of the rows, for the arrow-key scrolling */
  flex: 1;
  min-height: 0;
  margin: 0;
  padding: 4px;
  overflow-y: auto; scrollbar-gutter: stable;
  list-style: none;
}
.suggestions li {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 10px;
  padding: 6px 10px;
  border-radius: var(--radius-md);
  cursor: pointer;
  font-size: 0.9em;
}
.suggestions li.group {
  display: block;
  padding: 8px 10px 2px;
  cursor: default;
  font-size: 0.75em;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--muted);
}
.suggestions li.active {
  /* --bg on the --surface popup is barely different; the accent tint is clearly visible in both themes. */
  background: color-mix(in srgb, var(--accent) 16%, transparent);
  box-shadow: inset 3px 0 var(--accent);
}
.suggestions code {
  font-family: var(--mono);
}
.suggestions span {
  color: var(--muted);
}
.suggestions .hint {
  flex: none;
  margin: 0;
  padding: 6px 14px;
  border-top: 1px solid var(--border);
  font-size: 0.75em;
  color: var(--muted);
}
.box {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  --box-fill: var(--bg);
  background: var(--box-fill);
}
.box:has(textarea:focus, [contenteditable]:focus) {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
/* An answer is being written: the border takes the thinking bar's gradient and turns.
 * The negative margin pays for the wider border, so nothing inside moves. */
.box.working {
  margin: -1px;
  border: 2px solid transparent;
  background:
    linear-gradient(var(--box-fill), var(--box-fill)) padding-box,
    conic-gradient(from var(--box-turn), var(--accent), var(--box-dim), var(--accent), var(--box-dim), var(--accent)) border-box;
  --box-dim: color-mix(in srgb, var(--accent) 25%, var(--bg));
  animation: box-turn 2.4s linear infinite;
}
/* Focus stays visible without hiding the turning border. */
.box.working:focus-within {
  outline: 1px solid var(--muted);
}
@property --box-turn {
  syntax: "<angle>";
  inherits: false;
  initial-value: 0deg;
}
@keyframes box-turn { to { --box-turn: 360deg; } }
/* A file is being dragged over: dashed and tinted, so it reads as a drop target and not as focus. */
.box.dragging {
  border-style: dashed;
  border-color: var(--accent);
  background: color-mix(in srgb, var(--accent) 8%, var(--surface));
}
/* One inset on all four sides of the box, one gap between its controls, one size for them. */
.entry { display: flex; align-items: flex-end; gap: 8px; }
.entry > :not(.plus-wrap):not(.tools) { flex: 1; min-width: 0; }
.plus-wrap { position: relative; flex: none; }
/* One line beside the buttons: centred with them, the placeholder cut rather than wrapped. */
.entry textarea { box-sizing: border-box; min-height: 40px; padding: 8px 0; line-height: 24px; }
.entry textarea::placeholder { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.plus-wrap > .plus { width: 40px; height: 40px; border-radius: var(--radius-md); }
.plus[aria-expanded="true"] { color: var(--text); background: var(--surface); }
/* A tool is waiting for the person's answer: its dot is in the menu, so + carries one too. */
.plus-wrap :deep(.plus:has(+ .plus-panel .dot))::after { content: ""; position: absolute; top: 8px; right: 8px; width: 8px; height: 8px; border-radius: var(--radius-full); background: var(--accent); }
.plus-wrap > .plus { position: relative; }
.plus-panel {
  position: absolute; bottom: calc(100% + 8px); left: 0; z-index: 20; display: flex; flex-direction: column; box-sizing: border-box;
  width: min(280px, calc(100vw - 48px)); padding: 4px; border: 1px solid var(--border); border-radius: var(--radius-lg);
  background: var(--surface); box-shadow: 0 8px 24px rgb(0 0 0 / 22%);
}
.plus-panel > .attach,
.plus-panel :deep(.trigger),
.plus-panel :deep(.gear),
.plus-panel :deep(.mode-chip) {
  display: flex; align-items: center; justify-content: flex-start; gap: 12px; box-sizing: border-box; width: 100%; height: 40px; min-height: 40px;
  padding: 0 12px; border: none; border-radius: var(--radius-md); background: transparent; color: var(--text); font: inherit; font-size: 0.88rem; text-align: start; cursor: pointer;
}
.plus-panel > .attach:hover,
.plus-panel :deep(.trigger:hover),
.plus-panel :deep(.gear:hover),
.plus-panel :deep(.mode-chip:hover) { background: var(--bg); }
.plus-panel :deep(svg) { flex: none; }
.plus-panel :deep(.mode-chip .icon) { width: 18px; height: 18px; }
.plus-panel :deep(.mode-chip .lock-icon), .plus-panel .tick, .plus-panel :deep(.gear .dot) { margin-inline-start: auto; }
.plus-panel :deep(.gear .dot) { position: static; }
.plus-panel .independent.on { color: var(--accent); }
/* z-index too: it works on a static flex item, and would paint one row over another row's submenu. */
.plus-panel :deep(.settings-menu), .plus-panel :deep(.approval-picker), .plus-panel :deep(.picker) { position: static; z-index: auto; display: block; width: 100%; }
/* A submenu takes the menu's place, so no window covers another. Its own row stays on top and goes back. */
.plus-wrap :deep(.plus-panel:has([aria-expanded="true"]) > :not(:has([aria-expanded="true"]))) { display: none; }
.plus-panel :deep(.trigger[aria-expanded="true"]),
.plus-panel :deep(.gear[aria-expanded="true"]),
.plus-panel :deep(.mode-chip[aria-expanded="true"]) { border-bottom: 1px solid var(--border); border-radius: var(--radius-md) var(--radius-md) 0 0; color: var(--text); font-weight: 600; }
.plus-panel :deep([aria-expanded="true"])::before {
  content: ""; width: 8px; height: 8px; margin-inline: 4px 0; border: solid currentColor; border-width: 0 0 2px 2px; transform: rotate(45deg);
}
.plus-panel :deep(.popover), .plus-panel :deep(.settings-menu .panel), .plus-panel :deep(.approval-picker .menu) {
  position: static; box-sizing: border-box; width: 100%; min-width: 0; max-width: none; border: none; box-shadow: none; background: transparent;
  max-height: min(360px, calc(100dvh - var(--rail-height, 0px) - 200px)); overflow-y: auto; scrollbar-gutter: stable; overscroll-behavior: contain;
}
.tools { display: flex; flex: none; align-items: center; gap: 8px; min-height: 40px; }
.tools .round, .queue-slot { width: 40px; height: 40px; }
.toolbox { display: contents; }
/* While recording, the text takes a line of its own so the live words stay readable. */
.entry.dictating { flex-wrap: wrap; }
.entry.dictating > :not(.plus-wrap):not(.tools) { order: -1; flex-basis: 100%; }
.entry.dictating .plus-wrap { display: none; }
.entry.dictating .tools { flex: 1; min-height: 44px; }
.entry.dictating .send-slot { margin-inline-start: auto; }
.attach.more-tools { display: none; }
.keys {
  margin: 6px 0 0;
  font-size: 0.75em;
  text-align: center;
  color: var(--muted);
}
@media (hover: none) {
  .keys {
    display: none;
  }
}
.attach {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  padding: 0;
  border: none;
  cursor: pointer;
  color: var(--muted);
  background: transparent;
}
.attach:hover {
  color: var(--text);
}
.recall {
  margin: 0 0 4px 12px;
  font-size: 0.75em;
  color: var(--muted);
}
.independent-note {
  margin: 0 0 6px;
  padding: 6px 10px;
  border: 1px solid color-mix(in srgb, var(--warning) 35%, var(--border));
  border-radius: var(--radius-md);
  background: color-mix(in srgb, var(--warning) 8%, var(--surface));
  color: var(--warning);
  font-size: 0.8rem;
}
.attachments {
  display: flex;
  flex-wrap: wrap;
  /* Stretched to a picture tile's height, a round file chip becomes a giant oval. */
  align-items: flex-start;
  gap: 6px;
  margin: 0 0 4px -6px;
  padding: 0;
  list-style: none;
}
.attachments li {
  display: flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  padding: 2px 4px 2px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-full);
  font-size: 0.8em;
  background: var(--surface);
}
.attachments li.reading {
  color: var(--muted);
}
.attachments li.error {
  border-color: var(--danger);
  color: var(--danger);
}
/* A picture is its own tile: no chip around it, its notes underneath. Room above for the × that overlaps it. */
.attachments li.picture {
  flex-direction: column;
  align-items: flex-start;
  margin: 8px 8px 0 0;
  padding: 0;
  border: none;
  background: transparent;
}
.attachments li.picture .name {
  max-width: 220px;
  white-space: normal;
}
.attachments li.picture .name:empty {
  display: none;
}
.attachments .name {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.attachments small {
  color: var(--muted);
}
.attachments li:not(.picture) small {
  margin-left: 4px;
}
.attachments li > button {
  padding: 0 6px;
  border: none;
  cursor: pointer;
  font-size: 1.1em;
  color: inherit;
  background: transparent;
}
.attachments li > button.ocr {
  font-size: 1em;
  color: var(--accent);
}
.attachments li > button.ocr:disabled {
  cursor: not-allowed;
  color: var(--muted);
}
textarea {
  width: 100%;
  max-height: calc(1.55em * 5); /* 5 lines, then it scrolls */
  padding: 6px 0;
  border: none;
  outline: none;
  resize: none;
  background: transparent;
}
.round {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  border: none;
  border-radius: var(--radius-full);
  cursor: pointer;
  color: var(--accent-contrast);
  background: var(--accent);
}
.round:disabled {
  cursor: not-allowed;
  opacity: 0.35;
}
.stop {
  color: var(--bg);
  background: var(--text);
}
.send-slot {
  position: relative;
  display: grid;
  flex-shrink: 0;
}
.plane {
  position: absolute;
  top: 8px;
  left: 8px;
  pointer-events: none;
  color: var(--accent);
  animation: plane-fly 0.65s cubic-bezier(0.4, 0, 0.8, 0.6) forwards;
}
@media (max-width: 767px) {
  .composer { padding: 8px 12px; }
  .box { padding: 8px; border-radius: var(--radius-lg); --box-fill: var(--bg); }
  .entry textarea { min-height: 44px; padding: 10px 0; }
  button.dictation.active { background: var(--bg); }
  .tools { min-height: 44px; }
  .tools .round, .queue-slot { width: 44px; height: 44px; min-width: 44px; }
  .attach, button.dictation { width: 44px; min-width: 44px; height: 44px; border-radius: var(--radius-md); }
  .keys, .recall { display: none; }
  .keys.locked-hint { position: absolute; bottom: 100%; left: 12px; right: 12px; margin: 0; font-size: 0.75em; }
  .plus-wrap > .plus { width: 44px; height: 44px; }
  .plus-panel > .attach, .plus-panel :deep(.trigger), .plus-panel :deep(.gear), .plus-panel :deep(.mode-chip) { width: 100%; height: 44px; min-height: 44px; }
  .attach:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
}
@keyframes plane-fly {
  0% {
    opacity: 1;
    transform: translate(0, 0) scale(1);
  }
  100% {
    opacity: 0;
    transform: translate(46px, -52px) scale(0.6);
  }
}
</style>

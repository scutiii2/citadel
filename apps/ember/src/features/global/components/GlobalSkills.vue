<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { ConfirmModal, PanelHelp, RecordDrawer, SelectableCard } from "@citadel/ui";
import "@citadel/ui/infoPage.css";
import SearchField from "../../../components/ui/lists/SearchField.vue";
import CharacterCount from "../../../components/ui/status/CharacterCount.vue";
import DangerZone from "../../../components/ui/status/DangerZone.vue";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import { useAuthStore } from "../../../stores/auth";
import { errorMessage } from "../../../utils/errors";
import { matchesWords } from "../../../utils/search";
import { SKILL_LIMITS, type Skill, type SkillStatus, type SkillText } from "../../skills/api/SkillsClient";
import { globalClient } from "../api/GlobalClient";

const props = defineProps<{ canWrite: boolean; inHeader?: boolean }>();
const auth = useAuthStore();
const skills = ref<Skill[]>([]);
const query = ref("");
const loading = ref(false);
const loadError = ref("");
const actionError = ref("");
const notice = ref("");
const busy = ref(false);
const selectedId = ref<number>();
const editing = ref<Skill | null>(null);
const form = ref<HTMLFormElement>();
const deleting = ref<Skill | null>(null);
const confirmCancel = ref(false);
const editButton = ref<HTMLButtonElement>();
const draft = ref<SkillText>({ title: "", when_to_use: "", steps: "", tools: "" });
let run = 0;

const groups = [
  { status: "proposed", title: "Waiting for approval", hint: "Agents can use these after approval." },
  { status: "active", title: "Active", hint: "Agents may follow these when a task matches." },
  { status: "retired", title: "Retired", hint: "Agents cannot use these. Delete them or send them back for review." },
] as const;
const filtersOpen = ref(false);
const selectedStates = ref<SkillStatus[]>(groups.map(group => group.status));
const allStates = computed(() => selectedStates.value.length === groups.length);

function toggleStatus(status: SkillStatus): void {
  selectedStates.value = selectedStates.value.includes(status)
    ? selectedStates.value.filter(state => state !== status)
    : [...selectedStates.value, status];
}

const transitions = {
  proposed: { next: "active", label: "Approve", done: "Skill approved." },
  active: { next: "retired", label: "Retire", done: "Skill retired." },
  retired: { next: "proposed", label: "Send back for review", done: "Skill sent back for review." },
} as const satisfies Record<SkillStatus, { next: SkillStatus; label: string; done: string }>;
const fields = [
  { key: "title", label: "Title", required: true },
  { key: "when_to_use", label: "When to use", required: true },
  { key: "steps", label: "Steps", required: true },
  { key: "tools", label: "Tools", required: false },
] as const;
const matches = computed(() => skills.value.filter((s) => matchesWords(query.value, s.title, s.when_to_use, s.steps, s.tools)));
const selected = computed(() => skills.value.find(skill => skill.id === selectedId.value));
const sections = computed(() => (props.canWrite ? groups.filter(group => selectedStates.value.includes(group.status)) : [{ ...groups[1], title: "Active skills" }]).map((g) => ({
  ...g, items: matches.value.filter((s) => s.status === g.status),
})).filter(section => section.items.length));

function fieldProblem(field: typeof fields[number]): string {
  const value = draft.value[field.key];
  const limit = SKILL_LIMITS[field.key];
  if (value.length > limit) return `${field.label} must be ${limit} characters or fewer.`;
  if (field.required && !value.trim()) return `${field.label} is required.`;
  return "";
}

const dirty = computed(() => {
  const skill = editing.value;
  return !!skill && fields.some(({ key }) => draft.value[key] !== skill[key]);
});
const canSave = computed(() => props.canWrite && !busy.value && dirty.value && !fields.some(fieldProblem));

function edit(skill: Skill | null): void {
  editing.value = skill;
  draft.value = { title: skill?.title ?? "", when_to_use: skill?.when_to_use ?? "", steps: skill?.steps ?? "", tools: skill?.tools ?? "" };
  actionError.value = "";
  if (skill) void nextTick(() => form.value?.querySelector("input")?.focus());
}

async function cancelEdit(): Promise<void> {
  confirmCancel.value = false;
  edit(null);
  await nextTick();
  await nextTick();
  editButton.value?.focus();
}

function openSkill(skill: Skill): void {
  selectedId.value = skill.id;
  actionError.value = "";
}

function closeSkill(): void {
  if (busy.value || deleting.value) return;
  selectedId.value = undefined;
  edit(null);
}

function clear(): void {
  run++;
  skills.value = [];
  query.value = notice.value = loadError.value = "";
  selectedStates.value = groups.map(group => group.status);
  filtersOpen.value = false;
  selectedId.value = undefined;
  editing.value = deleting.value = null;
  confirmCancel.value = false;
  edit(null);
  busy.value = loading.value = false;
}

async function load(): Promise<void> {
  if (!auth.account) return;
  const current = ++run;
  loading.value = true;
  loadError.value = "";
  try {
    const items = await (props.canWrite ? globalClient.allSkills() : globalClient.skills());
    if (current === run) skills.value = items;
  } catch (err) {
    if (current === run) loadError.value = errorMessage(err);
  } finally {
    if (current === run) loading.value = false;
  }
}

watch(() => auth.account?.id, clear, { flush: "sync" });
watch(() => props.canWrite, () => { clear(); void load(); }, { immediate: true });
onBeforeUnmount(clear);

function replace(skill: Skill): void {
  skills.value = skills.value.map((row) => row.id === skill.id ? skill : row);
}

async function act<T>(work: () => Promise<T>, apply: (result: T) => void, message: string): Promise<void> {
  if (!auth.account || !props.canWrite || busy.value) return;
  const current = run;
  busy.value = true;
  notice.value = actionError.value = "";
  try {
    const result = await work();
    if (run !== current) return;
    apply(result);
    notice.value = message;
  } catch (err) {
    if (run === current) {
      deleting.value = null;
      actionError.value = errorMessage(err);
    }
  } finally {
    if (run === current) busy.value = false;
  }
}

function move(skill: Skill): void {
  const { next, done } = transitions[skill.status];
  void act(() => globalClient.setSkillStatus(skill.id, next), replace, done);
}

function save(): void {
  const skill = editing.value;
  if (!skill || !canSave.value) return;
  const text = { ...draft.value, title: draft.value.title.trim(), when_to_use: draft.value.when_to_use.trim(), steps: draft.value.steps.trim(), tools: draft.value.tools.trim() };
  void act(() => globalClient.updateSkill(skill.id, text), (updated) => {
    replace(updated);
    edit(null);
  }, "Skill saved. Its worked and failed counts started over.");
}

function remove(): void {
  const skill = deleting.value;
  if (!skill) return;
  void act(() => globalClient.removeSkill(skill.id), () => {
    skills.value = skills.value.filter((row) => row.id !== skill.id);
    selectedId.value = undefined;
    deleting.value = null;
  }, "Skill deleted.");
}
</script>

<template>
  <div class="global-skills">
    <div class="toolbar" :class="{ 'in-header': inHeader }">
      <Teleport defer to="#global-actions" :disabled="!inHeader">
        <button v-if="canWrite" type="button" class="admin-icon brain-filter-button" :class="{ 'has-filters': !allStates }"
          aria-label="Global skill filters" title="Global skill filters" :aria-expanded="filtersOpen" aria-controls="global-skill-filters" @click="filtersOpen = !filtersOpen">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M7 12h10m-7 6h4" /></svg>
        </button>
        <SearchField v-model="query" class="search" label="Search global skills" placeholder="Search…" />
      </Teleport>
    </div>
    <div v-if="canWrite" v-show="filtersOpen" id="global-skill-filters" class="brain-filters" role="group" aria-label="Global skill filters">
      <button v-for="group in groups" :key="group.status" type="button" class="chip"
        :aria-pressed="selectedStates.includes(group.status)" @click="toggleStatus(group.status)">{{ group.title }}</button>
      <button type="button" class="pill-btn ghost" :disabled="allStates" @click="selectedStates = groups.map(group => group.status)">Reset</button>
    </div>
    <p v-if="notice" class="feedback" role="status"><span aria-hidden="true">✓</span> {{ notice }}</p>
    <StateMessage v-if="loading" kind="loading">Loading skills…</StateMessage>
    <StateMessage v-else-if="loadError" class="load-state" kind="error" @retry="load"><span class="warning" aria-hidden="true">⚠</span> Could not load skills. {{ loadError }}</StateMessage>
    <template v-else>
      <StateMessage v-if="!sections.length" kind="empty">{{ !allStates ? "No skills match these filters." : query.trim() ? "No skills match your search." : "No skills yet." }}</StateMessage>
      <section v-for="section in sections" :key="section.status" class="skill-group" :aria-label="section.title">
        <h3>{{ section.title }}</h3>
        <p class="hint">{{ section.hint }}</p>
        <ul class="record-card-grid" :data-status="section.status">
          <li v-for="skill in section.items" :key="skill.id">
            <SelectableCard :aria-label="'Open ' + skill.title" @click="openSkill(skill)">
              <strong>{{ skill.title }}</strong>
              <span class="excerpt">{{ skill.when_to_use }}</span>
              <span v-if="skill.failing" class="warning"><span aria-hidden="true">⚠</span> Failing</span>
            </SelectableCard>
          </li>
        </ul>
      </section>
    </template>
    <RecordDrawer :open="!!selected" :title="editing ? 'Edit global skill' : 'Global skill'"
      :confirm-close="dirty" :busy="busy" :note="dirty ? 'Unsaved changes' : undefined" @close="closeSkill">
      <template #help><PanelHelp title="Global skill">Read a shared skill. Writers can edit, manage, or review its status.</PanelHelp></template>
      <form v-if="canWrite && editing" id="global-skill-editor" ref="form" class="skill-detail" @submit.prevent="save">
        <div v-for="field in fields" :key="field.key" class="field">
          <label :for="'global-skill-' + field.key" :class="{ 'sr-only': field.key === 'title' }">{{ field.label }}</label>
          <input v-if="field.key === 'title'" v-model="draft[field.key]" type="text" class="record-document-title"
            :id="'global-skill-' + field.key" :aria-label="field.label" :maxlength="SKILL_LIMITS[field.key]"
            :disabled="busy" :required="field.required" :aria-invalid="!!fieldProblem(field)"
            :aria-describedby="'global-skill-count-' + field.key + (fieldProblem(field) ? ' global-skill-error-' + field.key : '')" />
          <textarea v-else v-model="draft[field.key]" :rows="field.key === 'steps' ? 6 : field.key === 'tools' ? 2 : 3"
            :id="'global-skill-' + field.key" :aria-label="field.label" :maxlength="SKILL_LIMITS[field.key]"
            :disabled="busy" :required="field.required" :aria-invalid="!!fieldProblem(field)"
            :aria-describedby="'global-skill-count-' + field.key + (fieldProblem(field) ? ' global-skill-error-' + field.key : '')" />
          <CharacterCount :id="'global-skill-count-' + field.key" :class="{ 'sr-only': draft[field.key].length < SKILL_LIMITS[field.key] * .9 }" :length="draft[field.key].length" :max="SKILL_LIMITS[field.key]" />
          <p v-if="fieldProblem(field)" :id="'global-skill-error-' + field.key" class="feedback" role="alert">
            <span class="warning" aria-hidden="true">⚠</span> {{ fieldProblem(field) }}
          </p>
        </div>
        <p v-if="actionError" class="feedback" role="alert"><span class="warning" aria-hidden="true">⚠</span> {{ actionError }}</p>
      </form>
      <div v-else-if="selected" class="skill-detail">
        <h2 class="record-document-title">{{ selected.title }}</h2>
        <p class="hint"><span class="status-badge">{{ groups.find(group => group.status === selected?.status)?.title }}</span> <template v-if="selected.status === 'active'">{{ selected.successes }} worked · {{ selected.failures }} failed</template></p>
        <section class="reader-section"><h4>When to use</h4><p>{{ selected.when_to_use }}</p></section>
        <section class="reader-section"><h4>Steps</h4><pre>{{ selected.steps }}</pre></section>
        <section v-if="selected.tools" class="reader-section"><h4>Tools</h4><pre>{{ selected.tools }}</pre></section>
        <p v-if="selected.failing" class="feedback" role="note">
          <span class="warning" aria-hidden="true">⚠</span> Failing: agents are not offered it. Editing resets the counts.
        </p>
        <p v-if="actionError" class="feedback" role="alert"><span class="warning" aria-hidden="true">⚠</span> {{ actionError }}</p>
        <details v-if="canWrite" class="manage">
          <summary>Manage skill <span aria-hidden="true">›</span></summary>
          <button v-if="selected.status === 'active'" type="button" class="chip drawer-action" :disabled="busy" @click="move(selected)">Retire</button>
          <DangerZone label="Danger zone">
            <button type="button" class="danger drawer-action" :disabled="busy" @click="deleting = selected">Delete</button>
          </DangerZone>
        </details>
      </div>
      <template #footer>
        <template v-if="canWrite && editing">
          <button type="button" class="chip drawer-action" :disabled="busy" @click="dirty ? confirmCancel = true : cancelEdit()">Cancel</button>
          <button type="submit" form="global-skill-editor" class="primary drawer-action" :disabled="!canSave" :aria-busy="busy">Save</button>
        </template>
        <template v-else-if="canWrite && selected">
          <button ref="editButton" type="button" class="drawer-action" :class="selected.status === 'active' ? 'primary' : 'chip'" :disabled="busy" @click="edit(selected)">Edit</button>
          <button v-if="selected.status !== 'active'" type="button" class="primary drawer-action" :disabled="busy" @click="move(selected)">{{ transitions[selected.status].label }}</button>
        </template>
        <button v-else type="button" class="chip drawer-action" @click="closeSkill">Close</button>
      </template>
    </RecordDrawer>
    <ConfirmModal v-if="canWrite && confirmCancel" :open="true" title="Discard changes?" message="Your unsaved changes will be lost."
      danger confirm-label="Discard changes" @close="confirmCancel = false" @confirm="cancelEdit" />
    <ConfirmModal v-if="canWrite && deleting" :open="true" title="Delete global skill?" message="This removes the skill for everyone."
      danger confirm-label="Delete" :busy="busy" @close="!busy && (deleting = null)" @confirm="remove" />
  </div>
</template>

<style scoped>
.global-skills { display: grid; gap: 12px; min-width: 0; overflow-wrap: anywhere; }
h3, h4, p { margin: 0; }
.hint { color: var(--muted); font-size: .85em; margin: 4px 0 8px; }
.skill-group + .skill-group { margin-top: 14px; }
.toolbar { display: flex; justify-content: flex-end; align-items: center; gap: 8px; }
.toolbar.in-header { display: none; }
.search { flex: 0 1 280px; min-width: 0; }
.record-card-grid[data-status="proposed"] { --card-background: color-mix(in srgb, var(--accent) 7%, var(--surface)); }
.record-card-grid[data-status="active"] { --card-background: color-mix(in srgb, var(--context-builtin-tools) 7%, var(--surface)); }
.excerpt { font-size: .9em; }
.skill-detail { display: grid; gap: 16px; min-width: 0; padding-block-start: 12px; }
.reader-section { display: grid; gap: 6px; padding-block-start: 14px; border-top: 1px solid var(--border); line-height: 1.6; }
.reader-section h4 { font-size: .9em; }
pre { margin: 0; font: inherit; white-space: pre-wrap; overflow-wrap: anywhere; }
.field { display: grid; gap: 6px; min-width: 0; }
.field:has(textarea) { padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-lg); }
.field:has(textarea:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; }
.field textarea:focus-visible { outline: none; }
.field label { font-weight: 600; }
.field :is(input, textarea) { width: 100%; min-width: 0; padding: 4px 0; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text); }
.field textarea { font-size: max(1em, 16px); resize: vertical; scrollbar-gutter: stable; }
.field .character-count { justify-self: end; }
.manage { padding-inline: 12px; border: 1px solid var(--border); border-radius: var(--radius-lg); }
.manage[open] { padding-block-end: 12px; }
.manage summary { display: flex; align-items: center; justify-content: space-between; min-height: 44px; cursor: pointer; list-style: none; }
.manage summary::-webkit-details-marker { display: none; }
.manage > button { margin-block-end: 8px; }
.drawer-action, .search, .load-state :deep(button) { min-height: 44px; }
.feedback, .global-skills .load-state { color: var(--text); }
.warning { color: var(--warning); }
@media (max-width: 767px) {
  .search { flex: 1; }
}
</style>

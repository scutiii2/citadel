<script setup lang="ts">
import { ConfirmModal, DeleteButton, PageLayout, PanelHelp, RecordDrawer, SelectableCard } from "@citadel/ui";
import { computed, nextTick, ref, shallowRef, watch } from "vue";
import SkillRunLog from "./SkillRunLog.vue";
import SegmentedControl from "../../components/ui/forms/SegmentedControl.vue";
import { isApiStatus } from "../../api/http";
import SearchField from "../../components/ui/lists/SearchField.vue";
import PopupMenu from "../../components/ui/menus/PopupMenu.vue";
import { pointFromContext, type MenuPoint } from "../../components/ui/menus/menuPoint";
import type { MenuItem } from "../../components/ui/menus/menuTypes";
import CharacterCount from "../../components/ui/status/CharacterCount.vue";
import StateMessage from "../../components/ui/status/StateMessage.vue";
import { useDeleteConfirm } from "../../composables/useDeleteConfirm";
import { useListLoad } from "../../composables/useListLoad";
import { useUnsavedGuard } from "../../composables/useUnsavedGuard";
import { SKILLS_ICON } from "../../router/pages";
import { errorMessage } from "../../utils/errors";
import { matchesWords } from "../../utils/search";
import MoreButton from "../chat/components/MoreButton.vue";
import ShareDialog, { type ShareTarget } from "../sharing/components/ShareDialog.vue";
import { SKILL_LIMITS, skillsClient, type Skill, type SkillStatus, type SkillText } from "./api/SkillsClient";
import "@citadel/ui/infoPage.css";

defineProps<{ inBrain?: boolean }>();
const emit = defineEmits<{ count: [skills: number] }>();

const labels = { proposed: "Waiting for approval", active: "Active", retired: "Retired" };
const states = ["proposed", "active", "retired"] as const;
const fields = { title: "Title", when_to_use: "When to use", steps: "Steps", tools: "Tools" } satisfies Record<keyof SkillText, string>;
const fieldKeys = Object.keys(fields) as (keyof SkillText)[];
const icon = SKILLS_ICON;
const { items: skills, loading, loadError, load } = useListLoad(skillsClient.list);

const query = ref("");
// No pill pressed shows every state.
const selectedStates = ref<SkillStatus[]>([]);
const allSelected = computed(() => !selectedStates.value.length);
const filterRow = ref<HTMLElement>();
const focusFilters = () => filterRow.value?.querySelector("button")?.focus();
const sheetTab = ref<"details" | "log">("details");
const sheetTabs = [{ value: "details", label: "Details" }, { value: "log", label: "Run log" }] as const;
watch(() => loading.value || loadError.value ? undefined : skills.value.length,
  (total) => { if (total !== undefined) emit("count", total); }, { immediate: true });
const selectedId = ref<number>();
const reviewingId = ref<string>();
const draft = ref<SkillText>();
const shareTarget = ref<ShareTarget | null>(null);
const confirmDiscard = ref(false);
const notice = ref("");
const actionError = ref("");
const pending = ref(false);
const menu = shallowRef<(MenuPoint & { skillId?: number; updateId?: string }) | null>(null);
const menuItems = computed<MenuItem[]>(() => menu.value?.skillId === undefined ? [
  { id: "all", label: "All skills", disabled: allSelected.value },
  ...states.map(id => ({ id, label: labels[id], disabled: selectedStates.value.length === 1 && selectedStates.value[0] === id })),
] : menu.value.updateId ? [{ id: "open", label: "Review update" }] : [
  { id: "open", label: "Open skill" },
  { id: "edit", label: "Edit skill" },
  { id: "share", label: "Share a copy…" },
  { id: "delete", label: "Delete skill…", danger: true },
]);
const selected = computed(() => skills.value.find(skill => skill.id === selectedId.value));
const proposal = computed(() => {
  const update = selected.value?.pending_update;
  return reviewingId.value && update?.id === reviewingId.value ? update : undefined;
});
const changedFields = computed(() => {
  const skill = selected.value;
  const update = proposal.value;
  return skill && update ? fieldKeys.filter(field => skill[field] !== update.text[field]) : [];
});
const filled = computed(() => !!(draft.value?.title.trim() && draft.value.when_to_use.trim() && draft.value.steps.trim()));
const dirty = computed(() => {
  const text = draft.value;
  const skill = selected.value;
  return !!(text && skill && fieldKeys.some(field => text[field] !== skill[field]));
});

const groups = computed(() =>
  states.filter(status => allSelected.value || selectedStates.value.includes(status)).map(status => ({
    status,
    updates: status === "proposed" ? skills.value.filter(skill =>
      skill.pending_update && matchesWords(query.value, skill.title, skill.pending_update.reason, skill.pending_update.text.when_to_use)) : [],
    cards: skills.value.filter(skill => skill.status === status && matchesWords(query.value, skill.title, skill.when_to_use)),
  })).filter(group => group.cards.length || group.updates.length),
);

function toggleState(status: SkillStatus): void {
  selectedStates.value = selectedStates.value.includes(status)
    ? selectedStates.value.filter(value => value !== status)
    : [...selectedStates.value, status];
}

function resetStates(): void {
  selectedStates.value = [];
}

function close(): void {
  selectedId.value = undefined;
  reviewingId.value = undefined;
  draft.value = undefined;
  shareTarget.value = null;
  actionError.value = "";
  confirmDiscard.value = false;
}

function open(skill: Skill, updateId?: string, tab: "details" | "log" = "details"): void {
  sheetTab.value = tab;
  selectedId.value = skill.id;
  reviewingId.value = updateId;
  actionError.value = "";
}

function openMenu(skill: Skill, point: MenuPoint, updateId?: string): void {
  menu.value = { ...point, skillId: skill.id, updateId };
}

function openCardMenu(skill: Skill, event: MouseEvent, updateId?: string): void {
  const card = event.currentTarget as HTMLElement;
  const trigger = (event.target as Element).closest("button") ?? card.querySelector("button");
  openMenu(skill, pointFromContext(event, trigger), updateId);
}

function closeMenu(): void {
  menu.value?.trigger?.focus();
  menu.value = null;
}

function choose(action: string): void {
  const target = menu.value;
  closeMenu();
  if (target && target.skillId === undefined) {
    const status = states.find(value => value === action);
    if (status) selectedStates.value = [status];
    else if (action === "all") resetStates();
    return;
  }
  const skill = skills.value.find(item => item.id === target?.skillId);
  if (!skill || busy.value || dirty.value) return;
  if (action === "open") open(skill, target?.updateId);
  else if (action === "edit") {
    open(skill);
    void startEdit(skill);
  } else if (action === "share") share(skill);
  else if (action === "delete") askDelete(skill);
}

function share(skill: Skill): void {
  shareTarget.value = { kind: "skill", skillId: skill.id, label: skill.title };
}

function requestClose(): void {
  if (busy.value) return;
  if (dirty.value) confirmDiscard.value = true;
  else close();
}

async function startEdit(skill: Skill): Promise<void> {
  const { title, when_to_use, steps, tools } = skill;
  draft.value = { title, when_to_use, steps, tools };
  actionError.value = "";
  await nextTick();
  titleField.value?.focus();
}
const titleField = ref<HTMLInputElement>();
const guard = useUnsavedGuard({ dirty: () => dirty.value, busy: () => busy.value });
const routeDiscard = guard.open;
function answerLeave(discard: boolean): void {
  if (discard) close();
  guard.answer(discard);
}

const { deleting, removing, removeError, ask: askDelete, confirm: remove } = useDeleteConfirm<Skill>(
  skill => skillsClient.remove(skill.id),
  skill => {
    skills.value = skills.value.filter(item => item.id !== skill.id);
    close();
    notice.value = "Skill deleted.";
  },
  () => pending.value,
);
const busy = computed(() => pending.value || removing.value);
const activeBusy = ref("");
async function commit(action: string, change: () => Promise<Skill>, message: string): Promise<void> {
  if (busy.value) return;
  pending.value = true;
  activeBusy.value = action;
  actionError.value = "";
  try {
    const updated = await change();
    skills.value = skills.value.map(skill => skill.id === updated.id ? updated : skill);
    close();
    notice.value = message;
  } catch (error) {
    // Refresh the reviewed version after a concurrent edit or review. Keep the server's explanation visible.
    if (reviewingId.value && isApiStatus(error, 404, 409)) {
      try {
        skills.value = await skillsClient.list();
        if (!proposal.value) {
          close();
          notice.value = errorMessage(error);
          return;
        }
      } catch { /* Keep the current comparison when refreshing fails. */ }
    }
    actionError.value = errorMessage(error);
  } finally {
    pending.value = false;
    activeBusy.value = "";
  }
}

function save(skill: Skill): void {
  const text = draft.value;
  if (text && filled.value) {
    void commit("save", () => skillsClient.update(skill.id, text), "Skill saved. Its worked and failed counts started over.");
  }
}

function move(skill: Skill, status: SkillStatus, message: string): void {
  void commit(status, () => skillsClient.setStatus(skill.id, status), message);
}

function review(skill: Skill, decision: "apply" | "dismiss"): void {
  const update = proposal.value;
  if (!update || (decision === "apply" && update.stale)) return;
  void commit(decision, () => skillsClient.reviewUpdate(skill.id, update.id, decision),
    decision === "apply" ? "Update applied to the existing skill." : "Update dismissed.");
}
</script>

<template>
  <PageLayout class="skills info-content" :class="{ 'in-brain': inBrain }" :title="inBrain ? 'Brain' : 'Skills'" wide fill>
    <template #actions>
      <Teleport defer to="#brain-actions" :disabled="!inBrain">
        <PanelHelp title="Skills">Review how-tos Ember proposes after solving a task. New skills and updates need your approval before Ember uses them.</PanelHelp>
        <SearchField v-model="query" class="board-search" label="Search skills" placeholder="Search your skills…" />
      </Teleport>
    </template>

    <div class="board pane-scroll"
      :id="inBrain ? 'brain-panel-skills' : undefined" :role="inBrain ? 'tabpanel' : undefined"
      :aria-labelledby="inBrain ? 'brain-tab-skills' : undefined" :tabindex="inBrain ? 0 : undefined"
      @contextmenu.prevent="menu = pointFromContext($event, filterRow?.querySelector('button') ?? null)">
      <div id="skill-filters" ref="filterRow" class="brain-filters" role="group" aria-label="Skill filters">
        <button v-for="state in states" :key="state" type="button" class="chip"
          :aria-pressed="selectedStates.includes(state)" @click="toggleState(state)">{{ state === "proposed" ? "Waiting" : labels[state] }}</button>
        <button type="button" class="filter-reset" :class="{ idle: allSelected }" @click="resetStates(); focusFilters()">
          <svg class="line-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>Reset
        </button>
      </div>
      <div v-if="notice" class="board-inner notice" role="status">{{ notice }}</div>
      <StateMessage v-if="loading" kind="loading">Loading skills…</StateMessage>
      <StateMessage v-else-if="loadError" kind="error" @retry="load">Could not load skills: {{ loadError }}</StateMessage>
      <div v-else-if="groups.length" class="board-inner">
        <section v-for="group in groups" :key="group.status" class="skill-group" :aria-label="labels[group.status]">
          <h2 class="group-heading">{{ group.status === "proposed" ? "Waiting for your approval" : labels[group.status] }}</h2>
          <ul class="record-card-grid">
            <li v-for="skill in group.updates" :key="'update-' + skill.id" data-status="proposed"
              @contextmenu.stop.prevent="openCardMenu(skill, $event, skill.pending_update?.id)">
              <SelectableCard v-if="skill.pending_update" :aria-label="'Review update to ' + skill.title" @click="open(skill, skill.pending_update.id)">
                <strong class="card-title">{{ skill.title }}</strong>
                <span class="excerpt">{{ skill.pending_update.reason }}</span>
                <span class="card-tag proposal-kind">Update to existing skill</span>
                <template #actions>
                  <MoreButton class="admin-icon" :label="'Actions for update to ' + skill.title" :expanded="menu?.skillId === skill.id && !!menu.updateId"
                    @open="openMenu(skill, $event, skill.pending_update.id)" />
                </template>
                <template #footer>
                  <div class="card-buttons"><button type="button" class="approve" @click="open(skill, skill.pending_update.id)">Review update</button></div>
                </template>
              </SelectableCard>
            </li>
            <li v-for="skill in group.cards" :key="skill.id" :data-status="group.status" @contextmenu.stop.prevent="openCardMenu(skill, $event)">
              <article :aria-label="skill.title">
                <SelectableCard :aria-label="'Open ' + skill.title" @click="open(skill)">
                  <strong class="card-title">{{ skill.title }}</strong>
                  <span class="excerpt">{{ skill.when_to_use }}</span>
                  <template #actions>
                    <MoreButton class="admin-icon" :label="'Actions for ' + skill.title" :expanded="menu?.skillId === skill.id && !menu.updateId" @open="openMenu(skill, $event)" />
                  </template>
                  <template #footer>
                    <div v-if="skill.status === 'proposed'" class="card-buttons">
                      <button type="button" :aria-label="'Review ' + skill.title" :disabled="busy" @click="open(skill)">Review</button>
                      <button type="button" class="approve" :aria-label="'Approve ' + skill.title" :disabled="busy" @click="move(skill, 'active', 'Skill approved.')">Approve</button>
                    </div>
                    <button v-else type="button" class="outcomes" :class="{ failing: skill.failing }" :aria-label="'Run log of ' + skill.title" @click="open(skill, undefined, 'log')">
                      <span><template v-if="skill.failing">Often fails · </template>{{ skill.successes }} worked · {{ skill.failures }} failed ›</span>
                      <span class="score" aria-hidden="true"><i :style="{ flexGrow: skill.successes }" /><u :style="{ flexGrow: skill.failures }" /></span>
                    </button>
                  </template>
                </SelectableCard>
              </article>
            </li>
          </ul>
        </section>
      </div>
      <div v-else class="board-message">
        <div v-if="!query.trim()" class="skill-illustration" aria-hidden="true">
          <svg class="line-icon" viewBox="0 0 24 24"><path v-for="path in icon" :key="path" :d="path" /></svg>
        </div>
        <StateMessage v-if="query.trim() || !allSelected" kind="empty" :title="query.trim() ? 'No skills match your search' : 'No skills match these filters'">
          Try a different search or select more states.
          <template #action><button type="button" class="pill-btn" @click="query = ''; resetStates(); focusFilters()">Clear filters</button></template>
        </StateMessage>
        <StateMessage v-else kind="empty" title="No skills yet">
          When Ember learns a reusable procedure, it may propose a new skill or an update for you to review.
        </StateMessage>
      </div>
    </div>
    <PopupMenu v-if="menu" :key="menu.updateId ?? menu.skillId ?? 'board'" :items="menuItems" :x="menu.x" :y="menu.y"
      :label="menu.skillId === undefined ? 'Skills actions' : 'Skill actions'" @select="choose" @close="closeMenu" />

    <RecordDrawer card :open="!!selected" :title="proposal ? 'Review skill update' : draft ? 'Edit skill' : 'Skill'"
      :busy="busy" :note="dirty ? 'Unsaved changes' : undefined" :fallback-focus="focusFilters"
      @close="requestClose">
      <template #help>
        <PanelHelp title="Skill drawer">
          <p>Read or edit a saved skill. Review proposed changes before Ember uses them.</p>
        </PanelHelp>
      </template>
      <div v-if="selected && proposal" class="skill-detail">
        <div class="proposal-summary"><h2 class="record-document-title">{{ selected.title }}</h2><p>{{ proposal.reason }}</p></div>
        <p v-if="proposal.stale" class="warning" role="status">This skill changed after Ember proposed the update. Dismiss the update to keep your latest changes.</p>
        <section v-for="field in changedFields" :key="field" class="comparison">
          <h3>{{ fields[field] }}</h3>
          <div class="comparison-version"><h4>Current</h4><p>{{ selected[field] || "None" }}</p></div>
          <div class="comparison-version proposed-version"><h4>Proposed</h4><p>{{ proposal.text[field] || "None" }}</p></div>
        </section>
      </div>
      <div v-else-if="selected" class="skill-detail">
        <h2 v-if="!draft" class="record-document-title">{{ selected.title }}</h2>
        <p v-if="!draft" class="detail-status">
          <span class="card-tag">{{ labels[selected.status] }}</span>
          <span v-if="selected.status === 'active'">{{ selected.successes }} worked · {{ selected.failures }} failed</span>
        </p>
        <p v-if="selected.failing" class="warning">Often fails. Ember is no longer offered this skill. Edit it to try again, or retire it.</p>
        <form v-if="draft" id="skill-editor" class="editor" aria-label="Skill editor" @submit.prevent="save(selected)">
          <label class="editor-title">
            <span class="sr-only">Title</span>
            <input ref="titleField" v-model="draft.title" class="record-document-title" :maxlength="SKILL_LIMITS.title" required :disabled="busy" />
          </label>
          <div class="skill-fields">
            <div class="editor-field">
              <label for="skill-when">When to use</label>
              <textarea id="skill-when" v-model="draft.when_to_use" aria-describedby="skill-when-count" :maxlength="SKILL_LIMITS.when_to_use" rows="3" required :disabled="busy" />
              <CharacterCount id="skill-when-count" :class="{ 'sr-only': draft.when_to_use.length < SKILL_LIMITS.when_to_use * .9 }" :length="draft.when_to_use.length" :max="SKILL_LIMITS.when_to_use" />
            </div>
            <div class="editor-field">
              <label for="skill-steps">Steps</label>
              <textarea id="skill-steps" v-model="draft.steps" aria-describedby="skill-steps-count" :maxlength="SKILL_LIMITS.steps" rows="6" required :disabled="busy" />
              <CharacterCount id="skill-steps-count" :class="{ 'sr-only': draft.steps.length < SKILL_LIMITS.steps * .9 }" :length="draft.steps.length" :max="SKILL_LIMITS.steps" />
            </div>
          </div>
          <div class="skill-fields">
            <label class="editor-field">Tools (optional, comma-separated)<input v-model="draft.tools" :maxlength="SKILL_LIMITS.tools" :disabled="busy" /></label>
          </div>
          <p>Saving resets worked and failed counts. Keep steps generic and leave out personal details.</p>
        </form>
        <SegmentedControl v-if="!draft && selected.status !== 'proposed'" v-model="sheetTab" :options="sheetTabs" aria-label="Skill sections" />
        <SkillRunLog v-if="!draft && selected.status !== 'proposed' && sheetTab === 'log'" :key="selected.id"
          :runs="selected.runs ?? []" :recorded="selected.successes + selected.failures" />
        <template v-else-if="!draft">
          <section class="reader-section"><h3>When to use</h3><p>{{ selected.when_to_use }}</p></section>
          <section class="reader-section"><h3>Steps</h3><p class="steps">{{ selected.steps }}</p></section>
          <section v-if="selected.tools" class="reader-section"><h3>Tools</h3><p class="steps">{{ selected.tools }}</p></section>
          <details class="manage">
            <summary>Manage skill <span aria-hidden="true">›</span></summary>
            <div class="manage-body">
              <div class="manage-actions">
                <button type="button" class="chip" :disabled="busy" @click="share(selected)">Share a copy…</button>
                <button v-if="selected.status === 'active'" type="button" class="chip" :disabled="busy" :aria-busy="activeBusy === 'retired'" @click="move(selected, 'retired', 'Skill retired.')">Retire skill</button>
              </div>
            </div>
          </details>
        </template>
      </div>
      <p v-if="actionError" class="error" role="alert">{{ actionError }}</p>
      <template #footer>
        <DeleteButton v-if="selected && !proposal && !draft" label="Delete" :disabled="busy" @click="askDelete(selected)" />
        <template v-if="selected && proposal">
          <p v-if="!proposal.stale" class="update-note">Updates this skill and restarts its worked and failed counts.</p>
          <button type="button" class="chip drawer-action" :disabled="busy" :autofocus="proposal.stale" :aria-busy="activeBusy === 'dismiss'" @click="review(selected, 'dismiss')">Dismiss update</button>
          <button type="button" class="primary drawer-action" :disabled="busy || proposal.stale" :autofocus="!proposal.stale" :aria-busy="activeBusy === 'apply'" @click="review(selected, 'apply')">Apply update</button>
        </template>
        <template v-else-if="draft">
          <button type="button" class="chip drawer-action" :disabled="busy" @click="requestClose">Cancel</button>
          <button type="submit" form="skill-editor" class="primary drawer-action" :disabled="busy || !filled" :aria-busy="activeBusy === 'save'">Save changes</button>
        </template>
        <template v-else-if="selected?.status === 'proposed'">
          <button type="button" class="chip drawer-action" :disabled="busy" @click="startEdit(selected)">Edit skill</button>
          <button type="button" class="chip drawer-action" :disabled="busy" :aria-busy="activeBusy === 'retired'" @click="move(selected, 'retired', 'Skill rejected.')">Reject</button>
          <button type="button" class="primary drawer-action" autofocus :disabled="busy" :aria-busy="activeBusy === 'active'" @click="move(selected, 'active', 'Skill approved.')">Approve skill</button>
        </template>
        <button v-else-if="selected?.status === 'active'" type="button" class="primary drawer-action" autofocus :disabled="busy" @click="startEdit(selected)">Edit skill</button>
        <template v-else-if="selected">
          <button type="button" class="chip drawer-action" :disabled="busy" @click="startEdit(selected)">Edit skill</button>
          <button type="button" class="primary drawer-action" autofocus :disabled="busy" :aria-busy="activeBusy === 'proposed'" @click="move(selected, 'proposed', 'Skill sent back for review.')">Send back for review</button>
        </template>
      </template>
    </RecordDrawer>
    <ShareDialog v-if="shareTarget" :open="true" :target="shareTarget" @close="shareTarget = null" />
    <ConfirmModal :open="deleting !== null" title="Delete this skill?" :message="removeError || 'Ember will no longer know it. This cannot be undone.'" confirm-label="Delete skill" danger :busy="removing" @confirm="remove" @close="!removing && (deleting = null)" />
    <ConfirmModal :open="confirmDiscard" title="Discard your changes?" message="This skill has changes you have not saved." confirm-label="Discard" danger @confirm="close" @close="confirmDiscard = false" />
    <ConfirmModal :open="routeDiscard" title="Discard changes and leave?" message="This skill has changes you have not saved." confirm-label="Leave page" danger @confirm="answerLeave(true)" @close="answerLeave(false)" />
  </PageLayout>
</template>

<style scoped>
.skills :deep(.page-head) { align-items: center; margin-bottom: 12px; padding-bottom: 12px; border-bottom: 1px solid var(--border); }
.skills :deep(.page-actions) { flex: 1; flex-wrap: nowrap; min-width: 0; }
.skills :deep(.page-head-copy) { position: absolute; inline-size: 1px; block-size: 1px; clip-path: inset(50%); overflow: clip; white-space: nowrap; }
.skills.in-brain :deep(.page-head) { display: none; }
.board-search { flex: 1; min-width: 0; min-height: 40px; border-radius: var(--radius-full); }
.board { display: flex; flex: 1; flex-direction: column; min-height: 0; padding: 5px 7px 24px; overflow-y: auto; scrollbar-gutter: stable; overscroll-behavior: contain; }
.board-inner { width: 100%; }
.skill-group + .skill-group { margin-top: 24px; }
.group-heading { margin: 0 0 8px; color: var(--muted); font-size: 14px; font-weight: 600; }
.record-card-grid { align-items: stretch; gap: 16px; }
.record-card-grid li, .record-card-grid article { display: grid; }
.record-card-grid :deep(.selectable-card) { --card-background: var(--bg); display: flex; flex-direction: column; transition: border-color .15s, transform .15s; }
.record-card-grid :deep(.selectable-card:hover) { border-color: var(--accent); transform: translateY(-2px); }
.record-card-grid [data-status="proposed"] :deep(.selectable-card) { border-color: color-mix(in srgb, var(--accent) 40%, var(--border)); }
.record-card-grid :deep(.card-body) { display: flex; flex: 1; flex-direction: column; gap: 8px; min-height: 96px; padding: 16px; }
.record-card-grid :deep(.card-footer) { padding: 0 16px 16px; }
.card-title { padding-inline-end: 40px; font-size: 1em; line-height: 1.35; }
.excerpt { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; line-clamp: 3; overflow: clip; color: var(--muted); font-size: 14px; line-height: 1.55; }
.card-buttons { display: flex; gap: 8px; }
.card-buttons button { flex: 1; min-height: 32px; border: 1px solid var(--border); border-radius: var(--radius-full); background: none; color: var(--text); font: inherit; font-size: 14px; cursor: pointer; }
.card-buttons .approve { border-color: var(--accent); background: var(--accent); color: var(--accent-contrast); font-weight: 600; }
.outcomes { display: grid; gap: 8px; width: 100%; padding: 0; border: 0; background: none; color: var(--muted); font: inherit; font-size: 12px; font-variant-numeric: tabular-nums; text-align: start; cursor: pointer; }
.outcomes:hover { color: var(--text); }
.outcomes.failing { color: var(--status-failed); }
.score { display: flex; height: 4px; overflow: hidden; border-radius: var(--radius-full); background: var(--surface); }
.score i { flex-basis: 0; background: var(--accent); }
.score u { flex-basis: 0; background: var(--status-failed); }
.filter-reset { display: inline-flex; align-items: center; gap: 8px; min-height: 36px; padding: 0 16px; border: 0; border-radius: var(--radius-full); background: none; color: var(--accent); font: inherit; font-size: .85em; font-weight: 600; cursor: pointer; }
.filter-reset svg { width: 16px; height: 16px; }
.filter-reset.idle { visibility: hidden; }
.board .notice { padding-bottom: 12px; }
.warning { color: var(--warning); }
.card-tag { justify-self: start; align-self: end; border: 1px solid var(--border); border-radius: var(--radius-full); padding: 2px 8px; background: var(--bg); color: var(--muted); font-size: .78em; }
.board-message { display: grid; flex: 1; align-content: center; justify-items: center; gap: 16px; padding: 24px 12px; text-align: center; }
.board-message :deep(.state) { max-width: 38ch; padding: 0; }
.skill-illustration { position: relative; isolation: isolate; display: grid; place-items: center; width: 82px; height: 88px; color: var(--accent); }
.skill-illustration::before, .skill-illustration::after { content: ""; position: absolute; z-index: -1; width: 56px; height: 70px; border: 1px solid var(--border); border-radius: var(--radius-lg); }
.skill-illustration::before { transform: translateX(-10px) rotate(-12deg); background: var(--surface); }
.skill-illustration::after { transform: translateX(5px) rotate(8deg); background: color-mix(in srgb, var(--accent) 12%, var(--bg)); }
.skill-illustration svg { width: 28px; height: 28px; transform: translateX(5px) rotate(8deg); }
.skill-detail, .editor { display: grid; gap: 16px; min-width: 0; overflow-wrap: anywhere; }
.skill-detail { padding-block-start: 12px; }
.skill-detail section { display: grid; gap: 6px; }
.skill-detail h3, .skill-detail p { margin: 0; }
.skill-detail p { line-height: 1.6; }
.proposal-summary { display: grid; gap: 8px; }
.proposal-summary p { color: var(--muted); }
.comparison, .reader-section { border-top: 1px solid var(--border); padding-top: 14px; }
.comparison h3, .reader-section h3 { font-size: .9em; }
.comparison-version { border: 1px solid var(--border); border-radius: var(--radius-md); padding: 10px 12px; }
.comparison-version h4 { margin: 0 0 4px; font-size: .84em; }
.comparison-version p { white-space: pre-line; font-size: .88em; }
.proposed-version { background: color-mix(in srgb, var(--accent) 6%, var(--bg)); }
.update-note { width: 100%; margin: 0; color: var(--muted); font-size: .85em; }
.detail-status { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; font-size: .9em; color: var(--muted); }
.steps { white-space: pre-line; }
.manage, .skill-fields { border: 1px solid var(--border); border-radius: var(--radius-lg); }
.manage summary { display: flex; align-items: center; justify-content: space-between; min-height: 44px; padding: 8px 12px; cursor: pointer; list-style: none; }
.manage summary::-webkit-details-marker { display: none; }
.manage summary span { color: var(--muted); }
.manage[open] summary span { transform: rotate(90deg); }
.manage-body { display: grid; gap: 12px; padding: 0 12px 12px; }
.manage-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.skill-fields > .editor-field + .editor-field { border-top: 1px solid var(--border); }
.editor-field { display: grid; gap: 6px; min-width: 0; padding: 12px; }
.editor-field label, label.editor-field { font-weight: 600; }
.editor-field .character-count { justify-self: end; font-weight: 400; }
.editor textarea { resize: vertical; scrollbar-gutter: stable; }
.editor input, .editor textarea { width: 100%; min-width: 0; padding: 4px 0; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--text); font-weight: 400; }
.editor .editor-title input { font-weight: 650; }
.editor-field input, .editor-field textarea { font-size: max(1em, 16px); }
/* The row draws the ring, inward because the group box clips it. */
.editor-field:has(:is(input, textarea):focus-visible) { outline: 2px solid var(--accent); outline-offset: -2px; }
.editor-field :is(input, textarea):focus-visible { outline: none; }
.editor p { color: var(--muted); font-size: .9em; }
.drawer-action, .manage-actions button { min-height: 44px; }
@media (max-width: 767px) {
  .skills :deep(.page-column) { padding: 12px 12px 0; }
  .skills :deep(.page-head) { flex-direction: row; gap: 0; }
  .skills :deep(.page-actions) { gap: 6px; }
  .skills :deep(.admin-icon), .skills .pill-btn, .skill-detail button, .card-buttons button, .outcomes { min-height: 44px; }
  .skills :deep(.admin-icon) { min-width: 44px; }
  .board-search { min-height: 44px; padding-inline: 8px; }
}
</style>

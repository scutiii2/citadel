<script setup lang="ts">
/** The resume and the skills the match score uses. The file is turned into text on the server; the text and
 * the skills stay editable here. Suggested skills come from a fixed word list, so you accept or drop each one. */
import { ActionMessage, ConfirmModal, RecordDrawer } from "@citadel/ui";
import { computed, ref, watch } from "vue";
import { errorMessage } from "../../../utils/errors";
import { useAuthStore } from "../../../stores/auth";
import { useJobsStore } from "../stores/jobs";
import AtsConvertDrawer from "./AtsConvertDrawer.vue";

const props = defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: [] }>();

const store = useJobsStore();
const auth = useAuthStore();
const resumeName = ref("");
const resumeText = ref("");
const skills = ref<string[]>([]);
const newSkill = ref("");
const busy = ref(false);
const error = ref("");
const notice = ref("");
const confirmDelete = ref(false);
const fileInput = ref<HTMLInputElement | null>(null);
const convertOpen = ref(false);

function fromProfile(): void {
  resumeName.value = store.profile?.resume_name ?? "";
  resumeText.value = store.profile?.resume_text ?? "";
  skills.value = [...(store.profile?.skills ?? [])];
}

watch(() => props.open, async (open) => {
  if (!open) return;
  error.value = notice.value = newSkill.value = "";
  await store.loadProfile();
  fromProfile();
});

const suggested = computed(() => (store.profile?.suggested ?? []).filter((s) => !skills.value.includes(s)));

function addSkill(value: string): void {
  const skill = value.trim().toLowerCase().slice(0, 60);
  if (skill && !skills.value.includes(skill) && skills.value.length < 100) skills.value.push(skill);
  newSkill.value = "";
}

async function run(work: () => Promise<unknown>, done: string): Promise<void> {
  if (busy.value) return;
  busy.value = true;
  error.value = notice.value = "";
  try {
    await work();
    fromProfile();
    notice.value = done;
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    busy.value = false;
  }
}

function upload(event: Event): void {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (file) void run(() => store.uploadResume(file), "Resume read. Check the skills, then save.");
}

const save = () => run(() => store.saveProfile({ resume_name: resumeName.value, resume_text: resumeText.value, skills: skills.value }), "Saved.");

async function remove(): Promise<void> {
  confirmDelete.value = false;
  await run(() => store.deleteProfile(), "Resume deleted.");
}

const atsResult = computed(() => store.profile?.ats ?? null);
const canConvert = computed(() => !!store.profile?.resume_text && auth.hasPermission("tools.execute"));
</script>

<template>
  <RecordDrawer :open="open" title="Resume and skills" :busy="busy" @close="emit('close')">
    <div class="jobs-panel">
      <p class="muted">Your skills are matched against each job to give the match percentage. The resume text stays in your account.</p>

      <div class="row">
        <button type="button" class="pill-btn" :aria-busy="busy" @click="fileInput?.click()">Upload PDF, DOCX or text</button>
        <input ref="fileInput" type="file" accept=".pdf,.docx,.txt" hidden @change="upload" />
        <span class="muted">{{ resumeName || "No resume yet" }}</span>
      </div>

      <label class="field">Resume text
        <textarea v-model="resumeText" rows="8" maxlength="30000" placeholder="Paste your resume here, or upload a file."></textarea>
      </label>

      <section v-if="atsResult" class="ats-check" aria-label="ATS check">
        <div v-if="atsResult.friendly" class="ats-friendly">
          <svg viewBox="0 0 24 24" aria-hidden="true" class="ats-icon"><circle cx="12" cy="12" r="9" /><path d="m8.5 12.5 2.5 2.5 4.5-5" fill="none" stroke="currentColor" stroke-width="2" /></svg>
          <span>ATS-friendly</span>
        </div>
        <div v-else class="ats-not-friendly">
          <svg viewBox="0 0 24 24" aria-hidden="true" class="ats-icon"><circle cx="12" cy="12" r="9" /><path d="M9 9l6 6M15 9l-6 6" fill="none" stroke="currentColor" stroke-width="2" /></svg>
          <span class="ats-text">{{ atsResult.issues.length }} issue{{ atsResult.issues.length === 1 ? '' : 's' }}</span>
        </div>
        <ul v-if="atsResult.issues.length" class="ats-list">
          <li v-for="issue in atsResult.issues" :key="issue.code">
            <span :class="`ats-severity ats-${issue.severity}`">{{ issue.severity.toUpperCase() }}</span>
            <span>{{ issue.message }}</span>
          </li>
        </ul>
        <p v-if="atsResult.checked === 'pdf'" class="ats-pdf-note">PDF: columns and fonts cannot be checked.</p>
        <button v-if="!atsResult.friendly && canConvert" type="button" class="pill-btn" @click="convertOpen = true">Make ATS-friendly</button>
        <p v-else-if="!atsResult.friendly" class="muted">Running the converter needs the tools permission.</p>
      </section>

      <section class="field" aria-label="Skills">
        <span>Skills ({{ skills.length }})</span>
        <ul class="chips">
          <li v-for="skill in skills" :key="skill">
            <button type="button" class="chip" :aria-label="`Remove ${skill}`" @click="skills = skills.filter((s) => s !== skill)">{{ skill }} ×</button>
          </li>
          <li v-if="!skills.length" class="muted">None yet. Upload a resume for suggestions or add your own.</li>
        </ul>
        <form class="row" @submit.prevent="addSkill(newSkill)">
          <input v-model="newSkill" type="text" maxlength="60" placeholder="Add a skill" aria-label="Add a skill" />
          <button type="submit" class="pill-btn" :disabled="!newSkill.trim()">Add</button>
        </form>
      </section>

      <section v-if="suggested.length" class="field" aria-label="Suggested skills">
        <span>Found in your resume</span>
        <ul class="chips">
          <li v-for="skill in suggested" :key="skill">
            <button type="button" class="chip suggested" :aria-label="`Add ${skill}`" @click="addSkill(skill)">+ {{ skill }}</button>
          </li>
        </ul>
      </section>

      <ActionMessage v-if="error" kind="error" :text="error" />
      <ActionMessage v-else-if="notice" kind="ok" :text="notice" />

      <div class="row end">
        <button type="button" class="pill-btn danger" :disabled="busy || !store.profile?.resume_name && !store.profile?.skills?.length" @click="confirmDelete = true">Delete resume</button>
        <button type="button" class="pill-btn primary" :aria-busy="busy" :disabled="busy" @click="save">Save</button>
      </div>
    </div>

    <ConfirmModal :open="confirmDelete" title="Delete resume?" message="This removes the resume text and your skills. Jobs keep their match scores until the next refresh." confirm-label="Delete" danger @confirm="remove" @close="confirmDelete = false" />

    <AtsConvertDrawer v-if="convertOpen" :open="convertOpen" @close="convertOpen = false" />
  </RecordDrawer>
</template>

<style scoped>
.jobs-panel { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.muted { margin: 0; color: var(--muted); font-size: .85em; overflow-wrap: anywhere; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.row.end { justify-content: flex-end; }
.field { display: flex; flex-direction: column; gap: 6px; min-width: 0; color: var(--muted); font-size: .85em; }
.field :is(input, textarea) { min-width: 0; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); font: inherit; }
.field textarea { resize: vertical; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 0; padding: 0; list-style: none; }
.chip { padding: 3px 10px; border: 1px solid var(--border); border-radius: var(--radius-full); background: var(--surface); color: var(--text); cursor: pointer; font-size: .9em; }
.chip.suggested { border-style: dashed; color: var(--muted); }
.ats-check { display: flex; flex-direction: column; gap: 8px; padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-md); }
.ats-friendly, .ats-not-friendly { display: flex; align-items: center; gap: 8px; }
.ats-icon { width: 20px; height: 20px; }
.ats-friendly .ats-icon { color: var(--success); }
.ats-not-friendly .ats-icon { color: var(--warning); }
.ats-list { margin: 0; padding: 0 0 0 16px; display: flex; flex-direction: column; gap: 4px; }
.ats-severity { font-size: .72em; padding: 1px 6px; border-radius: var(--radius-full); border: 1px solid var(--border); }
.ats-error { color: var(--danger); border-color: var(--danger); }
.ats-warning { color: var(--warning); border-color: var(--warning); }
.ats-pdf-note { margin: 0; color: var(--muted); font-size: .82em; }
@media (pointer: coarse) { .chip, .row :is(input, .pill-btn) { min-height: 44px; } }
</style>
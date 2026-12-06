<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ActionMessage, PanelHelp, StatusFilters, RecordDrawer, PageLayout } from "@citadel/ui";
import StateMessage from "../../components/ui/status/StateMessage.vue";
import { formatUtc } from "../../utils/time";
import { useAuthStore } from "../../stores/auth";
import { useJobsStore } from "./stores/jobs";
import type { JobListing } from "./api/JobsClient";
import { EMPLOYMENT_LABEL, type JobEmployment } from "./labels";
import JobRow from "./components/JobRow.vue";
import ResumeDrawer from "./components/ResumeDrawer.vue";
import SearchesDrawer from "./components/SearchesDrawer.vue";
import "./jobs.css";

const store = useJobsStore();
const auth = useAuthStore();

const resumeOpen = ref(false);
const searchesOpen = ref(false);
const selectedId = ref("");
const stateFilter = ref("");
const typeFilter = ref("");

// Load on account change, then label the unknown jobs once (Triage runs with the signed-in account).
watch(() => auth.account?.id, async () => {
  await store.load();
  if (store.listings.some((j) => j.employment === "unknown")) void store.classifyUnknown();
}, { immediate: true });

const shown = computed(() => store.listings.filter((j) => stateFilter.value === "hidden" ? j.state === "hidden" : j.state !== "hidden"));

const stateOptions = computed(() => [
  { id: "", label: "All", count: shown.value.length },
  ...(["new", "saved", "applied", "hidden"] as const).map((id) => ({
    id, label: id[0]!.toUpperCase() + id.slice(1), count: store.listings.filter((j) => j.state === id).length,
  })),
]);

const typeOptions = computed(() => [
  { id: "", label: "Any type", count: shown.value.length },
  ...(Object.keys(EMPLOYMENT_LABEL) as JobEmployment[]).map((id) => ({
    id, label: EMPLOYMENT_LABEL[id], count: shown.value.filter((j) => j.employment === id).length,
  })),
]);

const visibleJobs = computed(() => shown.value
  .filter((j) => !stateFilter.value || stateFilter.value === "hidden" || j.state === stateFilter.value)
  .filter((j) => !typeFilter.value || j.employment === typeFilter.value));

const selectedJob = computed<JobListing | null>(() => store.listings.find((j) => j.id === selectedId.value) ?? null);
const noSearches = computed(() => store.status === "ready" && store.searches.length === 0);

const lastRun = computed(() => (store.summary?.last_run ? formatUtc(new Date(store.summary.last_run).toISOString()) : "never"));

function openJob(job: JobListing): void {
  selectedId.value = job.id;
  if (job.state === "new") void store.setState(job.id, "seen");
}

const mark = (job: JobListing, state: string) => store.setState(job.id, job.state === state ? "seen" : state);
</script>

<template>
  <PageLayout title="Jobs" wide>
    <template #actions>
      <PanelHelp title="Jobs">Find jobs in the Philippines that match your resume. Save a search and it runs by itself; each job is labelled full-time, part-time, contract, freelance or internship when its post says so.</PanelHelp>
      <button type="button" class="admin-icon" aria-label="Resume and skills" title="Resume and skills" @click="resumeOpen = true">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5M9 13h6M9 17h6" /></svg>
      </button>
      <button type="button" class="admin-icon" aria-label="Saved searches" title="Saved searches" @click="searchesOpen = true">
        <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
      </button>
      <button type="button" class="admin-icon accent" aria-label="Refresh all searches" title="Refresh all searches" :aria-busy="store.refreshing" :disabled="store.refreshing" @click="store.refreshAll">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12a9 9 0 1 1-3-6.7" /><path d="M21 4v5h-5" /></svg>
      </button>
    </template>

    <template #toolbar>
      <p v-if="store.summary" class="subtitle">
        {{ store.summary.new }} new • Last refreshed {{ lastRun }} • {{ store.summary.used }}/{{ store.summary.limit }} requests this month
      </p>
    </template>

    <ActionMessage v-if="store.status === 'ready' && store.error" kind="error" :text="store.error" />
    <ActionMessage v-else-if="store.notice" kind="ok" :text="store.notice" />

    <StateMessage v-if="store.status === 'loading' || store.status === 'idle'" kind="loading">Loading job listings…</StateMessage>
    <StateMessage v-else-if="store.status === 'error'" kind="error" @retry="store.load">Could not load jobs: {{ store.error }}</StateMessage>
    <StateMessage v-else-if="store.listings.length === 0" kind="empty" :title="noSearches ? 'No saved searches yet' : 'No jobs found yet'">
      <template v-if="noSearches">Add a search, such as “python developer”, and it will look for jobs in the Philippines. Upload your resume to see how well each job matches.</template>
      <template v-else>Press Refresh to run your searches now. If nothing appears, check the message above the list.</template>
      <template #action>
        <button v-if="noSearches" type="button" class="pill-btn primary" @click="searchesOpen = true">Add a search</button>
        <button v-else type="button" class="pill-btn primary" :aria-busy="store.refreshing" :disabled="store.refreshing" @click="store.refreshAll">Refresh now</button>
      </template>
    </StateMessage>

    <div v-else class="jobs-content">
      <StatusFilters v-model="stateFilter" :options="stateOptions" label="Job state" class="job-filters" />
      <StatusFilters v-model="typeFilter" :options="typeOptions" label="Job type" class="job-filters" />

      <p v-if="visibleJobs.length === 0" class="subtitle">No jobs match these filters.</p>
      <ul v-else class="job-lists">
        <li v-for="job in visibleJobs" :key="job.id">
          <JobRow :job="job" @click="openJob(job)" />
        </li>
      </ul>
    </div>

    <RecordDrawer :open="!!selectedJob" :title="selectedJob?.title || ''" @close="selectedId = ''">
      <div v-if="selectedJob" class="job-drawer">
        <h3>{{ selectedJob.company }}</h3>
        <p class="location">{{ selectedJob.location }}<template v-if="selectedJob.remote"> · Remote</template></p>
        <p v-if="selectedJob.posted_at" class="posted">Posted {{ formatUtc(selectedJob.posted_at) }} · via {{ selectedJob.publisher || "unknown source" }}</p>
        <p v-if="selectedJob.salary" class="salary">{{ selectedJob.salary }}</p>

        <label class="type-field">Type
          <select :value="selectedJob.employment" @change="store.setEmployment(selectedJob.id, ($event.target as HTMLSelectElement).value)">
            <option v-for="(label, id) in EMPLOYMENT_LABEL" :key="id" :value="id">{{ label }}</option>
          </select>
          <span class="posted">{{ selectedJob.employment_by === "manual" ? "Set by you" : selectedJob.employment_by === "triage" ? "Worked out by Citadel from the post" : selectedJob.employment === "unknown" ? "The post does not say" : "Read from the post" }}</span>
        </label>
        <div v-if="selectedJob.employment === 'unknown'" class="action-section">
          <button type="button" class="pill-btn accent" :aria-busy="store.classifying" :disabled="store.classifying" @click="store.classifyUnknown">Work out the type</button>
        </div>

        <div v-if="selectedJob.description" class="description">
          <h4>Description</h4>
          <p class="desc-text">{{ selectedJob.description }}</p>
        </div>

        <div class="actions">
          <a class="pill-btn primary" :href="selectedJob.url" target="_blank" rel="noopener noreferrer">View posting</a>
          <button type="button" class="pill-btn" :disabled="store.loading(selectedJob.id)" @click="mark(selectedJob, 'saved')">{{ selectedJob.state === "saved" ? "Unsave" : "Save" }}</button>
          <button type="button" class="pill-btn" :disabled="store.loading(selectedJob.id)" @click="mark(selectedJob, 'applied')">{{ selectedJob.state === "applied" ? "Not applied" : "Mark applied" }}</button>
          <button type="button" class="pill-btn" :disabled="store.loading(selectedJob.id)" @click="mark(selectedJob, 'hidden')">{{ selectedJob.state === "hidden" ? "Unhide" : "Hide" }}</button>
        </div>
      </div>
    </RecordDrawer>

    <ResumeDrawer :open="resumeOpen" @close="resumeOpen = false" />
    <SearchesDrawer :open="searchesOpen" @close="searchesOpen = false" />
  </PageLayout>
</template>

<style scoped>
.jobs-page { --list-gap: 8px; }

.subtitle { font-size: .9em; color: var(--muted); }

.jobs-content { display: flex; flex-direction: column; gap: 12px; padding: 8px 0; }

.job-lists { display: flex; flex-direction: column; gap: 8px; list-style: none; margin: 0; padding: 0; }

.job-drawer { display: flex; flex-direction: column; gap: 16px; }

.location, .posted, .salary { color: var(--muted); font-size: .9em; }

.location { font-weight: 500; }

.description { margin-top: 12px; }
.description h4 { margin: 0 0 8px; font-size: 1em; }
.desc-text { margin: 0; font-size: .9em; line-height: 1.6; white-space: pre-wrap; }

.action-section { padding: 12px 0; border-top: 1px solid var(--border); }

.actions { display: flex; gap: 8px; flex-wrap: wrap; }

@media (max-width: 767px) {
  .subtitle { font-size: .85em; }
  .job-lists { gap: 6px; }
}
</style>
<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { PanelHelp, StatusFilters, RecordDrawer, ConfirmModal, PageLayout } from "@citadel/ui";
import StateMessage from "../../components/ui/status/StateMessage.vue";
import { formatUtc } from "../../utils/time";
import { useAuthStore } from "../../stores/auth";
import { useJobsStore } from "./stores/jobs";
import type { JobListing, JobFilters, JobSearch } from "./api/JobsClient";
import JobRow from "./components/JobRow.vue";
import "./jobs.css";

const store = useJobsStore();
const auth = useAuthStore();

// State for drawers
const resumeOpen = ref(false);
const searchesOpen = ref(false);
const selectedJob = ref<JobListing | null>(null);

// Filter state
const filters = ref<JobFilters>({});

// State filter - separate ref for v-model
const stateFilter = ref("");

// Load on account change
watch(() => auth.account?.id, () => { void store.load(); }, { immediate: true });

// Filter options - computed from listings
const stateOptions = computed(() => [
  { id: "", label: "All", count: store.listings.filter(j => j.state !== "hidden").length },
  { id: "new", label: "New", count: store.listings.filter(j => j.state === "new").length },
  { id: "seen", label: "Seen", count: store.listings.filter(j => j.state === "seen").length },
  { id: "saved", label: "Saved", count: store.listings.filter(j => j.state === "saved").length },
  { id: "applied", label: "Applied", count: store.listings.filter(j => j.state === "applied").length },
  { id: "hidden", label: "Hidden", count: store.listings.filter(j => j.state === "hidden").length },
]);

// Combined from filters
const visibleJobs = computed(() => {
  return store.listings
    .filter(j => !stateFilter.value || j.state === stateFilter.value)
    .filter(j => !filters.value.employment || j.employment === filters.value.employment)
    .filter(j => !filters.value.q || j.title.toLowerCase().includes(filters.value.q.toLowerCase()) ||
                     j.company.toLowerCase().includes(filters.value.q.toLowerCase()));
});

const lastRun = computed(() => {
  const last = store.summary?.last_run;
  return last ? formatUtc(new Date(last).toISOString()) : "never";
});

function openJob(job: JobListing): void {
  if (job.state === "new") {
    void store.setState(job.id, "seen");
  }
  selectedJob.value = job;
}
</script>

<template>
  <PageLayout title="Jobs" wide>
    <template #actions>
      <PanelHelp title="Jobs">Find jobs in the Philippines that match your resume.</PanelHelp>
      <button type="button" class="admin-icon" aria-label="Resume" :title="`Resume: ${store.profile?.resume_name || 'not set' || 'none'}`" @click="resumeOpen = true">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 4H4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-6" /></svg>
      </button>
      <button type="button" class="admin-icon" aria-label="Saved searches" :title="`${store.searches.filter((s: JobSearch) => s.enabled).length} saved searches`" @click="searchesOpen = true">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7h18M3 12h18M3 17h18" /></svg>
      </button>
      <button type="button" class="admin-icon accent" :aria-busy="store.status === 'loading'" :title="store.status === 'loading' ? 'Refreshing...' : 'Refresh all searches'" @click="store.refreshAll">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3v2a2 2 0 0 0 2 2h2M21 21v-2a2 2 0 0 0-2 2h-2M4 4l2 2M20 20l-2-2M8 4a8 8 0 0 1 6.65 3.35" /></svg>
      </button>
    </template>

    <template #toolbar>
      <p v-if="store.summary" class="subtitle">
        {{ store.summary.new }} new • Last refreshed {{ lastRun }} • {{ store.summary.used }}/{{ store.summary.limit }} requests
      </p>
    </template>

    <StateMessage v-if="store.status === 'loading'" kind="loading">Loading job listings…</StateMessage>
    <StateMessage v-else-if="store.status === 'error'" kind="error" @retry="store.load">Could not load jobs: {{ store.error }}</StateMessage>
    <StateMessage v-else-if="visibleJobs.length === 0" :kind="'empty'" :title="stateFilter || filters.employment ? 'No jobs match' : 'No jobs found'">
      Your searches have not found any jobs yet.
      <template #action>
        <button type="button" class="pill-btn primary" @click="store.refreshAll">Refresh now</button>
      </template>
    </StateMessage>

    <div v-else class="jobs-content">
      <StatusFilters v-model="stateFilter" :options="stateOptions" label="Job state" class="job-filters" />

      <ul class="job-lists">
        <li v-for="job in visibleJobs" :key="job.id">
          <JobRow :job="job" @click="openJob(job)" />
        </li>
      </ul>
    </div>

    <!-- Job Drawer -->
    <RecordDrawer :open="!!selectedJob" :title="selectedJob?.title || ''" @close="selectedJob = null">
      <div v-if="selectedJob" class="job-drawer">
        <h3>{{ selectedJob.company }}</h3>
        <p class="location">{{ selectedJob.location }}</p>
        <p v-if="selectedJob.posted_at" class="posted">Posted {{ lastRun }}</p>
        <p v-if="selectedJob.salary" class="salary">{{ selectedJob.salary }}</p>

        <div v-if="selectedJob.description" class="description">
          <h4>Description</h4>
          <p class="desc-text">{{ selectedJob.description }}</p>
        </div>

        <div v-if="selectedJob.employment === 'unknown'" class="action-section">
          <button type="button" class="pill-btn accent" @click="store.classifyUnknown">Classify this job</button>
        </div>

        <div class="actions">
          <button v-if="selectedJob.state !== 'saved'" type="button" class="pill-btn" :disabled="store.loading(selectedJob.id)" @click="store.setState(selectedJob.id, 'saved')">Save job</button>
          <button v-else type="button" class="pill-btn">Saved</button>
          <button type="button" class="pill-btn ghost">Apply</button>
        </div>
      </div>
    </RecordDrawer>

    <!-- Resume Drawer -->
    <ConfirmModal
      :open="resumeOpen"
      title="Resume settings"
      message="Your resume helps match jobs to your skills."
      @close="resumeOpen = false"
    >
      <div class="resume-settings">
        <p v-if="store.profile">Currently: {{ store.profile.resume_name }}</p>
        <p v-else>No resume set</p>
        <button type="button" class="pill-btn primary" @click="store.refreshAll">Refresh jobs</button>
      </div>
    </ConfirmModal>

    <!-- Searches Drawer -->
    <ConfirmModal
      :open="searchesOpen"
      title="Saved searches"
      message="Saved job searches that run automatically."
      @close="searchesOpen = false"
    />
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
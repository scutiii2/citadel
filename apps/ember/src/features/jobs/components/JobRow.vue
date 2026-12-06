<script setup lang="ts">
import { computed } from "vue";
import ListRow from "../../../components/ui/lists/ListRow.vue";
import { EMPLOYMENT_LABEL } from "../labels";
import type { JobListing } from "../api/JobsClient";

const { job } = defineProps<{
  job: JobListing;
}>();

const age = computed(() => {
  if (!job.posted_at) return "—";
  const posted = new Date(job.posted_at);
  const now = new Date();
  const diff = Math.floor((now.getTime() - posted.getTime()) / (1000 * 60 * 60 * 24));
  if (diff < 1) return "Today";
  if (diff < 7) return `${diff} days ago`;
  if (diff < 30) return `${Math.floor(diff / 7)} weeks ago`;
  return `${Math.floor(diff / 30)} months ago`;
});

const matchText = computed(() => {
  if (job.match === null) return "";
  return `Match ${job.match}%`;
});

const employmentLabel = computed(() => EMPLOYMENT_LABEL[job.employment]);
</script>

<template>
  <ListRow class="job-row" :class="{ new: job.state === 'new' }">
    <div class="job-top">
      <span class="title">{{ job.title }}</span>
      <span class="company">{{ job.company }}</span>
      <span class="location">{{ job.location }}</span>
    </div>
    <div class="job-bottom">
      <span v-if="job.state === 'new'" class="new-marker">New</span>
      <span class="type-badge">{{ employmentLabel }}</span>
      <span v-if="matchText" class="match">{{ matchText }}</span>
      <span class="age">{{ age }}</span>
    </div>
  </ListRow>
</template>

<style scoped>
.job-row {
  flex-direction: column;
  gap: 8px;
  padding: 14px 12px;
}
.job-top { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
.title { font-weight: 600; color: var(--text); }
.company, .location { color: var(--muted); }
.job-bottom { display: flex; align-items: center; gap: 12px; color: var(--muted); font-size: .9em; }
.new-marker {
  background: var(--accent);
  color: var(--accent-contrast);
  border-radius: var(--radius-full);
  padding: 2px 8px;
  font-size: .8em;
  font-weight: 600;
}
.type-badge {
  border: 1px solid var(--border);
  border-radius: var(--radius-full);
  padding: 2px 8px;
  color: var(--muted);
}
.match { color: var(--muted); }
.age { color: var(--muted); }

@media (max-width: 767px) {
  .job-row { padding: 12px 10px; }
}
</style>
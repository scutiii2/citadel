import { defineStore } from "pinia";
import { ref, watch } from "vue";
import { ApiError } from "../../../api/http";
import { useAuthStore } from "../../../stores/auth";
import { errorMessage } from "../../../utils/errors";
import {
  jobsClient,
  type JobFilters,
  type JobListing,
  type JobProfile,
  type JobSearch,
  type JobSummary,
  type JobEmployment,
} from "../api/JobsClient";

/** The account's jobs: listings, saved searches, resume profile and quota summary.
 * Everything is private: `forget()` and a change of account drop it, and a reply
 * that arrives after a newer request is ignored. Changes show only after the server
 * answered. A 409 reloads the listings and sets `error` to the server's text. */
export const useJobsStore = defineStore("jobs", () => {
  const auth = useAuthStore();
  const status = ref<"idle" | "loading" | "ready" | "error">("idle");
  const error = ref("");
  const listings = ref<JobListing[]>([]);
  const searches = ref<JobSearch[]>([]);
  const profile = ref<JobProfile | null>(null);
  const summary = ref<JobSummary | null>(null);
  const filters = ref<JobFilters>({});
  const classifying = ref(false);
  let loads = 0;
  let epoch = 0; // raised by forget(): a change that started before it must not write after it

  const loading = (id: string) => listings.value.some(j => j.id === id && status.value === "loading");

  async function load(): Promise<void> {
    if (!auth.account) return;
    const run = ++loads;
    if (status.value !== "ready") status.value = "loading";
    try {
      const [searchList, jobList, sum] = await Promise.all([
        jobsClient.searches(),
        jobsClient.listings(filters.value),
        jobsClient.summary(),
      ]);
      if (run !== loads) return;
      searches.value = searchList;
      listings.value = jobList;
      summary.value = sum;
      status.value = "ready";
      error.value = "";
    } catch (err) {
      if (run !== loads) return;
      error.value = errorMessage(err);
      status.value = status.value === "ready" ? "ready" : "error";
    }
  }

  /** Runs one change, then reloads, so the list only shows what the server confirmed. A stale save
   * (409) reloads too, keeps the server's text in `error` and answers undefined. Other errors go to
   * the caller. Nothing is written after `forget()`. */
  async function change<T>(work: () => Promise<T>): Promise<T | undefined> {
    const started = epoch;
    try {
      const result = await work();
      if (started !== epoch) return undefined;
      await load();
      return started === epoch ? result : undefined;
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 409)) throw err;
      if (started !== epoch) return undefined;
      await load();
      error.value = err.message;
      return undefined;
    }
  }

  const setState = (id: string, state: string) =>
    change(() => {
      const job = listings.value.find((j) => j.id === id);
      return jobsClient.patchListing(id, { updated_at: job?.updated_at ?? "", state });
    });

  const setEmployment = (id: string, employment: string) =>
    change(() => {
      const job = listings.value.find((j) => j.id === id);
      return jobsClient.patchListing(id, { updated_at: job?.updated_at ?? "", employment });
    });

  const refreshAll = () =>
    change(async () => {
      for (const search of searches.value.filter((s) => s.enabled)) await jobsClient.runSearch(search.id);
    });

  /** Runs Triage once over the unknown jobs, then reloads, so the labels come from the server. */
  const classifyUnknown = async (): Promise<void> => {
    if (classifying.value) return;
    const started = epoch;
    classifying.value = true;
    try {
      await jobsClient.classify();
      if (started !== epoch) return;
      await load();
    } finally {
      classifying.value = false;
    }
  };

  async function loadProfile(): Promise<void> {
    if (!auth.account) return;
    const run = ++loads;
    try {
      const found = await jobsClient.profile();
      if (run !== loads) return;
      profile.value = found;
    } catch (err) {
      if (run !== loads) return;
      error.value = errorMessage(err);
    }
  }

  const saveProfile = (body: JobProfile) => change(() => jobsClient.saveProfile(body));

  const uploadResume = (file: File) => change(() => jobsClient.uploadResume(file));

  const deleteProfile = () => change(() => jobsClient.deleteProfile());

  const addSearch = (body: Parameters<typeof jobsClient.addSearch>[0]) => change(() => jobsClient.addSearch(body));

  const patchSearch = (id: string, body: { updated_at: string; name?: string; query?: string; remote?: boolean | null; types?: JobEmployment[]; interval_hours?: number; enabled?: boolean }) =>
    change(() => jobsClient.patchSearch(id, body));

  const deleteSearch = (id: string) => change(() => jobsClient.deleteSearch(id).then(() => undefined));

  const markSeen = () => change(() => jobsClient.markSeen());

  function forget(): void {
    epoch++;
    loads++;
    status.value = "idle";
    error.value = "";
    listings.value = [];
    searches.value = [];
    profile.value = null;
    summary.value = null;
    filters.value = {};
    classifying.value = false;
  }

  watch(() => auth.account?.id, forget, { flush: "sync" });

  return {
    status, error, listings, searches, profile, summary, filters, classifying, loading,
    load, refreshAll, setState, setEmployment, classifyUnknown, loadProfile,
    saveProfile, uploadResume, deleteProfile, addSearch, patchSearch, deleteSearch, markSeen, forget,
  };
});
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
  const refreshing = ref(false);
  const notice = ref("");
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

  /** Runs every enabled search, reloads, then says what happened: how many new jobs, or each search that
   * failed (its own error, or the one Stronghold saved on it, such as a missing key or a spent budget). */
  const refreshAll = async (): Promise<void> => {
    if (refreshing.value) return;
    const started = epoch;
    notice.value = error.value = "";
    const enabled = searches.value.filter((s) => s.enabled);
    if (!enabled.length) {
      notice.value = searches.value.length ? "Every saved search is switched off." : "Add a saved search first.";
      return;
    }
    refreshing.value = true;
    let found = 0;
    const problems: string[] = [];
    try {
      for (const search of enabled) {
        try {
          found += (await jobsClient.runSearch(search.id)).new;
        } catch (err) {
          problems.push(`${search.name}: ${errorMessage(err)}`);
        }
      }
      if (started !== epoch) return;
      await load();
      if (started !== epoch) return;
      for (const search of searches.value) {
        const name = `${search.name}: ${search.last_error}`;
        if (enabled.some((e) => e.id === search.id) && search.last_error && !problems.includes(name)) problems.push(name);
      }
      if (problems.length) error.value = problems.join(" • ");
      else notice.value = found ? `${found} new job${found === 1 ? "" : "s"} found.` : "No new jobs.";
    } finally {
      refreshing.value = false;
    }
  };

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

  /** The saved profile answers with `suggested` skills, so keep that answer instead of reloading it. */
  async function keepProfile(work: () => Promise<JobProfile>): Promise<JobProfile | undefined> {
    const saved = await change(work);
    if (saved) profile.value = saved;
    return saved;
  }

  const saveProfile = (body: Pick<JobProfile, "resume_name" | "resume_text" | "skills">) =>
    keepProfile(() => jobsClient.saveProfile(body));

  /** Asks Stronghold to turn the stored resume text into structured data. A failure sets `error`
   * to the server's message and answers undefined, so the caller keeps the old form. */
  const structureResume = async (text?: string) => {
    try {
      return await jobsClient.structureResume(text);
    } catch (err) {
      error.value = errorMessage(err);
      return undefined;
    }
  };

  const uploadResume = (file: File) => keepProfile(() => jobsClient.uploadResume(file));

  const deleteProfile = () => change(async () => { await jobsClient.deleteProfile(); profile.value = null; });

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
    refreshing.value = false;
    notice.value = "";
  }

  watch(() => auth.account?.id, forget, { flush: "sync" });

  return {
    status, error, notice, listings, searches, profile, summary, filters, classifying, refreshing, loading,
    load, refreshAll, setState, setEmployment, classifyUnknown, loadProfile,
    saveProfile, uploadResume, deleteProfile, addSearch, patchSearch, deleteSearch, markSeen, forget,
    structureResume,
  };
});
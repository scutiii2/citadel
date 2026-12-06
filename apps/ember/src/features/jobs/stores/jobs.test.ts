import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { ApiError } from "../../../api/http";
import { useAuthStore } from "../../../stores/auth";
import { makeAccount } from "../../../testing/account";
import { jobsClient, type JobListing, type JobProfile, type JobSearch, type JobSummary } from "../api/JobsClient";
import { useJobsStore } from "./jobs";

vi.mock("../api/JobsClient", () => ({
  jobsClient: {
    profile: vi.fn(), saveProfile: vi.fn(), uploadResume: vi.fn(), deleteProfile: vi.fn(),
    searches: vi.fn(), addSearch: vi.fn(), patchSearch: vi.fn(), deleteSearch: vi.fn(), runSearch: vi.fn(),
    listings: vi.fn(), patchListing: vi.fn(), markSeen: vi.fn(), classify: vi.fn(), summary: vi.fn(),
    structureResume: vi.fn(),
  },
}));

const client = vi.mocked(jobsClient);

const makeListing = (id: string, extra: Partial<JobListing> = {}): JobListing => ({
  id, owner: "u1", search_ids: ["s1"], title: "Python Dev", company: "Acme", location: "Makati",
  url: "https://x.test/1", publisher: "Jobstreet", posted_at: "2026-12-05T08:00:00Z",
  description: "Build APIs.", salary: "", remote: false, employment: "full_time", employment_by: "rule",
  match: 80, state: "new", first_seen: "2026-12-05T08:00:00Z", updated_at: "2026-12-05T08:00:00Z", ...extra,
});

const makeSearch = (id: string, extra: Partial<JobSearch> = {}): JobSearch => ({
  id, name: "py", query: "python", remote: null, types: [], interval_hours: 6, enabled: true,
  last_run: null, last_error: null, last_new: null, created_at: "2026-12-05T08:00:00Z",
  updated_at: "2026-12-05T08:00:00Z", ...extra,
});

const summary: JobSummary = { new: 1, last_run: "2026-12-05T08:00:00Z", used: 2, limit: 150 };
const profile: JobProfile = { resume_name: "cv.pdf", resume_text: "Python dev", skills: ["python"], updated_at: "2026-12-05T08:00:00Z", suggested: [], ats: null };

function setup() {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().account = makeAccount();
  return pinia;
}

beforeEach(() => {
  vi.clearAllMocks();
  setup();
  client.searches.mockResolvedValue([]);
  client.listings.mockResolvedValue([]);
  client.summary.mockResolvedValue(summary);
  client.profile.mockResolvedValue(profile);
  client.structureResume.mockResolvedValue({ resume: profile.resume_text ? { name: "Test", email: "test@example.com", phone: "", location: "", links: [], summary: "", experience: [], education: [], skills: [], certifications: [], projects: [] } : { name: "" } as any, truncated: false });
});

describe("structureResume", () => {
  it("is called with no text when the profile has a resume", async () => {
    const store = useJobsStore();
    client.structureResume.mockResolvedValue({ resume: { name: "Test" } as any, truncated: false });
    await store.loadProfile();
    await store.structureResume();
    expect(client.structureResume).toHaveBeenCalledWith(undefined);
  });

  it("shows error when structure returns 502", async () => {
    const store = useJobsStore();
    const err = new ApiError(502, "Stronghold unreachable");
    client.structureResume.mockResolvedValue({ resume: { name: "Test" } as any, truncated: false });
    await store.loadProfile();
    client.structureResume.mockRejectedValueOnce(err);
    await store.structureResume();
    expect(store.error).toBe("Stronghold unreachable");
  });
});

describe("useJobsStore", () => {
  it("load fills listings, searches and summary", async () => {
    const store = useJobsStore();
    client.listings.mockResolvedValue([makeListing("a")]);
    client.searches.mockResolvedValue([makeSearch("s1")]);
    await store.load();
    expect(store.listings).toHaveLength(1);
    expect(store.listings[0].title).toBe("Python Dev");
    expect(store.searches).toHaveLength(1);
    expect(store.summary?.new).toBe(1);
    expect(store.status).toBe("ready");
    expect(store.error).toBe("");
  });

  it("an older load that answers late is ignored", async () => {
    const store = useJobsStore();
    let late!: (rows: JobListing[]) => void;
    client.listings.mockReturnValueOnce(new Promise((resolve) => { late = resolve; })).mockResolvedValue([makeListing("new")]);
    const first = store.load();
    await store.load();
    late([makeListing("old")]);
    await first;
    expect(store.listings.map((j) => j.id)).toEqual(["new"]);
  });

  it("setState sends updated_at, reloads and shows the server's state", async () => {
    const store = useJobsStore();
    client.listings.mockResolvedValueOnce([makeListing("a")]).mockResolvedValue([makeListing("a", { state: "saved" })]);
    client.patchListing.mockResolvedValue(makeListing("a", { state: "saved" }));
    await store.load();
    await store.setState("a", "saved");
    expect(client.patchListing).toHaveBeenCalledWith("a", { updated_at: "2026-12-05T08:00:00Z", state: "saved" });
    expect(store.listings[0].state).toBe("saved");
  });

  it("a 409 reloads listings and sets error", async () => {
    const store = useJobsStore();
    client.listings.mockResolvedValue([makeListing("a")]);
    client.patchListing.mockRejectedValue(new ApiError(409, "This job changed meanwhile."));
    const result = await store.setState("a", "saved");
    expect(result).toBeUndefined();
    expect(store.error).toBe("This job changed meanwhile.");
    expect(store.listings).toHaveLength(1);
  });

  it("refreshAll runs every enabled search and reloads", async () => {
    const store = useJobsStore();
    client.searches.mockResolvedValue([makeSearch("s1"), makeSearch("s2", { enabled: false })]);
    client.runSearch.mockResolvedValue({ new: 0 });
    await store.load();
    await store.refreshAll();
    expect(client.runSearch).toHaveBeenCalledTimes(1);
    expect(client.runSearch).toHaveBeenCalledWith("s1");
    expect(client.listings).toHaveBeenCalledTimes(2); // load + reload after the run
  });

  it("refreshAll tells the user when there is nothing to run", async () => {
    const store = useJobsStore();
    await store.load();
    await store.refreshAll();
    expect(client.runSearch).not.toHaveBeenCalled();
    expect(store.notice).toBe("Add a saved search first.");
    expect(store.refreshing).toBe(false);
  });

  it("refreshAll reports new jobs, and each failed search with its reason", async () => {
    const store = useJobsStore();
    client.searches.mockResolvedValue([makeSearch("s1"), makeSearch("s2", { name: "ph" })]);
    client.runSearch.mockResolvedValueOnce({ new: 3 }).mockRejectedValueOnce(new ApiError(502, "JSearch could not be reached"));
    await store.load();
    await store.refreshAll();
    expect(store.error).toContain("ph: ");
    expect(store.error).toContain("JSearch could not be reached");
    expect(store.refreshing).toBe(false);
    client.runSearch.mockResolvedValue({ new: 2 });
    client.runSearch.mockResolvedValueOnce({ new: 2 });
    client.searches.mockResolvedValue([makeSearch("s1")]);
    await store.load();
    await store.refreshAll();
    expect(store.error).toBe("");
    expect(store.notice).toBe("2 new jobs found.");
  });

  it("refreshAll shows the error Stronghold saved on a search when the run itself answered 200", async () => {
    const store = useJobsStore();
    client.runSearch.mockResolvedValue({ new: 0 });
    client.searches.mockResolvedValue([makeSearch("s1", { last_error: "JSearch is not configured" })]);
    await store.load();
    await store.refreshAll();
    expect(store.error).toBe("py: JSearch is not configured");
    expect(store.notice).toBe("");
  });

  it("classifyUnknown runs once and reloads", async () => {
    const store = useJobsStore();
    client.listings.mockResolvedValue([makeListing("a")]);
    client.classify.mockResolvedValue({ classified: 1, remaining: 0 });
    await store.load();
    await Promise.all([store.classifyUnknown(), store.classifyUnknown()]);
    expect(client.classify).toHaveBeenCalledTimes(1);
    expect(store.listings).toHaveLength(1);
  });

  it("forget empties everything", async () => {
    const store = useJobsStore();
    client.listings.mockResolvedValue([makeListing("a")]);
    await store.load();
    expect(store.listings).toHaveLength(1);
    store.forget();
    expect(store.listings).toEqual([]);
    expect(store.searches).toEqual([]);
    expect(store.profile).toBeNull();
    expect(store.summary).toBeNull();
    expect(store.status).toBe("idle");
    expect(store.error).toBe("");
  });

  it("saveProfile calls the client", async () => {
    const store = useJobsStore();
    client.saveProfile.mockResolvedValue(profile);
    await store.saveProfile(profile);
    expect(client.saveProfile).toHaveBeenCalledWith(profile);
  });

  it("deleteSearch calls the client", async () => {
    const store = useJobsStore();
    client.deleteSearch.mockResolvedValue(undefined as never);
    await store.deleteSearch("s1");
    expect(client.deleteSearch).toHaveBeenCalledWith("s1");
  });

  it("markSeen calls the client", async () => {
    const store = useJobsStore();
    client.markSeen.mockResolvedValue(undefined as never);
    await store.markSeen();
    expect(client.markSeen).toHaveBeenCalledTimes(1);
  });
});

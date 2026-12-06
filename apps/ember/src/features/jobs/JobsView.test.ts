import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { useAuthStore } from "../../stores/auth";
import { makeAccount } from "../../testing/account";
import { jobsClient, type JobListing, type JobSearch } from "./api/JobsClient";
import JobsView from "./JobsView.vue";

vi.mock("./api/JobsClient", () => ({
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

const summary = { new: 1, last_run: "2026-12-05T08:00:00Z", used: 2, limit: 150 };

function setup() {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().account = makeAccount();
  return pinia;
}

async function page() {
  const pinia = setup();
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: "/jobs", component: JobsView }] });
  await router.push("/jobs");
  const wrapper = mount(JobsView, { global: { plugins: [pinia, router] }, attachTo: document.body });
  await flushPromises();
  return { wrapper, router };
}

const realShowModal = HTMLDialogElement.prototype.showModal;
const realClose = HTMLDialogElement.prototype.close;

beforeEach(() => {
  vi.resetAllMocks();
  setup();
  client.listings.mockResolvedValue([]);
  client.searches.mockResolvedValue([]);
  client.summary.mockResolvedValue(summary);
  client.structureResume.mockResolvedValue({ resume: { name: "Test" } as any, truncated: false });
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); this.dispatchEvent(new Event("close")); };
});
afterEach(() => {
  HTMLDialogElement.prototype.showModal = realShowModal;
  HTMLDialogElement.prototype.close = realClose;
  document.body.innerHTML = "";
});

describe("JobsView", () => {
  it("shows panel help button in header", async () => {
    const { wrapper } = await page();
    const helpBtn = wrapper.find('[aria-label="About Jobs"]');
    expect(helpBtn.element instanceof HTMLElement).toBe(true);
  });

  it("shows new count in subtitle", async () => {
    client.summary.mockResolvedValue({ new: 5, last_run: "2026-12-05T08:00:00Z", used: 2, limit: 150 });
    const { wrapper } = await page();
    expect(wrapper.text()).toContain("5 new");
  });

  it("shows job listings", async () => {
    client.listings.mockResolvedValue([makeListing("a")]);
    const { wrapper } = await page();
    expect(wrapper.text()).toContain("Python Dev");
    expect(wrapper.text()).toContain("Acme");
  });

  it("filters by state tab", async () => {
    const newJob = makeListing("a", { state: "new" });
    client.listings.mockResolvedValue([newJob]);
    const { wrapper } = await page();
    await wrapper.get('[aria-label="Job state"]').find("button").trigger("click");
    expect(wrapper.text()).toContain("Python Dev");
  });

  it("opens job drawer when row is clicked", async () => {
    client.listings.mockResolvedValue([makeListing("a")]);
    const { wrapper } = await page();
    await wrapper.get('.job-lists li').trigger("click");
    expect(wrapper.text()).toContain("Python Dev");
    expect(wrapper.text()).toContain("Acme");
    expect(wrapper.text()).toContain("Makati");
  });

  it("opens resume drawer with correct title", async () => {
    client.profile.mockResolvedValue({ resume_name: "cv.pdf", resume_text: "Python", skills: ["python"], updated_at: "2026-12-05T08:00:00Z", suggested: [], ats: null });
    const { wrapper } = await page();
    await flushPromises();
    await wrapper.get('[aria-label="Resume and skills"]').trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Resume and skills");
    expect((wrapper.get("textarea").element as HTMLTextAreaElement).value).toBe("Python");
    expect(wrapper.text()).toContain("python ×");
  });

  it("opens searches drawer", async () => {
    const search: JobSearch = {
      id: "s1", name: "Python", query: "python", remote: null, types: [], interval_hours: 6, enabled: true,
      last_run: "2026-12-05T08:00:00Z", last_error: null, last_new: null, created_at: "2026-12-05T08:00:00Z",
      updated_at: "2026-12-05T08:00:00Z",
    };
    client.searches.mockResolvedValue([search]);
    const { wrapper } = await page();
    await wrapper.get('[aria-label="Saved searches"]').trigger("click");
    expect(wrapper.text()).toContain("Saved searches");
  });

  it("lets the user add a saved search, which was impossible before", async () => {
    client.searches.mockResolvedValue([]);
    client.addSearch.mockResolvedValue({
      id: "s9", name: "python developer", query: "python developer", remote: null, types: [], interval_hours: 6,
      enabled: true, last_run: null, last_error: null, last_new: null, created_at: "2026-12-06T00:00:00Z",
      updated_at: "2026-12-06T00:00:00Z",
    });
    const { wrapper } = await page();
    await flushPromises();
    expect(wrapper.text()).toContain("No saved searches yet");
    await wrapper.get('[aria-label="Saved searches"]').trigger("click");
    await wrapper.get('input[placeholder="python developer"]').setValue("python developer");
    await wrapper.get("form.form").trigger("submit");
    await flushPromises();
    expect(client.addSearch).toHaveBeenCalledWith({
      name: "python developer", query: "python developer", remote: null, types: [], interval_hours: 6, enabled: true,
    });
  });

  it("opens resume drawer with ATS check when ats is not friendly", async () => {
    client.profile.mockResolvedValue({ resume_name: "cv.pdf", resume_text: "Python dev", skills: ["python"], updated_at: "2026-12-05T08:00:00Z", suggested: [], ats: { friendly: false, checked: "text", issues: [{ code: "font", severity: "warning", message: "Use standard fonts" }], checked_at: "2026-12-05T08:00:00Z" } });
    const { wrapper } = await page();
    await flushPromises();
    await wrapper.get('[aria-label="Resume and skills"]').trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("ATS-friendly");
    expect(wrapper.text()).toContain("Use standard fonts");
    expect(wrapper.text()).toContain("1 issue");
  });

  it("shows ATS-friendly badge when ats is friendly", async () => {
    client.profile.mockResolvedValue({ resume_name: "cv.pdf", resume_text: "Python dev", skills: ["python"], updated_at: "2026-12-05T08:00:00Z", suggested: [], ats: { friendly: true, checked: "docx", issues: [], checked_at: "2026-12-05T08:00:00Z" } });
    const { wrapper } = await page();
    await flushPromises();
    await wrapper.get('[aria-label="Resume and skills"]').trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("ATS-friendly");
  });

  it("shows 'Make ATS-friendly' when ats not friendly and has tools permission", async () => {
    client.profile.mockResolvedValue({ resume_name: "cv.pdf", resume_text: "Python dev", skills: ["python"], updated_at: "2026-12-05T08:00:00Z", suggested: [], ats: { friendly: false, checked: "text", issues: [], checked_at: "2026-12-05T08:00:00Z" } });
    const { wrapper } = await page();
    await flushPromises();
    await wrapper.get('[aria-label="Resume and skills"]').trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Make ATS-friendly");
  });

  it("shows 'tools permission' message when ats not friendly but lacks tools.execute", async () => {
    const accountWithoutTools = makeAccount({ permissions: ["chat.use", "files.download"] });
    const pinia = createPinia();
    setActivePinia(pinia);
    useAuthStore().account = accountWithoutTools;
    client.profile.mockResolvedValue({ resume_name: "cv.pdf", resume_text: "Python dev", skills: ["python"], updated_at: "2026-12-05T08:00:00Z", suggested: [], ats: { friendly: false, checked: "text", issues: [], checked_at: "2026-12-05T08:00:00Z" } });
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: "/jobs", component: JobsView }] });
    await router.push("/jobs");
    const wrapper = mount(JobsView, { global: { plugins: [pinia, router] }, attachTo: document.body });
    await flushPromises();
    await wrapper.get('[aria-label="Resume and skills"]').trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("tools permission");
  });
});

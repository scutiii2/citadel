import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api/http";
import { useAuthStore } from "../../stores/auth";
import { makeAccount } from "../../testing/account";
import { proposalsClient, type Proposal } from "../proposals/api/ProposalsClient";
import { brainClient, type BrainFile, type BrainFileRow, type BrainSummary, type SearchHit } from "./api/BrainClient";
import NotesView from "./NotesView.vue";
import { useBrainStore } from "./stores/brain";

vi.mock("./api/BrainClient", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api/BrainClient")>()),
  brainClient: { list: vi.fn(), get: vi.fn(), history: vi.fn(), create: vi.fn(), update: vi.fn(), revert: vi.fn(), remove: vi.fn(), search: vi.fn(), summary: vi.fn() },
}));

vi.mock("../proposals/api/ProposalsClient", () => ({
  proposalsClient: { list: vi.fn(), get: vi.fn(), accept: vi.fn(), decline: vi.fn() },
}));
vi.mock("../proposals/components/ProposalsDialog.vue", () => ({
  default: { props: ["open"], emits: ["close", "done"], template: '<button data-test="proposals-dialog" @click="$emit(\'done\', \'Kept as a file.\')">dialog</button>' },
}));

vi.mock("../sharing/components/ShareDialog.vue", () => ({
  default: {
    props: ["open", "target"],
    template: '<div data-test="share-dialog">{{ target.kind }} {{ target.fileId }} {{ target.headings.join("|") }}</div>',
  },
}));

const client = vi.mocked(brainClient);

const row = (id: string, title: string, extra: Partial<BrainFileRow> = {}): BrainFileRow => ({
  id, title, folder: "", tags: [], source: "manual", last_editor: "user", agent_editable: false, edited: false, revision: 1,
  created_at: "2026-01-01T00:00:00", updated_at: "2026-01-01T00:00:00", chars: 5, warning: null, shared_from: "", ...extra,
});
const full = (id: string, title: string, body = "text", extra: Partial<BrainFileRow> = {}): BrainFile => {
  const { chars: _chars, ...rest } = row(id, title, extra);
  return { ...rest, body };
};
const SUMMARY: BrainSummary = { files: 2, bytes: 1200, skipped: 0, max_files: 500, max_total_bytes: 5_000_000, max_record_chars: 20_000 };

let wrapper: VueWrapper | null = null;

async function setup(files: BrainFileRow[] = [], options: { folders?: string[]; summary?: Partial<BrainSummary> } = {}) {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().account = makeAccount();
  client.list.mockResolvedValue({ files, folders: options.folders ?? [] });
  client.summary.mockResolvedValue({ ...SUMMARY, ...options.summary });
  wrapper = mount(NotesView, { attachTo: document.body, global: { plugins: [pinia] } });
  await flushPromises();
  return wrapper;
}

const realShowModal = HTMLDialogElement.prototype.showModal;
const realClose = HTMLDialogElement.prototype.close;

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.mocked(proposalsClient).list.mockResolvedValue([]);
  // jsdom does not implement <dialog>.showModal; give it the open flag the component reads.
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
});
afterEach(() => {
  vi.useRealTimers();
  HTMLDialogElement.prototype.showModal = realShowModal;
  HTMLDialogElement.prototype.close = realClose;
  wrapper?.unmount();
  wrapper = null;
});

const buttonByText = (w: VueWrapper, text: string) => w.findAll("button").find((b) => b.text() === text);
// The confirm button draws its label letter by letter, so it is found by class, not by text.
const confirm = () => document.body.querySelector<HTMLButtonElement>("dialog[open] .confirm");
const cancel = () => document.body.querySelector<HTMLButtonElement>("dialog[open] button.cancel");
const rows = (w: VueWrapper) => w.findAll("ul[aria-label='Files'] li");
const title = (w: VueWrapper) => w.get('input[aria-label="Title"]');
const text = (w: VueWrapper) => w.get('textarea[aria-label="File text"]');
async function open(w: VueWrapper, id: string) {
  await w.get(`[data-file-id="${id}"]`).trigger("click");
  await flushPromises();
}

async function edit(w: VueWrapper) {
  await buttonByText(w, "Edit note")!.trigger("click");
  await flushPromises();
}

async function more(w: VueWrapper, action: string) {
  await buttonByText(w, "More")!.trigger("click");
  await buttonByText(w, action)!.trigger("click");
}

describe("NotesView", () => {
  it("guides users to the existing create action only when there are no files or search query", async () => {
    const w = await setup();
    expect(w.get(".first-note").text()).toContain("Write your first note");
    expect(w.findAll('button[aria-label="New note"]')).toHaveLength(1);
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    client.search.mockResolvedValueOnce({ results: [] });
    await w.get('input[aria-label="Search notes"]').setValue("tea");
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
    expect(w.find(".first-note").exists()).toBe(false);
    expect(w.text()).toContain("No notes match your search.");
  });

  it("shares the saved file, listing its headings for a section", async () => {
    client.get.mockResolvedValue(full("a", "Tea", "# Brewing\nSteep.\n## Storage\nDry."));
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    await more(w, "Share a copy…");
    expect(w.get('[data-test="share-dialog"]').text()).toBe("file a Brewing|Storage");
  });

  it("hides file actions while editing and returns to the saved note after discarding", async () => {
    client.get.mockResolvedValue(full("a", "Tea", "Body"));
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    await edit(w);
    await text(w).setValue("Edited");
    expect(buttonByText(w, "More")).toBeUndefined();
    await buttonByText(w, "Cancel")!.trigger("click");
    await flushPromises();
    expect(confirm()).not.toBeNull();
    confirm()!.click();
    await flushPromises();
    expect(w.get(".reader-text").text()).toBe("Body");
    expect(client.update).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(buttonByText(w, "Edit note")!.element);
  });

  it("lists the server's files and shows the quota", async () => {
    const w = await setup([row("a", "Tea"), row("b", "Plan")]);
    expect(rows(w).map((r) => r.text())[0]).toContain("Tea");
    expect(rows(w)).toHaveLength(2);
    expect(w.get('[data-test="quota"]').text()).toContain("2 of 500 files");
    expect(w.get('[data-test="quota"]').text()).not.toContain("full");
  });

  it("warns in words when the quota is nearly full, and refuses a new file when it is full", async () => {
    const near = await setup([row("a", "Tea")], { summary: { files: 410 } });
    expect(near.get('[data-test="quota"]').text()).toContain("nearly full");
    near.unmount();
    const w = await setup([row("a", "Tea")], { summary: { files: 500 } });
    expect(w.get('[data-test="quota"]').text()).toContain("full");
    await w.get('button[aria-label="New note"]').trigger("click");
    expect(w.find('input[aria-label="Title"]').exists()).toBe(false);
    expect(w.get('[role="status"]').text()).toContain("full");
  });

  it("names files that could not be read", async () => {
    const w = await setup([row("a", "Tea")], { summary: { skipped: 2 } });
    expect(w.text()).toContain("2 files in your brain folder could not be read");
  });

  it("filters by tags, including tags projected from an existing folder", async () => {
    const w = await setup([
      row("a", "Top"), row("b", "Food", { tags: ["food"] }),
      row("c", "Tea", { folder: "tea", board_tags: ["tea"] }),
      row("d", "Archived", { tags: ["food"], archived: true }),
    ]);
    const filters = w.get('button[aria-label="Note filters"]');
    expect(filters.attributes("aria-expanded")).toBe("false");
    await filters.trigger("click");
    await buttonByText(w, "food")!.trigger("click");
    expect(rows(w).map(r => r.get(".file-title").text())).toEqual(["Food"]);
    await buttonByText(w, "tea")!.trigger("click");
    expect(rows(w).map(r => r.get(".file-title").text())).toEqual(["Food", "Tea"]);
    await buttonByText(w, "Archive")!.trigger("click");
    expect(rows(w).map(r => r.get(".file-title").text())).toEqual(["Archived"]);
    expect(w.find('[aria-label="Pin Archived"]').exists()).toBe(false);
    await buttonByText(w, "Clear")!.trigger("click");
    expect(buttonByText(w, "Archive")!.attributes("aria-pressed")).toBe("false");
    expect(buttonByText(w, "food")!.attributes("aria-pressed")).toBe("false");
    expect(rows(w)).toHaveLength(3);
  });

  it("searches the server after a pause, shows the snippet, and clearing restores the list", async () => {
    const w = await setup([row("a", "Tea"), row("b", "Plan")]);
    // Fake only the timers the page's pause uses, after setup: flushPromises needs the real setImmediate.
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const hit: SearchHit = { ...row("b", "Plan"), score: 2, snippet: "the plan for tea" };
    client.search.mockResolvedValue({ results: [hit] });
    await w.get('input[aria-label="Search notes"]').setValue("plan");
    expect(client.search).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
    expect(client.search).toHaveBeenCalledExactlyOnceWith("plan", { archived: false, tag: "" });
    expect(rows(w)).toHaveLength(1);
    expect(rows(w)[0]!.text()).toContain("the plan for tea");
    await w.get('input[aria-label="Search notes"]').setValue("");
    await flushPromises();
    expect(rows(w)).toHaveLength(2);
  });

  it("opens a file by fetching its text", async () => {
    client.get.mockResolvedValue(full("a", "Tea", "Green tea"));
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    expect(client.get).toHaveBeenCalledExactlyOnceWith("a");
    expect(w.get(".reader-heading h2").text()).toBe("Tea");
    expect(w.get(".reader-text").text()).toBe("Green tea");
    expect(w.find("textarea").exists()).toBe(false);
    await edit(w);
    expect(document.activeElement).toBe(title(w).element);
    expect((text(w).element as HTMLTextAreaElement).value).toBe("Green tea");
  });

  it("shows why a file could not be opened and can try again", async () => {
    client.get.mockRejectedValueOnce(new ApiError(404, "No such file."));
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    expect(w.get('[role="alert"]').text()).toContain("No such file.");
    client.get.mockResolvedValueOnce(full("a", "Tea", "Back"));
    await w.get('[role="alert"] button').trigger("click");
    await flushPromises();
    expect(w.get(".reader-text").text()).toBe("Back");
  });

  it("creates a top-level note using the selected tag", async () => {
    const w = await setup([row("b", "Food", { tags: ["food"] })]);
    await w.get('button[aria-label="Note filters"]').trigger("click");
    await buttonByText(w, "food")!.trigger("click");
    await w.get('button[aria-label="New note"]').trigger("click");
    await flushPromises();
    expect(w.find('input[aria-label="Folder"]').exists()).toBe(false);
    await title(w).setValue("  Rice ");
    await text(w).setValue("Boil it");
    client.create.mockResolvedValue(full("n", "Rice", "Boil it", { tags: ["food"] }));
    client.list.mockResolvedValue({ files: [row("n", "Rice", { tags: ["food"] })], folders: [] });
    await buttonByText(w, "Save note")!.trigger("click");
    await flushPromises();
    expect(client.create).toHaveBeenCalledExactlyOnceWith({ title: "Rice", body: "Boil it", tags: ["food"], folder: "" });
    expect(w.text()).toContain("Saved.");
    expect(rows(w)[0]!.text()).toContain("Rice");
  });

  it("a save sends only what changed, with the revision it opened", async () => {
    client.get.mockResolvedValue({ ...full("a", "Tea", "Green"), revision: 4 });
    const w = await setup([row("a", "Tea", { revision: 4 })]);
    await open(w, "a");
    await edit(w);
    await text(w).setValue("Green and black");
    client.update.mockResolvedValue({ ...full("a", "Tea", "Green and black"), revision: 5 });
    await buttonByText(w, "Save changes")!.trigger("click");
    await flushPromises();
    expect(client.update).toHaveBeenCalledExactlyOnceWith("a", { body: "Green and black" }, 4);
    expect(w.text()).toContain("Saved.");
    expect(w.find(".unsaved").exists()).toBe(false);
  });

  it("the agent switch is saved as agent_editable", async () => {
    client.get.mockResolvedValue(full("a", "Tea"));
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    await edit(w);
    await w.get('input[type="checkbox"]').setValue(true);
    client.update.mockResolvedValue({ ...full("a", "Tea"), agent_editable: true, revision: 2 });
    await buttonByText(w, "Save changes")!.trigger("click");
    await flushPromises();
    expect(client.update).toHaveBeenCalledExactlyOnceWith("a", { agent_editable: true }, 1);
  });

  it("a refused save offers the newer version or saving over it", async () => {
    client.get.mockResolvedValueOnce(full("a", "Tea", "Mine v1"));
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    await edit(w);
    await text(w).setValue("Mine v2");
    client.update.mockRejectedValueOnce(new ApiError(412, "This file changed since you opened it."));
    client.get.mockResolvedValueOnce({ ...full("a", "Tea", "Theirs", { last_editor: "agent" }), revision: 7 });
    await buttonByText(w, "Save changes")!.trigger("click");
    await flushPromises();
    expect(w.get(".conflict").text()).toContain("An agent changed this file after you opened it.");
    client.update.mockResolvedValueOnce({ ...full("a", "Tea", "Mine v2"), revision: 8 });
    await buttonByText(w, "Save mine anyway")!.trigger("click");
    await flushPromises();
    expect(client.update).toHaveBeenLastCalledWith("a", { body: "Mine v2" }, 7);
    expect(w.find(".conflict").exists()).toBe(false);
  });

  it("showing their version drops the user's edits", async () => {
    client.get.mockResolvedValueOnce(full("a", "Tea", "Mine v1"));
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    await edit(w);
    await text(w).setValue("Mine v2");
    client.update.mockRejectedValueOnce(new ApiError(412, "This file changed since you opened it."));
    client.get.mockResolvedValueOnce({ ...full("a", "Tea", "Theirs"), revision: 3 });
    await buttonByText(w, "Save changes")!.trigger("click");
    await flushPromises();
    await buttonByText(w, "Show their version (drops my changes)")!.trigger("click");
    expect((text(w).element as HTMLTextAreaElement).value).toBe("Theirs");
    expect(w.find(".conflict").exists()).toBe(false);
  });

  it("another failure shows the server's reason and keeps the edits", async () => {
    client.get.mockResolvedValue(full("a", "Tea"));
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    await edit(w);
    await text(w).setValue("More");
    client.update.mockRejectedValue(new ApiError(422, "Invalid note."));
    await buttonByText(w, "Save changes")!.trigger("click");
    await flushPromises();
    expect(w.get(".form-error").text()).toBe("Invalid note.");
    expect((text(w).element as HTMLTextAreaElement).value).toBe("More");
  });

  it("archives with the opened revision and restores from Archive", async () => {
    const note = full("a", "Tea");
    client.get.mockResolvedValueOnce(note);
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    const archived = { ...note, revision: 2, archived: true };
    client.update.mockResolvedValueOnce(archived);
    client.list.mockResolvedValueOnce({ files: [row("a", "Tea", { archived: true })], folders: [] });
    await more(w, "Archive note");
    await flushPromises();
    expect(client.update).toHaveBeenLastCalledWith("a", { archived: true }, 1);
    expect(rows(w)).toHaveLength(0);
    await buttonByText(w, "Archive")!.trigger("click");
    client.get.mockResolvedValueOnce(archived);
    await open(w, "a");
    client.update.mockResolvedValueOnce({ ...note, revision: 3 });
    client.list.mockResolvedValueOnce({ files: [row("a", "Tea")], folders: [] });
    await more(w, "Move to Notes");
    await flushPromises();
    expect(client.update).toHaveBeenLastCalledWith("a", { archived: false }, 2);
    expect(rows(w)).toHaveLength(0);
  });

  it("loads history on demand and restores its content through a revision-checked save", async () => {
    const note = { ...full("a", "Tea", "Current"), revision: 2 };
    client.get.mockResolvedValueOnce(note);
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    client.history.mockResolvedValueOnce({ ...note, history: [
      { revision: 1, updated_at: note.updated_at, title: "First title", body: "First body", tags: ["tea"] },
    ] });
    await more(w, "Version history");
    await flushPromises();
    expect(client.history).toHaveBeenCalledExactlyOnceWith("a");
    await buttonByText(w, "Use version")!.trigger("click");
    expect((text(w).element as HTMLTextAreaElement).value).toBe("First body");
    expect(client.update).not.toHaveBeenCalled();
    client.update.mockResolvedValueOnce({ ...note, title: "First title", body: "First body", tags: ["tea"], revision: 3 });
    await buttonByText(w, "Save changes")!.trigger("click");
    await flushPromises();
    expect(client.update).toHaveBeenCalledExactlyOnceWith("a", { title: "First title", body: "First body", tags: ["tea"] }, 2);
  });

  it("an agent's file shows the warning, and restore asks first and waits for a clean editor", async () => {
    const agent = { source: "automatic", last_editor: "user", edited: true, warning: "Written by an agent. Editing it may break the agent that uses it." } as const;
    client.get.mockResolvedValue({ ...full("a", "Plan", "Steps", agent), revision: 3 });
    const w = await setup([row("a", "Plan", { ...agent, revision: 3 })]);
    await open(w, "a");
    expect(w.get('[data-test="agent-warning"]').text()).toContain("may break the agent that uses it");
    await more(w, "Restore original");
    await flushPromises();
    client.revert.mockResolvedValue({ ...full("a", "Plan", "Original steps", { ...agent, edited: false }), revision: 4 });
    confirm()!.click();
    await flushPromises();
    expect(client.revert).toHaveBeenCalledExactlyOnceWith("a", 3);
    expect(w.get(".reader-text").text()).toBe("Original steps");
    expect(w.text()).toContain("Original text restored.");
  });

  it("deleting asks first, then removes the file and shows the list", async () => {
    client.get.mockResolvedValue(full("a", "Tea"));
    const w = await setup([row("a", "Tea"), row("b", "Plan")]);
    await open(w, "a");
    await more(w, "Delete this file");
    await flushPromises();
    expect(client.remove).not.toHaveBeenCalled();
    client.remove.mockResolvedValue(undefined);
    client.list.mockResolvedValue({ files: [row("b", "Plan")], folders: [] });
    confirm()!.click();
    await flushPromises();
    expect(client.remove).toHaveBeenCalledExactlyOnceWith("a");
    expect(w.text()).toContain("File deleted.");
    expect(rows(w)).toHaveLength(1);
    expect(w.find('input[aria-label="Title"]').exists()).toBe(false);
  });

  it("asks before closing a file with unsaved edits", async () => {
    client.get.mockImplementation(async (id: string) => full(id, id === "a" ? "Tea" : "Plan", "Body"));
    const w = await setup([row("a", "Tea"), row("b", "Plan")]);
    await open(w, "a");
    await edit(w);
    await text(w).setValue("Edited");
    await w.get('dialog.record-drawer[open] button.close').trigger("click");
    await flushPromises();
    expect(client.get).toHaveBeenCalledTimes(1);
    expect(document.body.querySelector('dialog[open][aria-label="Discard changes?"]')).not.toBeNull();
    cancel()!.click();
    await flushPromises();
    expect((text(w).element as HTMLTextAreaElement).value).toBe("Edited");
    await w.get('dialog.record-drawer[open] button.close').trigger("click");
    await flushPromises();
    confirm()!.click();
    await flushPromises();
    expect(w.find('dialog.record-drawer[open]').exists()).toBe(false);
    await open(w, "b");
    expect(w.get(".reader-heading h2").text()).toBe("Plan");
  });

  it("pins files on this device and scopes them to the account", async () => {
    const w = await setup([row("a", "Tea"), row("b", "Plan")]);
    const account = useAuthStore().account!;
    await w.get('[aria-label="Pin Plan"]').trigger("click");
    expect(w.find('[aria-label="Pinned"] [data-file-id="b"]').exists()).toBe(true);
    expect(client.get).not.toHaveBeenCalled();
    useAuthStore().account = makeAccount({ id: account.id + 1 });
    await flushPromises();
    expect(w.find('[aria-label="Pinned"]').exists()).toBe(false);
    useAuthStore().account = account;
    await flushPromises();
    expect(w.find('[aria-label="Pinned"] [data-file-id="b"]').exists()).toBe(true);
    await w.get('[aria-label="Pin Plan"]').trigger("click");
    expect(w.find('[aria-label="Pinned"]').exists()).toBe(false);
  });

  it("a failed load shows the reason with a way to try again", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    useAuthStore().account = makeAccount();
    client.list.mockRejectedValueOnce(new ApiError(503, "Storage is unavailable"));
    client.summary.mockResolvedValue(SUMMARY);
    wrapper = mount(NotesView, { attachTo: document.body, global: { plugins: [pinia] } });
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("Storage is unavailable");
    client.list.mockResolvedValue({ files: [row("a", "Tea")], folders: [] });
    await wrapper.get('[role="alert"] button').trigger("click");
    await flushPromises();
    expect(rows(wrapper)).toHaveLength(1);
  });

  it("ignores an open reply from a previous account", async () => {
    let finish!: (file: BrainFile) => void;
    client.get.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    useAuthStore().account = null;
    client.list.mockResolvedValue({ files: [], folders: [] });
    useAuthStore().account = makeAccount();
    finish(full("a", "Tea", "Private text"));
    await flushPromises();
    expect(w.find('textarea[aria-label="File text"]').exists()).toBe(false);
    expect(rows(w)).toHaveLength(0);
  });

  it("drops a pending save when the account changes", async () => {
    let finish!: (file: BrainFile) => void;
    client.get.mockResolvedValueOnce(full("a", "Tea"));
    client.update.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const w = await setup([row("a", "Tea")]);
    await open(w, "a");
    await edit(w);
    await text(w).setValue("Private draft");
    await buttonByText(w, "Save changes")!.trigger("click");
    expect(client.update).toHaveBeenCalledTimes(1);
    useAuthStore().account = null;
    client.list.mockResolvedValue({ files: [], folders: [] });
    useAuthStore().account = makeAccount();
    finish(full("a", "Tea", "Private draft"));
    await flushPromises();
    expect(w.find('textarea[aria-label="File text"]').exists()).toBe(false);
    expect(w.text()).not.toContain("Saved.");
    expect(rows(w)).toHaveLength(0);
  });

  it("drops an older search reply while a new query is being typed", async () => {
    let finish!: (result: { results: SearchHit[] }) => void;
    client.search.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const w = await setup([row("a", "Tea")]);
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const input = w.get('input[aria-label="Search notes"]');
    await input.setValue("first");
    await vi.advanceTimersByTimeAsync(300);
    await input.setValue("second");
    finish({ results: [{ ...row("a", "Tea"), score: 2, snippet: "Old result" }] });
    await flushPromises();
    expect(w.text()).not.toContain("Old result");
  });

  it("drops the files from memory when the page goes away", async () => {
    const w = await setup([row("a", "Tea")]);
    const store = useBrainStore();
    expect(store.files).toHaveLength(1);
    w.unmount();
    wrapper = null;
    expect(store.files).toEqual([]);
  });
});

it("shows no Suggestions button when nothing waits", async () => {
  const w = await setup();
  expect(w.find("button.suggestions-btn").exists()).toBe(false);
});

it("shows the count, opens the dialog, and reloads the files after a keep", async () => {
  const row = (id: string): Proposal => ({
    id, title: "Tea", folder: "", tags: [], chat_id: "chat", item_ids: [], status: "pending",
    created_at: "2026-01-01T00:00:00Z", decided_at: null, result_id: null, chars: 9,
  });
  vi.mocked(proposalsClient).list.mockResolvedValue([row("p1"), row("p2")]);
  const w = await setup();
  const open = w.get('button[aria-label="Suggestions (2)"]');
  client.list.mockClear();
  await open.trigger("click");
  await w.get("[data-test='proposals-dialog']").trigger("click");
  await flushPromises();
  expect(w.find("[data-test='proposals-dialog']").exists()).toBe(false);
  expect(w.text()).toContain("Kept as a file.");
  expect(client.list).toHaveBeenCalled();
});

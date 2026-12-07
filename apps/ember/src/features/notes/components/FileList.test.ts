import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import type { BrainFileRow, SearchHit } from "../api/BrainClient";
import FileList from "./FileList.vue";

const row = (id: string, title: string, extra: Partial<BrainFileRow> = {}): BrainFileRow => ({
  id, title, folder: "", tags: [], source: "manual", last_editor: "user", agent_editable: false, edited: false, revision: 1,
  created_at: "2026-01-01T00:00:00", updated_at: "2026-01-01T00:00:00", chars: 5, warning: null, shared_from: "", ...extra,
});

function mountList(props: Record<string, unknown> = {}) {
  const wrapper = mount(FileList, {
    props: {
      rows: [row("a", "Tea notes", { folder: "food", tags: ["tea"], board_tags: ["tea", "food"] }), row("b", "Plan", { source: "automatic" })],
      pinned: new Set<string>(), isSearch: false, searchBusy: false, searchError: "",
      ...props,
    },
  });
  return wrapper;
}

const rowsOf = (w: ReturnType<typeof mountList>) => w.findAll("ul[aria-label='Files'] li");

describe("FileList", () => {
  it("opens actions for the right-clicked archived note and dispatches the selected action", async () => {
    const w = mountList({ archived: true });
    await rowsOf(w)[1]!.trigger("contextmenu", { button: 2, clientX: 20, clientY: 40 });
    await flushPromises();
    const menu = document.querySelector('[aria-label="Note actions"]')!;
    expect(menu.textContent).toContain("Move to Notes");
    expect(menu.querySelector('[data-id="pin"]')).toBeNull();
    menu.querySelector<HTMLButtonElement>('[data-id="archive"]')!.click();
    expect(w.emitted("action")).toEqual([["b", "archive"]]);
    expect(w.emitted("select")).toBeUndefined();
    w.unmount();
  });

  it("lists the rows with legacy and actual tags and an agent mark", () => {
    const w = mountList();
    expect(rowsOf(w)).toHaveLength(2);
    expect(rowsOf(w)[0]!.text()).toContain("Tea notes");
    expect(rowsOf(w)[0]!.text()).toContain("food");
    expect(rowsOf(w)[0]!.text()).toContain("tea");
    expect(rowsOf(w)[1]!.find('[aria-label="Written by an agent"]').exists()).toBe(true);
  });

  it("marks shared, edited and agent-editable files", () => {
    const w = mountList({ rows: [row("a", "S", { source: "shared", shared_from: "bo", edited: true }), row("b", "E", { agent_editable: true })] });
    expect(rowsOf(w)[0]!.text()).toContain("Shared by bo");
    expect(rowsOf(w)[0]!.text()).toContain("Edited");
    expect(rowsOf(w)[1]!.text()).toContain("Agents can edit");
  });

  it("selecting a row says which", async () => {
    const w = mountList();
    await w.get('[data-file-id="b"]').trigger("click");
    expect(w.emitted("select")).toEqual([["b"]]);
  });

  it("shows pinned cards first and keeps Pin separate from Open", async () => {
    const w = mountList({ pinned: new Set(["b"]) });
    const pin = w.get('[aria-label="Pinned"] [aria-label="Pin Plan"]');
    expect(rowsOf(w)[0]!.text()).toContain("Plan");
    expect(pin.attributes("aria-pressed")).toBe("true");
    await pin.trigger("click");
    expect(w.emitted("pin")).toEqual([["b"]]);
    expect(w.emitted("select")).toBeUndefined();
  });

  it("shows search results with their snippet", () => {
    const hit: SearchHit = { ...row("a", "Tea notes", { preview: "opening text" }), score: 2, snippet: "green tea steeps" };
    const w = mountList({ rows: [hit], isSearch: true });
    expect(w.text()).toContain("Search results");
    expect(rowsOf(w)[0]!.text()).toContain("green tea steeps");
    expect(rowsOf(w)[0]!.text()).not.toContain("opening text");
  });

  it("explains an empty list and an empty search", () => {
    expect(mountList({ rows: [] }).text()).toContain("No files here yet.");
    const searched = mountList({ rows: [], isSearch: true });
    expect(searched.text()).toContain("No notes match your search.");
  });

  it("shows a search that is running and one that failed", () => {
    expect(mountList({ searchBusy: true }).get('[role="status"]').text()).toContain("Searching");
    expect(mountList({ searchError: "Invalid brain request." }).get('[role="alert"]').text()).toBe("Invalid brain request.");
  });

  it("shows listing previews even outside search", () => {
    const w = mountList({ rows: [row("a", "Tea notes", { preview: "opening text" })] });
    expect(rowsOf(w)[0]!.text()).toContain("opening text");
  });
});

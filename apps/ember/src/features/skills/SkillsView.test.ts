import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api/http";
import { skillsClient, type Skill } from "./api/SkillsClient";
import SkillsView from "./SkillsView.vue";

vi.mock("./api/SkillsClient", () => ({
  skillsClient: { list: vi.fn(), setStatus: vi.fn(), update: vi.fn(), reviewUpdate: vi.fn(), remove: vi.fn() },
  SKILL_LIMITS: { title: 80, when_to_use: 300, steps: 1200, tools: 200 },
}));
vi.mock("../sharing/components/ShareDialog.vue", () => ({
  default: { props: ["open", "target"], template: '<div data-test="share-dialog">{{ target.kind }} {{ target.skillId }}</div>' },
}));

const client = vi.mocked(skillsClient);
const skill = (id: number, status: Skill["status"], extra: Partial<Skill> = {}): Skill => ({
  id, title: `Skill ${id}`, when_to_use: "an app is hung", steps: "stop it, then start it", tools: "tool_srv_stopApp",
  status, successes: 0, failures: 0, created_at: "2026-10-25T00:00:00Z", failing: false, ...extra,
});
const suggestion = {
  id: "proposal", reason: "Add a verification step.", stale: false,
  text: { title: "Skill 1", when_to_use: "an app is hung", steps: "restart it and verify health", tools: "tool_srv_stopApp" },
};
let wrapper: VueWrapper;
const realShow = HTMLDialogElement.prototype.showModal;
const realClose = HTMLDialogElement.prototype.close;
beforeEach(() => {
  vi.resetAllMocks();
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); };
});
afterEach(() => {
  wrapper?.unmount();
  HTMLDialogElement.prototype.showModal = realShow;
  HTMLDialogElement.prototype.close = realClose;
});
async function setup(skills: Skill[]) {
  client.list.mockResolvedValueOnce(skills);
  wrapper = mount(SkillsView, { attachTo: document.body });
  await flushPromises();
}
const button = (text: string) => wrapper.findAll("button").find(b => b.text() === text)!;
const card = (title: string) => wrapper.get(`button[aria-label="Open ${title}"]`);
const editor = () => wrapper.get('form[aria-label="Skill editor"]');
const filter = () => wrapper.get('button[aria-label="Skill filters"]');
const state = (label: string) => wrapper.get("#skill-filters").findAll("button").find(b => b.text().startsWith(label + " ("))!;
const field = (label: string) => {
  const caption = editor().findAll("label").find(item => item.text().startsWith(label))!;
  const id = caption.attributes("for");
  return id ? editor().get("#" + id) : caption.get("input");
};
async function edit(title = "Skill 1") {
  await card(title).trigger("click");
  expect(wrapper.get('dialog[aria-label="Skill"] h2').text()).toBe(title);
  await button("Edit skill").trigger("click");
  expect(wrapper.get('dialog[aria-label="Edit skill"]').attributes("open")).toBeDefined();
}

describe("SkillsView", () => {
  it("targets the right-clicked skill and asks before deleting it", async () => {
    await setup([skill(1, "active"), skill(2, "active")]);
    await card("Skill 2").trigger("contextmenu", { button: 2, clientX: 20, clientY: 40 });
    document.querySelector<HTMLButtonElement>('[aria-label="Skill actions"] [data-id="delete"]')!.click();
    await flushPromises();
    expect(client.remove).not.toHaveBeenCalled();
    client.remove.mockResolvedValue(undefined);
    await button("Delete skill").trigger("click");
    expect(client.remove).toHaveBeenCalledWith(2);
  });

  it("selects all states by default, filters with pills, and resets states independently of search", async () => {
    await setup([skill(1, "proposed"), skill(2, "active", { successes: 2, when_to_use: "a service is offline" }), skill(3, "retired")]);
    expect(wrapper.get('section[aria-label="Waiting for approval"]').text()).toContain("Skill 1");
    expect(wrapper.get('section[aria-label="Active"]').text()).toContain("2 worked");
    expect(wrapper.get('section[aria-label="Retired"]').text()).toContain("Skill 3");
    expect(filter().attributes("aria-expanded")).toBe("false");

    await filter().trigger("click");
    await state("Waiting for approval").trigger("click");
    await state("Active").trigger("click");
    expect(wrapper.get('section[aria-label="Retired"]').text()).toContain("Skill 3");
    expect(wrapper.findAll("article")).toHaveLength(1);
    await button("Reset").trigger("click");
    expect(wrapper.findAll("article")).toHaveLength(3);
    const search = wrapper.get('input[aria-label="Search skills"]');
    await search.setValue("offline");
    expect(wrapper.findAll("article").map(item => item.attributes("aria-label"))).toEqual(["Skill 2"]);
    await search.setValue("stop it");
    expect(wrapper.text()).toContain("No skills match your search");
    await button("Clear filters").trigger("click");
    expect(wrapper.findAll("article")).toHaveLength(3);
  });

  it("keeps approval explicit and moves a proposed skill into Active", async () => {
    await setup([skill(1, "proposed")]);
    client.setStatus.mockResolvedValue(skill(1, "active"));
    expect(client.setStatus).not.toHaveBeenCalled();
    await card("Skill 1").trigger("click");
    await button("Approve skill").trigger("click");
    await flushPromises();
    expect(client.setStatus).toHaveBeenCalledWith(1, "active");
    expect(wrapper.get('section[aria-label="Active"]').text()).toContain("Skill 1");
    expect(wrapper.text()).toContain("Skill approved.");
  });

  it("rejects, retires and sends retired skills back for review", async () => {
    await setup([skill(1, "proposed"), skill(2, "active")]);
    client.setStatus.mockImplementation(async (id, status) => skill(id, status));
    await card("Skill 1").trigger("click");
    await button("Reject").trigger("click");
    await flushPromises();
    await card("Skill 2").trigger("click");
    await wrapper.get(".manage summary").trigger("click");
    await button("Retire skill").trigger("click");
    await flushPromises();
    await card("Skill 1").trigger("click");
    await button("Send back for review").trigger("click");
    await flushPromises();
    expect(client.setStatus.mock.calls).toEqual([[1, "retired"], [2, "retired"], [1, "proposed"]]);
  });

  it("shares saved text from the drawer", async () => {
    await setup([skill(1, "active")]);
    await card("Skill 1").trigger("click");
    await wrapper.get(".manage summary").trigger("click");
    await button("Share a copy…").trigger("click");
    expect(wrapper.get('[data-test="share-dialog"]').text()).toBe("skill 1");
  });

  it("asks before deleting and allows retry after a refusal", async () => {
    await setup([skill(1, "active")]);
    client.remove.mockRejectedValueOnce(new Error("Skill storage is unavailable")).mockResolvedValueOnce(undefined);
    await card("Skill 1").trigger("click");
    await wrapper.get(".manage summary").trigger("click");
    await wrapper.get('button[aria-label="Delete skill Skill 1"]').trigger("click");
    const confirm = () => wrapper.get('dialog[aria-label="Delete this skill?"]');
    expect(client.remove).not.toHaveBeenCalled();
    await confirm().get("button.confirm").trigger("click");
    await flushPromises();
    expect(confirm().text()).toContain("unavailable");
    await confirm().get("button.confirm").trigger("click");
    await flushPromises();
    expect(client.remove).toHaveBeenCalledWith(1);
    expect(wrapper.text()).toContain("No skills yet");
  });

  it("edits the skill in its drawer and moves focus to the title", async () => {
    await setup([skill(1, "active", { successes: 1, failures: 3, failing: true })]);
    expect(wrapper.get("article").text()).toContain("Often fails");
    await edit();
    expect(document.activeElement).toBe(field("Title").element);
    expect((field("Steps").element as HTMLTextAreaElement).value).toBe("stop it, then start it");
    expect(wrapper.text()).toContain("no longer offered this skill");
    expect(button("Share a copy…")).toBeUndefined();

    await field("Title").setValue("Reboot an app");
    await field("Steps").setValue("restart it and verify health");
    client.update.mockResolvedValue(skill(1, "active", { title: "Reboot an app", steps: "restart it and verify health" }));
    await editor().trigger("submit");
    await flushPromises();

    expect(client.update).toHaveBeenCalledWith(1, {
      title: "Reboot an app", when_to_use: "an app is hung", steps: "restart it and verify health", tools: "tool_srv_stopApp",
    });
    expect(wrapper.get("article").text()).not.toContain("Often fails");
    expect(wrapper.text()).toContain("counts started over");
  });

  it("guards drafts, empty fields and server refusals", async () => {
    await setup([skill(1, "proposed")]);
    await edit();
    await field("Steps").setValue(" ");
    expect(button("Save changes").attributes("disabled")).toBeDefined();
    await editor().trigger("submit");
    expect(client.update).not.toHaveBeenCalled();
    await field("Steps").setValue("A revised step");
    client.update.mockRejectedValue(new Error("Another skill already has that title."));
    await editor().trigger("submit");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("already has that title");
    await button("Cancel").trigger("click");
    const confirm = wrapper.get('dialog[aria-label="Discard your changes?"]');
    await confirm.get("button.cancel").trigger("click");
    expect((field("Steps").element as HTMLTextAreaElement).value).toBe("A revised step");
    await button("Cancel").trigger("click");
    await confirm.get("button.confirm").trigger("click");
    expect(wrapper.find('form[aria-label="Skill editor"]').exists()).toBe(false);
  });

  it("compares and applies a revision without creating another active card", async () => {
    await setup([skill(1, "active", { pending_update: suggestion })]);
    const review = wrapper.get('button[aria-label="Review update to Skill 1"]');
    await review.trigger("click");
    const dialog = wrapper.get('dialog[aria-label="Review skill update"]');
    expect(dialog.text()).toContain("stop it, then start it");
    expect(dialog.text()).toContain("restart it and verify health");
    client.reviewUpdate.mockResolvedValue(skill(1, "active", { ...suggestion.text, pending_update: null }));
    await button("Apply update").trigger("click");
    await flushPromises();
    expect(client.reviewUpdate).toHaveBeenCalledWith(1, "proposal", "apply");
    expect(wrapper.find('section[aria-label="Waiting for approval"]').exists()).toBe(false);
    expect(wrapper.findAll('section[aria-label="Active"] article')).toHaveLength(1);
  });

  it("reloads a conflicted review and lets the user dismiss it", async () => {
    const record = skill(1, "active", { pending_update: suggestion });
    await setup([record]);
    await wrapper.get('button[aria-label="Review update to Skill 1"]').trigger("click");
    client.reviewUpdate.mockRejectedValueOnce(new ApiError(409, "The skill changed.")).mockResolvedValueOnce(skill(1, "active"));
    client.list.mockResolvedValueOnce([{ ...record, steps: "My newer edit.", pending_update: { ...suggestion, stale: true } }]);
    await button("Apply update").trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("The skill changed.");
    expect(button("Apply update").attributes("disabled")).toBeDefined();
    await button("Dismiss update").trigger("click");
    await flushPromises();
    expect(client.reviewUpdate).toHaveBeenLastCalledWith(1, "proposal", "dismiss");
  });

  it("offers a retry when the list cannot load", async () => {
    client.list.mockRejectedValueOnce(new Error("offline"));
    wrapper = mount(SkillsView, { attachTo: document.body });
    await flushPromises();
    expect(wrapper.text()).toContain("Could not load skills");
    client.list.mockResolvedValue([skill(1, "proposed")]);
    await button("Try again").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Skill 1");
  });
});

import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { jobsSettingsClient } from "../api/JobsSettingsClient";
import JobsSettingsView from "./JobsSettingsView.vue";

beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close ??= function () { this.removeAttribute("open"); };
});
afterEach(() => vi.restoreAllMocks());

async function mounted(settings = { key_set: true, limit: 150, used: 3 }) {
  vi.spyOn(jobsSettingsClient, "get").mockResolvedValue(settings);
  const wrapper = mount(JobsSettingsView, { attachTo: document.body });
  await flushPromises();
  return wrapper;
}

describe("JobsSettingsView", () => {
  it("says whether a key is saved and never shows it", async () => {
    const wrapper = await mounted();
    expect(wrapper.get('[data-test="key-status"]').text()).toContain("Key saved");
    expect(wrapper.get<HTMLInputElement>("input[type=password]").element.value).toBe("");
    wrapper.unmount();
  });

  it("sends only changed fields on save and never pre-fills the key", async () => {
    const save = vi.spyOn(jobsSettingsClient, "save").mockResolvedValue({ key_set: true, limit: 200, used: 3 });
    const wrapper = await mounted({ key_set: false, limit: 150, used: 0 });
    const input = wrapper.get<HTMLInputElement>("input[type=password]");
    await input.setValue("  my-key  ");
    const budget = wrapper.get<HTMLInputElement>("#budget");
    await budget.setValue("200");
    await wrapper.get('[data-test="form"]').trigger("submit");
    await flushPromises();
    expect(save).toHaveBeenCalledExactlyOnceWith({ key: "my-key", limit: 200 });
    expect(input.element.value).toBe("");
    expect(wrapper.get('[data-test="key-status"]').text()).toContain("Key saved");
    wrapper.unmount();
  });

  it("tests the saved key and shows ok with count or error text", async () => {
    vi.spyOn(jobsSettingsClient, "test").mockResolvedValue({ ok: true, count: 7 });
    const wrapper = await mounted();
    await wrapper.get('[data-test="test-key"]').trigger("click");
    await flushPromises();
    expect(wrapper.get('[data-test="notice"]').text()).toContain("7 jobs found");
    vi.spyOn(jobsSettingsClient, "test").mockResolvedValue({ ok: false, message: "JSearch rejected the key" });
    await wrapper.get('[data-test="test-key"]').trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("rejected");
    wrapper.unmount();
  });

  it("disables Test while a draft is typed", async () => {
    const wrapper = await mounted();
    await wrapper.get<HTMLInputElement>("input[type=password]").setValue("draft");
    expect(wrapper.get('[data-test="test-key"]').attributes("disabled")).toBeDefined();
    wrapper.unmount();
  });
});

import { flushPromises, mount } from "@vue/test-utils";
import { ConfirmModal } from "@citadel/ui";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { watchSettingsClient } from "../api/WatchSettingsClient";
import WatchSettingsView from "./WatchSettingsView.vue";

beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close ??= function () { this.removeAttribute("open"); };
});
afterEach(() => vi.restoreAllMocks());

async function mounted(tokenSet = true) {
  vi.spyOn(watchSettingsClient, "get").mockResolvedValue({ token_set: tokenSet });
  const wrapper = mount(WatchSettingsView, { attachTo: document.body });
  await flushPromises();
  return wrapper;
}

describe("WatchSettingsView", () => {
  it("says whether a token is saved and never shows it", async () => {
    const wrapper = await mounted();
    expect(wrapper.get('[data-test="token-status"]').text()).toContain("Token saved");
    expect(wrapper.get<HTMLInputElement>("input[type=password]").element.value).toBe("");
    wrapper.unmount();
  });

  it("saves the typed token and clears the field", async () => {
    const save = vi.spyOn(watchSettingsClient, "save").mockResolvedValue({ token_set: true });
    const wrapper = await mounted(false);
    const input = wrapper.get<HTMLInputElement>("input[type=password]");
    await input.setValue("  my-token  ");
    await wrapper.get('[data-test="form"]').trigger("submit");
    await flushPromises();
    expect(save).toHaveBeenCalledExactlyOnceWith("my-token");
    expect(input.element.value).toBe("");
    expect(wrapper.get('[data-test="token-status"]').text()).toContain("Token saved");
    wrapper.unmount();
  });

  it("tests the saved token without saving, and not while a draft is typed", async () => {
    const save = vi.spyOn(watchSettingsClient, "save");
    vi.spyOn(watchSettingsClient, "test").mockResolvedValue({ ok: false, message: "TMDB rejected the token" });
    const wrapper = await mounted();
    await wrapper.get('[data-test="test-token"]').trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("rejected");
    await wrapper.get("input[type=password]").setValue("draft");
    expect(wrapper.get('[data-test="test-token"]').attributes("disabled")).toBeDefined();
    expect(save).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("removes the token only after confirming", async () => {
    const save = vi.spyOn(watchSettingsClient, "save").mockResolvedValue({ token_set: false });
    const wrapper = await mounted();
    await wrapper.get('[data-test="remove-token"]').trigger("click");
    const dialog = () => wrapper.findAllComponents(ConfirmModal).find((modal) => modal.props("title").includes("TMDB"))!;
    expect(save).not.toHaveBeenCalled();
    dialog().vm.$emit("confirm");
    await flushPromises();
    expect(save).toHaveBeenCalledExactlyOnceWith("");
    expect(dialog().props("open")).toBe(false);
    wrapper.unmount();
  });
});

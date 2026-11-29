import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";
import ListInput from "./ListInput.vue";

let wrapper: VueWrapper;
afterEach(() => wrapper.unmount());

/** Mounted with the parent's half of v-model, so each change comes back as the new prop. */
function mounted(values: string[]) {
  wrapper = mount(ListInput, {
    attachTo: document.body,
    props: {
      modelValue: values, label: "Allowed tools", addLabel: "Add tool", emptyText: "All tools",
      "onUpdate:modelValue": (next: string[]) => wrapper.setProps({ modelValue: next }),
    },
  });
  return wrapper;
}
const values = () => wrapper.findAll("input").map((field) => field.element.value);

describe("ListInput", () => {
  it("adds a focused row and removes the chosen one", async () => {
    mounted([]);
    expect(wrapper.text()).toContain("All tools");
    await wrapper.get(".add").trigger("click");
    await flushPromises();
    expect(document.activeElement).toBe(wrapper.get("input").element);
    await wrapper.get("input").setValue("calc_*");
    await wrapper.get(".add").trigger("click");
    await wrapper.findAll("input")[1]!.setValue("docs_*");
    await wrapper.get("[aria-label='Remove calc_* from Allowed tools']").trigger("click");
    await flushPromises();
    expect(values()).toEqual(["docs_*"]);
    expect(document.activeElement).toBe(wrapper.get("input").element);
  });

  it("makes a row for each comma-separated value", async () => {
    mounted(["first"]);
    await wrapper.get("input").setValue("calc_*, docs_*,");
    await flushPromises();
    expect(values()).toEqual(["calc_*", "docs_*"]);
  });

  it("adds the next row on Enter without submitting a form", async () => {
    mounted(["calc_*", "docs_*"]);
    const enter = new KeyboardEvent("keydown", { key: "Enter", cancelable: true });
    wrapper.get("input").element.dispatchEvent(enter);
    await flushPromises();
    expect(enter.defaultPrevented).toBe(true);
    expect(values()).toEqual(["calc_*", "", "docs_*"]);
  });
});

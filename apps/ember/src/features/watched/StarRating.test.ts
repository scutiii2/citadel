import { mount } from "@vue/test-utils";
import { StarRating } from "@citadel/ui";
import { expect, it } from "vitest";

const slider = (value: number | null) => mount(StarRating, { props: { modelValue: value, label: "Rating" } }).get('[role="slider"]');

it("states the value and steps by half a star", async () => {
  const wrapper = mount(StarRating, { props: { modelValue: 7, label: "Rating" } });
  const control = wrapper.get('[role="slider"]');
  expect(control.attributes("aria-valuetext")).toBe("3.5 of 5 stars");
  await control.trigger("keydown", { key: "ArrowRight" });
  await control.trigger("keydown", { key: "Delete" });
  expect(wrapper.emitted("update:modelValue")).toEqual([[8], [null]]);
});

it("is one tab stop, fills halves and picks them by pointer", async () => {
  const wrapper = mount(StarRating, { props: { modelValue: 7, label: "Rating" } });
  expect(wrapper.get('[role="slider"]').attributes("tabindex")).toBe("0");
  expect(wrapper.findAll("button")).toHaveLength(0);
  expect(wrapper.findAll(".fill").map((f) => f.attributes("style"))).toEqual(
    ["width: 100%;", "width: 100%;", "width: 100%;", "width: 50%;", "width: 0%;"]);
  await wrapper.findAll(".half")[8].trigger("click");
  expect(wrapper.emitted("update:modelValue")).toEqual([[9]]);
});

it("is a labelled picture when readonly", () => {
  const wrapper = mount(StarRating, { props: { modelValue: 6.5, readonly: true, label: "Rating" } });
  expect(wrapper.get('[role="img"]').attributes("aria-label")).toBe("Rating: 3.3 of 5 stars");
  expect(wrapper.find(".half").exists()).toBe(false);
});

it("says when unrated", () => {
  expect(slider(null).attributes("aria-valuetext")).toBe("Not rated");
});

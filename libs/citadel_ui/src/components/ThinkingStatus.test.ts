import { mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import ThinkingStatus from "./ThinkingStatus.vue";

afterEach(() => vi.useRealTimers());

it("takes turns through the phrases, wraps round, and stops its clock when removed", async () => {
  vi.useFakeTimers();
  const wrapper = mount(ThinkingStatus, { props: { phrases: ["One", "Two"], every: 100 }, global: { stubs: { transition: true } } });
  const shown = () => wrapper.get(".phrase").text();

  expect(shown()).toBe("One …");
  await vi.advanceTimersByTimeAsync(100);
  expect(shown()).toBe("Two …");
  await vi.advanceTimersByTimeAsync(100);
  expect(shown()).toBe("One …");
  wrapper.unmount();
  expect(vi.getTimerCount()).toBe(0);
});

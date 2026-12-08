import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { effectScope, nextTick, ref } from "vue";
import { useWaitStages, type Waiting } from "./useWaitStages";

describe("useWaitStages", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it("moves through the stages, counts seconds and starts over", async () => {
    const waiting = ref<Waiting>();
    const scope = effectScope();
    const text = scope.run(() => useWaitStages(() => waiting.value))!;
    expect(text.value).toBe("");

    waiting.value = "reading";
    await nextTick();
    expect(text.value).toBe("Opening the file…");
    vi.advanceTimersByTime(3000);
    expect(text.value).toBe("Finding your details… 3s");
    vi.advanceTimersByTime(60_000);
    expect(text.value).toBe("Still working, long resumes take a while… 63s");

    waiting.value = "writing";
    await nextTick();
    expect(text.value).toBe("Laying out the page…");
    scope.stop();
  });

  it("shows improving stages for resume AI", async () => {
    const waiting = ref<Waiting>();
    const scope = effectScope();
    const text = scope.run(() => useWaitStages(() => waiting.value))!;

    waiting.value = "improving";
    await nextTick();
    expect(text.value).toBe("Reading your wording…");
    vi.advanceTimersByTime(3000);
    expect(text.value).toBe("Rewriting bullet points… 3s");
    vi.advanceTimersByTime(3000);
    expect(text.value).toBe("Checking the facts… 6s");
    vi.advanceTimersByTime(3000);
    expect(text.value).toBe("Still working… 9s");

    scope.stop();
  });
});

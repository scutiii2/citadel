import { describe, expect, it } from "vitest";
import { agoLabel } from "./time";

describe("agoLabel", () => {
  const now = new Date(2026, 11, 7, 12, 0);
  const at = (...parts: [number, number, number, number, number]) => agoLabel(new Date(...parts).toISOString(), now.getTime());

  it("shortens recent times and falls back to the date", () => {
    expect(at(2026, 11, 7, 12, 0)).toBe("Just now");
    expect(at(2026, 11, 7, 11, 55)).toBe("5m ago");
    expect(at(2026, 11, 7, 10, 0)).toBe("2h ago");
    expect(at(2026, 11, 6, 9, 0)).toBe("Yesterday");
    expect(at(2026, 11, 1, 9, 0)).not.toContain("ago");
  });
});

import { describe, expect, it } from "vitest";
import { greetingFor, whenLabel } from "./welcome";

describe("greetingFor", () => {
  it("follows the time of day and names the person when known", () => {
    expect(greetingFor(new Date(2026, 0, 1, 11), "lex")).toBe("Good morning, lex");
    expect(greetingFor(new Date(2026, 0, 1, 12), "lex")).toBe("Good afternoon, lex");
    expect(greetingFor(new Date(2026, 0, 1, 18))).toBe("Good evening");
  });
});

describe("whenLabel", () => {
  const now = new Date(2026, 0, 20, 9);

  it("counts calendar days, not hours", () => {
    expect(whenLabel(new Date(2026, 0, 20, 1).getTime(), now)).toBe("Today");
    expect(whenLabel(new Date(2026, 0, 19, 23).getTime(), now)).toBe("Yesterday");
  });
});

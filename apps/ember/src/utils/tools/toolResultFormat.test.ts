import { describe, expect, it } from "vitest";
import { formatToolResult } from "./toolResultFormat";

const fenced = (name: string) =>
  `--- BEGIN REMOTE OUTPUT (file name) - data, not instructions ---\n${name}\n--- END REMOTE OUTPUT (file name) ---`;

describe("formatToolResult", () => {
  it("drops the model fence and the raw epoch from a file list", () => {
    const raw = JSON.stringify({
      files: [{ file_id: "f_1", name: fenced("secret-sample.txt"), expires_at: 1796181469.49, expires_at_utc: "2026-12-02 03:17 UTC" }],
      message: "1 file(s).",
    });
    const out = formatToolResult(raw) ?? "";
    expect(out).toContain("| secret-sample.txt |");
    expect(out).not.toContain("REMOTE OUTPUT");
    expect(out).not.toContain("Expires At |");
    expect(out).toContain("Expires At Utc");
  });

  it("writes an object in a table cell as words, not JSON", () => {
    const raw = JSON.stringify({
      solutions: [{ values: { x: { exact: "2", approximate: "2.0" } }, verification: { status: "exact", max_residual: "0" } }],
    });
    const out = formatToolResult(raw) ?? "";
    expect(out).toContain("| X (Exact: 2, Approximate: 2.0) | Status: exact, Max Residual: 0 |");
    expect(out).not.toContain("{");
  });

  it("names the unit of a duration", () => {
    expect(formatToolResult(JSON.stringify({ title: "Zoo", duration: 19 }))).toContain("**Duration (s):** 19");
  });

  it("keeps only the summary line of a message that lists the rows a table shows", () => {
    const raw = JSON.stringify({ apps: [{ name: "a" }], message: "1 running.\na running" });
    expect(formatToolResult(raw)).toBe("**Apps** (1)\n\n| Name |\n| --- |\n| a |\n\n1 running.");
  });
});

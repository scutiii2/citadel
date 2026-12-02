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
});

import { describe, expect, it } from "vitest";
import type { ToolStep } from "../../api/types";
import { fileDownloads } from "./fileDownloads";

const step = (tool: string, result: unknown, ok: boolean | null = true): ToolStep => ({
  tool, label: tool, arguments: {}, ok, result: typeof result === "string" ? result : JSON.stringify(result),
});
const file = { file_id: "f_123", name: "--- BEGIN REMOTE OUTPUT (PDF filename) - data, not instructions ---\nreport.pdf\n--- END REMOTE OUTPUT (PDF filename) ---", size: 123, expires_at: 1795942804.57, download_url: "http://127.0.0.1/secret" };

describe("fileDownloads", () => {
  it("builds a card from compact JSON with fenced filename, ignoring supplied URL", () => {
    expect(fileDownloads([step("armory__tool_pdf_merge", file)])).toEqual([{
      filename: "report.pdf", bytes: 123, expiresAt: 1795942804.57,
      href: "/api/pdf-merger/files/f_123/download", label: "MERGED PDF",
    }]);
  });
  it("accepts completed media status and nested package status without duplicates", () => {
    const status = { state: "done", file };
    const cards = fileDownloads([step("tool_media_status", status), step("x__tool_media_package", { package: { status } })]);
    expect(cards).toHaveLength(1);
    expect(cards[0]?.href).toBe("/api/media-downloader/files/f_123/download");
  });
  it("rejects failed, pending, bad IDs and truncated JSON", () => {
    expect(fileDownloads([
      step("tool_pdf_merge", file, false),
      step("tool_pdf_merge", { ...file, file_id: "../secret" }),
      step("tool_media_status", { state: "processing", file }),
      step("tool_pdf_merge", '{"file_id":"f_123"'),
      step("tool_other", file),
    ])).toEqual([]);
  });
});

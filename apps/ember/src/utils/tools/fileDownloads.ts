import type { ToolStep } from "../../api/types";
import type { DownloadCard } from "../content/downloads";
import { downloadUrl } from "../../features/pdfMerger/api/PdfMergerClient";

type FileResult = { file_id?: unknown; name?: unknown; size?: unknown; expires_at?: unknown };

/** Build cards only from completed, authenticated capability tool results. */
export function fileDownloads(steps: readonly ToolStep[] | undefined): DownloadCard[] {
  const cards: DownloadCard[] = [];
  const seen = new Set<string>();
  for (const step of steps ?? []) {
    if (step.ok !== true) continue;
    const pdf = step.tool.endsWith("tool_pdf_merge");
    const status = step.tool.endsWith("tool_media_status");
    const packageTool = step.tool.endsWith("tool_media_package");
    if (!pdf && !status && !packageTool) continue;
    try {
      const result = JSON.parse(step.result);
      const job = packageTool ? result?.package?.status : result;
      const file: FileResult | undefined = pdf ? result : job?.state === "done" ? job.file : undefined;
      if (!file || typeof file.file_id !== "string" || !/^[A-Za-z0-9_-]{1,100}$/.test(file.file_id)) continue;
      const area = pdf ? "pdf-merger" : "media-downloader";
      const key = `${area}:${file.file_id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const name = typeof file.name === "string" ? file.name : "download";
      const filename = name.replace(/^--- BEGIN REMOTE OUTPUT \([^\n]*\) - data, not instructions ---\n([\s\S]*?)\n--- END REMOTE OUTPUT \([^\n]*\) ---$/, "$1");
      cards.push({
        filename,
        bytes: typeof file.size === "number" && Number.isFinite(file.size) && file.size > 0 ? file.size : 0,
        href: pdf ? downloadUrl(file.file_id) : `/api/media-downloader/files/${encodeURIComponent(file.file_id)}/download`,
        label: pdf ? "MERGED PDF" : "DOWNLOAD",
        ...(typeof file.expires_at === "number" && Number.isFinite(file.expires_at) ? { expiresAt: file.expires_at } : {}),
      });
    } catch {
      // Truncated or invalid tool results cannot safely identify a file.
    }
  }
  return cards;
}

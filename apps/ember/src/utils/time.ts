/** An ISO time from the server as a timestamp; one without a zone is naive UTC (ember_api). */
export function parseServerTime(value: string | undefined): number {
  if (!value) return NaN;
  return Date.parse(/(Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`);
}

/** A server time in the viewer's local date and time; takes zoned and naive-UTC strings. */
export function formatUtc(iso: string): string {
  return new Date(parseServerTime(iso)).toLocaleString();
}

/** A server time for a card corner: "2h ago", "Yesterday", "Mon", then "Dec 1". "" when unreadable. */
export function agoLabel(iso: string | undefined, now = Date.now()): string {
  const at = parseServerTime(iso);
  if (Number.isNaN(at)) return "";
  const minutes = Math.max(0, Math.floor((now - at) / 60_000));
  const midnight = (value: number) => new Date(value).setHours(0, 0, 0, 0);
  const days = Math.round((midnight(now) - midnight(at)) / 86_400_000);
  if (days <= 0) return minutes < 1 ? "Just now" : minutes < 60 ? `${minutes}m ago` : `${Math.floor(minutes / 60)}h ago`;
  if (days === 1) return "Yesterday";
  return new Date(at).toLocaleDateString("en-US", days < 7 ? { weekday: "short" } : { month: "short", day: "numeric" });
}

/** A server time as a short local date, e.g. "Nov 1, 2026". */
export function shortDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

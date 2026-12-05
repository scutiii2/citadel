/** Splits comment text into plain runs and links. Only http, https and email addresses become links.
 * The caller renders each run as a text node, never as HTML. */
export interface Segment { text: string; href?: string }

const FOUND = /\bhttps?:\/\/[^\s<>"']+|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/g;

/** Drops trailing punctuation, and a closing bracket that the link did not open. */
function trimmed(link: string): string {
  let end = link.length;
  while (end > 0) {
    const char = link[end - 1]!;
    const head = link.slice(0, end);
    const unopened = char === ")" && head.split(")").length > head.split("(").length;
    if (!".,;:!?]}".includes(char) && !unopened) break;
    end--;
  }
  return link.slice(0, end);
}

export function linkify(text: string): Segment[] {
  const parts: Segment[] = [];
  let at = 0;
  for (const match of text.matchAll(FOUND)) {
    const link = trimmed(match[0]);
    if (/^https?:\/\/$/.test(link) || /^https?:$/.test(link)) continue;
    if (match.index > at) parts.push({ text: text.slice(at, match.index) });
    parts.push({ text: link, href: /^https?:/.test(link) ? link : `mailto:${link}` });
    at = match.index + link.length;
  }
  if (at < text.length) parts.push({ text: text.slice(at) });
  return parts;
}

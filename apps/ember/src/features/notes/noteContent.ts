import type { BrainFileRow, NoteItem } from "./api/BrainClient";

const itemMarker = "\n\n<!-- ember:note-items -->\n";
const itemLine = /^- (?:\[([ x])\]|\(([ x])\)) (.*)$/;
export type NoteItemKind = "checklist" | "choices";

type NoteContent = { text: string; checklist: NoteItem[]; choices: NoteItem[] };

export function splitNote(body: string): NoteContent {
  const raw = { text: body, checklist: [], choices: [] };
  const marker = body.lastIndexOf(itemMarker);
  if (marker < 0) return raw;
  const content: NoteContent = { text: body.slice(0, marker), checklist: [], choices: [] };
  for (const line of body.slice(marker + itemMarker.length).split("\n")) {
    const item = itemLine.exec(line);
    if (!item) return raw;
    const group = item[1] === undefined ? content.choices : content.checklist;
    group.push({ text: item[3]!, checked: (item[1] ?? item[2]) === "x" });
  }
  return content;
}

export function joinNote({ text, checklist, choices }: NoteContent): string {
  const items = [
    ...checklist.map(item => `- [${item.checked ? "x" : " "}] ${item.text}`),
    ...choices.map(item => `- (${item.checked ? "x" : " "}) ${item.text}`),
  ];
  return items.length ? text + itemMarker + items.join("\n") : text;
}

export function noteTags(row: Pick<BrainFileRow, "board_tags" | "tags">): string[] {
  return row.board_tags ?? row.tags;
}

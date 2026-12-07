import type { DownloadCard } from "../../utils/content/downloads";
import { saveFile } from "../../utils/server";

/** Browsers drop downloads started in the same instant. */
const GAP_MS = 200;

/**
 * Downloads every card, one after another. Resolves to an error text, empty when
 * all were started.
 */
export async function downloadAll(cards: DownloadCard[], now = Date.now()): Promise<string> {
  if (cards.some(card => card.expiresAt !== undefined && card.expiresAt * 1000 <= now)) return "These links expired. Regenerate the resume.";
  if (cards.some(card => !card.href)) return "A file cannot be downloaded from here.";
  let failure = "";
  for (const [index, card] of cards.entries()) {
    if (index) await new Promise(resolve => setTimeout(resolve, GAP_MS));
    const href = card.href!;
    const link = Object.assign(document.createElement("a"), { href, download: card.filename });
    // In the Windows app saveFile takes the click over, since a link cannot send the bearer.
    let saving = Promise.resolve("");
    link.addEventListener("click", event => { saving = saveFile(event, href, card.filename); });
    document.body.append(link);
    link.click();
    link.remove();
    failure = (await saving) || failure;
  }
  return failure;
}

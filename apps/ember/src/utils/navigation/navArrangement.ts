import type { NavPrefs } from "../../api/navigation/NavPreferencesClient";

/** Sidebar order and placement, shared by the rail and Settings. */

export const EMPTY_PREFS: NavPrefs = { order: [], pinned: [], hidden: [] };

/** Pages pinned to the bottom until the account saves its own arrangement (a saved empty `footer` means none). */
export const DEFAULT_FOOTER: readonly string[] = ["/global", "/shares", "/folders"];

type Page = { to: string };

const GROUPS = ["pinned", "rest", "footer"] as const;
export type NavPlacement = typeof GROUPS[number];
type Arranged<T> = Record<NavPlacement, T[]>;

export function isDefault(prefs: NavPrefs, pages: readonly Page[]): boolean {
  const { order, pinned, hidden, footer } = prefs;
  return !pages.some(({ to }) => order.includes(to) || pinned.includes(to) || hidden.includes(to)) && (footer === undefined || footer.join() === DEFAULT_FOOTER.join());
}

/** Each group follows the saved order. Hidden pages sort with unpinned pages. */
export function arrange<T extends Page>(pages: T[], prefs: NavPrefs): Arranged<T> {
  const rank = new Map(prefs.order.map((id, i) => [id, i]));
  const ordered = [...pages].sort((a, b) => (rank.get(a.to) ?? prefs.order.length) - (rank.get(b.to) ?? prefs.order.length));
  const hidden = new Set(prefs.hidden);
  const pinned = new Set(prefs.pinned);
  const footer = new Set(prefs.footer ?? DEFAULT_FOOTER);
  const groups: Arranged<T> = { pinned: [], rest: [], footer: [] };
  for (const page of ordered) {
    const group = hidden.has(page.to) ? "rest" : pinned.has(page.to) ? "pinned" : footer.has(page.to) ? "footer" : "rest";
    groups[group].push(page);
  }
  return groups;
}

/** What the rail draws: the same groups without the hidden pages. */
export function railPages<T extends Page>(pages: T[], prefs: NavPrefs): Arranged<T> {
  const hidden = new Set(prefs.hidden);
  const groups = arrange(pages, prefs);
  return { ...groups, rest: groups.rest.filter((p) => !hidden.has(p.to)) };
}

function build<T extends Page>(groups: Arranged<T>, hidden: Iterable<string>, prefs: NavPrefs): NavPrefs {
  const order = GROUPS.flatMap(group => groups[group].map(p => p.to));
  const visibleIds = new Set(order);
  const unlisted = (ids: readonly string[]) => ids.filter(id => !visibleIds.has(id));
  const footer = [...groups.footer.map(p => p.to), ...unlisted(prefs.footer ?? DEFAULT_FOOTER)];
  return {
    order: [...order, ...unlisted(prefs.order)],
    pinned: [...groups.pinned.map(p => p.to), ...unlisted(prefs.pinned)],
    hidden: [...hidden],
    footer,
  };
}

/** Moves a page to where another page is: before it when moving up, after it
 * when moving down. It joins the target's group. */
export function dropPage<T extends Page>(pages: T[], prefs: NavPrefs, from: string, onto: string): NavPrefs {
  const groups = arrange(pages, prefs);
  const flat = GROUPS.flatMap(group => groups[group].map(page => ({ page, group })));
  const a = flat.findIndex(({ page }) => page.to === from);
  const b = flat.findIndex(({ page }) => page.to === onto);
  if (a < 0 || b < 0 || a === b) return prefs;
  const destination = flat[b]!.group;
  const [moved] = flat.splice(a, 1);
  flat.splice(b, 0, { page: moved!.page, group: destination });
  const hidden = new Set(prefs.hidden);
  if (destination !== "rest") hidden.delete(from);
  const reordered: Arranged<T> = { pinned: [], rest: [], footer: [] };
  for (const { page, group } of flat) reordered[group].push(page);
  return build(reordered, hidden, prefs);
}

/** Pin at the end of the destination, or return to the start of the unpinned group. */
export function setPlacement<T extends Page>(pages: T[], prefs: NavPrefs, id: string, placement: NavPlacement): NavPrefs {
  const page = pages.find((p) => p.to === id);
  if (!page) return prefs;
  const groups = arrange(pages, prefs);
  for (const group of GROUPS) groups[group] = groups[group].filter(p => p.to !== id);
  const hidden = new Set(prefs.hidden);
  if (placement === "rest") groups.rest.unshift(page);
  else {
    hidden.delete(id);
    groups[placement].push(page);
  }
  return build(groups, hidden, prefs);
}

export function setPinned<T extends Page>(pages: T[], prefs: NavPrefs, id: string, on: boolean): NavPrefs {
  return setPlacement(pages, prefs, id, on ? "pinned" : "rest");
}

/** Hiding also unpins the page. */
export function setHidden<T extends Page>(pages: T[], prefs: NavPrefs, id: string, on: boolean): NavPrefs {
  if (!pages.some(p => p.to === id)) return prefs;
  const hidden = new Set(prefs.hidden);
  if (on) {
    hidden.add(id);
    if (prefs.pinned.includes(id) || (prefs.footer ?? DEFAULT_FOOTER).includes(id)) prefs = setPlacement(pages, prefs, id, "rest");
  } else {
    hidden.delete(id);
  }
  return build(arrange(pages, prefs), hidden, prefs);
}

import { expect, test } from "@playwright/test";
import { installFakeApi, newState } from "./fakeApi.ts";

test("opens native-event context menus on Notes and Skills cards and boards", async ({ page }) => {
  const state = newState();
  await installFakeApi(page, state);
  const date = "2026-12-03T00:00:00";
  const note = {
    id: "note", title: "Example note", folder: "", tags: [], source: "manual", last_editor: "user",
    agent_editable: false, edited: false, revision: 1, created_at: date, updated_at: date,
    chars: 0, warning: null, shared_from: "",
  };
  const skill = {
    id: 1, title: "Example skill", when_to_use: "When testing", steps: "Run checks", tools: "",
    status: "active", successes: 0, failures: 0, created_at: date, failing: false,
  };
  await page.route("**/api/brain/files?*", route => route.fulfill({ json: { files: [note], folders: [] } }));
  await page.route("**/api/brain/summary", route => route.fulfill({ json: {} }));
  await page.route("**/api/brain/proposals", route => route.fulfill({ json: { proposals: [] } }));
  await page.route("**/api/skills", route => route.fulfill({ json: [skill] }));

  await page.goto("/notes");
  await expect(page).toHaveURL(/\/brain$/);
  const sections = page.getByRole("tablist", { name: "Brain sections" });
  const notes = sections.getByRole("tab", { name: "Notes", exact: true });
  const skills = sections.getByRole("tab", { name: "Skills", exact: true });
  await expect(notes).toHaveAttribute("aria-selected", "true");
  const header = page.locator(".brain-header");
  const add = header.getByRole("button", { name: "New note" });
  const noteFilters = header.getByRole("button", { name: "Note filters" });
  const search = header.getByRole("searchbox", { name: "Search notes" });
  await expect(search).toBeVisible();
  for (const width of [1370, 768, 767, 375, 320]) {
    await page.setViewportSize({ width, height: 760 });
    const [tabs, plus, toggle, input, frame] = (await Promise.all(
      [sections, add, noteFilters, search, header].map(control => control.boundingBox()),
    )).map(box => box!);
    expect(tabs!.x).toBeLessThan(plus!.x);
    expect(plus!.x).toBeLessThan(toggle!.x);
    expect(toggle!.x).toBeLessThan(input!.x);
    expect(input!.x + input!.width).toBeLessThanOrEqual(frame!.x + frame!.width);
    expect(Math.abs((tabs!.y + tabs!.height / 2) - (input!.y + input!.height / 2))).toBeLessThan(2);
  }
  await noteFilters.click();
  await expect(page.getByRole("group", { name: "Note filters" }).getByRole("button", { name: "Archive" })).toBeVisible();
  await noteFilters.click();
  await page.setViewportSize({ width: 1370, height: 760 });
  const highlight = sections.locator(".thumb");
  await expect(highlight).toHaveCSS("opacity", "1");
  const originalHighlight = await highlight.elementHandle();
  await highlight.evaluate(el => {
    el.addEventListener("transitionrun", (event: { propertyName: string }) => {
      if (event.propertyName === "transform") el.setAttribute("data-slid", "true");
    });
  });
  for (const [path, title, cardMenu, boardMenu] of [
    ["notes", note.title, "Note actions", "Notes actions"],
    ["skills", skill.title, "Skill actions", "Skills actions"],
  ]) {
    if (path === "skills") {
      await notes.press("ArrowRight");
      await expect(skills).toBeFocused();
      await expect(skills).toHaveAttribute("aria-selected", "true");
      await header.getByRole("button", { name: "Skill filters" }).click();
      const filters = page.getByRole("group", { name: "Skill filters" });
      await expect(filters.getByRole("button", { name: "Retired (0)" })).toHaveAttribute("aria-pressed", "true");
      await header.getByRole("button", { name: "Skill filters" }).click();
      expect(await highlight.evaluate((el, original) => el === original, originalHighlight)).toBe(true);
      await expect(highlight).toHaveAttribute("data-slid", "true");
    }
    await page.getByRole("button", { name: `Actions for ${title}` }).click({ button: "right" });
    await expect(page.getByRole("menu", { name: cardMenu, exact: true })).toBeVisible();
    await page.keyboard.press("Escape");
    await page.locator(`.${path} .board`).click({ button: "right", position: { x: 1, y: 1 } });
    await expect(page.getByRole("menu", { name: boardMenu, exact: true })).toBeVisible();
    await page.keyboard.press("Escape");
  }
  await expect(page).toHaveURL(/\/brain\/skills$/);
  await expect(page.getByRole("tabpanel", { name: "Skills" })).toBeVisible();
  await page.goBack();
  await expect(notes).toHaveAttribute("aria-selected", "true");
  expect(state.unexpected).toEqual([]);
});

test("Global shows shared cards and preserves its read-only scope", async ({ page }) => {
  const state = newState();
  await installFakeApi(page, state);
  const date = "2026-12-03T00:00:00";
  await page.route("**/api/brain/global/files", route => route.fulfill({ json: {
    files: [{ id: "shared", folder: "team", title: "Shared note", tags: ["handbook"], updated_at: date }],
    folders: ["team"],
  } }));
  await page.route("**/api/brain/global/summary", route => route.fulfill({ json: { max_record_chars: 4000 } }));
  await page.route("**/api/brain/global/skills", route => route.fulfill({ json: [{
    id: 1, title: "Shared skill", when_to_use: "When reviewing", steps: "Read the handbook",
    status: "active", successes: 0, failures: 0, created_at: date, failing: false,
  }] }));
  await page.goto("/global");
  await expect(page.getByRole("note").filter({ hasText: "everyone on this instance" })).toBeVisible();
  const note = page.getByRole("button", { name: "Open Shared note" });
  await expect(note).toBeVisible();
  const globalHeader = page.locator(".global .brain-header");
  await expect(globalHeader.getByRole("searchbox", { name: "Search global files" })).toBeVisible();
  await globalHeader.getByRole("button", { name: "Global file filters" }).click();
  await expect(page.getByRole("group", { name: "Folders" }).getByRole("button", { name: "team" })).toBeVisible();
  await expect(page.getByRole("button", { name: "New file" })).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "Review queue" })).toHaveCount(0);
  await page.getByRole("tab", { name: "Skills" }).click();
  await expect(globalHeader.getByRole("searchbox", { name: "Search global skills" })).toBeVisible();
  const open = page.getByRole("button", { name: "Open Shared skill" });
  await open.click();
  const drawer = page.getByRole("dialog", { name: "Global skill", exact: true });
  await expect(drawer.getByRole("heading", { name: "Shared skill" })).toBeVisible();
  await expect(drawer.getByText("Read the handbook")).toBeVisible();
  await expect(drawer.getByRole("button", { name: "Edit" })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(open).toBeFocused();
  for (const width of [1370, 768, 767, 375, 320]) {
    await page.setViewportSize({ width, height: 760 });
    expect(await page.locator(".global .sections").evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  }
  await page.getByRole("tab", { name: "Notes" }).click();
  await expect(note).toBeVisible();
  await expect(globalHeader.getByRole("searchbox", { name: "Search global files" })).toBeVisible();
  expect(state.unexpected).toEqual([]);
});

test("lifts a sidebar item, animates its preview order, and saves on release", async ({ page }) => {
  const state = newState();
  await installFakeApi(page, state);
  let saved: { order: string[] } | undefined;
  await page.route("**/api/nav-preferences", async route => {
    if (route.request().method() !== "PUT") return route.fallback();
    saved = route.request().postDataJSON() as typeof saved;
    await route.fulfill({ json: saved });
  });
  await page.goto("/overview");
  const pages = page.getByRole("navigation", { name: "Pages", exact: true });
  const brain = pages.getByRole("link", { name: "Brain", exact: true });
  const shares = pages.getByRole("link", { name: "Shares", exact: true });
  const from = (await brain.boundingBox())!;
  const to = (await shares.boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await expect(brain).toHaveCSS("cursor", "grabbing");
  await expect(brain).toHaveCSS("animation-duration", "1.5s");
  await expect(page.locator(".rail-drag-card")).toHaveCSS("animation-name", /^rail-shake(?:-|$)/);
  await expect(shares).toHaveCSS("animation-name", /^rail-shake(?:-|$)/);
  await expect(shares).toHaveCSS("cursor", "grabbing");
  await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2);
  await expect(shares).toHaveClass(/rail-reorder-move/);
  await expect(pages.locator("[data-rail-page]").first()).toHaveAttribute("href", "/shares");
  await expect(brain).toHaveClass(/grabbed/);
  expect(saved).toBeUndefined();
  await page.mouse.up();
  await expect.poll(() => saved?.order.filter(path => path === "/shares" || path === "/brain")).toEqual(["/shares", "/brain"]);
  await expect(page.locator(".rail-drag")).toHaveCount(0);
  await expect(brain).toHaveCSS("cursor", "pointer");
  await expect(page).toHaveURL(/\/overview$/);
  expect(state.unexpected).toEqual([]);
});

test("pins sidebar pages at either end and restores hidden pages from the plus button", async ({ page }) => {
  const state = newState();
  await installFakeApi(page, state);
  let saved = { order: [], pinned: [], hidden: [], footer: [] };
  await page.route("**/api/nav-preferences", async route => {
    if (route.request().method() === "PUT") saved = route.request().postDataJSON();
    await route.fulfill({ json: saved });
  });
  await page.goto("/overview");
  const pages = page.getByRole("navigation", { name: "Pages", exact: true });
  const brain = pages.getByRole("link", { name: "Brain", exact: true });
  const shares = pages.getByRole("link", { name: "Shares", exact: true });
  const actions = page.getByRole("menu", { name: "Sidebar page actions" });
  const plus = pages.getByRole("button", { name: "Show hidden pages" });
  await brain.click({ button: "right" });
  await actions.getByRole("menuitem", { name: "Pin to footer" }).click();
  await expect(pages.locator("[data-rail-page]").last()).toHaveAttribute("href", "/brain");
  await expect.poll(() => saved.footer).toEqual(["/brain"]);
  await shares.click({ button: "right" });
  await actions.getByRole("menuitem", { name: "Pin to header" }).click();
  await expect.poll(() => saved.pinned).toEqual(["/shares"]);

  await shares.click({ button: "right" });
  await actions.getByRole("menuitem", { name: "Hide", exact: true }).click();
  await expect.poll(() => saved.hidden).toEqual(["/shares"]);
  await page.reload();
  await expect(shares).toHaveCount(0);
  await expect(plus).toBeVisible();
  expect((await plus.boundingBox())!.y).toBeLessThan((await brain.boundingBox())!.y);
  await plus.click();
  await page.getByRole("menu", { name: "Show hidden pages" }).getByRole("menuitem", { name: "Shares" }).click();
  await expect(shares).toBeVisible();
  await expect(plus).toHaveCount(0);
  await expect.poll(() => saved.hidden).toEqual([]);
  expect(state.unexpected).toEqual([]);
});

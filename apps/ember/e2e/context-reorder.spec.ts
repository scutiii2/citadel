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

  for (const [path, title, cardMenu, boardMenu] of [
    ["notes", note.title, "Note actions", "Notes actions"],
    ["skills", skill.title, "Skill actions", "Skills actions"],
  ]) {
    await page.goto(`/${path}`);
    await page.getByRole("button", { name: `Actions for ${title}` }).click({ button: "right" });
    await expect(page.getByRole("menu", { name: cardMenu, exact: true })).toBeVisible();
    await page.keyboard.press("Escape");
    await page.locator(`.${path} .board`).click({ button: "right", position: { x: 1, y: 1 } });
    await expect(page.getByRole("menu", { name: boardMenu, exact: true })).toBeVisible();
  }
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
  const notes = pages.getByRole("link", { name: "Notes", exact: true });
  const skills = pages.getByRole("link", { name: "Skills", exact: true });
  const from = (await notes.boundingBox())!;
  const to = (await skills.boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await expect(notes).toHaveCSS("cursor", "grabbing");
  await expect(notes).toHaveCSS("animation-duration", "1.5s");
  await expect(page.locator(".rail-drag-card")).toHaveCSS("animation-name", /^rail-shake(?:-|$)/);
  await expect(skills).toHaveCSS("animation-name", /^rail-shake(?:-|$)/);
  await expect(skills).toHaveCSS("cursor", "grabbing");
  await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2);
  await expect(skills).toHaveClass(/rail-reorder-move/);
  await expect(pages.locator("[data-rail-page]").first()).toHaveAttribute("href", "/skills");
  await expect(notes).toHaveClass(/grabbed/);
  expect(saved).toBeUndefined();
  await page.mouse.up();
  await expect.poll(() => saved?.order.filter(path => path === "/skills" || path === "/notes")).toEqual(["/skills", "/notes"]);
  await expect(page.locator(".rail-drag")).toHaveCount(0);
  await expect(notes).toHaveCSS("cursor", "pointer");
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
  const notes = pages.getByRole("link", { name: "Notes", exact: true });
  const skills = pages.getByRole("link", { name: "Skills", exact: true });
  const actions = page.getByRole("menu", { name: "Sidebar page actions" });
  const plus = pages.getByRole("button", { name: "Show hidden pages" });
  await notes.click({ button: "right" });
  await actions.getByRole("menuitem", { name: "Pin to footer" }).click();
  await expect(pages.locator("[data-rail-page]").last()).toHaveAttribute("href", "/notes");
  await expect.poll(() => saved.footer).toEqual(["/notes"]);
  await skills.click({ button: "right" });
  await actions.getByRole("menuitem", { name: "Pin to header" }).click();
  await expect.poll(() => saved.pinned).toEqual(["/skills"]);

  await skills.click({ button: "right" });
  await actions.getByRole("menuitem", { name: "Hide", exact: true }).click();
  await expect.poll(() => saved.hidden).toEqual(["/skills"]);
  await page.reload();
  await expect(skills).toHaveCount(0);
  await expect(plus).toBeVisible();
  expect((await plus.boundingBox())!.y).toBeLessThan((await notes.boundingBox())!.y);
  await plus.click();
  await page.getByRole("menu", { name: "Show hidden pages" }).getByRole("menuitem", { name: "Skills" }).click();
  await expect(skills).toBeVisible();
  await expect(plus).toHaveCount(0);
  await expect.poll(() => saved.hidden).toEqual([]);
  expect(state.unexpected).toEqual([]);
});

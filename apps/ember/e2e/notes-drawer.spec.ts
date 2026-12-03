import { expect, test } from "@playwright/test";
import { installFakeApi, newState } from "./fakeApi.ts";

test("opens Notes drawer modes with reachable actions on desktop and narrow screens", async ({ page }) => {
  const state = newState();
  await installFakeApi(page, state);
  const date = "2026-12-03T00:00:00";
  const note = {
    id: "note", title: "Release handoff", folder: "", tags: ["citadel"], source: "manual",
    last_editor: "user", agent_editable: false, edited: false, revision: 1,
    created_at: date, updated_at: date, chars: 8, warning: null, shared_from: "",
  };
  await page.route("**/api/brain/files?*", route => route.fulfill({ json: { files: [note] } }));
  await page.route("**/api/brain/files/note", route => route.fulfill({ json: { ...note, body: "**Review**" } }));
  await page.route("**/api/brain/summary", route => route.fulfill({ json: { max_record_chars: 20_000 } }));
  await page.route("**/api/brain/proposals", route => route.fulfill({ json: { proposals: [] } }));
  await page.goto("/brain");

  for (const width of [1280, 375, 320]) {
    await page.setViewportSize({ width, height: 720 });
    const add = page.getByRole("button", { name: "New note" });
    await add.click();
    const create = page.getByRole("dialog", { name: "New note" });
    await expect(create.getByRole("textbox", { name: "Title" })).toBeFocused();
    await expect(create.getByRole("button", { name: "Save note" })).toBeDisabled();
    await create.getByRole("button", { name: "Cancel" }).click();
    await expect(add).toBeFocused();

    const card = page.getByRole("button", { name: "Open Release handoff" });
    await card.click();
    const view = page.getByRole("dialog", { name: "Note", exact: true });
    const more = view.getByRole("button", { name: "More" });
    await expect(view.locator("strong")).toHaveText("Review");
    await more.click();
    await expect(view.getByRole("button", { name: "Version history" })).toBeInViewport();
    await page.keyboard.press("Escape");
    await expect(more).toBeFocused();
    await expect(more).toHaveAttribute("aria-expanded", "false");

    await view.getByRole("button", { name: "Edit note" }).click();
    const edit = page.getByRole("dialog", { name: "Edit note" });
    await expect(edit.getByRole("textbox", { name: "Title" })).toBeFocused();
    await edit.getByRole("textbox", { name: "File text" }).fill("Draft");
    await expect(edit.getByRole("button", { name: "Save changes" })).toBeInViewport();
    expect(await edit.locator(".drawer-body").evaluate(el => el.scrollWidth)).toBeLessThanOrEqual(
      await edit.locator(".drawer-body").evaluate(el => el.clientWidth),
    );
    await edit.getByRole("button", { name: "Cancel" }).click();
    const discard = page.getByRole("dialog", { name: "Discard changes?" });
    await expect(discard.getByRole("button", { name: "Cancel" })).toBeFocused();
    await discard.getByRole("button", { name: "Discard changes" }).click();
    await expect(view.getByRole("button", { name: "Edit note" })).toBeFocused();
    await view.getByRole("button", { name: "Close", exact: true }).click();
    await expect(card).toBeFocused();
  }
  expect(state.unexpected).toEqual([]);
});

import { expect, test } from "@playwright/test";
import { installFakeApi, newState } from "./fakeApi.ts";

test("the drawer opens fullscreen, can shrink, and returns focus to the opener", async ({ page }) => {
  const state = newState();
  await installFakeApi(page, state);
  await page.goto("/agents");
  const opener = page.getByRole("button", { name: "Open EMBER", exact: true });
  await opener.click();
  const drawer = page.getByRole("dialog", { name: "EMBER", exact: true });
  const resize = drawer.getByRole("button", { name: "Expand drawer" });
  for (const width of [1280, 768, 767, 375]) {
    await page.setViewportSize({ width, height: 600 });
    expect(await page.evaluate<string>("getComputedStyle(document.querySelector('dialog.record-drawer .drawer-body')).overflowY")).toBe("auto");
    expect(await page.evaluate<boolean>("document.documentElement.scrollHeight <= window.innerHeight")).toBe(true);
    await expect(resize).toHaveAttribute("aria-pressed", "true");
    expect(await drawer.boundingBox()).toMatchObject({ x: 0, y: 0, width, height: 600 });
    await resize.click();
    await expect(resize).toHaveAttribute("aria-pressed", "false");
    if (width >= 768) expect((await drawer.boundingBox())!.width).toBeLessThan(width);
    await resize.click();
  }
  await resize.click();
  await drawer.getByRole("button", { name: "Close", exact: true }).click();
  await expect(drawer).toBeHidden();
  await expect(opener).toBeFocused();
  await opener.click();
  await expect(resize).toHaveAttribute("aria-pressed", "true");
  expect(state.unexpected).toEqual([]);
});

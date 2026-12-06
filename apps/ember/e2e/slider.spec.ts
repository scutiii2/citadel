import { expect, test } from "@playwright/test";
import { installFakeApi, newState } from "./fakeApi.ts";

test("ATS resume drawer fits narrow screens and reveals invalid fields", async ({ page }) => {
  await installFakeApi(page, newState());
  await page.goto("/generator");
  const opener = page.getByRole("button", { name: "Open ATS resume", exact: true });
  await opener.click();
  const drawer = page.getByRole("dialog", { name: "ATS resume", exact: true });
  const name = drawer.getByRole("textbox", { name: "Full name" });
  const email = drawer.getByRole("textbox", { name: "Email", exact: true });
  const contact = drawer.getByText("Contact & summary", { exact: true });
  const generate = drawer.getByRole("button", { name: "Generate resume" });
  await expect(name).toBeFocused();
  await expect(generate).toBeDisabled();
  await name.fill("Maria Santos");
  await email.fill("invalid");
  await contact.click();
  await expect(email).toBeHidden();
  await generate.click();
  await expect(email).toBeFocused();
  await email.fill("maria@example.com");

  const details = drawer.getByRole("region", { name: "Resume details" });
  const exports = drawer.getByRole("region", { name: "Export formats" });
  await page.setViewportSize({ width: 1360, height: 800 });
  expect((await exports.boundingBox())!.x).toBeGreaterThan((await details.boundingBox())!.x);
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const width of [768, 767, 375, 320]) {
      await page.setViewportSize({ width, height: 760 });
      await expect(generate).toBeInViewport();
      expect(await drawer.locator(".drawer-body").evaluate(body => body.scrollWidth <= body.clientWidth)).toBe(true);
    }
  }
  expect((await exports.boundingBox())!.y).toBeGreaterThan((await details.boundingBox())!.y);
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
});

test("the generator's split-track slider follows the keyboard and the pointer", async ({ page }) => {
  await installFakeApi(page, newState());
  await page.goto("/generator");
  await page.getByRole("button", { name: "Open Password", exact: true }).click();
  const drawer = page.getByRole("dialog", { name: "Password", exact: true });
  await expect(drawer.getByRole("button", { name: "Generate password" })).toBeFocused();
  const slider = drawer.getByRole("slider");
  await expect(slider).toBeVisible();
  const root = slider.locator("xpath=..");
  const handle = root.locator(".handle");
  const before = (await handle.boundingBox())!;
  await slider.focus();
  await page.keyboard.press("End");
  const after = (await handle.boundingBox())!;
  expect(after.x).toBeGreaterThan(before.x + 50);
  // The visible handle sits on the native thumb's track end, inside the control.
  const box = (await root.boundingBox())!;
  expect(after.x + after.width).toBeLessThanOrEqual(box.x + box.width + 1);
  expect(await root.evaluate((el) => el.ownerDocument.defaultView!.getComputedStyle(el).getPropertyValue("--v").trim())).toBe("1");
  // A click in the middle moves the value near half.
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  const v = Number(await root.evaluate((el) => el.ownerDocument.defaultView!.getComputedStyle(el).getPropertyValue("--v")));
  expect(v).toBeGreaterThan(0.4);
  expect(v).toBeLessThan(0.6);
  await slider.focus();
  await page.keyboard.press("Tab"); await page.keyboard.press("Shift+Tab");
  await expect(root).toHaveCSS("outline-style", "solid");
  await root.screenshot({ path: process.env.PROBE_SLIDER ?? "test-results/slider.png" });
});

test("generator cards and drawer fit narrow and wide Ember layouts", async ({ page }) => {
  await installFakeApi(page, newState());
  await page.goto("/generator");
  const search = page.getByRole("searchbox", { name: "Search generators" });
  const open = page.getByRole("button", { name: "Open TOTP code", exact: true });
  const filter = page.getByRole("button", { name: "Generator category filters" });

  await search.fill("unmatched");
  await expect(open).toBeHidden();
  await page.getByRole("button", { name: "Clear search" }).click();
  await expect(search).toBeFocused();
  await filter.click();
  const categories = page.getByRole("group", { name: "Generator categories" });
  const codes = categories.getByRole("button", { name: "One-time codes" });
  await codes.click();
  await expect(open).toBeHidden();
  await categories.getByRole("button", { name: "Reset" }).click();

  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    for (const width of [1370, 768, 767, 375, 320]) {
      await page.setViewportSize({ width, height: 760 });
      await expect(open).toBeVisible();
      await expect(categories).toBeVisible();
      await expect(search).toBeInViewport();
      const filterBox = (await filter.boundingBox())!;
      const searchBox = (await search.boundingBox())!;
      expect(searchBox.x).toBeGreaterThan(filterBox.x + filterBox.width);
      expect(searchBox.y).toBeLessThan(filterBox.y + filterBox.height);
      expect(await page.locator(".generator .page-head").evaluate(header => header.scrollWidth <= header.clientWidth)).toBe(true);
      expect(await page.locator(".generator .board").evaluate(board => board.scrollWidth <= board.clientWidth)).toBe(true);
    }
  }
  await open.click();
  const drawer = page.getByRole("dialog", { name: "TOTP code" });
  const secret = drawer.getByLabel("Secret", { exact: true });
  await expect(secret).toBeFocused();
  await expect(drawer.getByRole("button", { name: "Generate code" })).toBeDisabled();
  await secret.fill("JBSWY3DPEHPK3PXP");
  await expect(drawer.getByRole("button", { name: "Generate code" })).toBeInViewport();
  await page.keyboard.press("Escape");
  await expect(open).toBeFocused();
});

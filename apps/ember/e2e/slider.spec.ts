import { expect, test } from "@playwright/test";
import { installFakeApi, newState } from "./fakeApi.ts";

test("ATS resume drawer handles file drops, progress, and narrow layouts", async ({ page }) => {
  let finishImport!: () => void;
  let finishGeneration!: () => void;
  const importing = new Promise<void>(resolve => { finishImport = resolve; });
  const generating = new Promise<void>(resolve => { finishGeneration = resolve; });
  await installFakeApi(page, newState());
  await page.route("**/api/jobs/resume/structure", async route => {
    expect(route.request().postDataJSON()).toEqual({ filename: "resume.TXT", data: "TWFyaWE=" });
    await importing;
    return route.fulfill({ json: { resume: { name: "Maria Santos", email: "maria@example.com" }, truncated: false } });
  });
  await page.route("**/api/mcp/server", async route => {
    if (route.request().method() === "GET") return route.fulfill({ status: 405 });
    const request = route.request().postDataJSON();
    if (request.method === "notifications/initialized") return route.fulfill({ status: 202 });
    if (request.method === "initialize") {
      return route.fulfill({ json: { jsonrpc: "2.0", id: request.id, result: {
        protocolVersion: request.params.protocolVersion, serverInfo: { name: "Test Armory", version: "1" }, capabilities: { tools: {} },
      } } });
    }
    expect(request.params.name).toBe("tool_gen_atsResume");
    await generating;
    return route.fulfill({ json: { jsonrpc: "2.0", id: request.id, result: {
      content: [], structuredContent: { text: "Maria Santos", message: "Your resume is ready." },
    } } });
  });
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
  const importRow = drawer.getByText("Import existing resume", { exact: true });
  const paste = drawer.getByRole("textbox", { name: "Or paste resume text" });
  const attach = drawer.getByRole("button", { name: "Attach file" });
  await importRow.click();
  await page.setViewportSize({ width: 1360, height: 800 });
  expect((await exports.boundingBox())!.x).toBeGreaterThan((await details.boundingBox())!.x);
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    const nameStyle = await name.evaluate(input => {
      const style = input.ownerDocument.defaultView!.getComputedStyle(input);
      return { background: style.backgroundColor, radius: style.borderRadius };
    });
    await expect(paste).toHaveCSS("background-color", nameStyle.background);
    await expect(paste).toHaveCSS("border-radius", nameStyle.radius);
    await expect(attach).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
    for (const width of [768, 767, 375, 320]) {
      await page.setViewportSize({ width, height: 760 });
      await expect(generate).toBeInViewport();
      expect(await drawer.locator(".drawer-body").evaluate(body => body.scrollWidth <= body.clientWidth)).toBe(true);
    }
  }
  expect((await exports.boundingBox())!.y).toBeGreaterThan((await details.boundingBox())!.y);
  await details.getByText("Experience", { exact: true }).click();
  const add = details.getByRole("button", { name: "Add experience" });
  await expect(add).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await add.click();
  await expect(details.getByRole("textbox", { name: "Job title" })).toBeVisible();

  const importPanel = drawer.locator(".ats-import");
  const invalidFile = await page.evaluateHandle(`(() => {
    const transfer = new DataTransfer();
    transfer.items.add(new File(["Maria"], "resume.exe"));
    return transfer;
  })()`);
  await importPanel.dispatchEvent("drop", { dataTransfer: invalidFile });
  await expect(drawer.getByText("Choose a PDF, DOCX, or TXT file.")).toBeVisible();
  await expect(drawer.getByRole("progressbar")).toHaveCount(0);
  const resumeFile = await page.evaluateHandle(`(() => {
    const transfer = new DataTransfer();
    transfer.items.add(new File(["Maria"], "resume.TXT", { type: "text/plain" }));
    return transfer;
  })()`);
  await importPanel.dispatchEvent("dragover", { dataTransfer: resumeFile });
  await expect(importPanel).toHaveClass(/drag-over/);
  await importPanel.dispatchEvent("drop", { dataTransfer: resumeFile });
  const importProgress = drawer.getByRole("progressbar", { name: "Processing resume file…" });
  await expect(importProgress).toBeInViewport();
  await expect(importProgress).not.toHaveAttribute("value");
  await expect(generate).toBeDisabled();
  finishImport();
  await expect(importProgress).toHaveCount(0);
  await expect(name).toBeFocused();

  await generate.click();
  const generationProgress = drawer.getByRole("progressbar", { name: "Creating resume…" });
  await expect(generationProgress).toBeInViewport();
  await expect(generationProgress).not.toHaveAttribute("value");
  finishGeneration();
  await expect(generationProgress).toHaveCount(0);
  await expect(drawer.getByRole("heading", { name: "Resume ready" })).toBeFocused();
  await drawer.getByText("Plain text", { exact: true }).click();
  await expect(drawer.getByRole("button", { name: "Copy resume text" })).toBeVisible();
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

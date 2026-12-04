import { expect, test } from "@playwright/test";
import { installFakeApi, newState } from "./fakeApi.ts";

test("Picker imports a CSV and animates the selected entries", async ({ page, context }) => {
  await installFakeApi(page, newState());
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  let picks = 0;
  let releaseFirst!: () => void;
  const firstPick = new Promise<void>(resolve => { releaseFirst = resolve; });
  await page.route("**/api/mcp/server", async route => {
    if (route.request().method() === "GET") return route.fulfill({ status: 405 });
    const request = route.request().postDataJSON();
    if (request.method === "notifications/initialized") return route.fulfill({ status: 202 });
    if (request.method === "initialize") {
      return route.fulfill({ json: { jsonrpc: "2.0", id: request.id, result: {
        protocolVersion: request.params.protocolVersion, serverInfo: { name: "Test Armory", version: "1" }, capabilities: { tools: {} },
      } } });
    }
    expect(request.method).toBe("tools/call");
    expect(request.params).toMatchObject({ name: "tool_gen_pickItems", arguments: {
      pool: ["Ada, Jr.", "Bo", "Cora"], eliminations: true, weights: [1, 3, 1],
    } });
    if (picks++ === 0) await firstPick;
    const multi = request.params.arguments.rounds === 2;
    const structuredContent = multi ? { chosen: ["Bo", "Ada, Jr."], indices: [1, 0] } : { chosen: ["Bo"], indices: [1] };
    return route.fulfill({ json: { jsonrpc: "2.0", id: request.id, result: { content: [], structuredContent } } });
  });

  await page.setViewportSize({ width: 375, height: 680 });
  await page.goto("/generator");
  const opener = page.getByRole("button", { name: "Open Picker", exact: true });
  await opener.click();
  const drawer = page.getByRole("dialog", { name: "Picker", exact: true });
  const entries = drawer.getByRole("textbox", { name: "One entry per line" });
  const editList = drawer.getByRole("button", { name: "Edit list", exact: true });
  await expect(drawer.getByRole("button", { name: "Wheel", exact: true })).toBeFocused();
  await editList.click();
  await expect(entries).toBeFocused();
  await entries.fill("Old entry");
  await entries.press("Enter");
  await expect(entries).toHaveValue("Old entry\n");
  expect(picks).toBe(0);
  await drawer.getByRole("button", { name: "Apply list", exact: true }).click();
  const [chooser] = await Promise.all([
    page.waitForEvent("filechooser"), drawer.getByRole("button", { name: "Import CSV", exact: true }).click(),
  ]);
  await chooser.setFiles({
    name: "entries.csv", mimeType: "text/csv", buffer: Buffer.from('"Ada, Jr.",Bo\r\nCora'),
  });
  await expect(drawer.locator(".picker-weights .picker-weight > span")).toHaveText(["Ada, Jr.", "Bo", "Cora"]);
  await editList.click();
  await expect(entries).toHaveValue("Ada, Jr.\nBo\nCora");
  await entries.fill("Unapplied edit");
  await drawer.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(drawer.locator(".picker-weights .picker-weight > span")).toHaveText(["Ada, Jr.", "Bo", "Cora"]);
  await drawer.getByRole("spinbutton", { name: "Weight for Bo, entry 2", exact: true }).fill("3");
  const result = drawer.getByRole("region", { name: "Picker results" });
  const configuration = drawer.getByRole("region", { name: "Configuration" });
  expect((await result.boundingBox())!.y).toBeLessThan((await configuration.boundingBox())!.y);
  const pick = drawer.getByRole("button", { name: "Pick entry", exact: true });
  await pick.click();
  try {
    await expect.poll(() => result.locator(".picker-wheel").evaluate(el => el.getAnimations().length)).toBe(1);
    await expect(result.getByRole("listitem")).toHaveCount(0);
  } finally {
    releaseFirst();
  }
  await expect(result.getByRole("listitem")).toHaveText(["Bo"], { timeout: 9000 });
  await expect(result.locator(".picker-wheel")).toHaveCSS("transform", "matrix(-1, 0, 0, -1, 0, 0)");

  await drawer.getByRole("button", { name: "Card shuffle", exact: true }).click();
  await drawer.getByRole("spinbutton", { name: "Rounds", exact: true }).fill("2");
  await drawer.getByRole("button", { name: "Pick entries", exact: true }).click();
  await expect(result.getByRole("status")).toHaveText("2 cards face-down");
  await expect(result.locator(".deal-slot .picker-card")).toHaveCount(2);
  await expect(result.locator(".deal-slot .face")).toHaveCount(0);
  await expect(result.getByRole("status")).toHaveText("#2 · Ada, Jr.");
  await expect(result.getByRole("listitem")).toHaveText(["Bo", "Ada, Jr."]);
  await expect(result.locator(".deal-slot .card-label")).toHaveText(["Bo", "Ada, Jr."]);
  expect(await result.locator(".deal-slot .face").evaluateAll(cards => cards.map(card => card.ownerDocument.defaultView!.getComputedStyle(card).backgroundColor)))
    .toEqual(["rgb(121, 191, 198)", "rgb(244, 162, 113)"]);

  const visual = result.locator(".picker-visual");
  const resultPanel = result.locator(".picker-result");
  expect((await resultPanel.boundingBox())!.y).toBeGreaterThan((await visual.boundingBox())!.y);
  await page.setViewportSize({ width: 1280, height: 820 });
  expect((await resultPanel.boundingBox())!.x).toBeGreaterThan((await visual.boundingBox())!.x);
  const list = result.getByRole("list", { name: "Chosen entries" });
  const copy = result.getByRole("button", { name: "Copy chosen entries" });
  const copyY = (await copy.boundingBox())!.y;
  expect(await list.evaluate(el => {
    const sample = el.firstElementChild!;
    const extras = Array.from({ length: 30 }, () => sample.cloneNode(true));
    try {
      el.append(...extras);
      el.scrollTop = el.scrollHeight;
      return el.scrollTop;
    } finally {
      extras.forEach(extra => extra.parentNode?.removeChild(extra));
    }
  })).toBeGreaterThan(0);
  expect((await copy.boundingBox())!.y).toBe(copyY);
  await page.setViewportSize({ width: 375, height: 680 });

  await drawer.getByRole("button", { name: "Animal race", exact: true }).click();
  const runners = result.locator(".picker-runner");
  await expect(runners).toHaveCount(3);
  expect(new Set(await runners.evaluateAll(els => els.map(el => el.getBoundingClientRect().x))).size).toBe(1);
  await drawer.getByRole("button", { name: "Pick entries", exact: true }).click();
  await expect(result.getByRole("status")).toHaveText("1 of 2 finished…", { timeout: 9000 });
  await expect(result.getByRole("listitem")).toHaveCount(0);
  await expect(result.getByRole("listitem")).toHaveText(["Bo", "Ada, Jr."]);
  await result.getByRole("button", { name: "Copy chosen entries" }).click();
  await expect.poll(() => page.evaluate<string>("navigator.clipboard.readText()")).toMatch(/^Bo\r?\nAda, Jr\.$/);
  await drawer.getByRole("button", { name: "Close", exact: true }).click();
  const confirm = page.getByRole("dialog", { name: "Discard chosen entries?" });
  await expect(confirm.getByRole("button", { name: "Cancel" })).toBeFocused();
  await confirm.getByRole("button", { name: "Discard draw" }).click();
  await expect(opener).toBeFocused();
});

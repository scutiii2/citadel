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
  const add = drawer.getByRole("textbox", { name: "Add an entry" });
  const chips = drawer.locator(".picker-chip");
  await expect(drawer.getByRole("button", { name: "Pick one", exact: true })).toBeDisabled();
  await add.fill("Old entry");
  await add.press("Enter");
  await expect(chips).toHaveText(["Old entry"]);
  expect(picks).toBe(0);
  const [chooser] = await Promise.all([
    page.waitForEvent("filechooser"), drawer.getByRole("button", { name: "Import CSV", exact: true }).click(),
  ]);
  await chooser.setFiles({
    name: "entries.csv", mimeType: "text/csv", buffer: Buffer.from('"Ada, Jr.",Bo\r\nCora'),
  });
  await expect(chips).toHaveText(["Ada, Jr.", "Bo", "Cora"]);
  await chips.nth(1).click();
  await drawer.getByRole("spinbutton", { name: "Weight for Bo, entry 2", exact: true }).fill("3");
  await drawer.getByRole("button", { name: "Done", exact: true }).click();
  const result = drawer.getByRole("region", { name: "Picker results" });
  const panel = (await result.boundingBox())!.height;
  const pick = drawer.getByRole("button", { name: "Pick one", exact: true });
  await pick.click();
  try {
    await expect.poll(() => result.locator(".picker-wheel").evaluate(el => el.getAnimations().length)).toBe(1);
    await expect(result.getByRole("listitem")).toHaveCount(0);
  } finally {
    releaseFirst();
  }
  const flood = drawer.getByRole("button", { name: "Close the winner" });
  await expect(flood).toContainText("Bo", { timeout: 12_000 });
  await flood.click();
  await expect(result.getByRole("status")).toHaveText("Bo");
  await expect(result.locator(".picker-wheel")).toHaveCSS("transform", "matrix(-1, 0, 0, -1, 0, 0)");
  expect((await result.boundingBox())!.height).toBe(panel);

  await drawer.getByRole("button", { name: "Cards", exact: true }).click();
  await drawer.getByRole("spinbutton", { name: "Rounds", exact: true }).fill("2");
  await drawer.getByRole("button", { name: "Pick 2", exact: true }).click();
  await expect(result.getByRole("status")).toHaveText("2 cards face-down", { timeout: 9000 });
  await expect(result.locator(".deal-slot .picker-card")).toHaveCount(2);
  await expect(result.locator(".deal-slot .face")).toHaveCount(0);
  await expect(flood).toBeVisible({ timeout: 12_000 });
  await flood.click();
  await expect(result.getByRole("listitem")).toHaveText(["1 Bo", "2 Ada, Jr."]);
  await expect(result.locator(".deal-slot .card-label")).toHaveText(["Bo", "Ada, Jr."]);
  expect(await result.locator(".deal-slot .face").evaluateAll(cards => cards.map(card => card.ownerDocument.defaultView!.getComputedStyle(card).backgroundColor)))
    .toEqual(["rgb(121, 191, 198)", "rgb(244, 162, 113)"]);

  expect((await result.boundingBox())!.height).toBe(panel);

  await drawer.getByRole("button", { name: "Race", exact: true }).click();
  const runners = result.locator(".picker-runner");
  await expect(runners).toHaveCount(3);
  expect(new Set(await runners.evaluateAll(els => els.map(el => el.getBoundingClientRect().x))).size).toBe(1);
  await drawer.getByRole("button", { name: "Pick 2", exact: true }).click();
  await expect(result.getByRole("status")).toHaveText("1 of 2 finished…", { timeout: 9000 });
  await expect(result.getByRole("listitem")).toHaveCount(0);
  await expect(flood).toBeVisible({ timeout: 12_000 });
  await flood.click();
  await expect(result.getByRole("listitem")).toHaveText(["1 Bo", "2 Ada, Jr."]);
  expect((await result.boundingBox())!.height).toBe(panel);
  await result.getByRole("button", { name: "Copy chosen entries" }).click();
  await expect.poll(() => page.evaluate<string>("navigator.clipboard.readText()")).toMatch(/^Bo\r?\nAda, Jr\.$/);
  await drawer.getByRole("button", { name: "Close", exact: true }).click();
  const confirm = page.getByRole("dialog", { name: "Discard chosen entries?" });
  await expect(confirm.getByRole("button", { name: "Cancel" })).toBeFocused();
  await confirm.getByRole("button", { name: "Discard draw" }).click();
  await expect(opener).toBeFocused();
});

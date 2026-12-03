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
  const entries = drawer.getByRole("textbox", { name: "Entries", exact: true });
  await expect(entries).toBeFocused();
  await entries.fill("Old entry");
  await entries.press("Enter");
  await expect(entries).toHaveValue("Old entry\n");
  expect(picks).toBe(0);
  await drawer.getByLabel("Import CSV").setInputFiles({
    name: "entries.csv", mimeType: "text/csv", buffer: Buffer.from('"Ada, Jr.",Bo\r\nCora'),
  });
  await expect(entries).toHaveValue("Ada, Jr.\nBo\nCora");
  await drawer.getByText("Entry weights", { exact: true }).click();
  await drawer.getByRole("spinbutton", { name: "2. Bo", exact: true }).fill("3");
  const result = drawer.getByRole("region", { name: "Picker results" });
  const pick = drawer.getByRole("button", { name: "Pick entry", exact: true });
  await pick.click();
  try {
    await expect.poll(() => result.locator(".picker-wheel").evaluate(el => el.getAnimations().length)).toBe(1);
    await expect(result.getByRole("listitem")).toHaveCount(0);
  } finally {
    releaseFirst();
  }
  await expect(result.getByRole("listitem")).toHaveText(["Bo"]);
  await expect(result.locator(".picker-wheel")).toHaveCSS("transform", "matrix(-1, 0, 0, -1, 0, 0)");

  const animation = drawer.getByRole("combobox", { name: "Animation", exact: true });
  await animation.selectOption("cards");
  await pick.click();
  await expect(result.locator(".card-label")).toHaveText("Bo");
  await animation.selectOption("race");
  await pick.click();
  await expect(result.locator(".race-track.winner")).toContainText("🐢");
  await expect(result.getByRole("listitem")).toHaveText(["Bo"]);

  await drawer.getByRole("spinbutton", { name: "Rounds", exact: true }).fill("2");
  await drawer.getByRole("button", { name: "Pick entries", exact: true }).click();
  await expect(result.getByRole("listitem")).toHaveText(["Bo", "Ada, Jr."]);
  await result.getByRole("button", { name: "Copy chosen entries" }).click();
  await expect.poll(() => page.evaluate<string>("navigator.clipboard.readText()")).toMatch(/^Bo\r?\nAda, Jr\.$/);
  await drawer.getByRole("button", { name: "Close", exact: true }).click();
  const confirm = page.getByRole("dialog", { name: "Discard chosen entries?" });
  await expect(confirm.getByRole("button", { name: "Cancel" })).toBeFocused();
  await confirm.getByRole("button", { name: "Discard draw" }).click();
  await expect(opener).toBeFocused();
});

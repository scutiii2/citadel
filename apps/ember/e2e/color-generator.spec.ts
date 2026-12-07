import { expect, test } from "@playwright/test";
import { installFakeApi, newState } from "./fakeApi.ts";

test("Color celebrates each pick, copies it on request, and keeps history until discard", async ({ page, context }) => {
  const state = newState();
  let picks = 0;
  let releaseColor!: () => void;
  const pendingColor = new Promise<void>(resolve => { releaseColor = resolve; });
  await installFakeApi(page, state);
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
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
    expect(request.params).toMatchObject({ name: "tool_gen_generateColor", arguments: {} });
    await pendingColor;
    const structuredContent = picks++ === 0
      ? { color: "#408080", hue: 180, saturation: 0.5, brightness: 128 / 255 }
      : { color: "#FF0000", hue: 0, saturation: 1, brightness: 1 };
    return route.fulfill({ json: { jsonrpc: "2.0", id: request.id, result: {
      content: [], structuredContent,
    } } });
  });
  await page.setViewportSize({ width: 375, height: 680 });
  await page.goto("/generator");
  await page.getByRole("searchbox", { name: "Search generators" }).fill("color");
  const open = page.getByRole("button", { name: "Open Color", exact: true });
  await open.click();
  const drawer = page.getByRole("dialog", { name: "Color" });
  const generate = drawer.getByRole("button", { name: "Generate color", exact: true });
  const marker = drawer.locator(".color-marker");
  const shade = drawer.locator(".color-shade");
  const value = drawer.getByTestId("generated-value");
  const copyColor = drawer.getByRole("button", { name: "Copy hex color" });
  const resultRow = drawer.locator(".gen-hero");
  const celebration = drawer.locator(".color-flood");
  const history = drawer.getByRole("region", { name: "Chosen colors" });
  const autoCopy = drawer.getByRole("switch", { name: "Copy each color automatically" });
  const clipboard = () => page.evaluate<string>("navigator.clipboard.readText()");
  await expect(generate).toBeFocused();
  await expect(autoCopy).not.toBeChecked();
  await expect(value).toHaveText("#------");
  await expect(copyColor).toBeHidden();
  await expect(history.getByRole("listitem")).toHaveCount(0);
  const initialHeight = (await resultRow.boundingBox())!.height;
  await generate.click();
  try {
    await expect.poll(() => marker.evaluate(el => el.getAnimations().length)).toBe(1);
    await expect.poll(() => shade.evaluate(el => Number(el.ownerDocument.defaultView!.getComputedStyle(el).opacity))).toBeGreaterThan(0.01);
    await expect(value).toHaveText("#------");
    await expect(celebration).toBeHidden();
  } finally {
    releaseColor();
  }
  await expect(value).toHaveText("#408080");
  expect((await resultRow.boundingBox())!.height).toBe(initialHeight);
  await expect(celebration).toContainText("#408080");
  await expect(history.getByRole("listitem")).toHaveText(["#408080"]);
  const opacity = await shade.evaluate(el => Number(el.ownerDocument.defaultView!.getComputedStyle(el).opacity));
  expect(opacity).toBeCloseTo(1 - 128 / 255, 4);
  const wheel = (await drawer.locator(".color-wheel").boundingBox())!;
  const dot = (await marker.locator("span").boundingBox())!;
  expect(dot.x + dot.width / 2).toBeCloseTo(wheel.x + wheel.width / 2, 1);
  expect(dot.y + dot.height / 2).toBeCloseTo(wheel.y + wheel.height * 0.75, 1);
  await celebration.click();
  await expect.poll(clipboard).toBe("#408080");
  await expect(celebration).toBeHidden();

  await autoCopy.focus();
  await autoCopy.press("Space");
  await expect(autoCopy).toBeChecked();
  await drawer.getByRole("button", { name: "Regenerate color" }).click();
  await expect(celebration).toContainText("#FF0000");
  await expect(history.getByRole("listitem")).toHaveText(["#408080", "#FF0000"]);
  await expect(history.getByRole("status")).toHaveText("Hex color copied.");
  await expect.poll(clipboard).toBe("#FF0000");
  await history.getByRole("button", { name: "Copy all colors" }).click();
  await expect.poll(clipboard).toMatch(/^#408080\r?\n#FF0000$/);

  const confirm = page.getByRole("dialog", { name: "Discard chosen colors?" });
  const close = drawer.getByRole("button", { name: "Close", exact: true });
  await close.click();
  const cancel = confirm.getByRole("button", { name: "Cancel" });
  await expect(cancel).toBeFocused();
  await cancel.click();
  await expect(history.getByRole("listitem")).toHaveCount(2);
  await close.click();
  await confirm.getByRole("button", { name: "Discard colors" }).click();
  await expect(open).toBeFocused();
  await open.click();
  await expect(history.getByRole("listitem")).toHaveCount(0);
  await expect(value).toHaveText("#------");
  await close.click();
  await expect(drawer).toBeHidden();
  await expect(confirm).toBeHidden();
  await page.reload();
  await open.click();
  await expect(autoCopy).toBeChecked();
  expect(state.unexpected).toEqual([]);
});

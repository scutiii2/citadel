import { expect, test } from "@playwright/test";
import { installFakeApi, newState } from "./fakeApi.ts";

test("Color animates while waiting and settles on a copyable hex code", async ({ page, context }) => {
  const state = newState();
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
    return route.fulfill({ json: { jsonrpc: "2.0", id: request.id, result: {
      content: [], structuredContent: { color: "#408080", hue: 180, saturation: 0.5, brightness: 128 / 255 },
    } } });
  });
  await page.setViewportSize({ width: 375, height: 680 });
  await page.goto("/generator");
  await page.getByRole("searchbox", { name: "Search generators" }).fill("color");
  await page.getByRole("button", { name: "Open Color", exact: true }).click();
  const drawer = page.getByRole("dialog", { name: "Color" });
  const generate = drawer.getByRole("button", { name: "Generate color", exact: true });
  const marker = drawer.locator(".color-marker");
  const shade = drawer.locator(".color-shade");
  const value = drawer.getByTestId("generated-value");
  await expect(generate).toBeFocused();
  await generate.click();
  try {
    await expect.poll(() => marker.evaluate(el => el.getAnimations().length)).toBe(1);
    await expect.poll(() => shade.evaluate(el => Number(el.ownerDocument.defaultView!.getComputedStyle(el).opacity))).toBeGreaterThan(0.01);
    await expect(value).toHaveCount(0);
  } finally {
    releaseColor();
  }
  await expect(value).toHaveText("#408080");
  const opacity = await shade.evaluate(el => Number(el.ownerDocument.defaultView!.getComputedStyle(el).opacity));
  expect(opacity).toBeCloseTo(1 - 128 / 255, 4);
  const wheel = (await drawer.locator(".color-wheel").boundingBox())!;
  const dot = (await marker.locator("span").boundingBox())!;
  expect(dot.x + dot.width / 2).toBeCloseTo(wheel.x + wheel.width / 2, 1);
  expect(dot.y + dot.height / 2).toBeCloseTo(wheel.y + wheel.height * 0.75, 1);
  await drawer.getByRole("button", { name: "Copy hex color" }).click();
  await expect.poll(() => page.evaluate<string>("navigator.clipboard.readText()")).toBe("#408080");
  expect(state.unexpected).toEqual([]);
});

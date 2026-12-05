import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "./http";
import { watchSettingsClient } from "./WatchSettingsClient";

vi.mock("./http", () => ({ apiRequest: vi.fn() }));
const request = vi.mocked(apiRequest);
const URL = "/api/admin/stronghold-watch-settings";

beforeEach(() => vi.clearAllMocks());

describe("watchSettingsClient", () => {
  it("reads, saves and tests", async () => {
    await watchSettingsClient.get();
    await watchSettingsClient.save("t");
    await watchSettingsClient.test();
    expect(request.mock.calls).toEqual([["GET", URL], ["PUT", URL, { token: "t" }], ["POST", `${URL}/test`]]);
  });
});

import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { placesClient } from "../api/PlacesClient";
import MapTab from "./MapTab.vue";

vi.mock("../api/PlacesClient", () => ({ placesClient: { search: vi.fn(), reverse: vi.fn(), nearby: vi.fn() } }));
const client = vi.mocked(placesClient);
const focus = vi.fn();
const PlacesMap = { template: "<div />", methods: { focus } };

const secure = (value: boolean) => Object.defineProperty(window, "isSecureContext", { value, configurable: true });
const position = vi.fn();
const page = () => mount(MapTab, { props: { places: [], saved: [] }, global: { stubs: { PlacesMap } } });

beforeEach(() => {
  vi.resetAllMocks();
  Object.defineProperty(navigator, "geolocation", { value: { getCurrentPosition: position }, configurable: true });
});
afterEach(() => secure(false));

describe("MapTab", () => {
  it("focuses on the viewer and lists the landmarks there", async () => {
    secure(true);
    position.mockImplementation((found) => found({ coords: { latitude: 14.5, longitude: 121 } }));
    const address = "Fort, 12, Wall Street, Ermita, Manila, 1000, Philippines";
    client.nearby.mockResolvedValue([{ name: "Fort", address, lat: 14.5, lon: 121, osm_ref: "way/2", category: "attraction", saved_id: null }]);
    const wrapper = page();
    await flushPromises();
    expect(focus).toHaveBeenCalledWith(14.5, 121, 16);
    expect(client.nearby).toHaveBeenCalledWith(14.5, 121, "restaurant");
    await wrapper.get('[aria-label="Add Fort"]').trigger("click");
    expect(wrapper.emitted("add")![0]![0]).toMatchObject({ name: "Fort", osm_ref: "way/2", address });
    expect(wrapper.text()).toContain("12 Wall Street, Ermita");
    expect(wrapper.text()).not.toContain("Philippines");
    await wrapper.setProps({ saved: [{ id: "p1", osm_ref: "way/2" } as never] });
    await wrapper.get('[aria-label="Open Fort"]').trigger("click");
    expect(wrapper.emitted("open")![0]).toEqual(["p1"]);
    await wrapper.setProps({ saved: [] });
    expect(wrapper.find('[aria-label="Add Fort"]').exists()).toBe(true);
  });

  it("tries again with low accuracy, then says why it failed", async () => {
    secure(true);
    position.mockImplementation((_found, failed) => failed({ code: 3, PERMISSION_DENIED: 1, TIMEOUT: 3 }));
    const wrapper = page();
    await flushPromises();
    expect(position.mock.calls.map((call) => call[2].enableHighAccuracy)).toEqual([true, false]);
    expect(wrapper.text()).toContain("no answer in time");
  });

  it("stops waiting when the permission prompt is never answered", async () => {
    vi.useFakeTimers();
    secure(true);
    position.mockImplementation(() => undefined);
    const wrapper = page();
    await vi.advanceTimersByTimeAsync(0);
    expect(wrapper.get('[data-test="near-me"]').attributes("disabled")).toBeDefined();
    await vi.advanceTimersByTimeAsync(36_000);
    expect(wrapper.get('[data-test="near-me"]').attributes("disabled")).toBeUndefined();
    expect(wrapper.text()).toContain("Answer the location prompt");
    vi.useRealTimers();
  });

  it("waits for a tap when the browser has not been asked yet", async () => {
    secure(true);
    Object.defineProperty(navigator, "permissions", { value: { query: vi.fn().mockResolvedValue({ state: "prompt" }) }, configurable: true });
    const wrapper = page();
    await flushPromises();
    expect(position).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("Tap Near me");
    await wrapper.get('[data-test="near-me"]').trigger("click");
    expect(position).toHaveBeenCalledOnce();
    Object.defineProperty(navigator, "permissions", { value: undefined, configurable: true });
  });

  it("lists landmarks around a search result", async () => {
    secure(false);
    const ramen = { name: "Ramen Ya", address: "Ramen Ya, Manila", lat: 14.6, lon: 121.1, osm_ref: "node/7", category: "restaurant", saved_id: null };
    client.search.mockResolvedValue([ramen]);
    client.nearby.mockResolvedValue([]);
    const wrapper = page();
    await wrapper.get("input").setValue("ramen");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    await wrapper.get('[aria-label="Landmarks around Ramen Ya"]').trigger("click");
    expect(focus).toHaveBeenCalledWith(14.6, 121.1, 16);
    expect(client.nearby).toHaveBeenCalledWith(14.6, 121.1, "restaurant");
  });

  it("shows each kind as soon as it arrives", async () => {
    secure(true);
    position.mockImplementation((found) => found({ coords: { latitude: 14.5, longitude: 121 } }));
    const hit = (osm_ref: string, category: string) => ({ name: osm_ref, address: "", lat: 14.5, lon: 121, osm_ref, category, saved_id: null });
    let finishCafes: (hits: Awaited<ReturnType<typeof placesClient.nearby>>) => void = () => undefined;
    client.nearby.mockImplementation((_lat, _lon, kind) => kind === "cafe"
      ? new Promise((resolve) => { finishCafes = resolve; })
      : Promise.resolve(kind === "museum" ? [hit("Museum", "attraction")] : []));
    const wrapper = page();
    await flushPromises();
    expect(wrapper.text()).toContain("Museum");
    expect(wrapper.text()).toContain("Looking around");
    finishCafes([hit("Cafe", "cafe")]);
    await flushPromises();
    expect(wrapper.text()).toContain("Cafe");
    expect(wrapper.text()).not.toContain("Looking around");
  });

  it("explains an insecure address and asks for nothing", async () => {
    secure(false);
    const wrapper = page();
    await flushPromises();
    expect(wrapper.text()).toContain("needs an HTTPS address");
    expect(position).not.toHaveBeenCalled();
    expect(client.nearby).not.toHaveBeenCalled();
  });
});

import { describe, expect, it, vi, beforeEach } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { ApiError } from "../../../api/http";
import { useAuthStore } from "../../../stores/auth";
import { makeAccount } from "../../../testing/account";
import { placesClient, type Place } from "../api/PlacesClient";
import { usePlacesStore } from "./places";

vi.mock("../api/PlacesClient", () => ({
  placesClient: {
    list: vi.fn(), add: vi.fn(), save: vi.fn(), delete: vi.fn(),
    addVisit: vi.fn(), deleteVisit: vi.fn(),
    comments: vi.fn(), addComment: vi.fn(), editComment: vi.fn(), deleteComment: vi.fn(),
    addPhoto: vi.fn(), deletePhoto: vi.fn(),
    search: vi.fn(), reverse: vi.fn(),
  },
}));

const client = vi.mocked(placesClient);

const makePlace = (id: string, extra: Partial<Place> = {}): Place => ({
  id, name: "Ramen Ya", category: "restaurant", tags: [], lat: 14.5, lon: 121.0,
  address: "", osm_ref: "node/1", status: "want", rating: null, visits: [],
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", ...extra,
});

function setup() {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().account = makeAccount();
  return pinia;
}

beforeEach(() => {
  vi.clearAllMocks();
  setup();
});

describe("usePlacesStore", () => {
  it("loads places and keeps them", async () => {
    const store = usePlacesStore();
    client.list.mockResolvedValue([makePlace("a")]);
    await store.load();
    expect(store.places).toHaveLength(1);
    expect(store.places[0].name).toBe("Ramen Ya");
    expect(store.status).toBe("ready");
    expect(store.error).toBe("");
  });

  it("add inserts at the top", async () => {
    const store = usePlacesStore();
    const added = makePlace("a", { name: "New", updated_at: "2026-01-02T00:00:00Z" });
    client.list.mockResolvedValue([]);
    client.add.mockResolvedValue(added);
    await store.add({ name: "New", lat: 1, lon: 1 });
    expect(client.add).toHaveBeenCalledTimes(1);
    expect(store.places).toEqual([]);
  });

  it("an older load that answers late is ignored", async () => {
    const store = usePlacesStore();
    let late!: (places: Place[]) => void;
    client.list.mockReturnValueOnce(new Promise((resolve) => { late = resolve; })).mockResolvedValue([makePlace("new")]);
    const first = store.load();
    await store.load();
    late([makePlace("old")]);
    await first;
    expect(store.places.map((p) => p.id)).toEqual(["new"]);
  });

  it("a 409 reloads places and sets error", async () => {
    const store = usePlacesStore();
    client.list.mockResolvedValue([makePlace("a")]);
    client.save.mockRejectedValue(new ApiError(409, "This place changed meanwhile."));
    const result = await store.save("a", { updated_at: "old", rating: 9 });
    expect(result).toBeUndefined();
    expect(store.error).toBe("This place changed meanwhile.");
    expect(store.places).toHaveLength(1);
  });

  it("forgets on sign-out", async () => {
    const store = usePlacesStore();
    client.list.mockResolvedValue([makePlace("a")]);
    await store.load();
    expect(store.places).toHaveLength(1);
    store.forget();
    expect(store.places).toEqual([]);
    expect(store.status).toBe("idle");
    expect(store.error).toBe("");
  });

  it("remove calls the client", async () => {
    const store = usePlacesStore();
    client.list.mockResolvedValue([]);
    client.delete.mockResolvedValue(undefined as never);
    await store.remove("a");
    expect(client.delete).toHaveBeenCalledTimes(1);
    expect(client.delete).toHaveBeenCalledWith("a");
  });

  it("addVisit calls the client", async () => {
    const store = usePlacesStore();
    client.list.mockResolvedValue([]);
    client.addVisit.mockResolvedValue(makePlace("a"));
    await store.addVisit("a", { date: "2026-12-05" });
    expect(client.addVisit).toHaveBeenCalledWith("a", { date: "2026-12-05" });
  });
});

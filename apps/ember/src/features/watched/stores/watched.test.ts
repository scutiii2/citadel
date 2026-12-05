import { beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { ApiError } from "../../../api/http";
import { useAuthStore } from "../../../stores/auth";
import { makeAccount } from "../../../testing/account";
import { watchedClient, type WatchTitle } from "../api/WatchedClient";
import { useWatchedStore } from "./watched";

vi.mock("../api/WatchedClient", () => ({
  watchedClient: {
    list: vi.fn(), add: vi.fn(), save: vi.fn(), delete: vi.fn(),
    rateEpisode: vi.fn(), deleteEpisode: vi.fn(), logWatch: vi.fn(), deleteLog: vi.fn(),
    search: vi.fn(), seasons: vi.fn(), episodes: vi.fn(), recommendations: vi.fn(), hide: vi.fn(), stats: vi.fn(),
    shares: vi.fn(), share: vi.fn(), createShare: vi.fn(), deleteShare: vi.fn(),
  },
}));

const client = vi.mocked(watchedClient);

const makeTitle = (id: string, extra: Partial<WatchTitle> = {}): WatchTitle => ({
  id, media: "movie", tmdb_id: 11, name: "Heat", year: 1995, genres: ["Crime"], overview: "", poster_path: "",
  status: "watchlist", rating: null, review: "", episodes: {}, log: [], created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z", effective_rating: null, rating_is_average: false, ...extra,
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

describe("useWatchedStore", () => {
  it("loads titles and keeps them", async () => {
    const store = useWatchedStore();
    client.list.mockResolvedValue([makeTitle("a")]);
    await store.load();
    expect(store.titles).toHaveLength(1);
    expect(store.titles[0].name).toBe("Heat");
    expect(store.status).toBe("ready");
    expect(store.error).toBe("");
  });

  it("add inserts at the top", async () => {
    const store = useWatchedStore();
    const added = makeTitle("a", { name: "New", updated_at: "2026-01-02T00:00:00Z" });
    client.list.mockResolvedValue([]);
    client.add.mockResolvedValue(added);
    await store.add({ media: "movie", name: "New" });
    expect(client.add).toHaveBeenCalledTimes(1);
    expect(store.titles).toEqual([]);
  });

  it("an older load that answers late is ignored", async () => {
    const store = useWatchedStore();
    let late!: (titles: WatchTitle[]) => void;
    client.list.mockReturnValueOnce(new Promise((resolve) => { late = resolve; })).mockResolvedValue([makeTitle("new")]);
    const first = store.load();
    await store.load();
    late([makeTitle("old")]);
    await first;
    expect(store.titles.map((t) => t.id)).toEqual(["new"]);
  });

  it("a 409 reloads titles and sets error", async () => {
    const store = useWatchedStore();
    client.list.mockResolvedValue([makeTitle("a")]);
    client.save.mockRejectedValue(new ApiError(409, "This title changed meanwhile."));
    const result = await store.save("a", { updated_at: "old", rating: 9 });
    expect(result).toBeUndefined();
    expect(store.error).toBe("This title changed meanwhile.");
    expect(store.titles).toHaveLength(1);
  });

  it("forgets on sign-out", async () => {
    const store = useWatchedStore();
    client.list.mockResolvedValue([makeTitle("a")]);
    await store.load();
    expect(store.titles).toHaveLength(1);
    store.forget();
    expect(store.titles).toEqual([]);
    expect(store.status).toBe("idle");
    expect(store.error).toBe("");
  });

  it("deleteTitle calls the client", async () => {
    const store = useWatchedStore();
    client.list.mockResolvedValue([]);
    client.delete.mockResolvedValue(undefined as never);
    await store.deleteTitle("a");
    expect(client.delete).toHaveBeenCalledTimes(1);
    expect(client.delete).toHaveBeenCalledWith("a");
  });

  it("rateEpisode calls the client", async () => {
    const store = useWatchedStore();
    client.list.mockResolvedValue([]);
    client.rateEpisode.mockResolvedValue(makeTitle("a"));
    await store.rateEpisode("a", 1, 1, { rating: 9 });
    expect(client.rateEpisode).toHaveBeenCalledWith("a", 1, 1, { rating: 9 });
  });

  it("logWatch calls the client", async () => {
    const store = useWatchedStore();
    client.list.mockResolvedValue([]);
    client.logWatch.mockResolvedValue(makeTitle("a"));
    await store.logWatch("a", { date: "2026-12-05" });
    expect(client.logWatch).toHaveBeenCalledWith("a", { date: "2026-12-05" });
  });
});
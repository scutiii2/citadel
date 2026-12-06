import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { ApiError } from "../../api/http";
import { useAuthStore } from "../../stores/auth";
import { makeAccount } from "../../testing/account";
import { watchedClient, type WatchTitle } from "./api/WatchedClient";
import WatchedView from "./WatchedView.vue";

vi.mock("./api/WatchedClient", () => ({
  watchedClient: {
    list: vi.fn(), add: vi.fn(), save: vi.fn(), delete: vi.fn(),
    rateEpisode: vi.fn(), deleteEpisode: vi.fn(), logWatch: vi.fn(), deleteLog: vi.fn(),
    search: vi.fn(), seasons: vi.fn(), episodes: vi.fn(), recommendations: vi.fn(), moreRecommendations: vi.fn(), hide: vi.fn(), stats: vi.fn(),
    shares: vi.fn(), share: vi.fn(), createShare: vi.fn(), deleteShare: vi.fn(),
    playlists: vi.fn(), createPlaylist: vi.fn(), removePlaylist: vi.fn(), setPlaylistTitle: vi.fn(), latestSeason: vi.fn(),
  },
}));

const client = vi.mocked(watchedClient);
const heat: WatchTitle = {
  id: "a", media: "movie", tmdb_id: null, name: "Heat", year: 1995, genres: ["Crime"], overview: "", poster_path: "",
  status: "watched", rating: 9, review: "", episodes: {}, log: [], created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z", effective_rating: 9, rating_is_average: false,
};

async function page(path = "/watched") {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().account = makeAccount();
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: "/watched", component: WatchedView }] });
  await router.push(path);
  const wrapper = mount(WatchedView, { global: { plugins: [pinia, router] }, attachTo: document.body });
  await flushPromises();
  return { wrapper, router };
}

const button = (wrapper: Awaited<ReturnType<typeof page>>["wrapper"], text: string) => {
  const found = wrapper.findAll("button").find((b) => b.text() === text);
  if (!found) throw new Error(`No button "${text}"`);
  return found;
};

beforeEach(() => {
  vi.resetAllMocks();
  client.list.mockResolvedValue([heat]);
  client.playlists.mockResolvedValue([]);
  client.recommendations.mockResolvedValue({ items: [], popular: [], watchlist: [], note: "" });
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); };
});
afterEach(() => {
  vi.useRealTimers();
  document.body.innerHTML = "";
});

describe("WatchedView", () => {
  it("shows four shelves and keeps the same grid when filtering or expanding", async () => {
    client.list.mockResolvedValue([{ ...heat, status: "watching" }]);
    const { wrapper } = await page();
    expect(wrapper.find('[role="tablist"]').exists()).toBe(false);
    expect(wrapper.findAll(".w-shelf").filter(shelf => shelf.isVisible())).toHaveLength(4);
    const shelf = wrapper.get('[aria-label="Continue Watching"]');
    expect(shelf.get(".w-posters").classes()).toContain("w-rail");
    await wrapper.get('[aria-label="Library filters"]').trigger("click");
    expect(wrapper.get("#watched-filters").findAll("button").map(option => option.text())).toEqual(["Films", "Series"]);
    await button(wrapper, "Series").trigger("click");
    expect(shelf.find(".w-cover").exists()).toBe(false);
    await button(wrapper, "Series").trigger("click");
    await wrapper.get('[aria-label="View more Continue Watching"]').trigger("click");
    expect(shelf.get(".w-posters").classes()).not.toContain("w-rail");
    expect(wrapper.findAll(".w-shelf").filter(section => section.isVisible())).toHaveLength(1);
    await wrapper.get('[aria-label="Collapse Continue Watching"]').trigger("click");
    expect(shelf.get(".w-posters").classes()).toContain("w-rail");
    wrapper.unmount();
  });

  it("keeps personalized and popular suggestions separate and supports old For you links", async () => {
    const movie = { media: "movie" as const, tmdb_id: 5, name: "Collateral", year: 2004, genres: [], overview: "", poster_path: "", score: 7, because: [] };
    client.recommendations.mockResolvedValue({
      items: [movie], watchlist: [], note: "",
      popular: [movie, { ...movie, tmdb_id: 7, name: "Thief" }],
    });
    const { wrapper } = await page("/watched?tab=foryou");
    expect(wrapper.find('[aria-label="Collapse For you"]').exists()).toBe(true);
    const created = { ...heat, id: "b", name: movie.name, tmdb_id: movie.tmdb_id, status: "watchlist" as const };
    client.add.mockResolvedValue(created);
    client.list.mockResolvedValue([heat, created]);
    await wrapper.get('[aria-label="Add Collateral to Watch Next"]').trigger("click");
    await flushPromises();
    expect(client.add).toHaveBeenCalledWith({ media: "movie", tmdb_id: 5, status: "watchlist" });
    const removed = { ...created, watch_next: false };
    client.save.mockResolvedValue(removed);
    client.list.mockResolvedValue([heat, removed]);
    await wrapper.get('[aria-label="Remove Collateral from Watch Next"]').trigger("click");
    await flushPromises();
    expect(client.save).toHaveBeenCalledWith("b", expect.objectContaining({ watch_next: false }));
    expect(wrapper.find('[aria-label="Add Collateral to Watch Next"]').exists()).toBe(true);
    await wrapper.get('[aria-label="Collapse For you"]').trigger("click");
    expect(wrapper.get('section[aria-label="Suggestions"]').text()).toContain("Thief");
    expect(wrapper.get('section[aria-label="Suggestions"]').text()).not.toContain("Collateral");
    wrapper.unmount();
  });

  it("appends more unique titles to the focused shelf, retaining its page after an error", async () => {
    const movie = { media: "movie" as const, tmdb_id: 5, name: "Collateral", year: 2004, genres: [], overview: "", poster_path: "", score: 7, because: [] };
    const popular = { ...movie, tmdb_id: 7, name: "Thief" };
    client.recommendations.mockResolvedValue({ items: [movie], popular: [popular], watchlist: [], note: "" });
    client.moreRecommendations
      .mockRejectedValueOnce(new Error("Try again soon"))
      .mockResolvedValueOnce({ items: [movie, popular, { ...movie, tmdb_id: 8, name: "New pick" }], next_page: 2 })
      .mockResolvedValueOnce({ items: [], next_page: null });
    const { wrapper } = await page();
    expect(wrapper.find(".w-discovery-tools").exists()).toBe(false);
    await wrapper.get('[aria-label="View more For you"]').trigger("click");
    const findMore = button(wrapper, "Search for more");
    await findMore.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Try again soon");
    await findMore.trigger("click");
    await flushPromises();
    const forYou = wrapper.get('section[aria-label="For you"]');
    expect(forYou.findAll(".w-cover").map(card => card.attributes("aria-label"))).toEqual(["Collateral", "New pick"]);
    expect(client.moreRecommendations.mock.calls).toEqual([["for-you", 1], ["for-you", 1]]);
    await findMore.trigger("click");
    await flushPromises();
    expect(client.moreRecommendations).toHaveBeenLastCalledWith("for-you", 2);
    expect(findMore.attributes()).toHaveProperty("disabled");
    await wrapper.get('[aria-label="Collapse For you"]').trigger("click");
    await wrapper.get('[aria-label="View more Suggestions"]').trigger("click");
    client.moreRecommendations.mockResolvedValueOnce({ items: [], next_page: null });
    await button(wrapper, "Search for more").trigger("click");
    await flushPromises();
    expect(client.moreRecommendations).toHaveBeenLastCalledWith("suggestions", 1);
    wrapper.unmount();
  });

  it("puts Favorites and playlist buttons on every card and finishes the rating before favoriting a suggestion", async () => {
    const movie = { media: "movie" as const, tmdb_id: 5, name: "Collateral", year: 2004, genres: [], overview: "", poster_path: "", score: 7, because: [] };
    client.recommendations.mockResolvedValue({ items: [movie], watchlist: [], note: "", popular: [] });
    const { wrapper } = await page("/watched?tab=foryou");
    expect(wrapper.find('[aria-label="Add Collateral to a playlist"]').exists()).toBe(true);
    const created = { ...heat, id: "b", name: movie.name, tmdb_id: 5, rating: null, effective_rating: null, status: "watchlist" as const };
    const kept = { ...created, watch_next: false };
    client.add.mockResolvedValue(created);
    client.save.mockResolvedValue(kept);
    client.list.mockResolvedValue([heat, kept]);
    await wrapper.get('[aria-label="Add Collateral to Favorites"]').trigger("click");
    await flushPromises();
    expect(client.save).toHaveBeenCalledWith("b", expect.objectContaining({ watch_next: false }));
    expect(client.save).not.toHaveBeenCalledWith("b", expect.objectContaining({ favorite: true }));
    expect(wrapper.get("#watched-favorite-help").text()).toContain("rating");
    wrapper.unmount();
  });

  it("creates a private playlist through the toolbar and favorites a title only once its rating is complete", async () => {
    client.createPlaylist.mockResolvedValue({ id: "weekend", name: "Weekend", title_ids: [] });
    const { wrapper } = await page();
    const toolbar = wrapper.get('.w-toolbar [aria-label="Create playlist"]');
    await toolbar.trigger("click");
    const form = wrapper.get("dialog[open] form");
    await form.get("input").setValue("Weekend");
    await form.trigger("submit");
    await flushPromises();
    expect(client.createPlaylist).toHaveBeenCalledWith("Weekend");
    expect(wrapper.get('section[aria-label="Playlists"]').text()).toContain("Weekend");
    await wrapper.get("#watched-back-playlists").trigger("click");
    expect(wrapper.get('section[aria-label="Playlists"]').findAll(".w-cover").map(card => card.attributes("aria-label")))
      .toEqual(["Watch Next", "Favorites", "All titles", "Weekend"]);
    await wrapper.get("#watched-list-all").trigger("click");
    await wrapper.get('.w-cover[aria-label="Heat"]').trigger("click");
    await button(wrapper, "Add to playlist").trigger("click");
    expect(wrapper.get("#watched-playlist-choices").text()).toContain("Weekend");
    await button(wrapper, "Add to Favorites").trigger("click");
    expect(client.save).not.toHaveBeenCalled();
    expect(wrapper.get("#watched-favorite-help").text()).toContain("rating");
    expect(button(wrapper, "Cancel Favorites")).toBeTruthy();
    await wrapper.get("dialog[open] textarea").setValue("A classic.");
    const reviewed = { ...heat, review: "A classic.", updated_at: "2026-01-02T00:00:00Z" };
    const favorited = { ...reviewed, favorite: true, updated_at: "2026-01-03T00:00:00Z" };
    client.save.mockResolvedValueOnce(reviewed).mockResolvedValue(favorited);
    client.list.mockResolvedValueOnce([reviewed]).mockResolvedValue([favorited]);
    await wrapper.get("dialog[open] form").trigger("submit");
    await flushPromises();
    expect(client.save).toHaveBeenLastCalledWith(heat.id, { updated_at: reviewed.updated_at, favorite: true });
    expect(button(wrapper, "Remove from Favorites")).toBeTruthy();
    wrapper.unmount();
  });

  it("still offers manual add when TMDB is not configured", async () => {
    client.search.mockRejectedValue(new ApiError(503, "[1001] DEP_NOT_CONFIGURED tmdb not configured"));
    const { wrapper } = await page("/watched?tab=watchlist");
    vi.useFakeTimers();
    await wrapper.get('[data-test="add-title"]').trigger("click");
    await wrapper.get('dialog[open] input[type="search"]').setValue("alien");
    await vi.advanceTimersByTimeAsync(300);
    vi.useRealTimers();
    await flushPromises();
    expect(wrapper.text()).toContain("TMDB is not configured");
    expect(wrapper.text()).toContain("Name");
    expect(button(wrapper, "Add title")).toBeTruthy();
    wrapper.unmount();
  });

  it("focuses Cancel when asking to delete a title", async () => {
    const { wrapper } = await page();
    await wrapper.get("#watched-list-all").trigger("click");
    await wrapper.get('.w-cover[aria-label="Heat"]').trigger("click");
    await flushPromises();
    await button(wrapper, "Delete title").trigger("click");
    await flushPromises();
    const confirm = wrapper.findAll("dialog[open]").find((d) => d.text().includes("Delete title?"))!;
    expect(confirm.get("button.cancel").attributes()).toHaveProperty("autofocus");
    expect(client.delete).not.toHaveBeenCalled();
    wrapper.unmount();
  });
});

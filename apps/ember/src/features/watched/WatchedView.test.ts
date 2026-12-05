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
    search: vi.fn(), seasons: vi.fn(), episodes: vi.fn(), recommendations: vi.fn(), hide: vi.fn(), stats: vi.fn(),
    shares: vi.fn(), share: vi.fn(), createShare: vi.fn(), deleteShare: vi.fn(),
  },
}));

const client = vi.mocked(watchedClient);
const heat: WatchTitle = {
  id: "a", media: "movie", tmdb_id: null, name: "Heat", year: 1995, genres: ["Crime"], overview: "", poster_path: "",
  status: "watched", rating: 9, review: "", episodes: {}, log: [], created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z", effective_rating: 9, rating_is_average: false,
};

async function page() {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().account = makeAccount();
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: "/watched", component: WatchedView }] });
  await router.push("/watched");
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
  client.stats.mockResolvedValue({
    total: 1, by_media: { movie: 1 }, by_status: { watched: 1 }, average_rating: 9, ratings: { "9": 1 },
    genres: [{ genre: "Crime", count: 1 }], months: [{ month: "2026-01", count: 0 }],
  });
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); };
});
afterEach(() => {
  vi.useRealTimers();
  document.body.innerHTML = "";
});

describe("WatchedView", () => {
  it("shows the library and keeps the tab in the query", async () => {
    const { wrapper, router } = await page();
    expect(wrapper.text()).toContain("Heat");
    expect(wrapper.text()).toContain("4.5 of 5 stars");
    await wrapper.get("#watched-tab-stats").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query.tab).toBe("stats");
    expect(wrapper.text()).toContain("Rating spread");
    wrapper.unmount();
  });

  it("lists what is popular this week under For you", async () => {
    client.recommendations.mockResolvedValue({
      items: [], watchlist: [], note: "Rate a few titles.",
      popular: [{ media: "movie", tmdb_id: 5, name: "Collateral", year: 2004, genres: [], overview: "", poster_path: "", score: 7, because: [] }],
    });
    const { wrapper } = await page();
    await wrapper.get("#watched-tab-foryou").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("Popular this week");
    expect(wrapper.get('section[aria-label="Popular this week"] .w-poster-grid').text()).toContain("Collateral");
    wrapper.unmount();
  });

  it("still offers manual add when TMDB is not configured", async () => {
    client.search.mockRejectedValue(new ApiError(503, "[1001] DEP_NOT_CONFIGURED tmdb not configured"));
    const { wrapper } = await page();
    vi.useFakeTimers();
    await wrapper.get('[data-test="add-title"]').trigger("click");
    await wrapper.get('input[type="search"][maxlength="200"]').setValue("alien");
    await vi.advanceTimersByTimeAsync(300);
    vi.useRealTimers();
    await flushPromises();
    expect(wrapper.text()).toContain("TMDB is not configured");
    expect(wrapper.text()).toContain("Name");
    expect(button(wrapper, "Add title")).toBeTruthy();
    wrapper.unmount();
  });

  it("keeps a review in the docked details while filtering and asks before changing title", async () => {
    client.list.mockResolvedValue([heat, { ...heat, id: "b", name: "Collateral" }]);
    const { wrapper } = await page();
    const heatCard = wrapper.get<HTMLButtonElement>(".w-poster-grid button");
    await heatCard.trigger("click");
    await flushPromises();
    expect(heatCard.attributes("aria-pressed")).toBe("true");
    const details = wrapper.get('section[aria-label="Title details"]');
    const review = details.get<HTMLTextAreaElement>("textarea");
    await review.setValue("Keep this draft.");
    await wrapper.get("#watched-title-search").setValue("Collateral");
    expect(wrapper.get(".w-shelf-heading").text()).toContain("1 title");

    const collateral = wrapper.get<HTMLButtonElement>(".w-poster-grid button");
    await collateral.trigger("click");
    await flushPromises();
    const confirm = wrapper.get('dialog[aria-label="Discard changes?"][open]');
    await confirm.get("button.cancel").trigger("click");
    expect(review.element.value).toBe("Keep this draft.");

    await collateral.trigger("click");
    await flushPromises();
    await wrapper.get('dialog[aria-label="Discard changes?"][open] button.confirm').trigger("click");
    await flushPromises();
    expect(wrapper.get('section[aria-label="Title details"] h4').text()).toBe("Collateral");
    await wrapper.get('section[aria-label="Title details"] button[aria-label="Close"]').trigger("click");
    await flushPromises();
    expect(document.activeElement).toBe(collateral.element);
    wrapper.unmount();
  });

  it("focuses Cancel when asking to delete a title", async () => {
    const { wrapper } = await page();
    await wrapper.findAll("button").find((b) => b.text().includes("Heat"))!.trigger("click");
    await flushPromises();
    await button(wrapper, "Delete title").trigger("click");
    await flushPromises();
    const confirm = wrapper.findAll("dialog[open]").find((d) => d.text().includes("Delete title?"))!;
    expect(confirm.get("button.cancel").attributes()).toHaveProperty("autofocus");
    expect(client.delete).not.toHaveBeenCalled();
    wrapper.unmount();
  });
});

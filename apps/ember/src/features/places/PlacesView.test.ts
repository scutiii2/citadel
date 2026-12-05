import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { useAuthStore } from "../../stores/auth";
import { makeAccount } from "../../testing/account";
import { placesClient, type Place } from "./api/PlacesClient";
import PlacesView from "./PlacesView.vue";

vi.mock("./api/PlacesClient", () => ({
  placesClient: {
    list: vi.fn(), add: vi.fn(), save: vi.fn(), delete: vi.fn(), addVisit: vi.fn(), deleteVisit: vi.fn(),
    comments: vi.fn(), addComment: vi.fn(), editComment: vi.fn(), deleteComment: vi.fn(),
    addPhoto: vi.fn(), deletePhoto: vi.fn(), photoPath: vi.fn(), search: vi.fn(), reverse: vi.fn(),
  },
}));
vi.mock("./photo", () => ({ shrinkPhoto: vi.fn(async () => "AAAA") }));

const client = vi.mocked(placesClient);
const ramen: Place = {
  id: "a", name: "Ramen Ya", category: "restaurant", tags: [], lat: 14.5, lon: 121, address: "Manila", osm_ref: "",
  status: "visited", rating: 8, visits: [], created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};
const comment = (text: string) => ({ id: "c", place_id: "a", text, photos: [], created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" });

async function page() {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().account = makeAccount();
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: "/places", component: PlacesView }] });
  await router.push("/places?tab=list");
  const wrapper = mount(PlacesView, { global: { plugins: [pinia, router], stubs: { PlacesMap: true } }, attachTo: document.body });
  await flushPromises();
  return wrapper;
}

beforeEach(() => {
  vi.resetAllMocks();
  client.list.mockResolvedValue([ramen]);
  client.comments.mockResolvedValue([]);
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); };
});
afterEach(() => { document.body.innerHTML = ""; });

describe("PlacesView", () => {
  it("lists a saved place and filters it out", async () => {
    const wrapper = await page();
    expect(wrapper.text()).toContain("Ramen Ya");
    expect(wrapper.text()).toContain("4 of 5 stars");
    await wrapper.get('[data-test="category"]').setValue("cafe");
    expect(wrapper.text()).toContain("No places match these filters.");
    wrapper.unmount();
  });

  it("shows comment text as text and links only the address", async () => {
    client.comments.mockResolvedValue([comment("x <img src=y> https://a.test")]);
    const wrapper = await page();
    await wrapper.get(".place-card").trigger("click");
    await flushPromises();
    const text = wrapper.get(".comment-text");
    expect(text.findAll("img")).toHaveLength(0);
    const links = text.findAll("a");
    expect(links.map((a) => a.attributes("href"))).toEqual(["https://a.test"]);
    expect(links[0]!.attributes("rel")).toBe("noopener noreferrer");
    wrapper.unmount();
  });

  it("adds a typed place with numeric coordinates", async () => {
    client.add.mockResolvedValue(ramen);
    const wrapper = await page();
    await wrapper.get('[data-test="add-place"]').trigger("click");
    await wrapper.get('[data-test="name"]').setValue("New");
    await wrapper.get('[data-test="lat"]').setValue("1.5");
    await wrapper.get('[data-test="lon"]').setValue("2.5");
    wrapper.get('[data-test="name"]').element.closest("form")!.dispatchEvent(new Event("submit"));
    await flushPromises();
    expect(client.add).toHaveBeenCalledWith(expect.objectContaining({ name: "New", lat: 1.5, lon: 2.5 }));
    wrapper.unmount();
  });

  it("keeps a posted comment and names the photo that failed", async () => {
    client.addComment.mockResolvedValue(comment("good"));
    client.addPhoto.mockRejectedValue(new Error("Your photo storage is full."));
    const wrapper = await page();
    await wrapper.get(".place-card").trigger("click");
    await flushPromises();
    await wrapper.get('[data-test="comment"]').setValue("good");
    const input = wrapper.get('[data-test="photos"]');
    Object.defineProperty(input.element, "files", { value: [new File(["x"], "menu.jpg", { type: "image/jpeg" })] });
    await input.trigger("change");
    wrapper.get('[data-test="comment"]').element.closest("form")!.dispatchEvent(new Event("submit"));
    await flushPromises();
    expect(client.deleteComment).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("menu.jpg");
    wrapper.unmount();
  });
});

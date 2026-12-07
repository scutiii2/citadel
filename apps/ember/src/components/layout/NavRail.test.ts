import { flushPromises, mount } from "@vue/test-utils";
import { defineComponent, h } from "vue";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import type { Account } from "../../api/auth/AuthClient";
import { authClient } from "../../api/auth/AuthClient";
import { navPreferencesClient, type NavPrefs } from "../../api/navigation/NavPreferencesClient";
import { settingsClient } from "../../api/navigation/SettingsClient";
import { NAV_PAGES } from "../../router/pages";
import { useAuthStore } from "../../stores/auth";
import NavRail from "./NavRail.vue";
import { ticketsClient } from "../../features/tickets/api/TicketsClient";
vi.mock("../../features/tickets/api/TicketsClient", () => ({ ticketsClient: { unreadCount: vi.fn(() => Promise.resolve(2)) } }));

vi.mock("../../api/auth/AuthClient", () => ({ authClient: { logout: vi.fn(() => Promise.resolve()) } }));
vi.mock("../../api/navigation/SettingsClient", () => ({ settingsClient: { get: vi.fn(), pages: vi.fn() } }));
vi.mock("../../api/navigation/NavPreferencesClient", () => ({
  navPreferencesClient: { get: vi.fn(() => Promise.resolve({ order: [], pinned: [], hidden: [] })), save: vi.fn(async (prefs: NavPrefs) => prefs) },
}));

const ACCOUNT: Account = {
  id: 1,
  username: "lex",
  email: "lex@example.com",
  email_verified: true,
  roles: [],
  permissions: ["chat.use", "tools.view", "tools.execute", "files.upload", "files.download", "chat.share", "extensions.personal.manage"],
};

async function setup(account: Account | null) {
  const pinia = createPinia();
  setActivePinia(pinia);
  const auth = useAuthStore();
  auth.account = account;
  const stub = { template: "<div />" };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      ...NAV_PAGES.map((p) => ({ path: p.to === "/tickets" ? "/tickets/:id?" : p.to, component: stub })),
      { path: "/brain/skills", component: stub },
      { path: "/capabilities/:name", name: "capability-page", component: stub },
      { path: "/chat/:id", name: "chat-id", component: stub },
      { path: "/account", component: stub },
      { path: "/overview", component: stub },
      { path: "/more", component: stub },
      { path: "/login", name: "login", component: stub },
    ],
  });
    const Host = defineComponent({
    render: () => h("div", [h(NavRail)]),
  });
  const wrapper = mount(Host, { global: { plugins: [pinia, router], stubs: { TransitionGroup: false } } });
  await flushPromises(); // the arrangement loads first
  return { wrapper, router, auth };
}

const pageLinks = (wrapper: Awaited<ReturnType<typeof setup>>["wrapper"]) => wrapper.findAll("nav.pages a");
type Wrapper = Awaited<ReturnType<typeof setup>>["wrapper"];
async function openMenu(wrapper: Wrapper): Promise<void> {
  if (!wrapper.find(".menu").exists()) await wrapper.get("button.account").trigger("click");
  await flushPromises();
}
/** The linked rows of the account menu (its pages, then Profile), after opening it. */
async function footerLabels(wrapper: Wrapper): Promise<string[]> {
  await openMenu(wrapper);
  return wrapper.findAll(".menu a.row").map((l) => l.text());
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(settingsClient.pages).mockResolvedValue({ hidden: [] });
});

describe("NavRail", () => {
  it("saves a drag only after a 1.5-second hold and suppresses the release click", async () => {
    const { wrapper, router } = await setup(ACCOUNT);
    const links = pageLinks(wrapper);
    const [brain] = links;
    links.forEach((link, index) => {
      vi.spyOn(link.element, "getBoundingClientRect").mockReturnValue(new DOMRect(0, index * 40, 36, 36));
    });
    vi.useFakeTimers();
    try {
      const pointer = { pointerId: 1, isPrimary: true, button: 0, clientX: 20, clientY: 30 };
      await brain!.trigger("pointerdown", pointer);
      expect(brain!.classes()).toContain("pulling");
      await vi.advanceTimersByTimeAsync(1499);
      window.dispatchEvent(new PointerEvent("pointerup", pointer));
      expect(navPreferencesClient.save).not.toHaveBeenCalled();

      await brain!.trigger("pointerdown", pointer);
      await vi.advanceTimersByTimeAsync(1500);
      expect(brain!.classes()).toContain("grabbed");
      const target = { ...pointer, clientY: 60 };
      window.dispatchEvent(new PointerEvent("pointermove", target));
      await flushPromises();
      expect(navPreferencesClient.save).not.toHaveBeenCalled();
      expect(pageLinks(wrapper).slice(0, 2).map(link => link.attributes("href"))).toEqual(["/watched", "/brain"]);
      window.dispatchEvent(new PointerEvent("pointerup", target));
      await brain!.trigger("click", { detail: 1 });
      expect(router.currentRoute.value.path).not.toBe("/brain");
      expect(navPreferencesClient.save).toHaveBeenCalledOnce();
      expect(pageLinks(wrapper).slice(0, 2).map(link => link.attributes("href"))).toEqual(["/watched", "/brain"]);
    } finally {
      vi.useRealTimers();
      wrapper.unmount();
    }
  });

  it("keeps Tickets selected while a deep link is open", async () => {
    const { wrapper, router } = await setup({ ...ACCOUNT, permissions: [...ACCOUNT.permissions, "tickets.create"] });
    await router.push("/tickets/7");
    await flushPromises();
    expect(wrapper.find('a[href="/tickets"]').classes()).toContain("current");
    wrapper.unmount();
  });
  it("shows an unread badge for tickets and resets it after logout", async () => {
    const { wrapper, auth } = await setup({ ...ACCOUNT, permissions: [...ACCOUNT.permissions, "tickets.create"] });
    expect(wrapper.find(".ticket-count").text()).toBe("2");
    expect(wrapper.find('a[href="/tickets"]').attributes("aria-label")).toBe("Tickets, 2 unread");
    expect(ticketsClient.unreadCount).toHaveBeenCalled();
    auth.account = null;
    await flushPromises();
    expect(wrapper.find(".ticket-count").exists()).toBe(false);
    wrapper.unmount();
  });
  it("shows one icon-only link per page the account may open", async () => {
    const { wrapper } = await setup(ACCOUNT);

    const links = pageLinks(wrapper);

    // Capabilities, Agents, Usage and Settings sit in the account menu.
    expect(links.map((l) => l.attributes("aria-label"))).toEqual(["Brain", "Watched", "Jobs", "Places", "Generator", "PDF merger", "Media downloader", "Shares", "Global"]);
    for (const link of [...links, ...wrapper.findAll("nav.header a")]) {
      // The visible name is a decorative label (shown only while the sidebar is expanded); the link is named by aria-label.
      expect(link.find(".label").attributes("aria-hidden")).toBe("true");
      expect(link.find("svg").exists()).toBe(true);
    }
  });

  it("names each page for the hover tooltip", async () => {
    const { wrapper } = await setup(ACCOUNT);

    const [brain] = pageLinks(wrapper);

    expect(brain!.attributes("data-label")).toBe("Brain");
    expect(brain!.attributes("href")).toBe("/brain");
  });

  it("puts Chat first and locked, kept marked on a chat id", async () => {
    const { wrapper, router } = await setup(ACCOUNT);
    const chat = wrapper.get("nav.header a");

    expect(chat.attributes("data-label")).toBe("Chat");
    expect(chat.attributes("href")).toBe("/");
    expect(wrapper.find(".wordmark").exists()).toBe(false);
    expect(chat.element.compareDocumentPosition(wrapper.get("nav.pages").element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(pageLinks(wrapper).map((l) => l.attributes("aria-label"))).not.toContain("Chat");

    await chat.trigger("contextmenu");
    expect(document.querySelector('[role="menu"]')).toBeNull();

    await router.push("/chat/abc");
    await flushPromises();
    expect(chat.classes()).toContain("current");
  });

  it("opens the page menu with the four placements on a right click", async () => {
    const { wrapper } = await setup(ACCOUNT);
    await pageLinks(wrapper)[0]!.trigger("contextmenu");
    await flushPromises();

    const items = [...document.querySelectorAll('[role="menuitem"]')].map((i) => i.textContent?.trim());

    expect(items).toEqual(["Pin to top", "Pin to bottom", "Hide"]);
    wrapper.unmount();
  });

  it("pins Shares and Global and Temp folders at the bottom by default", async () => {
    const { wrapper } = await setup({ ...ACCOUNT, permissions: [...ACCOUNT.permissions, "files.upload"] });
    const labels = pageLinks(wrapper).map((l) => l.attributes("aria-label"));

    expect(labels.slice(-2)).toEqual(["Shares", "Global"]);
  });

  it("marks the page being viewed", async () => {
    const { wrapper, router } = await setup(ACCOUNT);
    await router.push("/brain/skills");
    await flushPromises();

    const current = pageLinks(wrapper).filter((l) => l.classes().includes("current"));

    expect(current.map((l) => l.attributes("aria-label"))).toEqual(["Brain"]);
  });

  it("marks the page being viewed in the account menu", async () => {
    const { wrapper, router } = await setup(ACCOUNT);
    await router.push("/agents");
    await flushPromises();
    await openMenu(wrapper);

    const current = wrapper.findAll(".menu a.row").filter((l) => l.classes().includes("router-link-exact-active"));

    expect(current.map((l) => l.text())).toEqual(["Agents"]);
  });

  it("keeps Capabilities marked in the menu while one of its pages is open", async () => {
    const { wrapper, router } = await setup(ACCOUNT);
    await router.push("/capabilities/pdf");
    await flushPromises();
    await openMenu(wrapper);

    const current = wrapper.findAll(".menu a.row").filter((l) => l.classes().includes("current"));

    expect(current.map((l) => l.text())).toEqual(["Capabilities"]);
  });

  it("shows no pages while the email still has to be verified", async () => {
    const { wrapper } = await setup({ ...ACCOUNT, email_verified: false });

    expect(pageLinks(wrapper)).toHaveLength(0);
    expect(wrapper.find(".account").exists()).toBe(true);
  });

  it("shows no pages and no account controls to a visitor", async () => {
    const { wrapper } = await setup(null);

    expect(pageLinks(wrapper)).toHaveLength(0);
    expect(wrapper.find(".account").exists()).toBe(false);
    expect(wrapper.find("button.logout").exists()).toBe(false);
    expect(wrapper.find("button.theme").exists()).toBe(true);
  });

  describe("the narrow-screen tab bar", () => {
    const tabLinks = (wrapper: Awaited<ReturnType<typeof setup>>["wrapper"]) => wrapper.findAll("nav.tabs > a");

    it("has the Usage button and four page tabs, Chat in the middle", async () => {
      const { wrapper } = await setup(ACCOUNT);

      expect(wrapper.get("nav.tabs button.meter").attributes("aria-expanded")).toBe("false");
      expect(wrapper.get("nav.tabs button.meter").text()).toContain("Usage");
      expect(tabLinks(wrapper).map((l) => l.attributes("aria-label"))).toEqual(["Brain", "Chat", "Generator", "Profile"]);
      expect(tabLinks(wrapper).map((l) => l.text())).toEqual(["Brain", "Chat", "Generator", "Profile"]);
    });

    it("keeps keyboard navigation in visual order", async () => {
      const { wrapper } = await setup(ACCOUNT);

      expect(tabLinks(wrapper).map((l) => l.attributes("href"))).toEqual(["/brain", "/", "/generator", "/more"]);
    });

    it("drops the tabs the account may not open but keeps Usage and Profile", async () => {
      const { wrapper } = await setup({ ...ACCOUNT, permissions: [] });

      expect(wrapper.find("nav.tabs button.meter").exists()).toBe(true);
      expect(tabLinks(wrapper).map((l) => l.attributes("aria-label"))).toEqual(["Profile"]);
    });

    it("keeps Chat marked while a chat is open by id", async () => {
      const { wrapper, router } = await setup(ACCOUNT);
      await router.push("/chat/7");
      await flushPromises();

      expect(wrapper.get('nav.tabs a[href="/"]').classes()).toContain("current");
    });

    it("is absent for a visitor", async () => {
      const { wrapper } = await setup(null);

      expect(wrapper.find("nav.tabs").exists()).toBe(false);
    });
  });

  describe("the account's arrangement", () => {
    const arrangement = (prefs: NavPrefs) => vi.mocked(navPreferencesClient.get).mockResolvedValueOnce(prefs);
    const labels = (wrapper: Awaited<ReturnType<typeof setup>>["wrapper"]) => pageLinks(wrapper).map((l) => l.attributes("aria-label"));

    it("puts pinned pages first, then a divider, then the rest", async () => {
      arrangement({ order: ["/generator"], pinned: ["/generator"], hidden: [] });
      const { wrapper } = await setup(ACCOUNT);

      expect(labels(wrapper)).toEqual(["Generator", "Brain", "Watched", "Jobs", "Places", "PDF merger", "Media downloader", "Shares", "Global"]);
      expect(wrapper.findAll("nav .divider")).toHaveLength(1);
      expect(wrapper.find("nav.pages").element.children[1]!.classList.contains("divider")).toBe(true);
    });

    it("leaves hidden pages out", async () => {
      arrangement({ order: [], pinned: [], hidden: ["/watched", "/jobs"] });
      const { wrapper } = await setup(ACCOUNT);

      expect(labels(wrapper)).toEqual(["Brain", "Places", "Generator", "PDF merger", "Media downloader", "Shares", "Global"]);
      expect(wrapper.find("nav .divider").exists()).toBe(false);
      expect(wrapper.get("button.restore-pages").text()).toBe("Hidden pages (2)");
    });

    it("ignores Memory in a saved arrangement", async () => {
      arrangement({ order: ["/memory", "/skills", "/notes"], pinned: ["/memory", "/skills"], hidden: ["/notes"] });
      const { wrapper } = await setup(ACCOUNT);

      expect(labels(wrapper)).toEqual(["Brain", "Watched", "Jobs", "Places", "Generator", "PDF merger", "Media downloader", "Shares", "Global"]);
    });

    it("keeps the account menu pages out of the arrangement", async () => {
      arrangement({ order: ["/usage", "/settings"], pinned: ["/usage"], hidden: ["/settings", "/agents"] });
      const { wrapper } = await setup(ACCOUNT);

      expect(await footerLabels(wrapper)).toEqual(["Capabilities", "Agents", "Usage", "Settings", "Profile"]);
      expect(labels(wrapper)).not.toContain("Usage");
    });

    it("draws no pages until the arrangement has loaded", async () => {
      let release: (prefs: NavPrefs) => void = () => {};
      vi.mocked(navPreferencesClient.get).mockReturnValueOnce(new Promise((resolve) => (release = resolve)));
      const { wrapper } = await setup(ACCOUNT);
      expect(pageLinks(wrapper)).toHaveLength(0);

      release({ order: [], pinned: [], hidden: [] });
      await flushPromises();

      expect(pageLinks(wrapper)).toHaveLength(9);
    });
  });

  it("opens an account menu with the email, Profile, theme and Log out, and closes it on Escape", async () => {
    const { wrapper } = await setup(ACCOUNT);
    const trigger = wrapper.get("button.account");
    expect(trigger.attributes("aria-label")).toContain("lex");
    expect(wrapper.find(".menu").exists()).toBe(false);

    await openMenu(wrapper);

    expect(wrapper.get(".menu .ident small").text()).toBe("lex@example.com");
    expect(wrapper.get('.menu a[href="/account"]').text()).toBe("Profile");
    expect(wrapper.get(".menu .theme-row").text()).toContain("Theme");
    await wrapper.get(".menu").trigger("keydown", { key: "Escape" });
    expect(wrapper.find(".menu").exists()).toBe(false);
  });

  it("logs out to the login page from the account menu", async () => {
    const { wrapper, router, auth } = await setup(ACCOUNT);
    await openMenu(wrapper);

    await wrapper.find("button.logout").trigger("click");
    await flushPromises();

    expect(authClient.logout).toHaveBeenCalled();
    expect(auth.account).toBeNull();
    expect(router.currentRoute.value.name).toBe("login");
  });
});

it("has no Ember Admin entry, even for delegated admins", async () => {
  const { wrapper } = await setup({ ...ACCOUNT, permissions: ["roles.view"] });
  await openMenu(wrapper);

  expect(wrapper.find(".admin-link").exists()).toBe(false);
  expect(wrapper.find('.menu a[href*="26501"]').exists()).toBe(false);
});

describe("pages hidden by the administrator", () => {
  it("leaves them out of the rail, keeps the visible menu pages", async () => {
    vi.mocked(settingsClient.pages).mockResolvedValue({ hidden: ["/usage"] });
    const { wrapper } = await setup(ACCOUNT);

    expect(pageLinks(wrapper).map((l) => l.attributes("aria-label"))).toEqual(["Brain", "Watched", "Jobs", "Places", "Generator", "PDF merger", "Media downloader", "Shares", "Global"]);
    expect(await footerLabels(wrapper)).toEqual(["Capabilities", "Agents", "Settings", "Profile"]);
  });

  it("never removes Chat or Settings, even if the list names them", async () => {
    vi.mocked(settingsClient.pages).mockResolvedValue({ hidden: ["/", "/settings"] });
    const { wrapper } = await setup(ACCOUNT);

    expect(wrapper.get("nav.header a").attributes("aria-label")).toBe("Chat");
    expect(await footerLabels(wrapper)).toContain("Settings");
  });

  it("draws no pages until the hidden list has loaded", async () => {
    let release: (value: { hidden: string[] }) => void = () => {};
    vi.mocked(settingsClient.pages).mockReturnValue(new Promise((resolve) => (release = resolve)));
    const { wrapper } = await setup(ACCOUNT);

    expect(pageLinks(wrapper)).toHaveLength(0);
    release({ hidden: [] });
    await flushPromises();
    expect(pageLinks(wrapper)).toHaveLength(9);
  });
});

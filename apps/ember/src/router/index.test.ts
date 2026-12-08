import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { authClient, type Account } from "../api/auth/AuthClient";
import { UnauthorizedError } from "../api/http";
import { router } from ".";
import { dedicatedCapabilityPage } from "./capabilityPages";
import { NAV_PAGES, visiblePages } from "./pages";
import { commandsClient } from "../api/tools/CommandsClient";
import { useAuthStore } from "../stores/auth";

vi.mock("../api/auth/AuthClient", () => ({ authClient: { me: vi.fn() } }));
vi.mock("../api/tools/CommandsClient", () => ({ commandsClient: { capabilities: vi.fn() } }));

const me = vi.mocked(authClient.me);

const ACCOUNT: Account = {
  id: 1,
  username: "root",
  email: "root@example.com",
  email_verified: true,
  roles: [],
  permissions: ["chat.use", "tools.execute", "files.upload", "files.download", "chat.share", "extensions.personal.manage"],
};

beforeEach(async () => {
  // Park the shared router on the login page as a visitor, then start the
  // test with a fresh auth store (the guard loads the account once per store)
  // and clean mocks.
  setActivePinia(createPinia());
  me.mockRejectedValue(new UnauthorizedError(401, "Not logged in"));
  await router.replace("/login");
  setActivePinia(createPinia());
  vi.clearAllMocks();
});

describe("shared chat route", () => {
  it("opens for someone who is not logged in", async () => {
    me.mockRejectedValue(new UnauthorizedError(401, "Not logged in"));

    await router.push("/shared/abc123");

    expect(router.currentRoute.value.name).toBe("shared");
    expect(router.currentRoute.value.params.token).toBe("abc123");
    expect(me).toHaveBeenCalledOnce();
  });

  it("stays put for a logged-in user, instead of redirecting them home", async () => {
    me.mockResolvedValue(ACCOUNT);

    await router.push("/shared/abc123");

    expect(router.currentRoute.value.name).toBe("shared");
  });

  it("redirects an unverified account even when the chat is shared", async () => {
    me.mockResolvedValue({ ...ACCOUNT, email_verified: false });

    await router.push("/shared/abc123");

    expect(router.currentRoute.value.name).toBe("verify-email");
  });

  it("stays put for an account with no permissions", async () => {
    me.mockResolvedValue({ ...ACCOUNT, permissions: [] });

    await router.push("/shared/abc123");

    expect(router.currentRoute.value.name).toBe("shared");
  });
});

describe("Shares route", () => {
  it("opens for a signed-in account with chat permission", async () => {
    me.mockResolvedValue(ACCOUNT);
    await router.push("/shares");
    expect(router.currentRoute.value.name).toBe("shares");
  });

  it("requires chat permission", () => {
    expect(router.resolve("/shares").meta.permission).toBe("chat.use");
  });
});

describe("removed page links", () => {
  it("opens chat for an old Memory link", async () => {
    me.mockResolvedValue(ACCOUNT);

    await router.push("/memory");

    expect(router.currentRoute.value.name).toBe("chat");
  });

  it("has no Memory nav entry or capability link", () => {
    expect(NAV_PAGES.map((page) => page.to)).not.toContain("/memory");
    expect(NAV_PAGES.map((page) => page.label)).not.toContain("Memory");
    expect(dedicatedCapabilityPage("memory")).toBeUndefined();
  });

  it("opens chat for an old Watchers link", async () => {
    me.mockResolvedValue({ ...ACCOUNT, permissions: [...ACCOUNT.permissions, "watchers.view"] });

    await router.push("/watchers");

    expect(router.currentRoute.value.name).toBe("chat");
  });
});

describe("the rest of the app stays behind the login", () => {
  it("sends a visitor who is not logged in to the login page", async () => {
    me.mockRejectedValue(new UnauthorizedError(401, "Not logged in"));

    await router.push("/usage");

    expect(router.currentRoute.value.name).toBe("login");
    expect(router.currentRoute.value.query.redirect).toBe("/usage");
  });

  it("does not turn other unknown paths into public pages", async () => {
    me.mockRejectedValue(new UnauthorizedError(401, "Not logged in"));

    await router.push("/shared");
    expect(router.currentRoute.value.name).toBe("login");

    await router.push("/sharedx/abc");
    expect(router.currentRoute.value.name).toBe("login");
  });

  it("only the shared route is marked public", () => {
    const publicRoutes = router.getRoutes().filter((r) => r.meta.public).map((r) => r.name);

    expect(publicRoutes).toEqual(["shared", "shared-folder"]);
  });
});

describe("email verification", () => {
  const UNVERIFIED = { ...ACCOUNT, email_verified: false };

  it.each(["/", "/chat/123", "/tools", "/capabilities/pdf_merger"])(
    "sends an unverified account to verification from %s", async (path) => {
      me.mockResolvedValue(UNVERIFIED);

      await router.push(path);

      expect(router.currentRoute.value.name).toBe("verify-email");
    },
  );

  it("keeps the account page reachable to update an email or log out", async () => {
    me.mockResolvedValue(UNVERIFIED);

    await router.push("/account");

    expect(router.currentRoute.value.name).toBe("account");
    expect(router.getRoutes().filter((route) => route.meta.anyAccount).map((route) => route.name)).toEqual(["more", "account"]);
  });

  it("sends a verified account away from the verify page", async () => {
    me.mockResolvedValue(ACCOUNT);

    await router.push("/verify-email");

    expect(router.currentRoute.value.name).toBe("chat");
  });
});

const ACCOUNT_WITH_TOOLS = { ...ACCOUNT, permissions: ["chat.use", "tools.view", "tools.execute", "files.upload", "files.download", "chat.share", "extensions.personal.manage"] };

describe("native capability pages", () => {
  beforeEach(() => {
    vi.mocked(commandsClient.capabilities).mockResolvedValue([
      { name: "pdf", label: "PDF merger", enabled: true, tools: [], resources: [] },
      { name: "media", label: "Media downloader", enabled: true, tools: [], resources: [] },
    ]);
  });
  it("opens the old PDF merger address in the Generator", async () => {
    me.mockResolvedValue(ACCOUNT_WITH_TOOLS);
    await router.push("/capabilities/pdf_merger");
    expect(router.currentRoute.value.fullPath).toBe("/generator?tool=pdf-merger");
  });
  it.each([["media_downloader", "media-downloader"]])("opens %s as a dedicated route", async (path, name) => {
    me.mockResolvedValue(ACCOUNT_WITH_TOOLS);
    await router.push(`/capabilities/${path}`);
    expect(router.currentRoute.value.name).toBe(name);
    expect(router.currentRoute.value.meta.permission).toBe("tools.execute");
    expect(NAV_PAGES.some((p) => p.to === `/capabilities/${path}`)).toBe(true);
  });
  it("redirects old downloader bookmarks to the canonical media route", async () => {
    me.mockResolvedValue(ACCOUNT_WITH_TOOLS);
    await router.push('/capabilities/video_downloader?tab=groups#packages');
    expect(router.currentRoute.value.path).toBe('/capabilities/media_downloader');
    expect(router.currentRoute.value.query.tab).toBe('groups');
    expect(router.currentRoute.value.hash).toBe('#packages');
  });
  it("keeps unknown capability pages generic", () => {
    expect(router.resolve("/capabilities/other").name).toBe("capability-page");
    expect(router.resolve("/capabilities/supermarket").name).toBe("supermarket");
  });
  it("allows execution without requiring the separate discovery permission", async () => {
    me.mockResolvedValue(ACCOUNT);
    await router.push("/capabilities/pdf_merger");
    expect(router.currentRoute.value.name).toBe("generator");
    expect(commandsClient.capabilities).not.toHaveBeenCalled();
  });
  it("ignores capability answers received after the account changes", async () => {
    me.mockResolvedValue(ACCOUNT_WITH_TOOLS);
    let resolve!: (value: Awaited<ReturnType<typeof commandsClient.capabilities>>) => void;
    vi.mocked(commandsClient.capabilities).mockReturnValue(new Promise((done) => { resolve = done; }));
    const navigation = router.push("/capabilities/pdf_merger");
    await vi.waitFor(() => expect(commandsClient.capabilities).toHaveBeenCalled());
    useAuthStore().account = { ...ACCOUNT_WITH_TOOLS, id: 2 };
    resolve([{ name: "pdf", label: "PDF merger", enabled: true, tools: [], resources: [] }]);
    await navigation;
    expect(router.currentRoute.value.name).toBe("chat");
  });
  it("refuses an offline capability", async () => {
    me.mockResolvedValue(ACCOUNT_WITH_TOOLS);
    vi.mocked(commandsClient.capabilities).mockResolvedValue([]);
    await router.push("/capabilities/video_downloader");
    expect(router.currentRoute.value.name).toBe("chat");
  });
  it("uses the existing permission redirect", async () => {
    me.mockResolvedValue({...ACCOUNT, permissions: ["chat.use"]});
    await router.push("/capabilities/pdf_merger");
    expect(router.currentRoute.value.name).toBe("chat");
    expect(commandsClient.capabilities).not.toHaveBeenCalled();
  });
});

describe("the merged Capabilities page", () => {
  it("sends the old Tools address to Capabilities, keeping the filter", async () => {
    me.mockResolvedValue(ACCOUNT_WITH_TOOLS);

    await router.push("/tools?q=merge");

    expect(router.currentRoute.value.name).toBe("capabilities");
    expect(router.currentRoute.value.path).toBe("/capabilities");
    expect(router.currentRoute.value.query.q).toBe("merge");
  });

  it("sends the old Extensions address to Capabilities", async () => {
    me.mockResolvedValue(ACCOUNT_WITH_TOOLS);

    await router.push("/extensions");

    expect(router.currentRoute.value.name).toBe("capabilities");
  });

  it("sends the old page of one extension to Capabilities", async () => {
    me.mockResolvedValue(ACCOUNT_WITH_TOOLS);

    await router.push("/extensions/pdf");

    expect(router.currentRoute.value.name).toBe("capabilities");
  });

  it("opens for chat.use alone, to switch extensions", async () => {
    me.mockResolvedValue({ ...ACCOUNT, permissions: ["chat.use", "tools.execute", "files.upload", "files.download", "chat.share", "extensions.personal.manage"] });

    await router.push("/capabilities");

    expect(router.currentRoute.value.name).toBe("capabilities");
  });

  it("redirects Supermarket bookmarks for chat.use alone", async () => {
    me.mockResolvedValue({ ...ACCOUNT, permissions: ["chat.use", "tools.execute", "files.upload", "files.download", "chat.share", "extensions.personal.manage"] });

    await router.push("/capabilities/supermarket");

    expect(router.currentRoute.value.name).toBe("capabilities");
  });

  it("keeps the Supermarket from being taken for a capability page", () => {
    expect(router.resolve("/capabilities/supermarket").name).toBe("supermarket");
    expect(router.resolve("/capabilities/pdf").name).toBe("capability-page");
  });


  it("stays closed to an account with neither tools.view nor chat.use", async () => {
    me.mockResolvedValue({ ...ACCOUNT, permissions: ["files.download"] });

    await router.push("/capabilities");

    expect(router.currentRoute.value.name).not.toBe("capabilities");
  });
});

describe("pages moved to Ember Admin", () => {
  it.each(["/admin", "/analytics", "/logs"])("opens the Web home for an old %s link", async (path) => {
    me.mockResolvedValue({ ...ACCOUNT, permissions: ["chat.use", "roles.manage", "logs.view", "tools.execute", "files.upload", "files.download", "chat.share", "extensions.personal.manage"] });
    await router.push(path);
    expect(router.currentRoute.value.name).toBe("chat");
  });
  it("does not use Admin as a Web landing page", async () => {
    me.mockResolvedValue({ ...ACCOUNT, permissions: ["roles.manage"] });
    await router.push("/");
    expect(router.currentRoute.value.name).toBe("no-access");
  });
});


it("does not expose personal Usage to a usage observer without chat permission", async () => {
  me.mockResolvedValue({ ...ACCOUNT, permissions: ["usage.all.view"] });
  await router.push("/");
  expect(router.currentRoute.value.name).toBe("no-access");
  await router.push("/usage");
  expect(router.currentRoute.value.name).toBe("no-access");
});

describe("Brain", () => {
  it.each([["/notes", "/brain"], ["/skills", "/brain/skills"]])("redirects %s bookmarks to %s", async (old, current) => {
    me.mockResolvedValue(ACCOUNT);
    await router.push(old + "?source=bookmark#saved");
    expect(router.currentRoute.value.fullPath).toBe(current + "?source=bookmark#saved");
    expect(router.currentRoute.value.meta.permission).toBe("chat.use");
  });

  it("requires chat access for the Skills section", async () => {
    me.mockResolvedValue({ ...ACCOUNT, permissions: ["files.download"] });
    await router.push("/brain/skills");
    expect(router.currentRoute.value.name).toBe("no-access");
  });
});

describe("pages hidden by the administrator", () => {
  const has = () => true;
  const ids = (hidden: string[]) => visiblePages(has, hidden).map((p) => p.to);

  it("drops the pages in the list and keeps the rest", () => {
    expect(ids(["/usage", "/agents"])).not.toContain("/usage");
    expect(ids(["/usage", "/agents"])).not.toContain("/agents");
    expect(ids(["/usage"])).toContain("/agents");
  });

  it("shows every page when nothing is hidden", () => {
    expect(visiblePages(has).map((p) => p.to)).toEqual(NAV_PAGES.map((p) => p.to));
  });

  it("never hides Chat or Settings, whatever the list says", () => {
    expect(ids(["/", "/settings"])).toEqual(expect.arrayContaining(["/", "/settings"]));
  });

  it("still applies the account's permissions to the pages left", () => {
    expect(visiblePages((p) => p === "", ["/usage"]).map((p) => p.to)).toEqual([]);
  });
});

describe("layout-only pages", () => {
  const narrow = (matches: boolean) => vi.stubGlobal("matchMedia", () => ({ matches }));
  afterEach(() => vi.unstubAllGlobals());

  it("keeps the Profile tab to portrait and Overview to landscape", async () => {
    me.mockResolvedValue(ACCOUNT);

    narrow(false);
    await router.push("/more");
    expect(router.currentRoute.value.name).toBe("chat");
    await router.push("/overview");
    expect(router.currentRoute.value.name).toBe("overview");

    narrow(true);
    await router.push("/more");
    expect(router.currentRoute.value.name).toBe("more");
    await router.push("/overview");
    expect(router.currentRoute.value.name).toBe("chat");
  });
});

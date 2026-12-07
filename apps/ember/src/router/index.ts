import AuthView from "../features/auth/views/AuthView.vue";
import { defineAsyncComponent, type Component } from "vue";
import { createRouter, createWebHistory, type RouteLocationRaw, type RouteMeta } from "vue-router";
import RouteSkeleton from "../components/layout/RouteSkeleton.vue";
import { useAuthStore } from "../stores/auth";
import ChatView from "../features/chat/views/ChatView.vue";
import { commandsClient } from "../api/tools/CommandsClient";
import { NATIVE_CAPABILITY_ROUTES } from "./capabilityPages";
import { ensureServer, isDesktop } from "../utils/server";

/** A page loaded on demand. The route changes at once and a skeleton shows until its code arrives. */
const lazy = (loader: () => Promise<{ default: Component }>): Component => defineAsyncComponent({ loader, loadingComponent: RouteSkeleton, delay: 0 });

declare module "vue-router" {
  interface RouteMeta {
    /** Reachable without logging in (login, register). */
    guestOnly?: boolean;
    /** The Windows app's connect screen: open before a server has answered. */
    connect?: boolean;
    /** A shared chat can open without signing in. */
    public?: boolean;
    /** Privacy, cookies, terms and help: readable by anyone, signed in or not. */
    legal?: boolean;
    /** The ember_api permission the page needs; a list = any one of them. */
    permission?: string | string[];
    /** Open to any logged-in account, verified or not (the Account page,
     * so a mistyped email can be fixed). */
    anyAccount?: boolean;
    capability?: string;
    /** The page exists in one layout only: the other one has no way to reach it. */
    layout?: "portrait" | "landscape";
  }
}

/** The shell's portrait layout (bottom bar, no header) starts under 768px. */
const PORTRAIT_QUERY = "(max-width: 767px)";

function wrongLayout(meta: RouteMeta): boolean {
  return meta.layout !== undefined && meta.layout !== (window.matchMedia?.(PORTRAIT_QUERY).matches ? "portrait" : "landscape");
}

// Pages a logged-in, verified user may land on, in order of preference.
const HOME_PAGES: { name: string; permission: string }[] = [
  { name: "chat", permission: "chat.use" },
  { name: "capabilities", permission: "tools.view" },
];

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", name: "chat", component: ChatView, meta: { permission: "chat.use" } },
    // The same page with one chat open; ChatView keeps the address and the open chat in step.
    { path: "/chat/:id", name: "chat-id", component: ChatView, meta: { permission: "chat.use" } },
    // Lazy: each of these loads its own chunk only when first opened.
    // Landscape only: reached from the header title.
    { path: "/overview", name: "overview", component: lazy(() => import("../features/overview/OverviewView.vue")), meta: { layout: "landscape" } },
    // The Tools page was merged into Capabilities; old links and bookmarks still work.
    { path: "/tools", redirect: (to) => ({ path: "/capabilities", query: to.query }) },
    {
      path: "/capabilities",
      name: "capabilities",
      component: lazy(() => import("../features/capabilities/views/CapabilitiesView.vue")),
      // tools.view for the capabilities and tools, chat.use for switching extensions.
      meta: { permission: ["tools.view", "chat.use"] },
    },
    // The catalog and account choices now share the Capabilities workspace.
    {
      path: "/capabilities/supermarket",
      name: "supermarket",
      redirect: (to) => ({ path: "/capabilities", query: { ...to.query, state: undefined }, hash: to.hash }),
    },
    { path: "/capabilities/video_downloader", redirect: (to) => ({ path: "/capabilities/media_downloader", query: to.query, hash: to.hash }) },
    ...NATIVE_CAPABILITY_ROUTES,
    {
      path: "/capabilities/:name",
      name: "capability-page",
      component: lazy(() => import("../features/capabilities/views/CapabilityPageView.vue")),
      meta: { permission: "tools.view" },
    },
    // The Extensions page was merged into Capabilities; old links and bookmarks still work.
    { path: "/extensions", redirect: (to) => ({ path: "/capabilities", query: { ...to.query, tab: "extensions" }, hash: to.hash }) },
    // An extension no longer has a page of its own; its card on Capabilities has everything.
    { path: "/extensions/:id", redirect: { path: "/capabilities", query: { tab: "extensions" } } },
    {
      path: "/agents",
      name: "agents",
      component: lazy(() => import("../features/agents/AgentsView.vue")),
      meta: { permission: "chat.use" },
    },
    {
      path: "/usage",
      name: "usage",
      component: lazy(() => import("../features/usage/UsageView.vue")),
      meta: { permission: "chat.use" },
    },
    {
      path: "/brain",
      component: lazy(() => import("../features/brain/BrainView.vue")),
      meta: { permission: "chat.use" },
      children: [
        { path: "", name: "notes", component: lazy(() => import("../features/notes/NotesView.vue")) },
        { path: "skills", name: "skills", component: lazy(() => import("../features/skills/SkillsView.vue")) },
      ],
    },
    { path: "/watched", name: "watched", component: lazy(() => import("../features/watched/WatchedView.vue")), meta: { permission: "chat.use" } },
    { path: "/jobs", name: "jobs", component: lazy(() => import("../features/jobs/JobsView.vue")), meta: { permission: "chat.use" } },
    { path: "/places", name: "places", component: lazy(() => import("../features/places/PlacesView.vue")), meta: { permission: "chat.use" } },
    { path: "/notes", redirect: (to) => ({ name: "notes", query: to.query, hash: to.hash }) },
    { path: "/skills", redirect: (to) => ({ name: "skills", query: to.query, hash: to.hash }) },
    { path: "/shares", name: "shares", component: lazy(() => import("../features/sharing/SharesView.vue")), meta: { permission: "chat.use" } },
    { path: "/global", name: "global", component: lazy(() => import("../features/global/GlobalView.vue")), meta: { permission: "chat.use" } },
    {
      path: "/generator",
      name: "generator",
      component: lazy(() => import("../features/generator/GeneratorView.vue")),
      meta: { permission: "tools.execute" },
    },
    {
      path: "/tickets/:id?",
      name: "tickets",
      component: lazy(() => import("../features/tickets/TicketsView.vue")),
      meta: { permission: "tickets.create" },
    },
    {
      path: "/folders",
      name: "folders",
      component: lazy(() => import("../features/folders/FoldersView.vue")),
      meta: { permission: "folders.use" },
    },
    {
      path: "/settings",
      name: "settings",
      component: lazy(() => import("../features/settings/SettingsView.vue")),
      meta: { permission: "chat.use" },
    },
    // Portrait only: the Profile tab, a page listing every page that is not in the bottom bar.
    { path: "/more", name: "more", component: lazy(() => import("../features/account/ProfileMenuView.vue")), meta: { anyAccount: true, layout: "portrait" } },
    {
      path: "/account",
      name: "account",
      component: lazy(() => import("../features/account/AccountView.vue")),
      meta: { anyAccount: true },
    },
    { path: "/connect", name: "connect", component: lazy(() => import("../features/auth/views/ConnectView.vue")), meta: { connect: true } },
    // One component for both: the page stays mounted between them, so the form morphs instead of remounting.
    { path: "/login", name: "login", component: AuthView, props: { mode: "login" }, meta: { guestOnly: true } },
    {
      path: "/register",
      name: "register",
      component: AuthView,
      props: { mode: "register" },
      meta: { guestOnly: true },
    },
    { path: "/verify-email", name: "verify-email", component: lazy(() => import("../features/auth/views/VerifyEmailView.vue")) },
    { path: "/no-access", name: "no-access", component: lazy(() => import("../features/auth/views/NoAccessView.vue")) },
    {
      path: "/shared/:token",
      name: "shared",
      component: lazy(() => import("../features/chat/views/SharedChatView.vue")),
      meta: { public: true },
    },
    {
      path: "/folder/:token",
      name: "shared-folder",
      component: lazy(() => import("../features/folders/SharedFolderView.vue")),
      meta: { public: true },
    },
    ...(["privacy", "cookies", "terms", "help"] as const).map((name) => ({
      path: `/${name}`,
      name,
      component: lazy(() => import("../features/auth/views/LegalView.vue")),
      meta: { legal: true },
    })),
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});

// Access rules. ember_api enforces every one of these itself; the guard only
// keeps the UI from showing pages whose calls would be refused.
router.beforeEach(async (to): Promise<true | RouteLocationRaw> => {
  // Windows app: nothing opens until the saved server has answered. The connect screen is the only way past.
  if (to.meta.connect) return true;
  if (wrongLayout(to.meta)) return { path: "/" };
  if (isDesktop() && !(await ensureServer())) {
    return { name: "connect", query: to.fullPath === "/" ? {} : { redirect: to.fullPath } };
  }
  const auth = useAuthStore();
  await auth.ensureLoaded();
  const account = auth.account;

  if (!account) {
    return to.meta.guestOnly || to.meta.public || to.meta.legal
      ? true
      : { name: "login", query: to.fullPath === "/" ? {} : { redirect: to.fullPath } };
  }
  if (auth.needsVerification) {
    return to.name === "verify-email" || to.meta.anyAccount || to.meta.legal ? true : { name: "verify-email" };
  }

  const home = HOME_PAGES.find((p) => auth.hasPermission(p.permission));
  if (to.meta.guestOnly || to.name === "verify-email") {
    return { name: home?.name ?? "no-access" };
  }
  const needed = to.meta.permission;
  if (needed && !(Array.isArray(needed) ? needed.some((p) => auth.hasPermission(p)) : auth.hasPermission(needed))) {
    return { name: home?.name ?? "no-access" };
  }
  if (to.name === "no-access" && home) return { name: home.name };
  if (to.meta.capability && auth.hasPermission("tools.view")) {
    // Execution access does not imply permission to browse the global catalog.
    // Native API routes always enforce the capability's current enabled state.
    try {
      const available = await commandsClient.capabilities();
      if (auth.account?.id !== account.id || !available.some((c) => c.name === to.meta.capability && c.enabled)) {
        return { name: home?.name ?? "no-access" };
      }
    } catch {
      return { name: home?.name ?? "no-access" };
    }
  }
  return true;
});

// Rotating or resizing can leave an open page in a layout that does not have it.
window.matchMedia?.(PORTRAIT_QUERY).addEventListener?.("change", () => {
  if (wrongLayout(router.currentRoute.value.meta)) void router.replace("/");
});

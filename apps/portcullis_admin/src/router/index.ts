import { routeBase } from "@citadel/ui";
import { createRouter, createWebHistory, type RouteLocationRaw } from "vue-router";
import { useAuthStore } from "../stores/auth";
import { useConfigIssuesStore } from "../stores/configIssues";
import { ADMIN_PAGES, ADMIN_PERMISSIONS, ADMIN_SECTIONS } from "./pages";

declare module "vue-router" {
  interface RouteMeta {
    /** Reachable without logging in (login). */
    guestOnly?: boolean;
    /** The portcullis permission the page needs; a list = any one of them. */
    permission?: string | string[];
  }
}

function allowed(needed: string | string[], has: (p: string) => boolean): boolean {
  return Array.isArray(needed) ? needed.some(has) : has(needed);
}

export const router = createRouter({
  history: createWebHistory(routeBase()),
  routes: [
    { path: "/", redirect: "/overview" },
    { path: "/overview", name: "overview", component: () => import("../views/OverviewView.vue"), meta: { permission: ADMIN_PERMISSIONS } },
    { path: "/profile", name: "profile", component: () => import("../views/ProfileView.vue") },
    { path: "/account", redirect: "/profile" },
    { path: "/verify-email", name: "verify-email", component: () => import("../views/VerifyEmailView.vue") },
    { path: "/config-issues", name: "config-issues", component: () => import("../views/ConfigIssuesView.vue"), meta: { permission: "config.issues.view" } },
    {
      path: "/admin", component: () => import("../views/AdminView.vue"), meta: { permission: ADMIN_PERMISSIONS },
      children: [
        { path: "", redirect: "/overview" },
        { path: "accounts", name: "admin-accounts", component: () => import("../views/AccountsAdminView.vue"), meta: { permission: ADMIN_SECTIONS[1]!.permission } },
        { path: "roles", name: "admin-roles", component: () => import("../views/RolesAdminView.vue"), meta: { permission: ADMIN_SECTIONS[2]!.permission } },
        { path: "invites", name: "admin-invites", component: () => import("../views/InvitesAdminView.vue"), meta: { permission: "invites.manage" } },
        { path: "service-routes", name: "admin-service-routes", component: () => import("../views/ServiceRoutesAdminView.vue"), meta: { permission: "settings.manage" } },
        { path: "settings", name: "admin-settings", component: () => import("../views/WorkspaceSettingsView.vue"), meta: { permission: "settings.manage" } },
      ],
    },
    { path: "/login", name: "login", component: () => import("../views/LoginView.vue"), meta: { guestOnly: true } },
    { path: "/no-access", name: "no-access", component: () => import("../views/NoAccessView.vue") },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});

// portcullis enforces every permission itself; the guard keeps the UI from
// showing pages whose calls would be refused.
router.beforeEach(async (to): Promise<true | RouteLocationRaw> => {
  const auth = useAuthStore();
  await auth.ensureLoaded();
  if (!auth.account) {
    return to.meta.guestOnly ? true : { name: "login", query: to.fullPath === "/" ? {} : { redirect: to.fullPath } };
  }
  if (auth.needsVerification && !["profile", "verify-email", "settings"].includes(String(to.name))) {
    return { name: "verify-email" };
  }
  if (to.name === "overview") {
    const section = ADMIN_SECTIONS.find((s) => s.to === `/admin/${String(to.query.tab)}`);
    if (section) {
      const { tab: _tab, ...query } = to.query;
      return { path: section.to, query, hash: to.hash };
    }
  }
  const home = ADMIN_PAGES.find((p) => allowed(p.permission, auth.hasPermission));
  if (to.meta.guestOnly) return { path: home?.to ?? "/no-access" };
  const needed = to.meta.permission;
  if (needed && !allowed(needed, auth.hasPermission)) return { path: home?.to ?? "/no-access" };
  // The Config issues page opens only while there are issues to show.
  if (to.name === "config-issues") {
    const configIssues = useConfigIssuesStore();
    await configIssues.ensureLoaded();
    if (configIssues.issues.length === 0) return { path: home?.to ?? "/no-access" };
  }
  if (to.name === "no-access" && home) return { path: home.to };
  return true;
});

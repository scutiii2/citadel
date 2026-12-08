/** Capability IDs, including legacy extension IDs, with native workspaces.
 * A page of its own also has a NAV_PAGES entry (router/pages.ts) with the same `to`. */
import type { RouteRecordRaw } from "vue-router";

interface CapabilityPage {
  to: string;
  permission: string;
  aliases?: string[];
  /** For a capability without a NAV_PAGES entry of its own. */
  icon?: string[];
  route?: RouteRecordRaw;
}

const CAPABILITY_PAGES: Record<string, CapabilityPage> = {
  notes: { to: "/brain", permission: "chat.use" },
  gen: { to: "/generator", permission: "tools.execute" },
  ticket: { to: "/tickets", permission: "tickets.create" },
  pdf: {
    to: "/capabilities/pdf_merger", permission: "tools.execute", aliases: ["pdf_merger"],
    icon: ["m8 6 4-4 4 4", "M12 2v10.3a4 4 0 0 1-1.172 2.872L4 22", "m20 22-5-5"],
    // The merger lives in the Generator; this address keeps its capability check, then opens it there.
    route: {
      path: "/capabilities/pdf_merger", name: "pdf-merger", component: () => import("../features/generator/GeneratorView.vue"),
      beforeEnter: () => ({ path: "/generator", query: { tool: "pdf-merger" } }),
    },
  },
  media: {
    to: "/capabilities/media_downloader", permission: "tools.execute", aliases: ["video_downloader", "media_downloader"],
    route: { path: "/capabilities/media_downloader", name: "media-downloader", component: () => import("../features/mediaDownloader/MediaDownloaderView.vue") },
  },
};

export function dedicatedCapabilityPage(name: string): CapabilityPage | undefined {
  return CAPABILITY_PAGES[name] ?? Object.values(CAPABILITY_PAGES).find((page) => page.aliases?.includes(name));
}

/** Register before the generic route. Adding a workspace needs one entry above and its view. */
export const NATIVE_CAPABILITY_ROUTES: RouteRecordRaw[] = Object.entries(CAPABILITY_PAGES).flatMap(([capability, page]) =>
  page.route ? [{ ...page.route, meta: { permission: page.permission, capability } }] : [],
);

import { apiRequest } from "./http";

export interface ServiceRoute {
  id: number;
  slug: string;
  name: string;
  target: string;
  /** A permission name; "" lets any verified account open it. */
  permission: string;
  enabled: boolean;
  /** Rewrite root-relative src/href/action/poster in HTML pages to this route's path. */
  rewrite_paths: boolean;
  /** Where accounts open it, relative to the site. */
  url: string;
}

export type ServiceRouteFields = Pick<ServiceRoute, "slug" | "name" | "target" | "permission" | "enabled" | "rewrite_paths">;

/** portcullis's /api/admin/service-routes: web UIs of other services opened through `/api/svc/<slug>/`. */
export const serviceRoutesClient = {
  list: () => apiRequest<{ routes: ServiceRoute[]; permissions: string[] }>("GET", "/api/admin/service-routes"),
  create: (fields: ServiceRouteFields) => apiRequest<ServiceRoute>("POST", "/api/admin/service-routes", fields),
  update: (id: number, fields: ServiceRouteFields) => apiRequest<ServiceRoute>("PATCH", `/api/admin/service-routes/${id}`, fields),
  remove: (id: number) => apiRequest<void>("DELETE", `/api/admin/service-routes/${id}`),
};

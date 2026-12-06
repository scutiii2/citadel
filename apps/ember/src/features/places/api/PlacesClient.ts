import type { LandmarkKind } from "../nearby";
import { apiRequest } from "../../../api/http";

/** One saved place: stored fields minus key and owner. Stars are 1-10 integers; null means unrated. */
export interface Place {
  id: string;
  name: string;
  category: "restaurant" | "cafe" | "bar" | "shop" | "attraction" | "lodging" | "other";
  tags: string[];
  lat: number;
  lon: number;
  address: string;
  osm_ref: string;
  status: "want" | "visited";
  rating: number | null;
  visits: Array<{ id: string; date: string; note: string }>;
  created_at: string;
  updated_at: string;
}

/** One comment on a place. */
export interface PlaceComment {
  id: string;
  place_id: string;
  text: string;
  photos: Array<{ id: string; type: string; bytes: number }>;
  created_at: string;
  updated_at: string;
}

/** One Nominatim hit, marked with what is already saved. */
export interface Hit {
  name: string;
  address: string;
  lat: number;
  lon: number;
  osm_ref: string;
  category: string;
  saved_id: string | null;
}

const path = (id: string) => `/api/places/${encodeURIComponent(id)}`;

export const placesClient = {
  /** List places with optional filters. GET /api/places */
  list: async (params?: {
    category?: Place["category"];
    status?: Place["status"];
    min_rating?: number;
    tag?: string;
    q?: string;
    sort?: "updated" | "name" | "rating";
  }) => {
    const search = new URLSearchParams();
    if (params?.category) search.set("category", params.category);
    if (params?.status) search.set("status", params.status);
    if (params?.min_rating !== undefined) search.set("min_rating", String(params.min_rating));
    if (params?.tag) search.set("tag", params.tag);
    if (params?.q) search.set("q", params.q);
    if (params?.sort) search.set("sort", params.sort);
    const qs = search.toString();
    return apiRequest<Place[]>("GET", `/api/places${qs ? "?" + qs : ""}`);
  },

  /** One place by id. GET /api/places/{id} */
  get: (id: string) => apiRequest<Place>("GET", path(id)),

  /** Add a place. POST /api/places */
  add: async (fields: {
    name: string;
    category?: Place["category"];
    tags?: string[];
    address?: string;
    osm_ref?: string;
    lat: number;
    lon: number;
    status?: Place["status"];
  }) => apiRequest<Place>("POST", "/api/places", fields),

  /** Patch a place: name, category, tags, address, lat, lon, status, rating. Sends the updated_at it read; stale saves get 409. PATCH /api/places/{id} */
  save: (id: string, changes: { updated_at: string; name?: string; category?: Place["category"]; tags?: string[]; address?: string; lat?: number; lon?: number; status?: Place["status"]; rating?: number | null }) =>
    apiRequest<Place>("PATCH", path(id), changes),

  /** Delete a place. DELETE /api/places/{id} */
  delete: (id: string) => apiRequest<void>("DELETE", path(id)),

  /** Log a visit date. POST /api/places/{id}/visits */
  addVisit: (id: string, entry: { date: string; note?: string }) =>
    apiRequest<Place>("POST", `${path(id)}/visits`, entry),

  /** Delete one visit. DELETE /api/places/{id}/visits/{visit} */
  deleteVisit: (id: string, visit_id: string) =>
    apiRequest<Place>("DELETE", `${path(id)}/visits/${encodeURIComponent(visit_id)}`),

  /** Comment feed of one place, newest first. GET /api/places/{id}/comments */
  comments: (id: string) => apiRequest<PlaceComment[]>("GET", `${path(id)}/comments`),

  /** Add a comment. POST /api/places/{id}/comments */
  addComment: (id: string, text: string) => apiRequest<PlaceComment>("POST", `${path(id)}/comments`, { text }),

  /** Edit comment text. PATCH /api/places/{id}/comments/{comment} */
  editComment: (id: string, comment_id: string, text: string) =>
    apiRequest<PlaceComment>("PATCH", `${path(id)}/comments/${encodeURIComponent(comment_id)}`, { text }),

  /** Delete a comment. DELETE /api/places/{id}/comments/{comment} */
  deleteComment: (id: string, comment_id: string) =>
    apiRequest<void>("DELETE", `${path(id)}/comments/${encodeURIComponent(comment_id)}`),

  /** Add one photo to a comment (base64 JPEG, no data-URL prefix). POST /api/places/{id}/comments/{comment}/photos */
  addPhoto: (id: string, comment_id: string, data: string) =>
    apiRequest<PlaceComment>("POST", `${path(id)}/comments/${encodeURIComponent(comment_id)}/photos`, { data }),

  /** Delete one photo. DELETE /api/places/{id}/comments/{comment}/photos/{photo} */
  deletePhoto: (id: string, comment_id: string, photo_id: string) =>
    apiRequest<PlaceComment>("DELETE", `${path(id)}/comments/${encodeURIComponent(comment_id)}/photos/${encodeURIComponent(photo_id)}`),

  /** The GET path for a photo's mediaUrl. GET /api/places/{id}/comments/{comment}/photos/{photo} */
  photoPath: (id: string, comment_id: string, photo_id: string) =>
    `${path(id)}/comments/${encodeURIComponent(comment_id)}/photos/${encodeURIComponent(photo_id)}`,

  /** Nominatim search for places. GET /api/places/search?q= */
  search: async (q: string) => apiRequest<Hit[]>("GET", `/api/places/search?q=${encodeURIComponent(q)}`),

  /** Named places of one kind within 2 km, nearest first. The position is rounded to about 100 m before it leaves. GET /api/places/nearby?lat=&lon=&kind= */
  nearby: (lat: number, lon: number, kind: LandmarkKind) =>
    apiRequest<Hit[]>("GET", `/api/places/nearby?lat=${lat.toFixed(3)}&lon=${lon.toFixed(3)}&kind=${kind}`),

  /** Name and address for a dropped pin. GET /api/places/reverse?lat=&lon= */
  reverse: (lat: number, lon: number) => apiRequest<Hit | null>("GET", `/api/places/reverse?lat=${lat.toFixed(6)}&lon=${lon.toFixed(6)}`),
};

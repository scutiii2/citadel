import { apiRequest } from "../../../api/http";

/** One title as Stronghold's /watch/titles view returns it: stored fields minus key/owner,
 * plus effective_rating and rating_is_average. Stars are 1-10 integers; null means unrated. */
export interface WatchTitle {
  id: string;
  media: "movie" | "series";
  tmdb_id: number | null;
  name: string;
  year: number | null;
  genres: string[];
  overview: string;
  poster_path: string;
  status: "watchlist" | "watching" | "watched" | "dropped";
  rating: number | null;
  review: string;
  favorite?: boolean;
  watch_next?: boolean | null;
  episodes: Record<string, { name: string; rating: number | null; review: string }>;
  log: Array<{ id: string; date: string; season: number | null; episode: number | null; note: string }>;
  created_at: string;
  updated_at: string;
  effective_rating: number | null;
  rating_is_average: boolean;
}

/** One TMDB search result, marked with what is already in the library. */
export interface Found {
  media: "movie" | "series";
  tmdb_id: number;
  name: string;
  year: number | null;
  genres: string[];
  overview: string;
  poster_path: string;
  score: number;
  in_library: boolean;
}

/** One recommendation with why it was suggested. */
export interface Recommendation {
  media: "movie" | "series";
  tmdb_id: number;
  name: string;
  year: number | null;
  genres: string[];
  overview: string;
  poster_path: string;
  score: number;
  because: string[];
}

export type DiscoveryShelf = "for-you" | "suggestions";

export interface WatchPlaylist {
  id: string;
  name: string;
  title_ids: string[];
}

export interface WatchSeason {
  season: number;
  name: string;
  episode_count: number;
}

export interface WatchTitleChanges {
  updated_at: string;
  status?: string;
  rating?: number | null;
  review?: string;
  favorite?: boolean;
  watch_next?: boolean;
}

/** Statistics for the Stats tab. */
export interface WatchStats {
  total: number;
  by_media: Record<string, number>;
  by_status: Record<string, number>;
  average_rating: number | null;
  ratings: Record<string, number>;
  genres: Array<{ genre: string; count: number }>;
  months: Array<{ month: string; count: number }>;
}

/** One share as the lists show it, without its rows. */
export interface WatchShare {
  id: string;
  owner_name: string;
  recipient_name: string;
  /** True for a public link share. */
  link: boolean;
  title: string;
  count: number;
  include_reviews: boolean;
  created_at: string;
  expires_at: string | null;
}

/** One share with its frozen rows. Names and reviews are another account's text: show them as plain text. */
export interface WatchShareDetail extends WatchShare {
  rows: Array<{
    media: "movie" | "series";
    tmdb_id: number | null;
    name: string;
    year: number | null;
    genres: string[];
    poster_path: string;
    status: WatchTitle["status"];
    /** 1-10; a series average can be fractional. */
    rating: number | null;
    review?: string;
  }>;
}

const path = (id: string) => `/api/watch/titles/${encodeURIComponent(id)}`;

export const watchedClient = {
  /** List titles with optional filters. GET /api/watch/titles */
  list: async (params?: {
    media?: "movie" | "series";
    status?: "watchlist" | "watching" | "watched" | "dropped";
    min_rating?: number;
    genre?: string;
    q?: string;
    sort?: "updated" | "name" | "rating" | "year";
  }) => {
    const search = new URLSearchParams();
    if (params?.media) search.set("media", params.media);
    if (params?.status) search.set("status", params.status);
    if (params?.min_rating !== undefined) search.set("min_rating", String(params.min_rating));
    if (params?.genre) search.set("genre", params.genre);
    if (params?.q) search.set("q", params.q);
    if (params?.sort) search.set("sort", params.sort);
    const qs = search.toString();
    return apiRequest<WatchTitle[]>("GET", `/api/watch/titles${qs ? "?" + qs : ""}`);
  },

  /** One title by id. GET /api/watch/titles/{id} */
  get: (id: string) => apiRequest<WatchTitle>("GET", path(id)),

  /** Add a title. POST /api/watch/titles. With tmdb_id fields come from TMDB; without, name is required. Returns 201 new / 200 existing. */
  add: async (fields: {
    media: "movie" | "series";
    tmdb_id?: number;
    name?: string;
    year?: number;
    status?: "watchlist" | "watching" | "watched" | "dropped";
  }) => apiRequest<WatchTitle>("POST", "/api/watch/titles", fields),

  /** Patch a title: status, rating, review. Sends the updated_at it read; stale saves get 409. PATCH /api/watch/titles/{id} */
  save: (id: string, changes: WatchTitleChanges) =>
    apiRequest<WatchTitle>("PATCH", path(id), changes),

  /** Delete a title. DELETE /api/watch/titles/{id} */
  delete: (id: string) => apiRequest<void>("DELETE", path(id)),

  /** Rate or review one episode of a series. PUT /api/watch/titles/{id}/episodes/{season}/{episode} */
  rateEpisode: (id: string, season: number, episode: number, changes: { name?: string; rating?: number | null; review?: string }) =>
    apiRequest<WatchTitle>("PUT", `/api/watch/titles/${encodeURIComponent(id)}/episodes/${season}/${episode}`, changes),

  /** Delete one episode rating/reviews. DELETE /api/watch/titles/{id}/episodes/{season}/{episode} */
  deleteEpisode: (id: string, season: number, episode: number) =>
    apiRequest<WatchTitle>("DELETE", `/api/watch/titles/${encodeURIComponent(id)}/episodes/${season}/${episode}`),

  /** Log a watch date for one title (movie) or one episode (series). POST /api/watch/titles/{id}/log */
  logWatch: (id: string, entry: { date: string; season?: number; episode?: number; note?: string }) =>
    apiRequest<WatchTitle>("POST", `/api/watch/titles/${encodeURIComponent(id)}/log`, entry),

  /** Delete one watch log row. DELETE /api/watch/titles/{id}/log/{row} */
  deleteLog: (id: string, row_id: string) =>
    apiRequest<WatchTitle>("DELETE", `/api/watch/titles/${encodeURIComponent(id)}/log/${encodeURIComponent(row_id)}`),

  /** Search TMDB for titles, marked with what is already in the library. GET /api/watch/search?q= */
  search: async (q: string) => apiRequest<Found[]>("GET", `/api/watch/search?q=${encodeURIComponent(q)}`),

  /** TMDB seasons of one series, by library title id. GET /api/watch/titles/{id}/seasons */
  seasons: (id: string) => apiRequest<Array<{ season: number; name: string; episode_count: number }>>("GET", `${path(id)}/seasons`),

  /** TMDB episodes of one season. GET /api/watch/titles/{id}/seasons/{season} */
  episodes: (id: string, season: number) =>
    apiRequest<Array<{ season: number; episode: number; name: string; air_date: string }>>("GET", `${path(id)}/seasons/${season}`),

  /** Recommendations for what to watch next. GET /api/watch/recommendations */
  recommendations: async () => {
    const out = await apiRequest<{ items: Recommendation[]; popular: Recommendation[]; watchlist: WatchTitle[]; note: string }>(
      "GET", "/api/watch/recommendations");
    return out;
  },

  moreRecommendations: (shelf: DiscoveryShelf, page: number) =>
    apiRequest<{ items: Recommendation[]; next_page: number | null }>("GET",
      `/api/watch/recommendations/more?${new URLSearchParams({ shelf, page: String(page) })}`),

  /** Hide a title from recommendations. POST /api/watch/recommendations/hide */
  hide: (media: "movie" | "series", tmdb_id: number) => apiRequest<void>("POST", "/api/watch/recommendations/hide", { media, tmdb_id }),

  latestSeason: (catalogId: number) =>
    apiRequest<WatchSeason | null>("GET", `/api/watch/catalog/series/${encodeURIComponent(catalogId)}/latest-season`),

  playlists: () => apiRequest<WatchPlaylist[]>("GET", "/api/watch/playlists"),
  createPlaylist: (name: string) => apiRequest<WatchPlaylist>("POST", "/api/watch/playlists", { name }),
  removePlaylist: (id: string) => apiRequest<void>("DELETE", `/api/watch/playlists/${encodeURIComponent(id)}`),
  setPlaylistTitle: (id: string, titleId: string, included: boolean) =>
    apiRequest<WatchPlaylist>("PUT", `/api/watch/playlists/${encodeURIComponent(id)}/titles/${encodeURIComponent(titleId)}`, { included }),

  /** Statistics. GET /api/watch/stats */
  stats: async () => apiRequest<WatchStats>("GET", "/api/watch/stats"),

  /** Shares: sent and received lists (without rows). GET /api/watch/shares */
  shares: async () => apiRequest<{ sent: WatchShare[]; received: WatchShare[] }>("GET", "/api/watch/shares"),

  /** Create a share: all titles or the current filter, name, reviews off by default, username or link with expiry. POST /api/watch/shares */
  createShare: async (fields: {
    title: string;
    ids?: string[];
    include_reviews?: boolean;
    recipient?: string;
    link?: boolean;
    expires_in_days?: 1 | 7 | 30 | null;
  }) => apiRequest<{ share: WatchShareDetail; token: string | null }>("POST", "/api/watch/shares", fields),

  /** One share with its rows. GET /api/watch/shares/{id} */
  share: (id: string) => apiRequest<WatchShareDetail>("GET", `/api/watch/shares/${encodeURIComponent(id)}`),

  /** Revoke a sent share, or remove a received one. DELETE /api/watch/shares/{id} */
  deleteShare: (id: string) => apiRequest<void>("DELETE", `/api/watch/shares/${encodeURIComponent(id)}`),
};

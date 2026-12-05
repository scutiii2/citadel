import type { WatchTitle } from "./api/WatchedClient";

export const STATUS_LABEL: Record<WatchTitle["status"], string> = {
  watchlist: "Watchlist", watching: "Watching", watched: "Watched", dropped: "Dropped",
};
export const MEDIA_LABEL: Record<WatchTitle["media"], string> = { movie: "Movie", series: "Series" };
export const TITLE_ATTRIBUTION = "Title data comes from Cinemeta (Stremio), or TMDB when set up. This product uses the TMDB API but is not endorsed or certified by TMDB.";

const CINEMETA_POSTERS = "https://images.metahub.space/";

/** Poster address on one of two fixed hosts, so a stored path cannot point elsewhere.
 * Cinemeta posters are stored whole; TMDB ones as a path. */
export const posterUrl = (path: string, size = "w342"): string => {
  if (!path || path.startsWith(CINEMETA_POSTERS)) return path;
  return `https://image.tmdb.org/t/p/${size}${path}`;
};

/** Stored ratings are 1-10; people read stars. */
export const starsText = (rating: number | null): string =>
  rating === null ? "Not rated" : `${Math.round(rating * 5) / 10} of 5 stars`;

/** Today as the date inputs write it, in the viewer's time zone. */
export function today(): string {
  const now = new Date();
  const two = (value: number) => String(value).padStart(2, "0");
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
}

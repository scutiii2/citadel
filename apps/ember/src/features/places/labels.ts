import type { Place } from "./api/PlacesClient";

export const CATEGORY_LABEL: Record<Place["category"], string> = {
  restaurant: "Restaurant",
  cafe: "Cafe",
  bar: "Bar",
  shop: "Shop",
  attraction: "Attraction",
  lodging: "Lodging",
  other: "Other",
};

export const STATUS_LABEL: Record<Place["status"], string> = {
  want: "Want to go",
  visited: "Visited",
};

export const OSM_ATTRIBUTION = "Map data © OpenStreetMap contributors";

/** Stored ratings are 1-10; people read stars. */
export const starsText = (rating: number | null): string =>
  rating === null ? "Not rated" : `${Math.round(rating * 5) / 10} of 5 stars`;

/** Today as the viewer sees it, in the form a date input takes. */
export function today(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

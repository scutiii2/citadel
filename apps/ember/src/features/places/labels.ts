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

/** Street and district out of an OpenStreetMap address, for lists of places that are all close by. */
export function nearAddress(name: string, address: string): string {
  const parts = address.split(", ").filter(Boolean);
  if (parts[0] === name) parts.shift();
  // A house number comes as its own part; it belongs to the street after it.
  if (parts.length > 1 && /^\d+[A-Za-z]?$/.test(parts[0]!)) parts.splice(0, 2, `${parts[0]} ${parts[1]}`);
  return parts.slice(0, 2).join(", ");
}

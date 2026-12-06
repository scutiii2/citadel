import type { Hit } from "./api/PlacesClient";

/** One lookup each, so a slow kind never holds back the others. Sights first, as they are what a visitor came for. */
export const LANDMARK_KINDS = ["attraction", "museum", "monument", "restaurant", "cafe", "fast_food", "bar"] as const;
export type LandmarkKind = (typeof LANDMARK_KINDS)[number];

const PER_GROUP = 30;

/** Flat-earth distance; exact enough to order places a few kilometres apart. */
function metres(lat: number, lon: number, hit: Hit): number {
  return Math.hypot(hit.lat - lat, (hit.lon - lon) * Math.cos((lat * Math.PI) / 180)) * 111_320;
}

/** Adds one kind's answer to what is shown: no repeats, sights then food, nearest first, each group capped. */
export function mergeLandmarks(current: Hit[], incoming: Hit[], lat: number, lon: number): Hit[] {
  const all = new Map([...current, ...incoming].map((hit) => [hit.osm_ref, hit]));
  const nearest = [...all.values()].sort((a, b) => metres(lat, lon, a) - metres(lat, lon, b));
  const sights = nearest.filter((hit) => hit.category === "attraction");
  return [...sights.slice(0, PER_GROUP), ...nearest.filter((hit) => hit.category !== "attraction").slice(0, PER_GROUP)];
}

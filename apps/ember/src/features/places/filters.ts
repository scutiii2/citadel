import { matchesWords } from "../../utils/search";
import type { Place } from "./api/PlacesClient";

/** The filters both tabs share. `stars` is a stored rating (2 to 10), 0 for any. */
export interface Filters { category: string; status: string; stars: number; tag: string; query: string }

export const noFilters = (): Filters => ({ category: "", status: "", stars: 0, tag: "", query: "" });

export const applyFilters = (places: Place[], f: Filters): Place[] => places.filter((p) =>
  (!f.category || p.category === f.category)
  && (!f.status || p.status === f.status)
  && (!f.stars || (p.rating ?? 0) >= f.stars)
  && (!f.tag || p.tags.includes(f.tag))
  && matchesWords(f.query, p.name, p.address, p.tags.join(" ")));

/** What the Add drawer starts with: a search hit or a dropped pin. */
export interface Prefill { name?: string; lat?: number; lon?: number; category?: Place["category"]; address?: string; osm_ref?: string }

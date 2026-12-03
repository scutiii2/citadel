import { apiRequest } from "../http";

/** Account sidebar order, header pins, footer pins and hidden pages by route. */
export interface NavPrefs {
  order: string[];
  pinned: string[];
  hidden: string[];
  footer?: string[];
}

/** ember_api's /api/nav-preferences routes (any logged-in account). */
export const navPreferencesClient = {
  get: () => apiRequest<NavPrefs>("GET", "/api/nav-preferences"),
  /** Replaces the whole arrangement; resolves to what ember_api stored. */
  save: (prefs: NavPrefs) => apiRequest<NavPrefs>("PUT", "/api/nav-preferences", prefs),
  reset: () => apiRequest<void>("DELETE", "/api/nav-preferences"),
};

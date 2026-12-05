import { apiRequest } from "./http";

/** Portcullis's /api/admin/stronghold-watch-settings (needs settings.manage), passed on to Stronghold, which checks
 * every value and stores the TMDB token encrypted. The admin app only ever sees whether a token is set. */
interface WatchSettings { token_set: boolean; }

export const watchSettingsClient = {
  get: () => apiRequest<WatchSettings>("GET", "/api/admin/stronghold-watch-settings"),
  save: (token: string) => apiRequest<WatchSettings>("PUT", "/api/admin/stronghold-watch-settings", { token }),
  test: () => apiRequest<{ ok: boolean; message: string }>("POST", "/api/admin/stronghold-watch-settings/test"),
};

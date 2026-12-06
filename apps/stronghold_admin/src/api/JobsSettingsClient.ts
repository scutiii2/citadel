import { apiRequest } from "./http";

/** Portcullis's /api/admin/stronghold-jobs-settings (needs settings.manage), passed on to Stronghold, which stores
 * the JSearch key encrypted. The admin app only ever sees whether one is set, plus the budget and usage. */
interface JobsSettings { key_set: boolean; limit: number; used: number; }

export const jobsSettingsClient = {
  get: () => apiRequest<JobsSettings>("GET", "/api/admin/stronghold-jobs-settings"),
  save: (changes: { key?: string; limit?: number }) => apiRequest<JobsSettings>("PUT", "/api/admin/stronghold-jobs-settings", changes),
  test: () => apiRequest<{ ok: boolean; count?: number; message?: string }>("POST", "/api/admin/stronghold-jobs-settings/test"),
};

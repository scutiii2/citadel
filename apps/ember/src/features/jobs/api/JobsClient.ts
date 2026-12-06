import { apiRequest } from "../../../api/http";

/** One saved search as Stronghold's /api/jobs/searches returns it. */
export interface JobSearch {
  id: string;
  name: string;
  query: string;
  remote: boolean | null;
  types: JobEmployment[];
  interval_hours: number;
  enabled: boolean;
  last_run: string | null;
  last_error: string | null;
  last_new: number | null;
  created_at: string;
  updated_at: string;
}

export type JobEmployment = "full_time" | "part_time" | "contract" | "freelance" | "internship" | "unknown";

/** One listing as Stronghold's /api/jobs/listings returns it. */
export interface JobListing {
  id: string;
  owner: string;
  search_ids: string[];
  title: string;
  company: string;
  location: string;
  url: string;
  publisher: string;
  posted_at: string | null;
  description: string;
  salary: string;
  remote: boolean;
  employment: JobEmployment;
  employment_by: "rule" | "triage" | "manual";
  match: number | null;
  state: "new" | "seen" | "saved" | "applied" | "hidden";
  first_seen: string;
  updated_at: string;
}

export interface AtsCheck {
  friendly: boolean;
  checked: "docx" | "pdf" | "text";
  issues: { code: string; severity: "error" | "warning"; message: string }[];
  checked_at: string;
}

export interface JobProfile {
  resume_name: string;
  resume_text: string;
  skills: string[];
  updated_at: string;
  suggested: string[];
  ats: AtsCheck | null;
}

export interface ResumeData {
  name: string;
  email: string;
  phone: string;
  location: string;
  links: string[];
  summary: string;
  experience: { title: string; company: string; location: string; start: string; end: string; bullets: string[] }[];
  education: { school: string; degree: string; location: string; start: string; end: string; details: string }[];
  skills: string[];
  certifications: string[];
  projects: { name: string; description: string; bullets: string[] }[];
}

export interface JobSummary {
  new: number;
  last_run: string | null;
  used: number;
  limit: number;
}

export type JobFilters = {
  state?: string;
  employment?: string;
  search?: string;
  min_match?: number;
  q?: string;
  sort?: "match" | "posted" | "seen";
};

export type JobChanges = {
  updated_at: string;
  state?: string;
  employment?: string;
};

export type SearchFields = {
  name: string;
  query: string;
  remote: boolean | null;
  types: JobEmployment[];
  interval_hours: number;
  enabled: boolean;
};

function toParams(filters?: JobFilters): string {
  const search = new URLSearchParams();
  if (filters?.state) search.set("state", filters.state);
  if (filters?.employment) search.set("employment", filters.employment);
  if (filters?.search) search.set("search", filters.search);
  if (filters?.min_match !== undefined) search.set("min_match", String(filters.min_match));
  if (filters?.q) search.set("q", filters.q);
  if (filters?.sort) search.set("sort", filters.sort);
  const qs = search.toString();
  return qs ? "?" + qs : "";
}

const searchPath = (id: string) => `/api/jobs/searches/${encodeURIComponent(id)}`;
const listingPath = (id: string) => `/api/jobs/listings/${encodeURIComponent(id)}`;

/** Portcullis's /api/jobs routes, passed on to Stronghold. Never fetch directly. */
export const jobsClient = {
  /** GET /api/jobs/profile */
  profile: async (): Promise<JobProfile> => apiRequest<JobProfile>("GET", "/api/jobs/profile"),
  /** PUT /api/jobs/profile */
  // Stronghold rejects unknown fields: send only what it stores, never updated_at or suggested.
  saveProfile: async (body: Pick<JobProfile, "resume_name" | "resume_text" | "skills">) =>
    apiRequest<JobProfile>("PUT", "/api/jobs/profile", {
      resume_name: body.resume_name, resume_text: body.resume_text, skills: body.skills,
    }),
  /** POST /api/jobs/profile/resume (5 MB PDF/DOCX/text) */
  uploadResume: async (file: File) => {
    const data = await readAsBase64(file);
    return apiRequest<JobProfile>("POST", "/api/jobs/profile/resume", { filename: file.name, data });
  },
  /** DELETE /api/jobs/profile */
  deleteProfile: () => apiRequest<void>("DELETE", "/api/jobs/profile"),
  /** GET /api/jobs/searches */
  searches: async (): Promise<JobSearch[]> => apiRequest<JobSearch[]>("GET", "/api/jobs/searches"),
  /** POST /api/jobs/searches */
  addSearch: async (body: SearchFields) => apiRequest<JobSearch>("POST", "/api/jobs/searches", body),
  /** PATCH /api/jobs/searches/{id} */
  patchSearch: (id: string, body: { updated_at: string; name?: string; query?: string; remote?: boolean | null; types?: JobEmployment[]; interval_hours?: number; enabled?: boolean }) =>
    apiRequest<JobSearch>("PATCH", searchPath(id), body),
  /** DELETE /api/jobs/searches/{id} */
  deleteSearch: (id: string) => apiRequest<void>("DELETE", searchPath(id)),
  /** POST /api/jobs/searches/{id}/run */
  runSearch: (id: string) => apiRequest<{ new: number }>("POST", `${searchPath(id)}/run`),
  /** GET /api/jobs/listings with filters */
  listings: async (filters?: JobFilters) => apiRequest<JobListing[]>("GET", `/api/jobs/listings${toParams(filters)}`),
  /** PATCH /api/jobs/listings/{id} */
  patchListing: (id: string, body: JobChanges) => apiRequest<JobListing>("PATCH", listingPath(id), body),
  /** POST /api/jobs/listings/seen */
  markSeen: () => apiRequest<{ marked: number }>("POST", "/api/jobs/listings/seen"),
  /** POST /api/jobs/classify */
  classify: () => apiRequest<{ classified: number; remaining: number }>("POST", "/api/jobs/classify"),
  /** GET /jobs/summary */
  summary: async (): Promise<JobSummary> => apiRequest<JobSummary>("GET", "/api/jobs/summary"),
  /** POST /api/jobs/resume/structure */
  structureResume: (text?: string) => apiRequest<{ resume: ResumeData; truncated: boolean }>("POST", "/api/jobs/resume/structure", text ? { text } : {}),
};

/** Base64 of a file (the same one-way upload the attachments client uses). */
function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const url = String(reader.result);
      resolve(url.slice(url.indexOf(",") + 1));
    };
    reader.onerror = () => reject(reader.error ?? new Error("Could not read the file"));
    reader.readAsDataURL(file);
  });
}

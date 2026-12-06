export type JobEmployment = "full_time" | "part_time" | "contract" | "freelance" | "internship" | "unknown";
export type JobState = "new" | "seen" | "saved" | "applied" | "hidden";

export const EMPLOYMENT_LABEL: Record<JobEmployment, string> = {
  full_time: "Full-time", part_time: "Part-time", contract: "Contract",
  freelance: "Freelance", internship: "Internship", unknown: "Unknown",
};

export const STATE_LABEL: Record<JobState, string> = {
  new: "New", seen: "Seen", saved: "Saved", applied: "Applied", hidden: "Hidden",
};

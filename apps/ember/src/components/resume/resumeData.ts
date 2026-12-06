/** The resume data the Generator tool, the Stronghold structuring route and the shared form all use.
 * Limits mirror the spec's table: the server refuses anything over them, so the form never sends it. */

export const MAX = {
  name: 120,
  contact: 120,
  link: 200,
  links: 5,
  summary: 1000,
  experience: 15,
  education: 6,
  projects: 8,
  skills: 60,
  skill: 60,
  certifications: 15,
  certification: 150,
  date: 30,
  bullet: 300,
  bullets: 12,
} as const;

export interface ResumeJob {
  title: string;
  company: string;
  location: string;
  start: string;
  end: string;
  bullets: string[];
}

export interface ResumeSchool {
  school: string;
  degree: string;
  location: string;
  start: string;
  end: string;
  details: string;
}

export interface ResumeProject {
  name: string;
  description: string;
  bullets: string[];
}

export interface ResumeData {
  name: string;
  email: string;
  phone: string;
  location: string;
  links: string[];
  summary: string;
  experience: ResumeJob[];
  education: ResumeSchool[];
  skills: string[];
  certifications: string[];
  projects: ResumeProject[];
}

export function emptyJob(): ResumeJob {
  return { title: "", company: "", location: "", start: "", end: "", bullets: [] };
}

export function emptySchool(): ResumeSchool {
  return { school: "", degree: "", location: "", start: "", end: "", details: "" };
}

export function emptyProject(): ResumeProject {
  return { name: "", description: "", bullets: [] };
}

export function emptyResume(): ResumeData {
  return {
    name: "", email: "", phone: "", location: "", links: [], summary: "",
    experience: [], education: [], skills: [], certifications: [], projects: [],
  };
}

const trim = (value: string): string => value.trim();

/** A repeating entry counts only when it has something besides whitespace. */
function kept<T extends object>(entry: T, values: (keyof T)[]): boolean {
  return values.some((key) => {
    const value = entry[key];
    return typeof value === "string" ? value.trim() !== "" : Array.isArray(value) && value.some((v) => v.trim() !== "");
  });
}

/** The tool arguments: trimmed, with empty entries, empty bullets and empty strings dropped, order kept.
 * The server refuses unknown fields, so only the known shape goes out. */
export type ResumeFormat = "docx" | "pdf" | "markdown" | "html";
export const RESUME_FORMATS: { id: ResumeFormat; label: string }[] = [
  { id: "docx", label: "DOCX" }, { id: "pdf", label: "PDF" }, { id: "markdown", label: "Markdown" }, { id: "html", label: "HTML" },
];

export function toToolArguments(resume: ResumeData, formats: ResumeFormat[], font: string): Record<string, unknown> {
  return {
    resume: {
      name: trim(resume.name),
      email: trim(resume.email),
      phone: trim(resume.phone),
      location: trim(resume.location),
      links: resume.links.map(trim).filter(Boolean),
      summary: trim(resume.summary),
      experience: resume.experience.filter((job) => kept(job, ["title", "company", "location", "start", "end", "bullets"])).map((job) => ({
        title: trim(job.title), company: trim(job.company), location: trim(job.location),
        start: trim(job.start), end: trim(job.end), bullets: job.bullets.map(trim).filter(Boolean),
      })),
      education: resume.education.filter((school) => kept(school, ["school", "degree", "location", "start", "end", "details"])).map((school) => ({
        school: trim(school.school), degree: trim(school.degree), location: trim(school.location),
        start: trim(school.start), end: trim(school.end), details: trim(school.details),
      })),
      skills: resume.skills.map(trim).filter(Boolean),
      certifications: resume.certifications.map(trim).filter(Boolean),
      projects: resume.projects.filter((project) => kept(project, ["name", "description", "bullets"])).map((project) => ({
        name: trim(project.name), description: trim(project.description), bullets: project.bullets.map(trim).filter(Boolean),
      })),
    },
    formats,
    font,
  };
}

/** A name and at least one other field, so Generate does not render an empty document. */
export function hasContent(resume: ResumeData): boolean {
  if (!resume.name.trim()) return false;
  return Boolean(
    resume.email.trim() || resume.phone.trim() || resume.location.trim()
    || resume.links.some((link) => link.trim()) || resume.summary.trim()
    || resume.experience.some((job) => kept(job, ["title", "company", "location", "start", "end", "bullets"]))
    || resume.education.some((school) => kept(school, ["school", "degree", "location", "start", "end", "details"]))
    || resume.skills.some((skill) => skill.trim())
    || resume.certifications.some((cert) => cert.trim())
    || resume.projects.some((project) => kept(project, ["name", "description", "bullets"])),
  );
}

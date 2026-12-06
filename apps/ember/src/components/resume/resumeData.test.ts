import { describe, expect, it } from "vitest";
import { emptyResume, hasContent, toToolArguments } from "./resumeData";

describe("toToolArguments", () => {
  it("trims strings, drops empty entries and empty bullets, keeps order", () => {
    const resume = emptyResume();
    resume.name = "  Maria Santos  ";
    resume.email = " maria@example.com ";
    resume.experience = [
      { title: "Senior Dev", company: "Acme", location: "", start: "Jan 2021", end: "Present", bullets: [" Led a team. ", "", "Cut latency."] },
      { title: "", company: "", location: "", start: "", end: "", bullets: [""] },
    ];
    resume.education = [{ school: "UP", degree: "", location: "", start: "", end: "", details: " " }];
    resume.projects = [{ name: "", description: "", bullets: [] }];
    const args = toToolArguments(resume, ["docx"], "Calibri");
    expect(args.formats).toEqual(["docx"]);
    expect(args.font).toBe("Calibri");
    const data = args.resume as Record<string, unknown>;
    expect(data.name).toBe("Maria Santos");
    expect(data.email).toBe("maria@example.com");
    expect(data.experience).toEqual([
      { title: "Senior Dev", company: "Acme", location: "", start: "Jan 2021", end: "Present", bullets: ["Led a team.", "Cut latency."] },
    ]);
    expect(data.education).toEqual([{ school: "UP", degree: "", location: "", start: "", end: "", details: "" }]);
    expect(data.projects).toEqual([]);
    expect(data.links).toEqual([]);
  });

  it("passes every chosen format through", () => {
    const args = toToolArguments({ ...emptyResume(), name: "Ana" }, ["pdf", "markdown", "html"], "Arial");
    expect(args.formats).toEqual(["pdf", "markdown", "html"]);
    expect(args.font).toBe("Arial");
  });
});

describe("hasContent", () => {
  it("is false without a name or with only a name", () => {
    expect(hasContent(emptyResume())).toBe(false);
    expect(hasContent({ ...emptyResume(), name: "Ana" })).toBe(false);
  });

  it("is true when any other field has content", () => {
    expect(hasContent({ ...emptyResume(), name: "Ana", skills: ["Excel"] })).toBe(true);
    expect(hasContent({ ...emptyResume(), name: "Ana", email: "a@x" })).toBe(true);
    expect(hasContent({ ...emptyResume(), name: "Ana", experience: [{ title: "Dev", company: "", location: "", start: "", end: "", bullets: [] }] })).toBe(true);
    expect(hasContent({ ...emptyResume(), name: "Ana", projects: [{ name: "", description: "x", bullets: [] }] })).toBe(true);
    expect(hasContent({ ...emptyResume(), name: "Ana", links: [" "] })).toBe(false);
  });
});

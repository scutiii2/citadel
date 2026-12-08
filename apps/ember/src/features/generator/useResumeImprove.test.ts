import { describe, expect, it, vi } from "vitest";
import { ref } from "vue";
import { useResumeImprove } from "./useResumeImprove";
import { emptyResume } from "../../components/resume/resumeData";

vi.mock("../../api/http", async (importOriginal) => {
  const actual = await importOriginal<object>();
  return { ...actual, apiRequest: vi.fn() };
});

import { apiRequest } from "../../api/http";

const resume = emptyResume();
resume.name = "Ana";
resume.summary = "I am a developer with four years of experience.";
resume.experience = [
  { title: "Software Developer", company: "Acme", location: "", start: "Jan 2023", end: "Present", bullets: ["Made reports faster", "Helped interns"] },
];
resume.education = [{ school: "Polytechnic University", degree: "BS IT", location: "", start: "2017", end: "2021", details: "Learned coding" }];
resume.projects = [{ name: "Receipt Reader", description: "A thing.", bullets: [] }];

function make() {
  return useResumeImprove(ref(resume));
}

describe("useResumeImprove", () => {
  it("applies only switched-on changes by path without mutating the original", async () => {
    const store = make();
    vi.mocked(apiRequest).mockResolvedValue({
      changes: [
        { path: "summary", before: "I am a developer with four years of experience.", after: "Software developer with 4 years experience." },
        { path: "experience.0.bullets.1", before: "Helped interns", after: "Mentored two interns." },
      ],
    });
    await store.improve(resume);
    expect(store.proposed.value.summary).toBe("Software developer with 4 years experience.");
    expect(store.proposed.value.experience[0].bullets[1]).toBe("Mentored two interns.");
    expect(resume.summary).toBe("I am a developer with four years of experience.");
    expect(resume.experience[0].bullets[1]).toBe("Helped interns");
  });

  it("keeps original value when a change is switched off", async () => {
    const store = make();
    vi.mocked(apiRequest).mockResolvedValue({
      changes: [{ path: "summary", before: "old", after: "new" }],
    });
    await store.improve(resume);
    store.changes.value[0].use = false;
    expect(store.proposed.value.summary).toBe("old");
  });

  it("apply changes stores original for undo and undo restores it", async () => {
    const store = make();
    vi.mocked(apiRequest).mockResolvedValue({
      changes: [{ path: "summary", before: "I am a developer with four years of experience.", after: "new" }],
    });
    await store.improve(resume);
    store.applyChanges();
    expect(store.proposed.value.summary).toBe("new");
    expect(store.previous.value?.summary).toBe("I am a developer with four years of experience.");
    store.undo();
    expect(store.proposed.value.summary).toBe("I am a developer with four years of experience.");
    expect(store.previous.value).toBeUndefined();
  });

  it("keep original discards changes without applying", async () => {
    const store = make();
    vi.mocked(apiRequest).mockResolvedValue({
      changes: [{ path: "summary", before: "old", after: "new" }],
    });
    await store.improve(resume);
    store.keepOriginal();
    expect(store.changes.value).toEqual([]);
    expect(store.reviewing.value).toBe(false);
  });

  it("drops a reply that arrives after another resume took over, and forgets undo", async () => {
    const store = make();
    let answer!: (value: unknown) => void;
    vi.mocked(apiRequest).mockReturnValueOnce(new Promise(resolve => { answer = resolve; }) as never);
    const pending = store.improve(resume);
    store.reset();
    answer({ changes: [{ path: "summary", before: "old", after: "new" }] });
    await pending;
    expect(store.changes.value).toEqual([]);
    expect(store.previous.value).toBeUndefined();
  });

  it("applies nothing when the changes list is empty", async () => {
    const store = make();
    vi.mocked(apiRequest).mockResolvedValue({ changes: [] });
    await store.improve(resume);
    expect(store.reviewing.value).toBe(false);
    expect(store.changes.value).toEqual([]);
  });
});

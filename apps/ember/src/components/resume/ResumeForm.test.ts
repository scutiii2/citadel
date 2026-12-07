import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import { reactive } from "vue";
import ResumeForm from "./ResumeForm.vue";
import { emptyResume, hasContent } from "./resumeData";

describe("ResumeForm list fields", () => {
  it("shows one entry per line and keeps the model a list while typing", async () => {
    const resume = reactive({ ...emptyResume(), name: "Alex", skills: ["Vue", "SQL"] });
    const wrapper = mount(ResumeForm, { props: { modelValue: resume } });
    const skills = wrapper.get('textarea[placeholder^="Python"]');
    expect((skills.element as HTMLTextAreaElement).value).toBe("Vue\nSQL");

    await skills.setValue("Vue\n");
    expect(resume.skills).toEqual(["Vue", ""]);
    expect(wrapper.text()).toContain("1/60");
    expect(hasContent(resume)).toBe(true);

    await skills.setValue("");
    expect(resume.skills).toEqual([]);
  });
});

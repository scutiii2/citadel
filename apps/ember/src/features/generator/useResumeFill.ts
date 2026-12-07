import { nextTick, onScopeDispose, ref, type Ref } from "vue";
import { emptyJob, emptyProject, emptyResume, emptySchool, type ResumeData } from "../../components/resume/resumeData";
import type { ResumeSection } from "../../components/resume/ResumeForm.vue";

/** One value to type into a field of the layer on screen, in the order the form shows them. */
interface Field {
  text: string;
  set(part: string): void;
}

const TICK_MS = 16;
const SLIDE_MS = 120;
const DWELL_MS = 160;
/** A field takes at most this many ticks, however long its text is. */
const MAX_TICKS = 16;

const pause = (ms: number): Promise<void> => new Promise(resolve => setTimeout(resolve, ms));

function fieldsOf<T extends object>(target: T, source: T, keys: (keyof T)[]): Field[] {
  return keys.map(key => {
    const value = source[key];
    const list = Array.isArray(value);
    return {
      text: list ? value.join("\n") : String(value ?? ""),
      set: part => { target[key] = (list ? part.split("\n") : part) as T[keyof T]; },
    };
  });
}

/** The layers that have something to show. Only the first entry of a list is typed; the rest arrive with the result. */
function layers(found: ResumeData, draft: () => ResumeData): { section: ResumeSection; fields: () => Field[] }[] {
  const job = found.experience[0];
  const school = found.education[0];
  const steps: ({ section: ResumeSection; fields: () => Field[] } | false | undefined)[] = [
    { section: "contact", fields: () => fieldsOf(draft(), found, ["name", "email", "phone", "location", "links", "summary"]) },
    job && {
      section: "experience",
      fields: () => {
        draft().experience.push(emptyJob());
        return fieldsOf(draft().experience[0]!, { ...emptyJob(), ...job }, ["title", "company", "location", "start", "end", "bullets"]);
      },
    },
    school && {
      section: "education",
      fields: () => {
        draft().education.push(emptySchool());
        return fieldsOf(draft().education[0]!, { ...emptySchool(), ...school }, ["school", "degree", "location", "start", "end", "details"]);
      },
    },
    (found.skills.length || found.certifications.length || found.projects.length) > 0 && {
      section: "more",
      fields: () => {
        if (found.projects.length) draft().projects.push(emptyProject());
        return fieldsOf(draft(), found, ["skills", "certifications"]);
      },
    },
  ];
  return steps.filter((step): step is { section: ResumeSection; fields: () => Field[] } => !!step);
}

/**
 * Puts an imported resume into the form where the user can watch it: each layer
 * opens and its fields are typed. With `skip` on, the resume arrives at once.
 */
export function useResumeFill(
  resume: Ref<ResumeData>,
  panel: Readonly<Ref<HTMLElement | null>>,
  go: (section: ResumeSection) => void,
  skip: () => boolean,
) {
  const typing = ref(false);
  let run = 0;

  async function type(field: Field, input: HTMLElement | undefined, live: () => boolean): Promise<void> {
    input?.classList.add("typing");
    input?.scrollIntoView?.({ block: "nearest" });
    const size = Math.max(8, Math.ceil(field.text.length / MAX_TICKS));
    for (let end = size; end - size < field.text.length && live(); end += size) {
      field.set(field.text.slice(0, end));
      await pause(TICK_MS);
    }
    input?.classList.replace("typing", "typed");
  }

  /** Resolves false when a newer fill or the closing drawer took over. */
  async function pour(found: ResumeData): Promise<boolean> {
    const mine = ++run;
    const live = (): boolean => mine === run && !skip();
    if (!skip()) {
      typing.value = true;
      resume.value = emptyResume();
      for (const layer of layers(found, () => resume.value)) {
        if (!live()) break;
        const fields = layer.fields();
        go(layer.section);
        await nextTick();
        await pause(SLIDE_MS);
        const inputs = panel.value?.querySelectorAll<HTMLElement>(".resume-form :is(input, textarea)");
        for (const [index, field] of fields.entries()) {
          if (field.text && live()) await type(field, inputs?.[index], live);
        }
        await pause(DWELL_MS);
      }
    }
    if (mine !== run) return false;
    typing.value = false;
    resume.value = found;
    return true;
  }

  onScopeDispose(() => { run++; });

  return { typing, pour };
}

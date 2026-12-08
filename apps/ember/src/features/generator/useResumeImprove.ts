import { computed, onScopeDispose, ref, type Ref } from "vue";
import { apiRequest } from "../../api/http";
import { errorMessage } from "../../utils/errors";
import { toToolArguments, type ResumeData } from "../../components/resume/resumeData";

export interface ResumeChange {
  id: string;
  path: string;
  before: string;
  after: string;
  where: string;
  use: boolean;
}

function labelFor(path: string, data: ResumeData): string {
  const parts = path.split(".");
  const key = parts[0];
  switch (key) {
    case "summary":
      return "Summary";
    case "experience": {
      const i = Number(parts[1]);
      const job = data.experience[i];
      return job ? `${job.title || `Job ${i + 1}`}, bullet ${Number(parts[3]) + 1}` : `Experience ${i + 1}, bullet ${Number(parts[3]) + 1}`;
    }
    case "education": {
      const i = Number(parts[1]);
      const school = data.education[i];
      return school ? `${school.school || `School ${i + 1}`}, details` : `Education ${i + 1}, details`;
    }
    case "projects": {
      const i = Number(parts[1]);
      const project = data.projects[i];
      const name = project?.name || `Project ${i + 1}`;
      return parts[2] === "description" ? `${name}, description` : `${name}, bullet ${Number(parts[3]) + 1}`;
    }
    default:
      return path;
  }
}

function applyByPath(data: ResumeData, path: string, text: string): void {
  const parts = path.split(".");
  const key = parts[0];
  switch (key) {
    case "summary":
      data.summary = text;
      return;
    case "experience": {
      const i = Number(parts[1]);
      if (parts[2] === "bullets") {
        const j = Number(parts[3]);
        data.experience[i]!.bullets[j] = text;
      }
      return;
    }
    case "education": {
      const i = Number(parts[1]);
      if (parts[2] === "details") data.education[i]!.details = text;
      return;
    }
    case "projects": {
      const i = Number(parts[1]);
      if (parts[2] === "description") {
        data.projects[i]!.description = text;
      } else if (parts[2] === "bullets") {
        const j = Number(parts[3]);
        data.projects[i]!.bullets[j] = text;
      }
      return;
    }
  }
}

/** Holds the AI's suggested changes, applies them by path without mutating the original,
 *  and offers apply / keep-original / one-step undo. A late reply (newer run, new import,
 *  drawer closed) is ignored. */
export function useResumeImprove(resume: Ref<ResumeData>) {
  const changes = ref<ResumeChange[]>([]);
  const improving = ref(false);
  const error = ref("");
  /** Set when the AI had nothing to suggest. */
  const empty = ref(false);
  let run = 0;
  const reviewing = computed(() => changes.value.length > 0);
  const chosen = computed(() => changes.value.filter(item => item.use).length);
  const previous = ref<ResumeData | undefined>(undefined);

  /** The resume with the switched-on changes applied; the original while not reviewing. */
  const proposed = computed(() => {
    if (!reviewing.value) return resume.value;
    const copy: ResumeData = JSON.parse(JSON.stringify(resume.value));
    for (const item of changes.value) {
      applyByPath(copy, item.path, item.use ? item.after : item.before);
    }
    return copy;
  });

  /** Sends the cleaned resume to the improve job and builds the change list from the reply. */
  async function improve(draft: ResumeData): Promise<void> {
    const mine = ++run;
    improving.value = true;
    error.value = "";
    empty.value = false;
    try {
      const cleaned = toToolArguments(draft, ["docx"], "Calibri").resume as ResumeData;
      // Assigning an equal copy would still count as an edit and throw away the generated files.
      if (JSON.stringify(cleaned) !== JSON.stringify(draft)) resume.value = cleaned;
      const answer = await apiRequest<{ changes: { path: string; before: string; after: string }[] }>("POST", "/api/jobs/resume/improve", { resume: cleaned });
      if (mine !== run) return;
      improving.value = false;
      empty.value = !answer.changes.length;
      changes.value = answer.changes.map((c, i) => ({
        id: `c${i}`,
        path: c.path,
        before: c.before,
        after: c.after,
        where: labelFor(c.path, cleaned),
        use: true,
      }));
    } catch (err) {
      if (mine === run) {
        improving.value = false;
        error.value = errorMessage(err);
      }
    }
  }

  /** Switch the resume to the proposed draft and remember the original for Undo. */
  function applyChanges(): void {
    if (chosen.value) {
      previous.value = JSON.parse(JSON.stringify(resume.value));
      resume.value = proposed.value;
    }
    changes.value = [];
  }

  /** Drop the suggested changes and go back to the original resume. */
  function keepOriginal(): void {
    changes.value = [];
    previous.value = undefined;
  }

  /** Restore the resume as it was before the last apply. */
  function undo(): void {
    if (previous.value) {
      resume.value = previous.value;
      previous.value = undefined;
    }
  }

  /** Forget everything about the resume in the form, because another one is replacing it. */
  function reset(): void {
    run++;
    improving.value = empty.value = false;
    error.value = "";
    changes.value = [];
    previous.value = undefined;
  }

  onScopeDispose(() => { run++; });

  return { changes, improving, error, empty, reviewing, chosen, proposed, previous, improve, applyChanges, keepOriginal, undo, reset };
}

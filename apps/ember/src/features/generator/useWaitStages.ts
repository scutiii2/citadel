import { computed, onScopeDispose, ref, watch } from "vue";

export type Waiting = "reading" | "writing" | "improving";

/** How long one line of the story stays before the next one. */
const STAGE_SECONDS = 3;
const STAGES: Record<Waiting, string[]> = {
  reading: ["Opening the file", "Finding your details", "Sorting work and education", "Picking out skills", "Still working, long resumes take a while"],
  writing: ["Laying out the page", "Setting the headings", "Writing the files", "Still working"],
  improving: ["Reading your wording", "Rewriting bullet points", "Checking the facts", "Still working"],
};

/**
 * What to say while the server works, with the seconds passed so the user sees
 * it is alive. Empty while nothing is waited for.
 */
export function useWaitStages(waiting: () => Waiting | undefined) {
  const seconds = ref(0);
  let timer: ReturnType<typeof setInterval> | undefined;
  const stop = (): void => clearInterval(timer);

  watch(waiting, kind => {
    stop();
    seconds.value = 0;
    if (kind) timer = setInterval(() => seconds.value++, 1000);
  }, { immediate: true });
  onScopeDispose(stop);

  return computed(() => {
    const kind = waiting();
    if (!kind) return "";
    const stages = STAGES[kind];
    const stage = stages[Math.min(Math.floor(seconds.value / STAGE_SECONDS), stages.length - 1)]!;
    return seconds.value ? `${stage}… ${seconds.value}s` : `${stage}…`;
  });
}

// What the screen of a new chat says and offers.

export interface Starter {
  title: string;
  line: string;
  /** Put in the message box on a click, to be changed or sent. */
  prompt: string;
  /** Path of a 24px line icon. */
  icon: string;
}

export const STARTERS: readonly Starter[] = [
  {
    title: "Pick a movie",
    line: "Rate what you watched and find the next one.",
    prompt: "What should I watch next based on what I rated highly?",
    icon: "M4 4h16v16H4zM8 4v16M16 4v16M4 12h16",
  },
  {
    title: "Find a place",
    line: "Cafés, parks or a spot to work from.",
    prompt: "Find three quiet cafés near Ortigas and save them to Places.",
    icon: "M12 21s7-6.2 7-11a7 7 0 1 0-14 0c0 4.8 7 11 7 11zM12 7.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  },
  {
    title: "Save a note",
    line: "Capture an idea so Ember remembers it.",
    prompt: "Remember that I prefer window seats on flights.",
    icon: "M12 18V5M17.6 6.5A3 3 0 1 0 12 5a3 3 0 1 0-5.6 1.5 4 4 0 0 0-2.8 5.6 4 4 0 0 0 .6 6.9A4 4 0 0 0 12 20a4 4 0 0 0 7.8-1 4 4 0 0 0 .6-6.9 4 4 0 0 0-2.8-5.6",
  },
  {
    title: "Tailor a resume",
    line: "Match your resume to a job post.",
    prompt: "Rewrite my resume summary for a backend engineer role.",
    icon: "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h4",
  },
];

export function greetingFor(now: Date, name?: string): string {
  const hour = now.getHours();
  const part = hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening";
  return name ? `Good ${part}, ${name}` : `Good ${part}`;
}

/** "Today", "Yesterday", the weekday within a week, else the date. */
export function whenLabel(at: number, now: Date): string {
  const day = (d: Date): number => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const then = new Date(at);
  const days = Math.round((day(now) - day(then)) / 86_400_000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  return then.toLocaleDateString(undefined, days < 7 ? { weekday: "short" } : { month: "short", day: "numeric" });
}

import type { WatchTitle } from "../api/WatchedClient";

/** Runs one change of a title through the drawer's queue. `key` marks the busy button; `work` gets the
 * title as it is when its turn comes, so two quick changes do not send the same `updated_at`. */
export type Act = (key: string, work: (title: WatchTitle) => Promise<unknown>) => Promise<boolean>;

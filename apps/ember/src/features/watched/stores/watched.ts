import { defineStore } from "pinia";
import { ref, watch } from "vue";
import { ApiError } from "../../../api/http";
import { useAuthStore } from "../../../stores/auth";
import { errorMessage } from "../../../utils/errors";
import { watchedClient, type WatchTitle } from "../api/WatchedClient";

/** The account's watched titles: ratings, reviews, watch log, watchlist.
 * Everything is private: `forget()` and a change of account drop it, and a reply that
 * arrives after a newer request is ignored. Changes show only after the server answered.
 * A 409 reloads that title and sets `error` to the server's text. */
export const useWatchedStore = defineStore("watched", () => {
  const auth = useAuthStore();
  const status = ref<"idle" | "loading" | "ready" | "error">("idle");
  const error = ref("");
  const titles = ref<WatchTitle[]>([]);
  let loads = 0;
  let epoch = 0; // raised by forget(): a change that started before it must not write after it

  async function load(): Promise<void> {
    if (!auth.account) return;
    const run = ++loads;
    if (status.value !== "ready") status.value = "loading";
    try {
      const found = await watchedClient.list();
      if (run !== loads) return;
      titles.value = found;
      status.value = "ready";
      error.value = "";
    } catch (err) {
      if (run !== loads) return;
      error.value = errorMessage(err);
      status.value = status.value === "ready" ? "ready" : "error";
    }
  }

  /** Runs one change, then reloads, so the list only shows what the server confirmed. A stale save
   * (409) reloads too, keeps the server's text in `error` and answers undefined. Other errors go to
   * the caller. Nothing is written after `forget()`. */
  async function change<T>(work: () => Promise<T>): Promise<T | undefined> {
    const started = epoch;
    try {
      const result = await work();
      if (started !== epoch) return undefined;
      await load();
      return result;
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 409)) throw err;
      if (started !== epoch) return undefined;
      await load();
      error.value = err.message;
      return undefined;
    }
  }

  const add = (input: { media: "movie" | "series"; tmdb_id?: number; name?: string; year?: number; status?: string }) =>
    change(() => watchedClient.add(input as { media: "movie" | "series"; tmdb_id?: number; name?: string; year?: number; status?: "watchlist" | "watching" | "watched" | "dropped" }));

  const save = (id: string, changes: { updated_at: string; status?: string; rating?: number | null; review?: string }) =>
    change(() => watchedClient.save(id, changes));

  const deleteTitle = (id: string) =>
    change(() => watchedClient.delete(id).then(() => undefined));

  const rateEpisode = (id: string, season: number, episode: number, changes: { name?: string; rating?: number | null; review?: string }) =>
    change(() => watchedClient.rateEpisode(id, season, episode, changes));

  const deleteEpisode = (id: string, season: number, episode: number) =>
    change(() => watchedClient.deleteEpisode(id, season, episode).then(() => undefined));

  const logWatch = (id: string, entry: { date: string; season?: number; episode?: number; note?: string }) =>
    change(() => watchedClient.logWatch(id, entry));

  const deleteLog = (id: string, row_id: string) =>
    change(() => watchedClient.deleteLog(id, row_id).then(() => undefined));

  function forget(): void {
    epoch++;
    loads++;
    status.value = "idle";
    error.value = "";
    titles.value = [];
  }

  watch(() => auth.account?.id, forget, { flush: "sync" });

  return { status, error, titles, load, add, save, deleteTitle, rateEpisode, deleteEpisode, logWatch, deleteLog, forget };
});
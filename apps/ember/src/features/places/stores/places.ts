import { defineStore } from "pinia";
import { ref, watch } from "vue";
import { ApiError } from "../../../api/http";
import { useAuthStore } from "../../../stores/auth";
import { errorMessage } from "../../../utils/errors";
import { placesClient, type Place } from "../api/PlacesClient";

/** The account's saved places: ratings, visits and comments. Everything is private:
 * `forget()` and a change of account drop it, and a reply that arrives after a newer
 * request is ignored. Changes show only after the server answered. A stale save (409)
 * reloads and keeps the server's text in `error`. */
export const usePlacesStore = defineStore("places", () => {
  const auth = useAuthStore();
  const status = ref<"idle" | "loading" | "ready" | "error">("idle");
  const error = ref("");
  const places = ref<Place[]>([]);
  let loads = 0;
  let epoch = 0; // raised by forget(): a change that started before it must not write after it

  async function load(): Promise<void> {
    if (!auth.account) return;
    const run = ++loads;
    if (status.value !== "ready") status.value = "loading";
    try {
      const found = await placesClient.list();
      if (run !== loads) return;
      places.value = found;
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

  const add = (input: { name: string; category?: Place["category"]; tags?: string[]; address?: string; osm_ref?: string; lat: number; lon: number; status?: Place["status"] }) =>
    change(() => placesClient.add(input));

  const save = (id: string, changes: { updated_at: string; name?: string; category?: Place["category"]; tags?: string[]; address?: string; lat?: number; lon?: number; status?: Place["status"]; rating?: number | null }) =>
    change(() => placesClient.save(id, changes));

  const remove = (id: string) =>
    change(() => placesClient.delete(id).then(() => undefined));

  const addVisit = (id: string, entry: { date: string; note?: string }) =>
    change(() => placesClient.addVisit(id, entry));

  const deleteVisit = (id: string, visit_id: string) =>
    change(() => placesClient.deleteVisit(id, visit_id).then(() => undefined));

  function forget(): void {
    epoch++;
    loads++;
    status.value = "idle";
    error.value = "";
    places.value = [];
  }

  watch(() => auth.account?.id, forget, { flush: "sync" });

  return { status, error, places, load, add, save, remove, addVisit, deleteVisit, forget };
});

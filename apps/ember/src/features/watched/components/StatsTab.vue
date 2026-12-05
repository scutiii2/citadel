<script setup lang="ts">
import { StatTile } from "@citadel/ui";
import { computed, onMounted, ref } from "vue";
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import { errorMessage } from "../../../utils/errors";
import { watchedClient, type WatchStats } from "../api/WatchedClient";
import { starsText } from "../labels";

/** Counts, average stars, rating spread, top genres and watches per month. Every bar has its number as text. */
const stats = ref<WatchStats>();
const loadError = ref("");

async function load(): Promise<void> {
  stats.value = undefined;
  loadError.value = "";
  try { stats.value = await watchedClient.stats(); }
  catch (err) { loadError.value = errorMessage(err); }
}
onMounted(load);

const tiles = computed(() => {
  const s = stats.value;
  if (!s) return [];
  return [
    { label: "Titles", value: s.total },
    { label: "Movies", value: s.by_media.movie ?? 0 },
    { label: "Series", value: s.by_media.series ?? 0 },
    { label: "Watched", value: s.by_status.watched ?? 0 },
    { label: "Watching", value: s.by_status.watching ?? 0 },
    { label: "Watchlist", value: s.by_status.watchlist ?? 0 },
    { label: "Dropped", value: s.by_status.dropped ?? 0 },
    { label: "Average stars", value: s.average_rating === null ? null : Math.round(s.average_rating * 5) / 10 },
  ];
});

const charts = computed(() => {
  const s = stats.value;
  if (!s) return [];
  return [
    { title: "Rating spread", rows: Object.entries(s.ratings).map(([rating, count]) => ({ label: starsText(Number(rating)), count })).reverse() },
    { title: "Top genres", rows: s.genres.map((g) => ({ label: g.genre, count: g.count })) },
    { title: "Watches per month", rows: s.months.map((m) => ({ label: m.month, count: m.count })) },
  ].map((chart) => ({ ...chart, max: Math.max(1, ...chart.rows.map((row) => row.count)) }));
});
</script>

<template>
  <div class="w-panel">
    <StateMessage v-if="loadError" kind="error" @retry="load">Statistics unavailable: {{ loadError }}</StateMessage>
    <StateMessage v-else-if="!stats" kind="loading">Counting …</StateMessage>
    <StateMessage v-else-if="!stats.total" kind="empty">Add a title to see statistics.</StateMessage>
    <template v-else>
      <div class="tiles"><StatTile v-for="tile in tiles" :key="tile.label" :label="tile.label" :value="tile.value" /></div>
      <section v-for="chart in charts" :key="chart.title" class="w-section" :aria-label="chart.title">
        <h3 class="w-heading">{{ chart.title }}</h3>
        <p v-if="!chart.rows.length" class="w-muted">Nothing to show yet.</p>
        <ul v-else class="bars">
          <li v-for="row in chart.rows" :key="row.label">
            <span class="label">{{ row.label }}</span>
            <span class="track" aria-hidden="true"><span class="bar" :style="{ width: `${(row.count / chart.max) * 100}%` }" /></span>
            <span class="count">{{ row.count }}</span>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<style scoped>
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 12px; }
.bars { display: flex; flex-direction: column; gap: 6px; margin: 0; padding: 0; list-style: none; }
.bars li { display: grid; grid-template-columns: minmax(0, 9rem) minmax(0, 1fr) 3rem; align-items: center; gap: 10px; font-size: .85em; }
.label { overflow-wrap: anywhere; }
.track { height: 10px; background: var(--code-bg); border-radius: var(--radius-sm); }
.bar { display: block; height: 100%; background: var(--accent); border-radius: var(--radius-sm); }
.count { text-align: end; color: var(--muted); }
</style>

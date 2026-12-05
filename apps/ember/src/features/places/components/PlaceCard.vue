<script setup lang="ts">
import type { Place } from "../api/PlacesClient";
import { CATEGORY_LABEL, STATUS_LABEL, starsText } from "../labels";

defineProps<{ place: Place }>();
defineEmits<{ open: [] }>();
</script>

<template>
  <button type="button" class="place-card" @click="$emit('open')">
    <strong class="place-name">{{ place.name }}</strong>
    <span class="places-muted">{{ CATEGORY_LABEL[place.category] }} · {{ STATUS_LABEL[place.status] }}</span>
    <span class="places-muted">{{ starsText(place.rating) }}</span>
  </button>
</template>

<style scoped>
.place-card { display: flex; flex-direction: column; gap: 6px; width: 100%; height: 100%; min-width: 0; padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--surface); color: var(--text); font: inherit; text-align: start; cursor: pointer; }
.place-card:hover { border-color: var(--accent); }
.place-card:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.place-name { overflow-wrap: anywhere; }
</style>

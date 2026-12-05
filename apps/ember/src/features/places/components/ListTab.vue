<script setup lang="ts">
import StateMessage from "../../../components/ui/status/StateMessage.vue";
import type { Place } from "../api/PlacesClient";
import PlaceCard from "./PlaceCard.vue";

/** The filtered places as cards. `total` is the count before filtering. */
defineProps<{ places: Place[]; total: number }>();
defineEmits<{ open: [id: string]; clear: [] }>();
</script>

<template>
  <StateMessage v-if="!total" kind="empty">No places yet. Add a restaurant, cafe or other place you want to remember.</StateMessage>
  <StateMessage v-else-if="!places.length" kind="empty">
    No places match these filters.
    <template #action><button type="button" class="pill-btn ghost" @click="$emit('clear')">Clear filters</button></template>
  </StateMessage>
  <ul v-else class="places-grid" aria-label="Places">
    <li v-for="place in places" :key="place.id"><PlaceCard :place="place" @open="$emit('open', place.id)" /></li>
  </ul>
</template>

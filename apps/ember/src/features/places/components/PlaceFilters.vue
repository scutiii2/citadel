<script setup lang="ts">
import { computed } from "vue";
import SearchField from "../../../components/ui/lists/SearchField.vue";
import type { Place } from "../api/PlacesClient";
import type { Filters } from "../filters";
import { CATEGORY_LABEL, STATUS_LABEL } from "../labels";

const props = defineProps<{ places: Place[] }>();
const model = defineModel<Filters>({ required: true });
const tags = computed(() => [...new Set(props.places.flatMap((p) => p.tags))].sort());
</script>

<template>
  <div class="places-row" role="group" aria-label="Filters">
    <SearchField v-model="model.query" class="search" label="Filter your places" placeholder="Filter…" />
    <label class="places-field">Category
      <select v-model="model.category" data-test="category"><option value="">All</option><option v-for="(label, value) in CATEGORY_LABEL" :key="value" :value="value">{{ label }}</option></select>
    </label>
    <label class="places-field">Status
      <select v-model="model.status"><option value="">All</option><option v-for="(label, value) in STATUS_LABEL" :key="value" :value="value">{{ label }}</option></select>
    </label>
    <label class="places-field">Stars
      <select v-model.number="model.stars"><option :value="0">Any</option><option v-for="n in 5" :key="n" :value="n * 2">{{ n }} or more</option></select>
    </label>
    <label class="places-field">Tag
      <select v-model="model.tag"><option value="">All</option><option v-for="t in tags" :key="t" :value="t">{{ t }}</option></select>
    </label>
  </div>
</template>

<style scoped>
.search { flex: 1 1 12rem; }
</style>

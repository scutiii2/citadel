<script setup lang="ts">
import { ActionMessage, RecordDrawer } from "@citadel/ui";
import { computed, ref } from "vue";
import { errorMessage } from "../../../utils/errors";
import type { Place } from "../api/PlacesClient";
import type { Prefill } from "../filters";
import { CATEGORY_LABEL, STATUS_LABEL } from "../labels";
import { usePlacesStore } from "../stores/places";

/** A new place, empty or filled from a search hit or a dropped pin. The parent mounts it per use. */
const props = defineProps<{ prefill: Prefill }>();
const emit = defineEmits<{ close: []; added: [id: string] }>();
const store = usePlacesStore();

const name = ref(props.prefill.name ?? "");
const category = ref<Place["category"]>(props.prefill.category ?? "restaurant");
const lat = ref<number | "">(props.prefill.lat ?? "");
const lon = ref<number | "">(props.prefill.lon ?? "");
const address = ref(props.prefill.address ?? "");
const status = ref<Place["status"]>("want");
const busy = ref(false);
const error = ref("");
const within = (value: number | "", limit: number) => typeof value === "number" && Math.abs(value) <= limit;
const ready = computed(() => !!name.value.trim() && within(lat.value, 90) && within(lon.value, 180));

async function add(): Promise<void> {
  if (busy.value || !ready.value) return;
  busy.value = true;
  error.value = "";
  try {
    const added = await store.add({
      name: name.value.trim(), category: category.value, lat: Number(lat.value), lon: Number(lon.value),
      address: address.value.trim(), osm_ref: props.prefill.osm_ref ?? "", status: status.value,
    });
    if (added) emit("added", added.id);
    else error.value = store.error;
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <RecordDrawer :open="true" title="Add a place" :busy="busy" @close="emit('close')">
    <form class="places-panel" @submit.prevent="add">
      <label class="places-field">Name <input v-model="name" type="text" required maxlength="200" autofocus data-test="name" /></label>
      <label class="places-field">Category
        <select v-model="category"><option v-for="(label, value) in CATEGORY_LABEL" :key="value" :value="value">{{ label }}</option></select>
      </label>
      <label class="places-field">Status
        <select v-model="status"><option v-for="(label, value) in STATUS_LABEL" :key="value" :value="value">{{ label }}</option></select>
      </label>
      <div class="places-row">
        <label class="places-field">Latitude <input v-model.number="lat" type="number" step="any" min="-90" max="90" required data-test="lat" /></label>
        <label class="places-field">Longitude <input v-model.number="lon" type="number" step="any" min="-180" max="180" required data-test="lon" /></label>
      </div>
      <label class="places-field">Address (optional) <input v-model="address" type="text" maxlength="500" /></label>
      <ActionMessage v-if="error" kind="error" :text="error" />
      <div class="places-row places-end">
        <button type="submit" class="pill-btn primary" :aria-busy="busy" :disabled="busy || !ready">Add place</button>
      </div>
    </form>
  </RecordDrawer>
</template>

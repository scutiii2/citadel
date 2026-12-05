<script setup lang="ts">
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { Place } from "../api/PlacesClient";

/** The OpenStreetMap view: one pin per place, plus an optional dropped pin. Names go in as DOM text. */
const props = defineProps<{ places: Place[]; dropped?: { lat: number; lon: number } | null }>();
const emit = defineEmits<{ open: [id: string]; pick: [lat: number, lon: number] }>();

const host = ref<HTMLElement>();
let map: L.Map | undefined;
let pins: L.LayerGroup | undefined;
let observer: ResizeObserver | undefined;
const icon = (kind: string) => L.divIcon({ className: `place-pin ${kind}`, iconSize: [18, 18] });

function draw(): void {
  if (!pins) return;
  pins.clearLayers();
  for (const place of props.places) {
    const label = document.createElement("span");
    label.textContent = place.name;
    L.marker([place.lat, place.lon], { icon: icon(place.status), alt: place.name, title: place.name })
      .bindTooltip(label).on("click", () => emit("open", place.id)).addTo(pins);
  }
  if (props.dropped) L.marker([props.dropped.lat, props.dropped.lon], { icon: icon("dropped"), alt: "Dropped pin" }).addTo(pins);
}

function fit(): void {
  if (props.places.length) map?.fitBounds(L.latLngBounds(props.places.map((p) => [p.lat, p.lon])), { maxZoom: 15, padding: [24, 24] });
}

onMounted(() => {
  map = L.map(host.value!).setView([20, 0], 2);
  // The tile servers expect a Referer; send the origin only.
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: "© OpenStreetMap contributors", referrerPolicy: "strict-origin-when-cross-origin",
  }).addTo(map);
  pins = L.layerGroup().addTo(map);
  map.on("click", (event: L.LeafletMouseEvent) => {
    const at = event.latlng.wrap();
    emit("pick", at.lat, at.lng);
  });
  observer = new ResizeObserver(() => map?.invalidateSize());
  observer.observe(host.value!);
  draw();
  fit();
});
watch(() => [props.places, props.dropped], draw, { deep: true });
watch(() => props.places.length, (now, before) => { if (!before && now) fit(); });
defineExpose({ focus: (lat: number, lon: number) => map?.setView([lat, lon], 17) });
onBeforeUnmount(() => { observer?.disconnect(); map?.remove(); map = pins = undefined; });
</script>

<template><div ref="host" class="places-map" role="application" aria-label="Map of places" /></template>

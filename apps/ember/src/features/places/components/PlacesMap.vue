<script setup lang="ts">
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { Hit, Place } from "../api/PlacesClient";

/** The OpenStreetMap view: saved places, landmarks, the viewer and an optional dropped pin. Names go in as DOM text. */
type Point = { lat: number; lon: number };
const props = defineProps<{ places: Place[]; landmarks?: Hit[]; me?: Point | null; dropped?: Point | null }>();
const emit = defineEmits<{ open: [id: string]; landmark: [hit: Hit]; pick: [lat: number, lon: number] }>();

const host = ref<HTMLElement>();
let map: L.Map | undefined;
let pins: L.LayerGroup | undefined;
let observer: ResizeObserver | undefined;
/** Set once something asked for a view; saved places no longer move the map then. */
let aimed = false;
const icon = (kind: string) => L.divIcon({ className: `place-pin ${kind}`, iconSize: [18, 18] });

function pin(at: Point, kind: string, name: string, press?: () => void): void {
  const label = document.createElement("span");
  label.textContent = name;
  const marker = L.marker([at.lat, at.lon], { icon: icon(kind), alt: name, title: name }).bindTooltip(label).addTo(pins!);
  if (press) marker.on("click", press);
}

function draw(): void {
  if (!pins) return;
  pins.clearLayers();
  // A landmark whose saved place is on the map shows as that place only.
  const shown = new Set(props.places.map((place) => place.id));
  for (const hit of props.landmarks ?? []) if (!shown.has(hit.saved_id ?? "")) pin(hit, "landmark", hit.name, () => emit("landmark", hit));
  for (const place of props.places) pin(place, place.status, place.name, () => emit("open", place.id));
  if (props.me) pin(props.me, "me", "You are here");
  if (props.dropped) L.marker([props.dropped.lat, props.dropped.lon], { icon: icon("dropped"), alt: "Dropped pin" }).addTo(pins);
}

function fit(): void {
  if (!aimed && props.places.length) map?.fitBounds(L.latLngBounds(props.places.map((p) => [p.lat, p.lon])), { maxZoom: 15, padding: [24, 24] });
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
watch(() => [props.places, props.landmarks, props.me, props.dropped], draw, { deep: true });
watch(() => props.places.length, (now, before) => { if (!before && now) fit(); });
defineExpose({
  focus(lat: number, lon: number, zoom = 17): void {
    aimed = true;
    map?.setView([lat, lon], zoom);
  },
});
onBeforeUnmount(() => { observer?.disconnect(); map?.remove(); map = pins = undefined; });
</script>

<template><div ref="host" class="places-map" role="application" aria-label="Map of places" /></template>

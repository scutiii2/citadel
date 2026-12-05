<script setup lang="ts">
import { PageLayout, PanelHelp } from "@citadel/ui";
import "@citadel/ui/infoPage.css";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import SegmentedControl from "../../components/ui/forms/SegmentedControl.vue";
import StateMessage from "../../components/ui/status/StateMessage.vue";
import { useAuthStore } from "../../stores/auth";
import AddPlace from "./components/AddPlace.vue";
import ListTab from "./components/ListTab.vue";
import MapTab from "./components/MapTab.vue";
import PlaceDrawer from "./components/PlaceDrawer.vue";
import PlaceFilters from "./components/PlaceFilters.vue";
import { applyFilters, noFilters, type Prefill } from "./filters";
import { usePlacesStore } from "./stores/places";
import "./places.css";

/** Places the account saved, on a map and as a list. The tab lives in `?tab=`. */
const TABS = [{ value: "map", label: "Map" }, { value: "list", label: "List" }] as const;
type Tab = (typeof TABS)[number]["value"];

const route = useRoute();
const router = useRouter();
const store = usePlacesStore();
const auth = useAuthStore();
const tab = computed<Tab>(() => TABS.find((t) => t.value === route.query.tab)?.value ?? "map");
const select = (value: Tab) => void router.replace({ query: { ...route.query, tab: value } });

const filters = ref(noFilters());
const shown = computed(() => applyFilters(store.places, filters.value));
const openId = ref("");
const opened = computed(() => store.places.find((p) => p.id === openId.value));
/** Set while the Add drawer is open. */
const adding = ref<Prefill>();

function added(id: string): void {
  adding.value = undefined;
  openId.value = id;
}

watch(() => auth.account?.id, () => {
  filters.value = noFilters();
  openId.value = "";
  adding.value = undefined;
  void store.load();
}, { immediate: true });
onBeforeUnmount(() => store.forget());
</script>

<template>
  <PageLayout class="places info-content" title="Places" wide>
    <template #actions>
      <PanelHelp title="Places">Rate restaurants and other places, log visits and keep comments with photos. Only you see them. Map tiles and place searches go to OpenStreetMap.</PanelHelp>
      <button type="button" class="admin-icon accent" aria-label="Add place" title="Add place" data-test="add-place" @click="adding = {}">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
      </button>
    </template>
    <template #toolbar>
      <SegmentedControl :model-value="tab" :options="TABS" mode="tabs" id-prefix="places" aria-label="Places sections" @update:model-value="select" />
    </template>
    <div v-for="t in TABS" :id="`places-panel-${t.value}`" :key="t.value" role="tabpanel" :aria-labelledby="`places-tab-${t.value}`" :hidden="t.value !== tab">
      <!-- Keyed by account, so nothing private stays on screen after a change of account. -->
      <div v-if="t.value === tab" :key="auth.account?.id" class="places-panel">
        <PlaceFilters v-if="tab === 'list' && store.places.length" v-model="filters" :places="store.places" />
        <StateMessage v-if="store.status === 'idle' || store.status === 'loading'" kind="loading">Loading …</StateMessage>
        <StateMessage v-else-if="store.status === 'error'" kind="error" @retry="store.load()">Could not load your places: {{ store.error }}</StateMessage>
        <MapTab v-if="tab === 'map'" :places="shown" :saved="store.places" @open="openId = $event" @add="adding = $event">
          <!-- Below the OpenStreetMap search: finding a new place comes before narrowing the pins. -->
          <template #filters><PlaceFilters v-if="store.places.length" v-model="filters" :places="store.places" /></template>
        </MapTab>
        <ListTab v-else-if="store.status === 'ready'" :places="shown" :total="store.places.length" @open="openId = $event" @clear="filters = noFilters()" />
      </div>
    </div>
    <AddPlace v-if="adding" :prefill="adding" @close="adding = undefined" @added="added" />
    <PlaceDrawer v-if="opened" :key="opened.id" :place="opened" @close="openId = ''" />
  </PageLayout>
</template>

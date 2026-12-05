<script setup lang="ts">
import { PageLayout, PanelHelp } from "@citadel/ui";
import "@citadel/ui/infoPage.css";
import { computed, onBeforeUnmount, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import SegmentedControl from "../../components/ui/forms/SegmentedControl.vue";
import { useAuthStore } from "../../stores/auth";
import ForYouTab from "./components/ForYouTab.vue";
import LibraryTab from "./components/LibraryTab.vue";
import SharedTab from "./components/SharedTab.vue";
import StatsTab from "./components/StatsTab.vue";
import { useWatchedStore } from "./stores/watched";
import "./watched.css";

/** Movies and series the account watched. The tab lives in `?tab=`. */
const TABS = [
  { value: "library", label: "Library" },
  { value: "watchlist", label: "Watchlist" },
  { value: "foryou", label: "For you" },
  { value: "stats", label: "Stats" },
  { value: "shared", label: "Shared" },
] as const;
type Tab = (typeof TABS)[number]["value"];

const route = useRoute();
const router = useRouter();
const store = useWatchedStore();
const auth = useAuthStore();
const tab = computed<Tab>(() => TABS.find((t) => t.value === route.query.tab)?.value ?? "library");
const select = (value: Tab) => void router.replace({ query: { ...route.query, tab: value } });

watch(() => auth.account?.id, () => void store.load(), { immediate: true });
onBeforeUnmount(() => store.forget());
</script>

<template>
  <PageLayout class="watched info-content" title="Watched" wide>
    <template #actions>
      <PanelHelp title="Watched">Rate the movies and series you watched, keep a watchlist and find the next one. Only you see your record unless you share a list.</PanelHelp>
    </template>
    <template #toolbar>
      <SegmentedControl :model-value="tab" :options="TABS" mode="tabs" id-prefix="watched" aria-label="Watched sections" @update:model-value="select" />
    </template>
    <div v-for="t in TABS" :id="`watched-panel-${t.value}`" :key="t.value" role="tabpanel" :aria-labelledby="`watched-tab-${t.value}`" :hidden="t.value !== tab">
      <!-- Keyed by account, so nothing private stays on screen after a change of account. -->
      <template v-if="t.value === tab">
        <LibraryTab v-if="tab === 'library' || tab === 'watchlist'" :key="`${auth.account?.id}-${tab}`" :watchlist="tab === 'watchlist'" />
        <ForYouTab v-else-if="tab === 'foryou'" :key="auth.account?.id" />
        <StatsTab v-else-if="tab === 'stats'" :key="auth.account?.id" />
        <SharedTab v-else :key="auth.account?.id" />
      </template>
    </div>
  </PageLayout>
</template>

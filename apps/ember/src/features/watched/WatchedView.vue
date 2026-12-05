<script setup lang="ts">
import { ConfirmModal, PageLayout, PanelHelp } from "@citadel/ui";
import "@citadel/ui/infoPage.css";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from "vue-router";
import SegmentedControl from "../../components/ui/forms/SegmentedControl.vue";
import { useAuthStore } from "../../stores/auth";
import ForYouTab from "./components/ForYouTab.vue";
import LibraryTab from "./components/LibraryTab.vue";
import SharedTab from "./components/SharedTab.vue";
import StatsTab from "./components/StatsTab.vue";
import TitleDrawer from "./components/TitleDrawer.vue";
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
function select(value: Tab): void {
  if (value !== tab.value) void router.replace({ query: { ...route.query, tab: value } });
}
const inLibrary = computed(() => tab.value === "library" || tab.value === "watchlist");
const adding = ref(false);
const sharing = ref(false);
const openId = ref("");
const opened = computed(() => store.titles.find(title => title.id === openId.value));
const drawer = ref<InstanceType<typeof TitleDrawer>>();
const confirming = ref(false);
let opener: HTMLButtonElement | undefined;
let answerDiscard: ((discard: boolean) => void) | undefined;

function canChangeTitle(): boolean | Promise<boolean> {
  if (drawer.value?.busy || confirming.value) return false;
  if (!drawer.value?.dirty) return true;
  confirming.value = true;
  return new Promise(resolve => { answerDiscard = resolve; });
}

function finishDiscard(discard: boolean): void {
  confirming.value = false;
  answerDiscard?.(discard);
  answerDiscard = undefined;
}

async function openTitle(id: string, trigger?: HTMLButtonElement): Promise<void> {
  const account = auth.account?.id;
  const fromTab = tab.value;
  if (id === openId.value || !await canChangeTitle()) return;
  if (account !== auth.account?.id || fromTab !== tab.value) return;
  opener = trigger;
  openId.value = id;
}

async function closeTitle(): Promise<void> {
  openId.value = "";
  await nextTick();
  const target = opener?.isConnected ? opener : document.getElementById("watched-title-search");
  target?.focus({ preventScroll: true });
  opener = undefined;
}

function resetPanel(): void {
  openId.value = "";
  opener = undefined;
  adding.value = sharing.value = false;
  finishDiscard(false);
}

onBeforeRouteLeave(canChangeTitle);
onBeforeRouteUpdate((to, from) => to.query.tab === from.query.tab || canChangeTitle());
watch(tab, resetPanel);
watch(() => auth.account?.id, () => {
  resetPanel();
  void store.load();
}, { immediate: true });
watch(opened, (current, previous) => {
  if (!current && previous && openId.value === previous.id) void closeTitle();
});
onBeforeUnmount(() => {
  finishDiscard(false);
  store.forget();
});
</script>

<template>
  <div class="watched w-workspace" :class="{ 'w-has-detail': opened }">
    <PageLayout class="w-library info-content" title="Watched" wide>
      <template #actions>
        <PanelHelp title="Watched">Rate the movies and series you watched, keep a watchlist and find the next one. Only you see your record unless you share a list.</PanelHelp>
        <button v-if="tab === 'library'" type="button" class="pill-btn ghost" :disabled="!store.titles.length" @click="sharing = true">Share</button>
        <button v-if="inLibrary" type="button" class="pill-btn primary" data-test="add-title" @click="adding = true">Add title</button>
      </template>
      <template #toolbar>
        <SegmentedControl class="w-tabs" :model-value="tab" :options="TABS" mode="tabs" id-prefix="watched" aria-label="Watched sections" @update:model-value="select" />
      </template>
      <div v-for="t in TABS" :id="`watched-panel-${t.value}`" :key="t.value" role="tabpanel" :aria-labelledby="`watched-tab-${t.value}`" :hidden="t.value !== tab">
        <!-- Keyed by account, so nothing private stays on screen after a change of account. -->
        <template v-if="t.value === tab">
          <LibraryTab v-if="inLibrary" :key="`${auth.account?.id}-${tab}`" v-model:adding="adding" v-model:sharing="sharing"
            :watchlist="tab === 'watchlist'" :selected-id="openId" @open="openTitle" />
          <ForYouTab v-else-if="tab === 'foryou'" :key="auth.account?.id" />
          <StatsTab v-else-if="tab === 'stats'" :key="auth.account?.id" />
          <SharedTab v-else :key="auth.account?.id" />
        </template>
      </div>
    </PageLayout>
    <TitleDrawer v-if="opened" :key="`${auth.account?.id}-${opened.id}`" ref="drawer" :title="opened" @close="closeTitle" />
    <ConfirmModal :open="confirming" title="Discard changes?" message="Your changes will be lost." confirm-label="Discard changes"
      danger @confirm="finishDiscard(true)" @close="finishDiscard(false)" />
  </div>
</template>

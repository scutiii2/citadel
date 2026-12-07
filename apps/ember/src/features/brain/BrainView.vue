<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import { RouterView, useRoute, useRouter } from "vue-router";
import SegmentedControl from "../../components/ui/forms/SegmentedControl.vue";
import "@citadel/ui/infoPage.css";
import { brainClient } from "../notes/api/BrainClient";
import { skillsClient } from "../skills/api/SkillsClient";

const sections = [
  { value: "notes", label: "Notes" },
  { value: "skills", label: "Skills" },
] as const;
type Section = (typeof sections)[number]["value"];
const route = useRoute();
const router = useRouter();
const active = computed<Section>(() => route.name === "skills" ? "skills" : "notes");
const inactive = computed<Section>(() => active.value === "notes" ? "skills" : "notes");
const control = ref<HTMLElement>();
// Tab counts. The open section reports its own live number; the other keeps the one fetched here.
const counts = reactive<Partial<Record<Section, number>>>({});
const tabs = computed(() => sections.map(section => ({ ...section, count: counts[section.value] })));
onMounted(() => {
  // A count is a hint: without it the tab simply shows its name.
  Promise.resolve(brainClient.summary()).then(summary => { counts.notes ??= summary?.files; }).catch(() => {});
  Promise.resolve(skillsClient.list()).then(list => { counts.skills ??= list?.length; }).catch(() => {});
});

async function selectSection(name: Section): Promise<void> {
  if (name === active.value) return;
  const restoreFocus = control.value?.contains(document.activeElement);
  if (await router.push({ name })) return;
  await nextTick();
  if (restoreFocus) control.value?.querySelector<HTMLElement>('[aria-selected="true"]')?.focus();
}
</script>

<template>
  <div class="brain">
    <header ref="control" class="brain-header page-column page-column-wide">
      <h2 class="sr-only">Brain</h2>
      <SegmentedControl
        :model-value="active" :options="tabs" mode="tabs" id-prefix="brain" aria-label="Brain sections"
        @update:model-value="selectSection"
      />
      <div id="brain-actions" class="brain-actions" />
    </header>
    <div :id="'brain-panel-' + inactive" role="tabpanel" :aria-labelledby="'brain-tab-' + inactive" hidden />
    <RouterView v-slot="{ Component }">
      <component :is="Component" in-brain @count="counts[active] = $event" />
    </RouterView>
  </div>
</template>

<style scoped>
.brain-header { border-bottom: 0; padding-bottom: 0; }
.brain { display: flex; flex: 1; flex-direction: column; min-width: 0; min-height: 0; }
@media (max-width: 767px) {
  /* Search takes its own line; the filter pills scroll sideways with Reset pinned at the end. */
  .brain-header { flex-wrap: wrap; }
  .brain-header .brain-actions { display: contents; }
  .brain-header :deep(.segmented-control) { flex: 1; }
  .brain-header :deep(.search-field) { order: 1; flex: 1 0 100%; }
  .brain :deep(.brain-filters) { flex: none; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }
  .brain :deep(.brain-filters > *) { flex: none; }
  .brain :deep(.brain-filters .filter-reset) { position: sticky; inset-inline-end: 0; background: var(--bg); }
}
</style>

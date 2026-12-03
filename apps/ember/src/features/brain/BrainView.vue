<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { RouterView, useRoute, useRouter } from "vue-router";
import SegmentedControl from "../../components/ui/forms/SegmentedControl.vue";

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
        :model-value="active" :options="sections" mode="tabs" id-prefix="brain" aria-label="Brain sections"
        @update:model-value="selectSection"
      />
      <div id="brain-actions" class="brain-actions" />
    </header>
    <div :id="'brain-panel-' + inactive" role="tabpanel" :aria-labelledby="'brain-tab-' + inactive" hidden />
    <RouterView v-slot="{ Component }">
      <component :is="Component" in-brain />
    </RouterView>
  </div>
</template>

<style scoped>
.brain { display: flex; flex: 1; flex-direction: column; min-width: 0; min-height: 0; }
.brain-header { display: flex; flex-shrink: 0; align-items: center; gap: 12px; padding-block: 16px 12px; border-bottom: 1px solid var(--border); }
.brain-header :deep(.segmented-control) { flex: none; }
.brain-actions { display: flex; flex: 1; min-width: 0; align-items: center; justify-content: flex-end; gap: 8px; }
.brain-header :deep(button[role="tab"]) { min-width: 44px; min-height: 36px; }
@media (max-width: 767px) {
  .brain-header { gap: 6px; padding: 12px; }
  .brain-actions { gap: 4px; }
  .brain-actions :deep(.admin-icon) { flex: 0 0 44px; min-height: 44px; }
  .brain-actions :deep(.search-field) { flex: 1 1 280px; padding-inline: 6px; }
}
@media (max-width: 420px) {
  .brain-actions :deep(.search-field svg) { display: none; }
}
@media (max-width: 767px), (pointer: coarse) {
  .brain-header :deep(button[role="tab"]) { min-height: 44px; }
}
</style>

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
    <div ref="control" class="sections page-column page-column-wide">
      <SegmentedControl
        :model-value="active" :options="sections" mode="tabs" id-prefix="brain" aria-label="Brain sections"
        @update:model-value="selectSection"
      />
    </div>
    <div :id="'brain-panel-' + inactive" role="tabpanel" :aria-labelledby="'brain-tab-' + inactive" hidden />
    <RouterView v-slot="{ Component }">
      <component :is="Component" in-brain />
    </RouterView>
  </div>
</template>

<style scoped>
.brain { display: flex; flex: 1; flex-direction: column; min-width: 0; min-height: 0; }
.sections { flex-shrink: 0; padding-block: 16px 0; }
.sections :deep(button[role="tab"]) { min-width: 44px; min-height: 36px; }
@media (max-width: 767px) { .sections { padding: 12px 12px 0; } }
@media (max-width: 767px), (pointer: coarse) {
  .sections :deep(button[role="tab"]) { min-height: 44px; }
}
</style>

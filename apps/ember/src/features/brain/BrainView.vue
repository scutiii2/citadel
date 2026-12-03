<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { RouterView, useRoute, useRouter } from "vue-router";
import SegmentedControl from "../../components/ui/forms/SegmentedControl.vue";
import "@citadel/ui/infoPage.css";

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
</style>

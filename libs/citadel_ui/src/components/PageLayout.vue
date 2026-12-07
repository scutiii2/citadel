<script setup lang="ts">
import { inject, type Ref } from "vue";
import ActionsScope from "./ActionsScope.vue";
// Shared component copies: apply future fixes in both ember_web and ember_admin.
defineProps<{
  title: string;
  description?: string;
  wide?: boolean;
  /** Keep workspace panels in the view height so their own lists can scroll. */
  fill?: boolean;
}>();
/** An app may provide `pageBack`: a function that returns to where the page was opened from. Shown as a back arrow in portrait. */
const back = inject<Ref<(() => void) | null> | null>("pageBack", null);
const goBack = (): void => back?.value?.();
</script>

<template>
  <section class="page info-page" :class="{ 'page-layout-fill': fill }">
    <div class="page-column" :class="{ 'page-column-wide': wide }">
      <header class="page-head">
        <button v-if="back" type="button" class="page-back" aria-label="Back" @click="goBack">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5M11 6l-6 6 6 6" /></svg>
        </button>
        <div class="page-head-copy">
          <h2 class="page-title">{{ title }}</h2>
          <p v-if="description" class="page-description">{{ description }}</p>
        </div>
        <div v-if="$slots.actions" class="page-actions"><ActionsScope><slot name="actions" /></ActionsScope></div>
      </header>
      <div v-if="$slots.toolbar" class="page-toolbar"><slot name="toolbar" /></div>
      <slot />
    </div>
  </section>
</template>

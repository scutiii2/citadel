<script setup lang="ts">
import { RouterLink, RouterView } from "vue-router";
</script>

<template>
  <RouterView v-slot="{ Component }">
    <component :is="Component">
      <template #sections>
        <nav class="section-links" aria-label="Brain sections">
          <RouterLink :to="{ name: 'notes' }" class="chip">Notes</RouterLink>
          <RouterLink :to="{ name: 'skills' }" class="chip">Skills</RouterLink>
        </nav>
      </template>
    </component>
  </RouterView>
</template>

<style scoped>
.section-links { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.section-links a { display: inline-flex; align-items: center; justify-content: center; text-decoration: none; }
.section-links a.router-link-exact-active {
  border-color: var(--accent);
  background: color-mix(in srgb, var(--accent) 10%, var(--bg));
  color: var(--accent);
}
@media (max-width: 767px), (pointer: coarse) {
  .section-links a { min-height: 44px; }
}
</style>

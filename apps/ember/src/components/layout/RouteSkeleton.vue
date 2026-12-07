<script setup lang="ts">
// Shown in place of a page whose code is still loading. Full-page screens (login, connect, legal) show nothing.
import { computed } from "vue";
import { useRoute } from "vue-router";
import { PageSkeleton } from "@citadel/ui";

const route = useRoute();
const bare = computed(() => Boolean(route.meta.guestOnly || route.meta.connect || route.meta.legal));
</script>

<template>
  <PageSkeleton v-if="!bare" />
</template>

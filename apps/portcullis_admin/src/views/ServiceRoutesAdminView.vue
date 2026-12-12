<script setup lang="ts">
import { PageLayout } from "@citadel/ui";
import ServiceRoutesPanel from "../components/admin/ServiceRoutesPanel.vue";
</script>

<template>
  <PageLayout class="admin-panel" title="Service routes" wide>
    <ServiceRoutesPanel />
  </PageLayout>
</template>

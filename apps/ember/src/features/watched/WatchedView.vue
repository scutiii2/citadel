<script setup lang="ts">
import { onBeforeUnmount, watch } from "vue";
import { useAuthStore } from "../../stores/auth";
import LibraryTab from "./components/LibraryTab.vue";
import { useWatchedStore } from "./stores/watched";
import "./watched.css";

const store = useWatchedStore();
const auth = useAuthStore();
watch(() => auth.account?.id, () => void store.load(), { immediate: true });
onBeforeUnmount(() => store.forget());
</script>

<template>
  <LibraryTab v-if="auth.account" :key="auth.account.id" />
</template>

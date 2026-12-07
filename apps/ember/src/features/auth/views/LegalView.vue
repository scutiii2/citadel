<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import AuthCard from "../../../components/auth/AuthCard.vue";

// One page for privacy, cookies, terms and help. The text is not written yet: this is the place the links go to.
const TITLES: Record<string, string> = { privacy: "Privacy policy", cookies: "Cookie policy", terms: "Terms", help: "Help" };
const route = useRoute();
const router = useRouter();
const title = computed(() => TITLES[String(route.name)] ?? "Help");
</script>

<template>
  <AuthCard :title="title" subtitle="This page has not been written yet.">
    <form @submit.prevent="router.back()">
      <button class="primary">Back</button>
    </form>
  </AuthCard>
</template>

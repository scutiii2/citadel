<script setup lang="ts">
import { computed } from "vue";
import { linkify } from "../linkify";

const props = defineProps<{ text: string }>();
const parts = computed(() => linkify(props.text));
</script>

<template>
  <p class="comment-text"><template v-for="(part, index) in parts" :key="index"><a v-if="part.href" :href="part.href" target="_blank" rel="noopener noreferrer">{{ part.text }}</a><template v-else>{{ part.text }}</template></template></p>
</template>

<style scoped>
.comment-text { white-space: pre-wrap; overflow-wrap: anywhere; margin: 0; }
</style>
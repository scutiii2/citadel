<script setup lang="ts">
import { ToggleSwitch } from "@citadel/ui";
import type { ResumeChange } from "./useResumeImprove";

defineProps<{ changes: ResumeChange[]; chosen: number }>();
</script>

<template>
  <div class="review">
    <p class="review-head">
      <strong>Suggested changes</strong>
      <small class="gen-hint">{{ chosen }} of {{ changes.length }} on</small>
    </p>
    <ul class="gen-box review-list">
      <li v-for="item in changes" :key="item.id" :class="{ off: !item.use }">
        <ToggleSwitch small :checked="item.use" @change="item.use = !item.use">{{ item.where }}</ToggleSwitch>
        <p class="before"><span>Before</span> {{ item.before }}</p>
        <p class="after"><span>After</span> {{ item.after }}</p>
      </li>
    </ul>
    <small class="gen-hint">AI can be wrong. Check that every line is still true.</small>
  </div>
</template>

<style scoped>
.review { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.review-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; margin: 0; }
.review-list { display: grid; align-content: start; gap: 8px; height: 368px; margin: 0; padding: 8px; overflow-y: auto; list-style: none; scrollbar-width: thin; }
.review-list li { display: grid; gap: 8px; padding: 8px 16px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); }
.review-list p { margin: 0; overflow-wrap: anywhere; }
.review-list span { display: block; color: var(--muted); font-size: 12px; }
.before { color: var(--muted); }
.review-list li.off .after { color: var(--muted); }
.review-list li.off .before { color: var(--text); }
@container (min-width: 800px) {
  .review-list { height: calc(100dvh - 304px); min-height: 256px; }
}
</style>

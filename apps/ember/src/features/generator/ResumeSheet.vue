<script setup lang="ts">
import { computed } from "vue";
import type { ResumeData } from "../../components/resume/resumeData";

/** The small paper in the resume's value box: bars that fill as the resume does. */
const props = defineProps<{ resume: ResumeData; idle: boolean; writing: boolean }>();

const kept = (values: string[]): string[] => values.map(value => value.trim()).filter(Boolean);
const joined = (values: string[]): string => kept(values).join(", ");

const contact = computed(() => kept([props.resume.email, props.resume.phone, props.resume.location]).join(" · "));
const sections = computed(() => [
  { title: "Summary", lines: kept([props.resume.summary]) },
  { title: "Experience", lines: kept(props.resume.experience.map(job => joined([job.title, job.company]))) },
  { title: "Education", lines: kept(props.resume.education.map(school => joined([school.degree, school.school]))) },
  { title: "Skills", lines: kept([kept(props.resume.skills).join(" · ")]) },
]);
</script>

<template>
  <div class="sheet" :class="{ idle, writing }" aria-hidden="true">
    <div class="bars">
      <i class="title" :class="{ on: resume.name }" />
      <i :class="{ on: contact }" />
      <template v-for="item in sections" :key="item.title">
        <i class="head" :class="{ on: item.lines.length }" /><i :class="{ on: item.lines.length }" /><i class="short" :class="{ on: item.lines.length }" />
      </template>
    </div>
  </div>
</template>

<style scoped>
/* A sheet of paper stays white in both themes. */
.sheet { position: relative; width: 80px; height: 112px; overflow: hidden; border-radius: var(--radius-md); background: #fff; color: #111; text-align: left; forced-color-adjust: none; }
.bars { display: grid; align-content: start; gap: 4px; padding: 8px; }
.bars i { height: 2px; border-radius: var(--radius-full); background: #ddd; }
.bars i.title { width: 70%; height: 8px; }
.bars i.head { width: 40%; height: 4px; }
.bars i.short { width: 60%; }
.bars i.on { background: #555; }
.bars i.head.on, .bars i.title.on { background: var(--accent); }
.sheet.idle .bars i { animation: sheet-wave 1600ms ease-in-out infinite; }
.sheet.writing .bars i { background: var(--accent); transform-origin: left; animation: sheet-write 450ms ease-out infinite; }
.sheet.writing::after { content: ""; position: absolute; inset: 0 0 auto; height: 8px; background: color-mix(in srgb, var(--accent) 40%, transparent); animation: sheet-scan 450ms linear infinite alternate; }
.bars i:nth-child(3n + 2) { animation-delay: 80ms; }
.bars i:nth-child(3n) { animation-delay: 160ms; }
@keyframes sheet-wave { 50% { opacity: .3; } }
@keyframes sheet-write { from { transform: scaleX(0); } }
@keyframes sheet-scan { to { top: calc(100% - 8px); } }
</style>

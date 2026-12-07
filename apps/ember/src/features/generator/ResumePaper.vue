<script setup lang="ts">
/** The resume as the generator lays it out, drawn from the form. Keep in step with Armory's `ats_resume.py`. */
import { computed } from "vue";
import type { ResumeData } from "../../components/resume/resumeData";

const props = defineProps<{ resume: ResumeData }>();

const kept = (values: string[]): string[] => values.map(value => value.trim()).filter(Boolean);
const line = (...parts: string[]): string => kept(parts).join("  |  ");

const entries = computed(() => [
  {
    title: "Experience",
    items: props.resume.experience.map(job => ({ head: job.title, dates: kept([job.start, job.end]).join(" - "), sub: kept([job.company, job.location]).join(", "), bullets: kept(job.bullets) })),
  },
  {
    title: "Education",
    items: props.resume.education.map(school => ({ head: school.degree || school.school, dates: kept([school.start, school.end]).join(" - "), sub: kept([school.degree ? school.school : "", school.location]).join(", "), bullets: kept([school.details]) })),
  },
]);
</script>

<template>
  <div class="sheet">
    <article class="page">
      <header>
        <h1>{{ resume.name || "Your name" }}</h1>
        <p class="meta">{{ line(resume.email, resume.phone, resume.location) || "Email | phone | location" }}</p>
        <p v-if="kept(resume.links).length" class="meta">{{ line(...resume.links) }}</p>
      </header>
      <template v-if="resume.summary"><h2>Summary</h2><p>{{ resume.summary }}</p></template>
      <template v-for="section in entries" :key="section.title">
        <template v-if="section.items.length">
          <h2>{{ section.title }}</h2>
          <section v-for="(item, i) in section.items" :key="i">
            <h3><span>{{ item.head }}</span><span class="dates">{{ item.dates }}</span></h3>
            <p class="sub">{{ item.sub }}</p>
            <ul><li v-for="(bullet, j) in item.bullets" :key="j">{{ bullet }}</li></ul>
          </section>
        </template>
      </template>
      <template v-if="kept(resume.skills).length"><h2>Skills</h2><p>{{ kept(resume.skills).join(", ") }}</p></template>
      <template v-if="kept(resume.certifications).length">
        <h2>Certifications</h2>
        <ul><li v-for="(item, i) in kept(resume.certifications)" :key="i">{{ item }}</li></ul>
      </template>
      <template v-if="resume.projects.length">
        <h2>Projects</h2>
        <section v-for="(project, i) in resume.projects" :key="i">
          <h3><span>{{ project.name }}</span></h3>
          <p class="sub">{{ project.description }}</p>
          <ul><li v-for="(bullet, j) in kept(project.bullets)" :key="j">{{ bullet }}</li></ul>
        </section>
      </template>
    </article>
  </div>
</template>

<style scoped>
.sheet { container-type: inline-size; }
/* A4 in points: 1em is the 10.5pt body, so the page keeps its proportions at any width. Paper stays white in both themes. */
.page { min-height: calc(100cqw * 842 / 595); padding: calc(100cqw * 48 / 595) calc(100cqw * 54 / 595); border-radius: var(--radius-sm); background: #fff; color: #1a1a1a; font: calc(100cqw * 10.5 / 595) / 1.35 Calibri, Carlito, Arial, sans-serif; overflow-wrap: anywhere; forced-color-adjust: none; }
p, ul, h1, h2, h3 { margin: 0; }
header { padding-bottom: .6em; border-bottom: .16em solid #b4480f; }
h1 { color: #b4480f; font-size: 2.2em; line-height: 1.15; }
.meta { color: #4a4a4a; font-size: .92em; white-space: pre-wrap; }
h2 { margin: 1.1em 0 .45em; padding-bottom: .15em; border-bottom: 1px solid #ebcdbb; color: #b4480f; font-size: 1.05em; letter-spacing: .08em; text-transform: uppercase; }
section + section { margin-top: .7em; }
h3 { display: flex; justify-content: space-between; gap: 1em; font-size: 1.05em; }
.dates { color: #4a4a4a; font-size: .9em; font-weight: 400; white-space: nowrap; }
.sub { color: #4a4a4a; font-style: italic; }
ul { padding-left: 1.2em; list-style: disc; }
li { margin-top: .15em; }
</style>

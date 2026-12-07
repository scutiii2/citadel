<script lang="ts">
export type ResumeSection = "contact" | "experience" | "education" | "more";
</script>

<script setup lang="ts">
/** The shared resume form for the whole resume data shape, used by the Generator drawer and the Jobs
 * conversion drawer. Repeating entries are rows inside this form, never nested modals. No checkboxes. */
import { MAX, emptyJob, emptyProject, emptySchool, type ResumeData } from "./resumeData";

const resume = defineModel<ResumeData>({ required: true });
/** Show only this part, for a drawer that walks the form in layers. Without it the whole form shows. */
defineProps<{ section?: ResumeSection }>();

/** The list fields hold one entry per line. A blank line stays while typing and is dropped when sent. */
const lines = (event: Event): string[] => {
  const text = (event.target as HTMLTextAreaElement).value;
  return text ? text.split("\n") : [];
};
const filled = (list: string[]): number => list.filter(item => item.trim()).length;

function move<T>(list: T[], index: number, step: -1 | 1): void {
  const target = index + step;
  if (target < 0 || target >= list.length) return;
  const [entry] = list.splice(index, 1);
  list.splice(target, 0, entry!);
}
</script>

<template>
  <div class="resume-form" :class="{ sectioned: section }">
    <fieldset v-if="!section || section === 'contact'" class="resume-section">
      <legend>Details</legend>
      <div class="r-fields r-contact">
        <label class="r-field r-contact-wide">Full name
          <input v-model="resume.name" type="text" required :maxlength="MAX.name" autocomplete="name" />
        </label>
        <div class="r-pair r-contact-wide">
          <label class="r-field">Email
            <input v-model="resume.email" type="email" :maxlength="MAX.contact" autocomplete="email" />
          </label>
          <label class="r-field">Phone
            <input v-model="resume.phone" type="tel" :maxlength="MAX.contact" autocomplete="tel" />
          </label>
        </div>
        <label class="r-field">Location
          <input v-model="resume.location" type="text" :maxlength="MAX.contact" />
        </label>
        <label class="r-field">Links, one per line ({{ filled(resume.links) }}/{{ MAX.links }})
          <textarea :value="resume.links.join('\n')" @input="resume.links = lines($event)" rows="2" :maxlength="MAX.links * (MAX.link + 1)" placeholder="linkedin.com/in/you" spellcheck="false"></textarea>
        </label>
        <label class="r-field r-contact-wide">Summary
          <textarea v-model="resume.summary" rows="3" :maxlength="MAX.summary"></textarea>
        </label>
      </div>
    </fieldset>

    <fieldset v-if="!section || section === 'experience'" class="resume-section">
      <legend><span>Experience</span> <span class="r-count">{{ resume.experience.length }}/{{ MAX.experience }}</span></legend>
      <div class="r-fields">
        <div v-for="(job, index) in resume.experience" :key="index" class="r-entry">
          <div class="r-entry-head">
            <strong>Experience {{ index + 1 }}</strong>
            <span class="r-entry-tools">
              <button type="button" class="admin-icon" :aria-label="`Move experience ${index + 1} up`" :disabled="index === 0" @click="move(resume.experience, index, -1)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6" /></svg>
              </button>
              <button type="button" class="admin-icon" :aria-label="`Move experience ${index + 1} down`" :disabled="index === resume.experience.length - 1" @click="move(resume.experience, index, 1)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14m-6-6 6 6 6-6" /></svg>
              </button>
              <button type="button" class="admin-icon" :aria-label="`Remove experience ${index + 1}`" @click="resume.experience.splice(index, 1)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2m-9 0v14h10V6" /></svg>
              </button>
            </span>
          </div>
          <div class="r-pair">
            <label class="r-field">Job title
              <input v-model="job.title" type="text" :maxlength="MAX.name" />
            </label>
            <label class="r-field">Company
              <input v-model="job.company" type="text" :maxlength="MAX.name" />
            </label>
          </div>
          <label class="r-field">Location
            <input v-model="job.location" type="text" :maxlength="MAX.contact" />
          </label>
          <div class="r-pair">
            <label class="r-field">Start
              <input v-model="job.start" type="text" :maxlength="MAX.date" placeholder="Jan 2021" />
            </label>
            <label class="r-field">End
              <input v-model="job.end" type="text" :maxlength="MAX.date" placeholder="Present" />
            </label>
          </div>
          <label class="r-field">Achievements, one per line ({{ filled(job.bullets) }}/{{ MAX.bullets }})
            <textarea :value="job.bullets.join('\n')" @input="job.bullets = lines($event)" rows="3" :maxlength="MAX.bullets * (MAX.bullet + 1)"></textarea>
          </label>
        </div>
        <button type="button" class="add-entry pill-btn" :disabled="resume.experience.length >= MAX.experience" @click="resume.experience.push(emptyJob())">Add experience</button>
      </div>
    </fieldset>

    <fieldset v-if="!section || section === 'education'" class="resume-section">
      <legend><span>Education</span> <span class="r-count">{{ resume.education.length }}/{{ MAX.education }}</span></legend>
      <div class="r-fields">
        <div v-for="(school, index) in resume.education" :key="index" class="r-entry">
          <div class="r-entry-head">
            <strong>Education {{ index + 1 }}</strong>
            <span class="r-entry-tools">
              <button type="button" class="admin-icon" :aria-label="`Move education ${index + 1} up`" :disabled="index === 0" @click="move(resume.education, index, -1)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6" /></svg>
              </button>
              <button type="button" class="admin-icon" :aria-label="`Move education ${index + 1} down`" :disabled="index === resume.education.length - 1" @click="move(resume.education, index, 1)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14m-6-6 6 6 6-6" /></svg>
              </button>
              <button type="button" class="admin-icon" :aria-label="`Remove education ${index + 1}`" @click="resume.education.splice(index, 1)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2m-9 0v14h10V6" /></svg>
              </button>
            </span>
          </div>
          <label class="r-field">School
            <input v-model="school.school" type="text" :maxlength="MAX.name" />
          </label>
          <label class="r-field">Degree
            <input v-model="school.degree" type="text" :maxlength="MAX.name" />
          </label>
          <label class="r-field">Location
            <input v-model="school.location" type="text" :maxlength="MAX.contact" />
          </label>
          <div class="r-pair">
            <label class="r-field">Start
              <input v-model="school.start" type="text" :maxlength="MAX.date" />
            </label>
            <label class="r-field">End
              <input v-model="school.end" type="text" :maxlength="MAX.date" />
            </label>
          </div>
          <label class="r-field">Details
            <textarea v-model="school.details" rows="2" :maxlength="MAX.bullet"></textarea>
          </label>
        </div>
        <button type="button" class="add-entry pill-btn" :disabled="resume.education.length >= MAX.education" @click="resume.education.push(emptySchool())">Add education</button>
      </div>
    </fieldset>

    <div v-if="!section || section === 'more'" class="resume-section">
      <div class="r-fields r-additional">
      <fieldset class="resume-section">
        <legend>Skills <span class="r-count">{{ filled(resume.skills) }}/{{ MAX.skills }}</span></legend>
        <label class="r-field">One per line, up to {{ MAX.skills }}
          <textarea :value="resume.skills.join('\n')" @input="resume.skills = lines($event)" rows="3" :maxlength="MAX.skills * (MAX.skill + 1)" placeholder="Python&#10;SQL"></textarea>
        </label>
      </fieldset>

      <fieldset class="resume-section">
        <legend>Certifications <span class="r-count">{{ filled(resume.certifications) }}/{{ MAX.certifications }}</span></legend>
        <label class="r-field">One per line, up to {{ MAX.certifications }}
          <textarea :value="resume.certifications.join('\n')" @input="resume.certifications = lines($event)" rows="2" :maxlength="MAX.certifications * (MAX.certification + 1)"></textarea>
        </label>
      </fieldset>

      <fieldset class="resume-section">
        <legend>Projects <span class="r-count">{{ resume.projects.length }}/{{ MAX.projects }}</span></legend>
        <div v-for="(project, index) in resume.projects" :key="index" class="r-entry">
          <div class="r-entry-head">
            <strong>Project {{ index + 1 }}</strong>
            <span class="r-entry-tools">
              <button type="button" class="admin-icon" :aria-label="`Move project ${index + 1} up`" :disabled="index === 0" @click="move(resume.projects, index, -1)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6" /></svg>
              </button>
              <button type="button" class="admin-icon" :aria-label="`Move project ${index + 1} down`" :disabled="index === resume.projects.length - 1" @click="move(resume.projects, index, 1)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14m-6-6 6 6 6-6" /></svg>
              </button>
              <button type="button" class="admin-icon" :aria-label="`Remove project ${index + 1}`" @click="resume.projects.splice(index, 1)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2m-9 0v14h10V6" /></svg>
              </button>
            </span>
          </div>
          <label class="r-field">Name
            <input v-model="project.name" type="text" :maxlength="MAX.name" />
          </label>
          <label class="r-field">Description
            <textarea v-model="project.description" rows="2" :maxlength="MAX.bullet"></textarea>
          </label>
          <label class="r-field">Highlights, one per line ({{ filled(project.bullets) }}/{{ MAX.bullets }})
            <textarea :value="project.bullets.join('\n')" @input="project.bullets = lines($event)" rows="2" :maxlength="MAX.bullets * (MAX.bullet + 1)"></textarea>
          </label>
        </div>
            <button type="button" class="add-entry pill-btn" :disabled="resume.projects.length >= MAX.projects" @click="resume.projects.push(emptyProject())">Add project</button>
      </fieldset>
      </div>
    </div>
  </div>
</template>

<style scoped>
.resume-form { display: grid; gap: 18px; min-width: 0; }
.resume-section, .r-fields { display: grid; gap: 10px; min-width: 0; margin: 0; padding: 0; border: 0; }
.r-additional { gap: 18px; }
.resume-section legend { padding: 0; font-size: .92rem; font-weight: 650; }
.r-contact-wide { grid-column: 1 / -1; }
.r-count { margin-inline-start: 6px; color: var(--muted); font-size: .78rem; font-weight: 400; }
.r-field { display: grid; align-content: start; gap: 6px; min-width: 0; font-size: .85rem; }
.r-field input, .r-field textarea { width: 100%; min-width: 0; min-height: 44px; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); font: inherit; }
.r-field textarea { resize: vertical; overflow-y: auto; scrollbar-gutter: stable; }
.r-pair { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr)); gap: 10px; }
.r-entry { display: grid; gap: 10px; min-width: 0; padding: 12px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--surface); }
.r-entry-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 44px; }
.r-entry-head strong { font-size: .85rem; }
.r-entry-tools { display: flex; gap: 2px; }
.r-entry-tools .admin-icon { width: 36px; height: 36px; }
.add-entry { justify-self: start; min-height: 44px; }
@media (max-width: 767px) {
  .r-field input, .r-field textarea { font-size: max(1em, 16px); }
}
/* One layer at a time: the step bar names it, so the legend is for screen readers. */
.sectioned > fieldset > legend { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.sectioned .r-contact { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.sectioned .r-contact textarea { padding-block: 4px; resize: none; }
.sectioned .r-field { gap: 4px; font-size: 12px; }
/* Beats the info page's `input { font: inherit }`, which would shrink the text to the label's size. */
.resume-form.sectioned .r-field input, .resume-form.sectioned .r-field textarea { font-size: 16px; }
.sectioned .admin-icon { display: inline-grid; place-items: center; width: 32px; height: 32px; padding: 0; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--bg); color: var(--text); }
.sectioned .admin-icon:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
.sectioned .admin-icon:disabled { opacity: .4; }
.sectioned .admin-icon svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
</style>

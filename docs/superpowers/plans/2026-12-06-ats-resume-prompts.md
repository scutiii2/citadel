# ATS resume: subagent prompts

Run prompts 1, 2, 3 and 4 at the same time. They edit different folders. Run prompt 5 after all four have reported.

| Prompt | Plan tasks | Edits |
|---|---|---|
| 1 Armory | 1, 2 | `apps/armory/` |
| 2 Stronghold and Legion | 3, 4 | `apps/stronghold/`, `apps/legion/agents/resume-writer.json` (and its README line) |
| 3 Portcullis | 5 | `apps/portcullis/` |
| 4 Ember | 6, 7 | `apps/ember/`, `libs/citadel_ui/` only if a shared component is missing |
| 5 Integration | 8 and cross-checks | fixes, READMEs, the one commit |

## Prompt 1: Armory

```text
You build the Armory side of the "ATS resume" feature (a DOCX and PDF resume generator inside the
Generator capability) in D:\User\Documents\Programming\Applications\Citadel.

Read first, completely:
- AGENTS.md in that folder
- .agents/skills/armory-capability-scaffold/SKILL.md and .agents/skills/armory-tool-conventions/SKILL.md
- docs/superpowers/specs/2026-12-06-ats-resume-design.md
- docs/superpowers/plans/2026-12-06-ats-resume.md (Global Constraints, then Tasks 1 and 2)
- apps/armory/src/capabilities/generator/ (README, contract, domain, tool, help.json) and
  apps/armory/src/capabilities/server_manager/domain.py lines 90 to 120 (how a download is offered)

Do Tasks 1 and 2 in that order. The plan code has not been run: if it is wrong (python-docx style
names, reportlab bullets, pypdf), fix it, keep the behaviour of the spec, and report the difference.
Add the new dependencies to apps/armory/pyproject.toml and run `uv lock` there.

Edit only apps/armory/. Other agents are editing apps/stronghold/, apps/legion/, apps/portcullis/
and apps/ember/ in the same checkout at the same time. Do not touch their files.

Rules: work in the current checkout and branch. No commit, no branch, no worktree, no subagents.
Run no baseline tests. Run only the test command at the end of each task, once. If a run takes more
than about 2 minutes, stop and report. Never read .env files or secrets folders.

Report: files changed, test commands with results, every difference from the plan, and the exact
tool signature and result fields of tool_gen_atsResume (Ember depends on them).
```

## Prompt 2: Stronghold and Legion

```text
You build the Stronghold and Legion side of the "ATS resume" feature (an ATS check of an uploaded
resume, and a model-backed conversion of resume text into structured data) in
D:\User\Documents\Programming\Applications\Citadel.

Read first, completely:
- AGENTS.md in that folder
- docs/superpowers/specs/2026-12-06-ats-resume-design.md
- docs/superpowers/plans/2026-12-06-ats-resume.md (Global Constraints, then Tasks 3 and 4)
- apps/stronghold/src/jobs/ (the Jobs feature built earlier; routes.py, store.py, classifier.py)
- apps/stronghold/src/triage/questions.py (the titles method: how an internal agent is called),
  apps/stronghold/src/tickets/classifier.py (usage check and record),
  apps/legion/agents/title-writer.json and apps/legion/agents/README.md

Do Tasks 3 and 4 in that order. The plan code has not been run: if it is wrong, fix it, keep the
behaviour of the spec, and report the difference. The ResumeData limits are the spec's table; keep
the Pydantic copy in apps/stronghold/src/jobs/resume_schema.py equal to the Armory one (another agent
writes that one; use the same field names and limits from the spec).

Edit only apps/stronghold/ and apps/legion/agents/ (the new agent file and, if it lists agents, the
README). Other agents are editing apps/armory/, apps/portcullis/ and apps/ember/ in the same checkout
at the same time. Do not touch their files.

Rules: work in the current checkout and branch. No commit, no branch, no worktree, no subagents.
Run no baseline tests. Run only the test command at the end of each task, once. If a run takes more
than about 2 minutes, stop and report. Never read .env files or secrets folders. Never call a model
yourself: the agent is only defined, not run.

Report: files changed, test commands with results, every difference from the plan, the final route
list with request and response shapes (including the profile's new `ats` field and
POST /jobs/resume/structure), and the port you gave the resume-writer agent.
```

## Prompt 3: Portcullis

```text
You add one pass-through route to Portcullis for the "ATS resume" feature in
D:\User\Documents\Programming\Applications\Citadel.

Read first, completely:
- AGENTS.md in that folder
- docs/superpowers/specs/2026-12-06-ats-resume-design.md (Structuring section)
- docs/superpowers/plans/2026-12-06-ats-resume.md (Global Constraints, then Task 5)
- apps/portcullis/src/routes/jobs.py and apps/portcullis/tests/test_jobs_routes.py

Do Task 5 only: POST /api/jobs/resume/structure, permission chat.use, passed to Stronghold's
/jobs/resume/structure. Use a fake Stronghold forwarder in the test, like the existing ones.

Edit only apps/portcullis/. Other agents are editing apps/armory/, apps/stronghold/, apps/legion/
and apps/ember/ in the same checkout at the same time. Do not touch their files.

Rules: work in the current checkout and branch. No commit, no branch, no worktree, no subagents.
Run no baseline tests. Run only the test command of Task 5, once. If a run takes more than about
2 minutes, stop and report. Never read .env files or secrets folders.

Report: files changed, the test command and result, every difference from the plan.
```

## Prompt 4: Ember

```text
You build the Ember side of the "ATS resume" feature in D:\User\Documents\Programming\Applications\Citadel:
a shared resume form, an "ATS resume" tool on the Generator page, and an ATS check with a
"Make ATS-friendly" conversion on the Jobs page.

Read first, completely:
- AGENTS.md in that folder and apps/ember/AGENTS.md
- .agents/skills/ember-frontend-design/SKILL.md and the skills it names (ember-design-system,
  ember-shared-components, ember-page-layouts; global mobile-ui and ux-checks)
- docs/superpowers/specs/2026-12-06-ats-resume-design.md (all of it)
- docs/superpowers/plans/2026-12-06-ats-resume.md (Global Constraints, then Tasks 6 and 7)
- apps/ember/src/features/generator/ (GeneratorView.vue, PickerDrawer.vue, tests) and
  apps/ember/src/features/jobs/ (the Jobs page, ResumeDrawer.vue, SearchesDrawer.vue, the store)

Do Tasks 6 and 7 in that order. The server routes and the Armory tool are being written by other
agents: build against the shapes in the spec and the plan, and use fakes in tests. The Armory tool is
tool_gen_atsResume(resume, format, font) and returns filename, format, size, download_markers, text
and message; the Stronghold route is POST /api/jobs/resume/structure answering {resume, truncated};
the profile gets an `ats` field.

IMPORTANT, from the last Ember feature: its first version shipped drawers that were empty stubs, and
the tests did not notice. Every button, field and state the spec lists must exist and work against the
fake client, and each needs a test that clicks it or fills it and checks the call or the text. Do not
write a placeholder drawer, a "TODO", or a button with no handler. In your report, list each spec item
and the test that proves it.

Edit only apps/ember/ (and libs/citadel_ui/ only if a shared component you need is missing; then
export it from src/index.ts). Other agents are editing apps/armory/, apps/stronghold/, apps/legion/
and apps/portcullis/ in the same checkout at the same time. Do not touch their files.

Rules: work in the current checkout and branch. No commit, no branch, no worktree, no subagents.
Run no baseline tests. Run only the commands the tasks name, once each. If a run takes more than about
2 minutes, stop and report. Never read .env files or secrets folders. No reduced-motion code. Never
call fetch directly. Dialogs open on their primary button; delete or replace confirms focus Cancel.
architecture.test.ts already fails on a pdfMerger import before this work: report it, do not fix it.

Report: files changed, commands and results, every difference from the plan, the spec-item to test
table, and the list of fields and routes the UI assumes.
```

## Prompt 5: Integration (run after 1 to 4 have reported)

```text
You integrate the "ATS resume" feature in D:\User\Documents\Programming\Applications\Citadel after
four agents built its parts at the same time.

Read first: AGENTS.md in that folder, docs/superpowers/specs/2026-12-06-ats-resume-design.md,
docs/superpowers/plans/2026-12-06-ats-resume.md (Global Constraints, then Task 8).

Do these, in order:
1. Compare across the parts, and fix each mismatch on the side that departs from the spec:
   - the ResumeData fields and limits in apps/armory/src/capabilities/generator/utils/ats_resume.py,
     apps/stronghold/src/jobs/resume_schema.py and apps/ember/src/components/resume/resumeData.ts;
   - the tool_gen_atsResume arguments and result fields (Armory) against what Ember sends and reads;
   - POST /jobs/resume/structure and the profile `ats` field (Stronghold) against Portcullis
     (apps/portcullis/src/routes/jobs.py) and Ember (apps/ember/src/features/jobs/api/JobsClient.ts);
   - the resume-writer agent file: unique port, valid against the agent config test.
2. Check that no stub is left: search apps/ember/src/features/jobs and features/generator for empty
   drawers, handlers that do nothing, and TODO text. Every control in the spec's Ember section must
   exist.
3. Do Task 8: README text, then only the test commands it lists, once each, then the one local commit.
   No push, no publish.

Rules: work in the current checkout and branch. No branch, no worktree, no subagents, no baseline or
full-suite runs. If a run takes more than about 2 minutes, stop and report. Never read .env files or
secrets folders.

Report: mismatches found and fixed, test commands with results, what was not run (Docker builds,
full suites, any real model call, any real resume), and the commit id.
```

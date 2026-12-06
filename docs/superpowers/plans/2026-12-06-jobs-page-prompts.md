# Jobs page: subagent prompts

Run prompts 1, 2, 3 and 4 at the same time. They edit different folders. Run prompt 5 after all four have reported.

| Prompt | Plan tasks | Edits |
|---|---|---|
| 1 Stronghold | 1, 2, 3, 4 | `apps/stronghold/` |
| 2 Portcullis | 5 | `apps/portcullis/` |
| 3 Stronghold Admin | 6 | `apps/stronghold_admin/` |
| 4 Ember | 7 | `apps/ember/`, `libs/citadel_ui/` only if a shared component is missing |
| 5 Integration | 8 and cross-checks | fixes, READMEs, the one commit |

Tasks 1 to 4 stay in one prompt: they share `apps/stronghold/src/jobs/` and `api.py`, and each builds on the one before.

## Prompt 1: Stronghold

```text
You build the Stronghold side of the "Jobs" feature (Philippine job search from a resume, labelled by
employment type) in D:\User\Documents\Programming\Applications\Citadel.

Read first, completely:
- AGENTS.md in that folder
- docs/superpowers/specs/2026-12-06-jobs-page-design.md
- docs/superpowers/plans/2026-12-06-jobs-page.md (Global Constraints, then Tasks 1, 2, 3 and 4)

Do Tasks 1, 2, 3 and 4 in that order. The existing Watched feature (apps/stronghold/src/watch/,
src/api.py wiring, src/schema/catalog.py, tests/test_watch_*.py) is the pattern to copy. The plan
code has not been run: if it is wrong, fix it, keep the behaviour of the spec, and report the
difference. In Task 2 skip Step 5 (the real JSearch call): no key is available to you; say so.
Tasks 3 and 4 leave some code to you on purpose (store, routes): write it fully, with the tests the
plan lists.

Edit only apps/stronghold/. Other agents are editing apps/portcullis/, apps/stronghold_admin/ and
apps/ember/ in the same checkout at the same time. Do not touch their files.

Rules: work in the current checkout and branch. No commit, no branch, no worktree, no subagents.
Run no baseline tests. Run only the test command at the end of each task, once. If a run takes more
than about 2 minutes, stop and report. Never read .env files or secrets folders.

Report: files changed, test commands with their results, every difference from the plan, and the
final Stronghold route list with request and response shapes (Portcullis, Admin and Ember depend on
them). Name any field whose name or type differs from the spec.
```

## Prompt 2: Portcullis

```text
You build the Portcullis pass-through for the "Jobs" feature in
D:\User\Documents\Programming\Applications\Citadel.

Read first, completely:
- AGENTS.md in that folder
- docs/superpowers/specs/2026-12-06-jobs-page-design.md (Routes section)
- docs/superpowers/plans/2026-12-06-jobs-page.md (Global Constraints, then Task 5)

Do Task 5 only. apps/portcullis/src/routes/watch.py, apps/portcullis/src/routes/
stronghold_watch_settings.py and the Watched route test are the pattern to copy. The Stronghold
routes are being written by another agent: build against the route table in the spec and use a fake
Stronghold forwarder in tests. Write the full test code for the cases Task 5 lists.

Edit only apps/portcullis/. Other agents are editing apps/stronghold/, apps/stronghold_admin/ and
apps/ember/ in the same checkout at the same time. Do not touch their files.

Rules: work in the current checkout and branch. No commit, no branch, no worktree, no subagents.
Run no baseline tests. Run only the test command of Task 5, once. If a run takes more than about
2 minutes, stop and report. Never read .env files or secrets folders.

Report: files changed, the test command and result, every difference from the plan, and which
account-purge file you changed.
```

## Prompt 3: Stronghold Admin

```text
You build the Stronghold Admin settings page for the "Jobs" feature in
D:\User\Documents\Programming\Applications\Citadel.

Read first, completely:
- AGENTS.md in that folder
- .agents/skills/ember-frontend-design/SKILL.md and the skills it names for admin apps
  (ember-admin-ui first)
- docs/superpowers/specs/2026-12-06-jobs-page-design.md (JSearch, Quota, Routes and Admin sections)
- docs/superpowers/plans/2026-12-06-jobs-page.md (Global Constraints, then Task 6)

Do Task 6 only. apps/stronghold_admin/src/views/WatchSettingsView.vue, api/WatchSettingsClient.ts
and their tests are the pattern to copy. The routes are served by Portcullis at
/api/admin/stronghold-jobs-settings (GET, PUT) and /api/admin/stronghold-jobs-settings/test (POST).
Shapes: GET answers {key_set: boolean, limit: number, used: number}; PUT takes {key?: string,
limit?: number}; POST test answers {ok: boolean, count?: number, error?: string}. The API key is
write-only: never show it, never prefill it. Other agents are building the server side now; use fake
clients in tests.

Edit only apps/stronghold_admin/. Other agents are editing apps/stronghold/, apps/portcullis/ and
apps/ember/ in the same checkout at the same time. Do not touch their files.

Rules: work in the current checkout and branch. No commit, no branch, no worktree, no subagents.
Run no baseline tests. Run only the test command of Task 6, once. If a run takes more than about
2 minutes, stop and report. Never read .env files or secrets folders. No reduced-motion code.

Report: files changed, the test command and result, every difference from the plan.
```

## Prompt 4: Ember

```text
You build the Ember "Jobs" page in D:\User\Documents\Programming\Applications\Citadel.

Read first, completely:
- AGENTS.md in that folder and apps/ember/AGENTS.md
- .agents/skills/ember-frontend-design/SKILL.md and the skills it names (ember-design-system,
  ember-shared-components, ember-page-layouts; global mobile-ui and ux-checks)
- docs/superpowers/specs/2026-12-06-jobs-page-design.md (all of it)
- docs/superpowers/plans/2026-12-06-jobs-page.md (Global Constraints, then Task 7)

Do Task 7 only. apps/ember/src/features/watched/ (view, store, client, drawers, tests) is the
pattern to copy. The server routes are being written by other agents: build the client against the
route table in the spec (Ember calls /api/jobs/... through apiRequest) and use a fake client in
tests. Listing, search, profile and summary field names are the ones in the spec's Data section.
Skip Step 7 of Task 7 if the dev server cannot serve /api/jobs; say so.

Edit only apps/ember/, and libs/citadel_ui/ only if a shared component you need is missing (then
export it from src/index.ts). Other agents are editing apps/stronghold/, apps/portcullis/ and
apps/stronghold_admin/ in the same checkout at the same time. Do not touch their files.

Rules: work in the current checkout and branch. No commit, no branch, no worktree, no subagents.
Run no baseline tests. Run only the commands of Task 7 Step 6, once each. If a run takes more than
about 2 minutes, stop and report. Never read .env files or secrets folders. No reduced-motion code.
Dialogs open on their primary button; delete confirms focus Cancel. Never call fetch directly.

Report: files changed, commands and results, every difference from the plan, and the list of
Stronghold fields and routes the page assumes (so the integration agent can compare them).
```

## Prompt 5: Integration (run after 1 to 4 have reported)

```text
You integrate the "Jobs" feature in D:\User\Documents\Programming\Applications\Citadel after four
agents built its parts at the same time.

Read first: AGENTS.md in that folder, docs/superpowers/specs/2026-12-06-jobs-page-design.md,
docs/superpowers/plans/2026-12-06-jobs-page.md (Global Constraints, then Task 8).

Do these, in order:
1. Compare the real Stronghold routes (apps/stronghold/src/jobs/routes.py) with the Portcullis
   pass-through (apps/portcullis/src/routes/jobs.py, stronghold_jobs_settings.py), the Admin client
   (apps/stronghold_admin/src/api/JobsSettingsClient.ts) and the Ember client
   (apps/ember/src/features/jobs/api/JobsClient.ts): paths, methods, field names, status codes.
   Fix each mismatch in the side that departs from the spec. Report each one.
2. Check that api.py in Stronghold starts the refresh loop and cancels it on shutdown, and that the
   purge route is wired in both Stronghold's catalog and Portcullis' account-data purge.
3. Do Task 8: README text, then the test commands it lists (only the new and changed test files,
   once each), then the one local commit. No push.

Rules: work in the current checkout and branch. No branch, no worktree, no subagents, no baseline
or full-suite runs. If a run takes more than about 2 minutes, stop and report. Never read .env files
or secrets folders.

Report: mismatches found and fixed, test commands with results, what was not run (Docker builds,
full suites, any real JSearch call), and the commit id.
```

# Places page: subagent prompts

Run prompts 1, 2 and 3 at the same time. They edit different files. Run prompt 4 after all three have reported.

| Prompt | Plan tasks | Edits |
|---|---|---|
| 1 Stronghold | 1, 2, 3 | `apps/stronghold/`, `apps/legion/agents/ember.json` |
| 2 Portcullis | 4 | `apps/portcullis/` |
| 3 Ember | 5, 6 | `apps/ember/`, `libs/citadel_ui/` if a shared component is missing, `pnpm-lock.yaml` |
| 4 Integration | 7 and cross-checks | fixes only |

## Prompt 1: Stronghold

```text
You build the Stronghold side of the "Places" feature (rating places on a map) in
D:\User\Documents\Programming\Applications\Citadel.

Read first, completely:
- AGENTS.md in that folder
- docs/superpowers/specs/2026-12-05-places-page-design.md
- docs/superpowers/plans/2026-12-05-places-page.md (Global Constraints, then Tasks 1, 2 and 3)

Do Tasks 1, 2 and 3 in that order. The existing Watched feature (apps/stronghold/src/watch/,
src/mcp_tools/watch_tools.py and their tests) is the pattern to copy. The plan code has not been
run: if it is wrong, fix it, keep the behaviour of the spec, and report the difference.

Edit only apps/stronghold/ and apps/legion/agents/ember.json. Other agents are editing
apps/portcullis/ and apps/ember/ in the same checkout at the same time. Do not touch their files.

Rules: work in the current checkout and branch. No commit, no branch, no worktree, no subagents.
Run no baseline tests. Run only the test command at the end of each task, once. If a run takes more
than about 2 minutes, stop and report. Never read .env files or secrets folders.

Report: files changed, test commands with their results, every difference from the plan, and the
final route list with response shapes (Portcullis and Ember depend on them).
```

## Prompt 2: Portcullis

```text
You build the Portcullis passthrough for the "Places" feature in
D:\User\Documents\Programming\Applications\Citadel.

Read first, completely:
- AGENTS.md in that folder
- docs/superpowers/specs/2026-12-05-places-page-design.md
- docs/superpowers/plans/2026-12-05-places-page.md (Global Constraints, then Task 4)

Do Task 4 only. apps/portcullis/src/routes/watch.py and apps/portcullis/tests/test_watch.py are the
pattern to copy. The Stronghold routes are being written by another agent: build against the route
table in the plan and use a fake upstream in tests. Write the full test code for the cases Task 4
lists.

Edit only apps/portcullis/. Other agents are editing apps/stronghold/ and apps/ember/ in the same
checkout at the same time. Do not touch their files.

Rules: work in the current checkout and branch. No commit, no branch, no worktree, no subagents.
Run no baseline tests. Run only the test command of Task 4, once. If a run takes more than about
2 minutes, stop and report. Never read .env files or secrets folders.

Report: files changed, the test result, and every difference from the plan.
```

## Prompt 3: Ember

```text
You build the Ember page for the "Places" feature (rating places on a map) in
D:\User\Documents\Programming\Applications\Citadel.

Read first, completely:
- AGENTS.md in that folder and apps/ember/AGENTS.md
- .agents/skills/ember-frontend-design/SKILL.md and the skills it points to, plus the ux-checks and
  mobile-ui skills
- docs/superpowers/specs/2026-12-05-places-page-design.md
- docs/superpowers/plans/2026-12-05-places-page.md (Global Constraints, Tasks 5 and 6, and the
  Interfaces of Tasks 1 and 2 for data shapes)

Do Task 5, then Task 6. apps/ember/src/features/watched/ is the pattern to copy. The server routes
are being written by other agents: build against the spec and the plan, and mock the client in tests.
A search hit is {name, address, lat, lon, osm_ref, category, saved_id}. A place is the stored fields
of the spec without key and owner. Comment and photo changes answer the comment. The plan code has
not been run: if it is wrong, fix it, keep the behaviour of the spec, and report the difference.

Never render user or OpenStreetMap text as HTML, including Leaflet tooltips and popups.

Edit only apps/ember/, the root pnpm-lock.yaml (by adding leaflet with pnpm), and libs/citadel_ui/
only when a needed shared component does not exist. Other agents are editing apps/stronghold/ and
apps/portcullis/ in the same checkout at the same time. Do not touch their files.

Rules: work in the current checkout and branch. Use pnpm, never npm. No commit, no branch, no
worktree, no subagents. Run no baseline tests. Run only the test commands of Tasks 5 and 6, once.
If a run takes more than about 2 minutes, stop and report. Do not build the installer, publish or
deploy. Leave existing untracked files in apps/ember/ alone.

Report: files changed, test and type-check results, every difference from the plan, and what you
could not check in a browser.
```

## Prompt 4: Integration (after 1, 2 and 3)

```text
Three agents built the "Places" feature in D:\User\Documents\Programming\Applications\Citadel:
Stronghold, Portcullis and Ember. Nothing is committed. Check that the parts fit and finish.

Read first: AGENTS.md in that folder, docs/superpowers/specs/2026-12-05-places-page-design.md and
docs/superpowers/plans/2026-12-05-places-page.md.

1. Compare, in the uncommitted code, every Ember client call (apps/ember/src/features/places/api/)
   with the Portcullis route (apps/portcullis/src/routes/places.py) and the Stronghold route
   (apps/stronghold/src/places/routes.py): method, path, query names, body fields, response shape.
   Fix mismatches at the side that differs from the spec.
2. Check the spec section by section and list anything missing. Fix small gaps.
3. Check that no user or OpenStreetMap text can reach HTML, and that only the owner can read a photo.
4. Run only the tests that cover your own fixes, once.
5. If a local stack is already running, look at /places in a browser at desktop and 375 px, light and
   dark. If none is running, say so. Do not start Docker.
6. Commit only the Places files (leave unrelated working-tree changes), message
   "feat(places): rate places on a map in Ember", ending with your tool's usual co-author line.
   No push, no installer build, no publish.

Report: mismatches found and fixed, test results, what was not checked (OpenStreetMap tiles and
external links in the Windows app, a saved server override of ember.json).
```

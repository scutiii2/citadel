# Jobs: finding jobs in the Philippines from your resume in Ember

Date: 2026-12-06. Status: design approved in chat, spec awaiting review.

## Goal

Each account stores its resume and a skills profile, saves job searches, and gets a list of Philippine jobs from a job aggregator. Every job is labelled full-time, part-time, contract, freelance, internship or unknown, and scored against the profile. Saved searches refresh on their own, and new jobs show as alerts in Ember.

## Decisions taken in chat

- Country: Philippines (`ph`).
- Source: one aggregator API, JSearch on RapidAPI (Google-for-Jobs based, so it also carries listings that originate on LinkedIn and other boards). No LinkedIn scraping, no login-walled pages.
- Auto refresh with alerts.

## Placement

Resume, profile, searches and job state are per-account data, so Stronghold owns them (`src/jobs/`), calls JSearch, and serves the page's routes. This is the same shape as Watched with TMDB. Armory is not involved: it has no per-account data and may not depend on Stronghold, so it could not know the saved searches.

Path: Ember, then Portcullis `/api/jobs/...` (permission `chat.use`), then Stronghold `src/jobs/`, then Treasury.

Classification of unclear jobs goes through Legion's Triage Assistant, the same path as ticket triage (`src/triage`, `src/tickets/classifier.py`). Stronghold makes no direct model call.

Differences from the first chat plan, and why:

| Chat plan | This spec | Reason |
|---|---|---|
| Armory `jobs` capability and `JobWatcher` | Stronghold background loop | Searches belong to accounts; Armory cannot read them |
| Email alert | In-app alert (new count, "New" marker) | Stronghold has no mail path; Portcullis owns mail. Email is listed under Not in v1 |
| Legion agent extracts profile from resume | Resume text stored; skills suggested from a built-in vocabulary; user edits the list | Triage answers choices, not free text; a vocabulary needs no model and cannot invent skills |
| Legion agent scores match | Skill overlap score computed in code | Deterministic, free, testable |

## Data

### `job_profile`, key `<owner uid>`

| Field | Content |
|---|---|
| `owner` | account uid, never from a request body |
| `resume_name` | file name, up to 200 characters, or empty |
| `resume_text` | extracted text, up to 30,000 characters |
| `skills` | list of up to 100 strings, each up to 60 characters, lower-cased on save |
| `updated_at` | timestamp |

### `job_searches`, key `<owner uid>:<search id>`

| Field | Content |
|---|---|
| `id` | 32 hex characters |
| `name` | up to 80 characters |
| `query` | up to 200 characters, for example `python developer` |
| `remote` | `true`, `false` or empty (any) |
| `types` | subset of `FULLTIME`, `PARTTIME`, `CONTRACTOR`, `INTERN`; empty means any |
| `interval_hours` | 6, 12 or 24 |
| `enabled` | boolean |
| `last_run`, `last_error`, `last_new` | when it last ran, the last error text or empty, number of new jobs it found |
| `created_at`, `updated_at` | timestamps |

Limit: 5 searches per account. Country is fixed to the account-wide setting `ph` in v1 (see Settings).

### `job_listings`, key `<owner uid>:<job id>`

`job id` is the first 32 hex characters of SHA-1 over `title|company|location`, each lower-cased with runs of whitespace collapsed. The same job returned by two searches or two refreshes is one document.

| Field | Content |
|---|---|
| `id`, `owner`, `search_ids` | the id, the uid, searches that returned it |
| `title`, `company`, `location`, `url`, `publisher` | plain text; `url` must be `http` or `https` |
| `posted_at` | ISO time or empty |
| `description` | up to 4,000 characters |
| `salary` | text such as `PHP 30,000 - 45,000` or empty |
| `remote` | boolean |
| `employment` | `full_time`, `part_time`, `contract`, `freelance`, `internship`, `unknown` |
| `employment_by` | `rule`, `triage` or `manual` |
| `match` | integer 0 to 100, or empty when the profile has no skills |
| `state` | `new`, `seen`, `saved`, `applied`, `hidden` |
| `first_seen`, `updated_at` | timestamps |

Rules:

- A job that already exists keeps its `state`, `employment` when `employment_by` is `manual` or `triage`, and `first_seen`. Refresh only updates `search_ids`, `match` and fields the source changed.
- A new job starts as `new`. Opening its drawer sets `seen`.
- Limit 1,000 listings per account. Over the limit, the oldest `hidden`, then `seen` rows are deleted. `saved` and `applied` are never pruned.
- A save sends the `updated_at` it read. A stale save is refused with 409.

All three collections go in `src/schema/catalog.py` with the purge route `DELETE /jobs/accounts/{uid}`. Portcullis calls it when it deletes an account's data.

## Classification

Order, first match wins:

1. The title names one of: freelance (`freelance`, `project-based`, `per project`, `gig`, `independent contractor`), part-time, contract (`contract`, `b2b`, `fixed-term`, `temporary`), internship (`intern`, `internship`, `ojt`), full-time (`full-time`, `permanent`, `regular employment|position|staff`). The first family in that order wins.
2. The source types are exactly `{CONTRACTOR}` gives `contract`.
3. The source gives exactly one other type: `FULLTIME` gives `full_time`, `PARTTIME` gives `part_time`, `INTERN` gives `internship`.
4. The first 2,000 characters of the description name exactly one family. A post that lists several (for example full-time, part-time and freelance together) says nothing and stays `unknown`.
5. Otherwise `unknown`.

Measured on 10 real JSearch jobs for `country=ph` (2026-12-06): the source types were empty on all 10 and about half the posts never state a type, so many jobs stay `unknown` by design.

`unknown` jobs are classified by Triage as a `choice` question over the five labels, with the job text fenced as data. At most 20 jobs per request to `POST /jobs/classify`, run with the signed-in account's identity. The background refresh has no account token and does not call Triage. If Triage is unavailable, low-confidence or uncertain, the job stays `unknown`; the code never guesses. A user can set the label by hand (`employment_by` = `manual`).

## Match score

`match = min(100, round(100 * hits / min(len(skills), 8)))`, where `hits` is the number of profile skills found as whole words in the job title and description, case-insensitive. A profile with no skills gives no score.

Skill suggestions: when a resume is saved, the response lists terms from a bundled vocabulary (`src/jobs/vocabulary.py`) that appear in the resume text. The page shows them as chips the user accepts or removes.

## JSearch

- Host fixed to `https://jsearch.p.rapidapi.com/search-v2`. Async client, 8 second timeout, no redirects.
- Request: `query`, `page=1`, `num_pages=1`, `country=ph`, `date_posted=week`, plus `work_from_home` and `employment_types` when the search sets them.
- Headers `X-RapidAPI-Key` and `X-RapidAPI-Host`. The key is entered in Stronghold Admin, stored encrypted with `SecretBox` in the settings database, write-only. A Test button runs one search.
- The answer shape is `{status, request_id, parameters, data: {jobs: [...], cursor}}`; the path is `/search-v2` (`/search` returns 404 "Endpoint does not exist"). The `employment_types` and `work_from_home` filters are accepted but their effect is unproven, and `job_is_remote` was `false` on every job, so `remote` is also true when the title contains the word "remote".
- Used response fields: `job_title`, `employer_name`, `job_city`, `job_state`, `job_country`, `job_apply_link`, `job_publisher`, `job_posted_at_datetime_utc`, `job_description`, `job_employment_types` (fall back to `job_employment_type`), `job_is_remote`, `job_min_salary`, `job_max_salary`, `job_salary_currency`. Task 2 checks these names against one real answer and fixes the fixture if they differ.
- Text from JSearch is plain text everywhere and fenced as data in tool results.
- No key: search answers "JSearch is not configured" (error 1001). A JSearch failure or HTTP 429 uses the existing dependency error numbers and is saved in the search's `last_error`.

## Quota

The free plan is small and its size is unverified. Stronghold counts JSearch requests per calendar month (UTC) in the settings database and refuses to call past a budget set in Stronghold Admin (default 150). A refused refresh sets `last_error` to "Monthly request budget reached" and does not count. Search results from "Search now" count like any other request. The page shows used and budget.

## Refresh and alerts

- A background task starts with Stronghold, like `HoldSender`. Every 15 minutes it takes the enabled searches whose `last_run` is older than `interval_hours`, oldest first, and runs one at a time with a 2 second pause. It never runs two refreshes of one search at once.
- One run: call JSearch, normalize, classify by rules, score, upsert. Jobs not seen before are `new`; `last_new` records their count.
- Alerts are in-app. `GET /jobs/summary` returns `{new: n, last_run: ...}`. The page header shows "N new". A job stays `new` until its drawer is opened or the user marks all as seen.
- A failing search keeps its schedule, saves `last_error`, and waits for the next interval. Three failures in a row set `enabled` to false with the error shown on the search.

## Routes (Stronghold; Portcullis passes them on under `/api`)

| Route | Purpose |
|---|---|
| `GET, PUT /jobs/profile` | read and save resume text, file name and skills; the answer includes `suggested` |
| `POST /jobs/profile/resume` | upload a PDF, DOCX or text file (up to 5 MB); extracts text with `src/attachments/extraction.py` |
| `DELETE /jobs/profile` | delete resume and profile |
| `GET, POST /jobs/searches` | list, add |
| `PATCH, DELETE /jobs/searches/{id}` | change, delete |
| `POST /jobs/searches/{id}/run` | run now, answers the new count |
| `GET /jobs/listings` | filters `state`, `employment`, `search`, `min_match`, `q`, `sort` (`match`, `posted`, `seen`) |
| `PATCH /jobs/listings/{id}` | set `state` or `employment` |
| `POST /jobs/listings/seen` | mark every `new` job `seen` |
| `POST /jobs/classify` | Triage on up to 20 `unknown` jobs |
| `GET /jobs/summary` | new count, last run, requests used and budget |
| `DELETE /jobs/accounts/{uid}` | purge, Portcullis only |
| `GET, PUT /admin/jobs-settings`, `POST /admin/jobs-settings/test` | key and budget; Portcullis `/api/admin/stronghold-jobs-settings`, permission `settings.manage` |

Portcullis path parameters are pattern-limited so the purge route cannot be reached from outside.

## Ember page

Route `/jobs`, nav entry "Jobs", permission `chat.use`. Code in `apps/ember/src/features/jobs/`. Shared components come from `@citadel/ui`.

- Header: `PanelHelp` first, then icon buttons: Resume and skills, Saved searches, Refresh (runs every enabled search, then loads).
- Subtitle: "N new, last refreshed <time>, requests used/budget".
- Filter chips: state (All, New, Saved, Applied, Hidden), type (Full-time, Part-time, Contract, Freelance, Internship, Unknown), and search.
- List rows: title, company, location, type chip, match percentage as text, "New" marker, posted age.
- Row opens a `RecordDrawer`: description, salary, source, link out (`rel="noopener noreferrer"`), actions Save, Applied, Hide, and a type selector. If the type is `unknown` the drawer offers "Classify".
- Resume drawer: file upload, resume text, skills chips with suggestions, Save. Delete asks first in a dialog that focuses Cancel.
- Searches drawer: list with last run and error; add and edit form with `ToggleSwitch` for enabled and remote; delete asks first, focusing Cancel.
- The page loads listings first, then runs `POST /jobs/classify` once in the background if there are `unknown` jobs.

## Admin

A "Jobs" settings page in Stronghold Admin holds the JSearch key, the monthly budget and the Test button. Same shape as the Watched settings page.

## Agent tools

None in v1.

## Errors and limits

- Every route takes the owner uid from the signed requester.
- Request bodies reject unknown fields. Text limits above are enforced on save.
- Refused saves and limit hits return the existing error shape with a readable `message`.

## Not in v1

- Email or push alerts (needs a Portcullis mail route for Stronghold).
- LinkedIn scraping or any login-walled source; a second aggregator (Jooble).
- Model-written profile extraction or cover letters.
- Agent tools over the job list.
- A per-search country; v1 uses `ph` for all.

## Open risks

- JSearch's coverage of Philippine listings and the real free-tier size are unverified. Task 2 of the plan makes one real call before the rest is built.
- Philippine employers often write "regular" for permanent staff; the word is in the full-time rule, but descriptions that use it for other meanings can mislabel. The user can override the label.

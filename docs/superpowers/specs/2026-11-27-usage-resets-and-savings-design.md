# Free resets, limit boosts and token savings

**Goal:** administrators can send free usage resets, clear usage and raise limits for chosen accounts; users can spend
their resets; and a question uses fewer tokens against the limits.

## Rules

### Windows

An account has two rolling windows, 6 hours and 7 days, each with a base limit from the usage settings (0 = unlimited).

- **Effective limit** = base limit plus the boost percent, rounded down. A base of 0 stays unlimited.
- **Cleared time:** each window may have one. The window counts only usage rows created after it and inside its span.
  `reset_at` is worked out from those rows. Reports, records and admin totals ignore cleared times.
- **Counted tokens** of a row = `total_tokens - floor(cached_input_tokens * (1 - cached_token_weight))`. The new usage
  setting `cached_token_weight` is 0 to 1, default 0.1, edited on the Usage settings page. Only the limit windows use
  counted tokens. A row without a cached count counts in full, which covers older rows and providers that report none
  (the OpenAI provider reports none today).

### Free resets

- A reset has a kind (`six_hour`, `weekly` or `both`), a granted time and an optional expiry time.
- Using one sets the cleared time of its windows to now and removes the reset.
- Using one by hand is refused when none of its windows has counted tokens.
- An expired reset cannot be used and is removed at the next write.
- An account holds at most 100 unused resets. A send that would pass the cap fails for that account only.

### Using resets automatically

A per-account switch, off by default. It applies when a chat turn or a Triage Assistant question would be blocked.
Nothing else spends a reset: not suggestions, summaries, memory compaction, ticket classification, slash-command
explanations or any other background call.

| Blocked windows | Spent, in order of preference |
|---|---|
| 6-hour only | the `six_hour` reset expiring soonest, else a `both` |
| weekly only | the `weekly` reset expiring soonest, else a `both` |
| both | a `both`, else one `six_hour` and one `weekly` |

Resets without an expiry come after those with one. When the table gives no way to unblock the account, nothing is
spent. After spending, the limit is checked again and the question goes on.

### Admin usage reset

Sets the cleared time of the chosen windows to now. It spends no free reset.

### Boost

- A boost has the windows it covers, a percent from 1 to 1000, a granted time and an end time in the future.
- With several active boosts, the highest percent applies to each window. They do not add up.
- An ended boost is ignored and removed at the next write.

### Recipients

Admin actions take either chosen accounts or all users. All users means the enabled accounts that exist at that
moment. Accounts created later get nothing.

## Data

New collection `usage_allowances`, one document per account, key `<uid>`:

```json
{
  "owner": "<uid>",
  "resets": [{"id": "r_...", "kind": "six_hour", "granted_at": "...", "expires_at": null}],
  "boosts": [{"id": "b_...", "windows": ["weekly"], "percent": 50, "granted_at": "...", "ends_at": "..."}],
  "cleared": {"six_hour": null, "weekly": null},
  "auto_use": false
}
```

- Add it to `schema/catalog.py` and `schema/models.py`, purged by `DELETE /usage/accounts/{uid}` with the usage rows.
- Every change is a read, change and write under one `asyncio.Lock` per account, so one reset cannot be spent twice.
  This relies on Stronghold running as one process, as the turn engine already does.
- `usage_records` rows gain `cached_input_tokens` (optional, 0 or more). `usage/rows.py` and Portcullis's
  `services/usage_rows.py` copy it from `agent_usage`; the `POST /usage/records` body accepts it.

## Stronghold

New `usage/allowances.py` (the document, its rules and the lock). `UsageService` asks it for cleared times and
effective limits.

| Route | Does |
|---|---|
| `GET /usage` | Each window gains `base_limit` and `boost` (`{percent, ends_at}` or null); `used` is counted tokens, `limit` is effective. Adds `resets`, `auto_use` and `cached_token_weight`. |
| `POST /usage/resets/{id}/use` | 200 with the new windows and resets. 404 unknown or expired. 409 nothing to clear. |
| `PUT /usage/auto-reset` | Body `{"enabled": bool}`. |
| `GET /admin/usage-allowances` | Resets, boosts and switch of every account that has a document. |
| `POST /admin/usage-allowances/resets` | `{uids, kind, count: 1..20, expires_at?}` |
| `POST /admin/usage-allowances/clear` | `{uids, windows}` |
| `POST /admin/usage-allowances/boosts` | `{uids, windows, percent, ends_at}` |
| `DELETE /admin/usage-allowances/{uid}/resets/{id}` | Removes an unused reset. |
| `DELETE /admin/usage-allowances/{uid}/boosts/{id}` | Ends a boost. |

- Admin posts take 1 to 500 uids and answer `{"done": n, "failed": [uid, ...]}`; one account failing does not stop
  the others.
- `usage.check(uid)` stays read-only. A new `usage.admit(uid)` adds automatic use and returns the block, or what was
  spent. Only the chat turn start and `triage/routes.py` call `admit`.
- A chat turn that spent resets publishes a notice before the answer: "A free 6-hour reset was used so this question
  could run." A triage answer carries the same text in `notice`.
- The 429 message adds "You have a free reset: use it from the usage ring." when an unused reset could unblock the
  account.

## Portcullis

- `/api/usage` already passes Stronghold's answer through. Add `POST /api/usage/resets/{id}/use` and
  `PUT /api/usage/auto-reset` (`chat.use`).
- `/api/admin/usage-allowances...` mirrors the admin routes and needs `settings.manage`. Bodies name recipients as
  `{"all": true}` or `{"account_ids": [...]}`, never uids. Portcullis resolves them, splits long lists into groups of
  500, and answers with usernames for any that failed.
- The list route returns `account_id` and `username` in place of uid.
- Each admin action writes one action log line: what, how many accounts, kind, count, percent and dates.

## Stronghold Admin

Usage page, shown only with `settings.manage`:

- Three header icon buttons with accessible names: **Send resets**, **Reset usage**, **Boost limits**.
- Each opens a `RecordDrawer`: recipients (**All users** or **Selected**, with a search box and a small
  `ToggleSwitch` per account), then the fields. Resets: kind, count, optional expiry. Reset usage: windows. Boost:
  windows, percent, end date.
- **Reset usage**, and any action sent to all users, asks in a `ConfirmModal` that names the number of accounts.
- The account drawer lists unused resets (with **Remove**) and active boosts (with **End**).
- The result says how many accounts were done and names any that failed.

Usage settings page: one new field, **Share of cached input counted toward limits (0 to 1)**.

## Ember

- One component, used by the usage ring's panel and the Usage page, so phones have it too: unused resets grouped by
  kind with the soonest expiry, a **Use** button per kind (confirmed; off when nothing would be cleared), the **Use
  automatically** switch (pending until the server answers), and active boosts ("+50% until <date>").
- When the weight is below 1, a line says "Cached input counts at <percent>".
- The ring stays hidden only when both limits are unlimited and the account has no reset.
- `TurnNotice` gains an optional `message`, shown as it is, for the reset notice.
- Needs a new installer.

## Token savings

1. Cached input weighting, above. It changes what counts against limits, not what the provider charges.
2. **Analyst** (`data-analyst.json`): replace `tool_math_*` with `tool_math_solve`, `tool_math_batch` and
   `tool_math_table`; remove the `tool_math_continue` sentence from its instructions.
3. **`tool_math_solve` definition:** from 7,406 characters to at most 4,500. Describe the equation's option objects in
   one line each (still validated in full); keep the binding schema, which the model needs to build bindings.
4. **Reviewer** (`reviewer.json`): allow `tool_math_*`, `tool_tables_*`, `tool_files_list`, `tool_files_inspect`,
   `tool_web_search`, `tool_web_readPage`, `tool_repo_*`, `tool_email_*`, `tool_gen_*`, `u_*` and
   `stronghold__tool_ticket_createTicket`. Email and generator stay because no other agent has them. It loses PDF,
   media and server tools, which have their own specialists, and Armory's proxied extensions. It keeps image viewing:
   Legion attaches images and PDF pages itself, whatever an agent's tool list says.

A saved Legion Admin override of an agent hides changes 2 and 4 for that agent.

## Errors

- An unknown `account_id`: Portcullis refuses the whole admin request (422) before anything is written.
- Expiry or end time not in the future, percent or count out of range: 422.
- Usage storage unavailable: 503. A blocked question goes on only after the spent reset has been saved.

## Tests

| Part | Covers |
|---|---|
| Stronghold | window counting with cleared times, boosts and cached weight; the spending table, expiry, cap, double spend; admin routes; purge; notice; only turn and triage spend |
| Portcullis | permissions, recipient resolving, grouping, log lines, cached count copied |
| Stronghold Admin | the three drawers, recipients, confirm, account drawer |
| Ember | resets list, use and confirm, switch, boost line, notice, ring visibility |
| Armory and Legion | `tool_math_solve` definition size and schema, agent tool lists |

## Out of scope

Notifications or email about new resets, history of spent resets beyond the admin log, resets or boosts for accounts
created later, boosts as token amounts or custom limits, and changing Legion's per-turn token budget (it still counts
cached input in full).

## Order

1. Stronghold and Portcullis.
2. Stronghold Admin.
3. Ember and installer.
4. Token savings 2 to 4 (independent).

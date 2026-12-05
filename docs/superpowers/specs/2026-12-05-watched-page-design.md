# Watched: rating movies and TV series in Ember

Date: 2026-12-05. Status: design approved in chat, spec awaiting review.

## Goal

Each account keeps a record of the movies and TV series it watched: ratings, reviews, watch dates and a watchlist. Ember shows it on a new page, recommends what to watch next, shows statistics and shares lists. Agents can read and update the record through tools.

## Placement

Ratings are per-account data, so Stronghold stores them and serves the agent tools. Armory is not involved.

Path: Ember, then Portcullis `/api/watch/...` (permission `chat.use`), then Stronghold `src/watch/`, then Treasury.

## Data

### `watch_titles`, key `<owner uid>:<title id>`

| Field | Content |
|---|---|
| `id` | 32 hex characters |
| `owner` | account uid, never taken from a request body or tool argument |
| `media` | `movie` or `series` |
| `tmdb_id` | integer, or empty for a manual entry |
| `name`, `year`, `genres`, `overview`, `poster_path` | copied from TMDB or typed |
| `status` | `watchlist`, `watching`, `watched`, `dropped` |
| `rating` | integer 1 to 10 (half stars), or empty |
| `review` | text, up to 5,000 characters |
| `episodes` | map `"<season>x<episode>"` to `{name, rating, review}`; series only |
| `log` | list of `{id, date, season, episode, note}`; one row per watch or rewatch |
| `created_at`, `updated_at` | timestamps |

Rules:

- One account holds one document per `media` and `tmdb_id`. Adding it again returns the existing title.
- A series without its own rating shows the average of its rated episodes, marked as an average.
- A new title starts on `watchlist` unless the request gives a status.
- Rating a movie or logging a watch on it sets `watched`. Logging or rating an episode sets `watching` on a series that is on the watchlist. The user marks a series `watched`.
- A watch date cannot be in the future.
- Limits: 2,000 titles per account, 500 log rows and 2,000 episode entries per title.
- A save sends the `updated_at` it read. A stale save is refused with 409.

### `watch_hidden`, key `<owner uid>`

TMDB ids the account hid from recommendations.

### `watch_shares`, key `<share id>`, or the SHA-256 of the token for a link

A frozen snapshot: owner, recipient uid or link, list title, rows (`media`, `tmdb_id`, `name`, `year`, `genres`, `poster_path`, `status`, `rating`, and `review` only when the sender included reviews), created and expiry times.

All three collections go in `src/schema/catalog.py` with the purge route `DELETE /watch/accounts/{uid}`. Portcullis calls it when it deletes an account's data, like the other domains.

## TMDB

- Stronghold calls TMDB over HTTPS with an async client, a 6 second timeout and no redirects to other hosts. The host is fixed.
- The API read token is entered in Stronghold Admin and stored encrypted with `SecretBox` in the settings database. It is write-only: the admin app sees only whether it is set. A "Test" button checks it.
- Used calls: multi search (movies and series only), title details, season episodes, and recommendations.
- Answers are cached in memory: search 10 minutes, details and recommendations 24 hours, capped by entry count.
- No token: manual entry works. Search, episode lists and recommendations answer "TMDB is not configured" (error 1001). A TMDB failure uses the existing dependency error numbers.
- Posters load from `https://image.tmdb.org`. Add it to `img-src` in `apps/ember/nginx.conf`; the desktop CSP already allows it. TMDB sees the viewer's address.
- The page and the settings card show TMDB's required attribution.
- Text from TMDB is shown as plain text and is fenced as data in tool results.

## Recommendations

Seeds: up to 10 titles rated 8 or higher (4 stars), newest first. For each seed, take TMDB's recommendations. Drop titles already in the library with a status other than `watchlist`, and hidden ones. Rank by the number of seeds that suggest a title, then by TMDB's score. Return up to 30, each with "because you liked ...".

Watchlist titles are listed as candidates too, marked as already on the watchlist. With no rated seeds, the answer says to rate a few titles first and returns the watchlist.

## Routes (Stronghold; Portcullis passes them on under `/api`)

| Route | Purpose |
|---|---|
| `GET, POST /watch/titles` | list with filters (`media`, `status`, `min_rating`, `genre`, `q`, `sort`), add |
| `GET, PATCH, DELETE /watch/titles/{id}` | one title |
| `PUT, DELETE /watch/titles/{id}/episodes/{season}/{episode}` | episode rating and review |
| `POST /watch/titles/{id}/log`, `DELETE /watch/titles/{id}/log/{row}` | watch log |
| `GET /watch/search?q=` | TMDB search, marked with what is already in the library |
| `GET /watch/titles/{id}/seasons[/{season}]` | seasons and episodes from TMDB |
| `GET /watch/recommendations`, `POST /watch/recommendations/hide` | recommendations |
| `GET /watch/stats` | statistics |
| `GET, POST /watch/shares`, `GET, DELETE /watch/shares/{id}` | shares sent and received |
| `GET /watch/shares/public/{token}` | public read, no requester |
| `DELETE /watch/accounts/{uid}` | purge, Portcullis only |
| `GET, PUT /admin/watch-settings`, `POST /admin/watch-settings/test` | TMDB token; Portcullis `/api/admin/stronghold-watch-settings`, permission `settings.manage` |

Portcullis path parameters are pattern-limited so the purge route cannot be reached from outside.

## Sharing

- The sender picks the titles (all, or the current filter), a list name, and whether reviews are included (off by default).
- To an account: by username, using the lookup and block list that brain shares use. The recipient reads the list and can add a title to their own watchlist.
- Public link: 1, 7 or 30 days or no expiry; revocable. Portcullis serves it as a plain text-only HTML page, rate-limited by address and not cached, like shared chats. The token is shown once.
- A snapshot holds at most 500 titles. An account holds at most 50 active shares.

## Ember page

Route `/watched`, nav entry "Watched", permission `chat.use`. Code in `apps/ember/src/features/watched/`. Shared components come from `@citadel/ui`; a missing shared one (the half-star rating input) is created there.

| Tab | Content |
|---|---|
| Library | poster grid, filters, search and add (TMDB or manual). A drawer holds status, stars, review, watch log and, for a series, seasons and episodes |
| Watchlist | titles to watch, "Mark watched" |
| For you | recommendations; add to watchlist or hide |
| Stats | counts by type and status, average stars, rating spread, top genres, watches per month for 12 months |
| Shared | lists received, lists and links sent, delete or revoke |

The rating input works with keyboard (arrow keys step half a star) and touch, and states its value as text. Delete asks first, in a dialog that focuses Cancel.

## Admin

A "Watched" settings page in Stronghold Admin holds the TMDB token and the Test button.

## Agent tools (Stronghold MCP)

| Tool | Does | Read-only |
|---|---|---|
| `tool_watch_search` | find a title in the library and on TMDB | yes |
| `tool_watch_list` | filter by media, status, stars, genre | yes |
| `tool_watch_get` | one title with ratings, episodes and log | yes |
| `tool_watch_rate` | rate or review a movie, series or episode; optionally log a watch date | no |
| `tool_watch_setStatus` | add to watchlist, or mark watching, watched or dropped | no |
| `tool_watch_recommend` | candidates with a short taste summary, so the agent can pick by mood or request | yes |
| `tool_watch_stats` | totals and top genres | yes |
| `tool_watch_remove` | delete a title, a rating or a log row; marked destructive | no |

- Stars are 0.5 to 5 in tool arguments and results.
- Tools act on the signed-in account only.
- A write names a title by its library id or its `tmdb_id`, never by name alone, so an agent cannot rate the wrong film. `tool_watch_search` returns both. A manual entry is created by passing name, year and media.
- There is no sharing tool.
- Add `stronghold__tool_watch_*` to `apps/legion/agents/ember.json`, with one instruction line: use these tools for watch history and recommendations, and never invent a rating the user did not state.

## Tests

- Stronghold: store rules (duplicate add, episode average, status changes, limits, stale save), recommendation filter and ranking, TMDB client with a fake transport, share access (owner, recipient, other account, expired, revoked), purge, tools.
- Portcullis: permission and passthrough, purge route not reachable.
- Ember: store and page tests for the five tabs and the rating input.

## Not in this version

Import from IMDb or Letterboxd, new-episode alerts, a friends feed, posters on public share pages.

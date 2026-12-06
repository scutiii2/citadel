# Places: rating locations on a map in Ember

Date: 2026-12-05. Status: design approved in chat, spec awaiting review.

## Goal

Each account keeps a record of places such as restaurants, shops and sights: a pin on a map, a star rating, dated visits and a feed of comments with photos. Ember shows it on a new page. Agents can read and update the record through tools.

## Placement

Places are per-account data, so Stronghold stores them and serves the agent tools, like Watched. Armory is not involved: its uploads expire.

Path: Ember, then Portcullis `/api/places/...` (permission `chat.use`), then Stronghold `src/places/`, then Treasury (documents) and the Stronghold data volume (photos).

## Data

### `places`, key `<owner uid>:<place id>`

| Field | Content |
|---|---|
| `id` | 32 hex characters |
| `owner` | account uid, never taken from a request body or tool argument |
| `name` | text, 1 to 200 characters |
| `category` | `restaurant`, `cafe`, `bar`, `shop`, `attraction`, `lodging`, `other` |
| `tags` | up to 20, each up to 40 characters |
| `lat`, `lon` | latitude -90 to 90, longitude -180 to 180; both required |
| `address` | text, up to 500 characters, may be empty |
| `osm_ref` | OpenStreetMap type and id such as `node/123`, or empty for a hand-dropped pin |
| `status` | `want` or `visited` |
| `rating` | integer 1 to 10 (half stars), or empty |
| `visits` | list of `{id, date, note}`; note up to 1,000 characters |
| `created_at`, `updated_at` | timestamps |

### `place_comments`, key `<owner uid>:<comment id>`

| Field | Content |
|---|---|
| `id` | 32 hex characters |
| `owner`, `place_id` | account uid and place id |
| `text` | up to 5,000 characters |
| `photos` | up to 6 of `{id, type, bytes}` |
| `created_at`, `updated_at` | timestamps |

Rules:

- One account holds one place per non-empty `osm_ref`. Adding it again returns the existing place.
- A new place starts on `want` unless the request gives a status.
- Rating a place or logging a visit sets `visited`.
- A visit date cannot be in the future.
- A save sends the `updated_at` it read. A stale save is refused with 409.
- A comment keeps its text as typed. Links, URLs and email addresses are ordinary text. The server never parses or fetches them.
- A comment may have empty text only to receive photos. Ember deletes a comment that ends with no text and no photos.
- Limits: 2,000 places per account, 500 visits and 500 comments per place, 500 MB of photos per account.
- Deleting a place deletes its comments and photo files. Deleting a comment deletes its photo files.

Both collections go in `src/schema/catalog.py` with the purge route `DELETE /places/accounts/{uid}`. The purge also removes the account's photo folder. Portcullis calls it when it deletes an account's data.

## Photos

- Ember scales each photo to at most 2,048 px on the long side and re-encodes it as JPEG before upload. This removes EXIF data, including GPS position.
- The upload is base64 in JSON, one photo per request.
- Stronghold accepts JPEG, PNG and WebP by their leading bytes, not by file name, up to 5 MB each. It does not re-encode, so a direct API client keeps whatever metadata it sends. Only the owner can read the photo.
- Files are stored at `<data dir>/places/<owner uid>/<photo id>`. Both ids are checked as hex before a path is built. File I/O runs off the event loop.
- Photos are served only through the authenticated route, with the stored content type and `nosniff`. Ember shows them with `mediaUrl`.
- Portcullis adds `/api/places` to `LARGE_BODY_PREFIXES`.

## Map and search

- Ember draws the map with Leaflet (new dependency) and OpenStreetMap tiles from `https://tile.openstreetmap.org`, with the OpenStreetMap attribution visible.
- Add the tile host to `img-src` in `apps/ember/nginx.conf`. The desktop CSP already allows it. OpenStreetMap sees the viewer's address and the area viewed.
- Pins use a local marker (CSS or bundled asset), so no marker image is fetched from outside.
- Search and reverse lookup go through Stronghold to `https://nominatim.openstreetmap.org`: async client, 6 second timeout, no redirects to other hosts, fixed host.
- Nominatim usage policy: at most 1 request per second for the whole server, an identifying `User-Agent` (`Citadel-Places`, no personal data), no search as you type. Answers are cached in memory for 24 hours, capped by entry count.
- A Nominatim failure uses the existing dependency error numbers. A place can still be added by dropping a pin and typing the name.
- There is no key or setting, so there is no admin page.
- Text from OpenStreetMap is shown as plain text and is fenced as data in tool results.

## Near the viewer

Added 2026-12-05, replacing the "my location" exclusion below.

- The Map tab asks the browser for the position on opening and on "Near me", centres on it at zoom 16 and marks it. No tracking while the viewer moves.
- Browsers give a position only to a secure page. On a plain HTTP address the tab says so, and "Landmarks here" works around a dropped pin.
- `GET /places/nearby?lat=&lon=&kind=` asks Nominatim for named places of one kind in a box about 2 km around, nearest first, up to 40. The kinds are `attraction`, `museum`, `monument`, `restaurant`, `cafe`, `fast_food` and `bar`. Ember sends all seven at once and adds each answer to the list when it arrives; the server paces them at 1 request per second and queues up to 10 seconds. Ember shows sights first, then food and drink, nearest first, up to 30 of each group. The position is rounded to 3 decimals (about 100 m), shares the 24 hour cache, and is not stored in the places record.
- Overpass was tried first and dropped: the public server answered in 25 to 55 seconds or not at all.

## Routes (Stronghold; Portcullis passes them on under `/api`)

| Route | Purpose |
|---|---|
| `GET, POST /places` | list with filters (`category`, `status`, `min_rating`, `tag`, `q`, `sort`), add |
| `GET, PATCH, DELETE /places/{id}` | one place |
| `POST /places/{id}/visits`, `DELETE /places/{id}/visits/{visit}` | visit log |
| `GET, POST /places/{id}/comments` | comment feed, newest first |
| `PATCH, DELETE /places/{id}/comments/{comment}` | edit text, delete |
| `POST /places/{id}/comments/{comment}/photos` | add one photo |
| `GET, DELETE /places/{id}/comments/{comment}/photos/{photo}` | read or delete one photo |
| `GET /places/search?q=` | Nominatim search, marked with what is already saved |
| `GET /places/reverse?lat=&lon=` | name and address for a dropped pin |
| `DELETE /places/accounts/{uid}` | purge, Portcullis only |

Portcullis path parameters are pattern-limited so the purge route cannot be reached from outside.

## Ember page

Route `/places`, nav entry "Places", permission `chat.use`. Code in `apps/ember/src/features/places/`. Shared components come from `@citadel/ui` (`StarRating` exists); a missing shared one is created there. The page follows `apps/ember/AGENTS.md`, the `ux-checks` skill and the `mobile-ui` skill.

| Tab | Content |
|---|---|
| Map | pins for the filtered places, search on Enter or button, click the map to drop a pin, "Add this place" |
| List | cards with name, category, stars and status; filters by category, status, stars, tag and text |

Selecting a pin or card opens a `RecordDrawer` with name, category, tags, address, status, stars, visit log and the comment feed. The comment box takes text and photos (file picker, paste or drop). A failed photo upload keeps the typed text and says which photo failed.

In a shown comment, only `http://`, `https://` and email addresses become links. Links open in a new tab with `rel="noopener noreferrer"`. The text is built from text nodes, never `v-html`. No link previews.

Everything on the Map tab that adds or opens a place also works from the List tab or the keyboard. A new place can be added with typed coordinates. Delete asks first, in a dialog that focuses Cancel.

## Agent tools (Stronghold MCP)

| Tool | Does | Read-only |
|---|---|---|
| `tool_place_search` | find a place in the saved list and on OpenStreetMap | yes |
| `tool_place_list` | filter by category, status, stars, tag, text | yes |
| `tool_place_get` | one place with visits and comments (photo count only) | yes |
| `tool_place_add` | save a place from a search result or from name and coordinates | no |
| `tool_place_rate` | set stars; optionally log a visit date and note | no |
| `tool_place_setStatus` | mark want to go or visited | no |
| `tool_place_comment` | add a text comment | no |
| `tool_place_remove` | delete a place, a visit or a comment; marked destructive | no |

- Stars are 0.5 to 5 in tool arguments and results.
- Tools act on the signed-in account only.
- A write names a place by its id, never by name alone.
- Comments and place text are fenced as data in tool results.
- Agents cannot upload or read photos.
- Add `stronghold__tool_place_*` to `apps/legion/agents/ember.json`, with one instruction line: use these tools for saved places, and never invent a rating or a visit the user did not state.

## Tests

- Stronghold: store rules (duplicate add, status changes, limits, stale save, cascade delete), photo type, size, quota and path checks, access by another account, Nominatim client with a fake transport (rate limit, cache, failure), purge, tools.
- Portcullis: permission and passthrough, large body accepted, purge route not reachable.
- Ember: store and page tests for both tabs and the drawer, comment link rendering (no `javascript:` link, no markup injection).

## To check on a real run

- OpenStreetMap tiles load in the Tauri window. The tile servers expect a `Referer`, and the webview origin differs from the browser one.

## Not in this version

Sharing, statistics, import from Google Maps, live position tracking, directions, offline maps, files other than photos.

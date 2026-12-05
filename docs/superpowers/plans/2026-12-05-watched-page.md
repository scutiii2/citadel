# Watched Page Implementation Plan

> **For agentic workers:** use superpowers:executing-plans. One agent runs the tasks in order and reports once at the end. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Ember gets a "Watched" page for rating movies and series, with watchlist, watch log, recommendations, statistics, sharing and agent tools.

**Architecture:** Stronghold owns the data (`src/watch/`, Treasury documents), calls TMDB and serves MCP tools. Portcullis passes `/api/watch` on. Ember holds the page. Stronghold Admin holds the TMDB token.

**Tech Stack:** FastAPI, httpx, Pydantic, Treasury documents, FastMCP, Vue 3, Pinia, Vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-watched-page-design.md`. Read it first.

## Global Constraints

- Paths are relative to `Applications/Citadel`.
- The owner uid comes from the signed requester, never from a body or tool argument.
- Ratings are integers 1 to 10 in storage and REST. Tools and UI show stars 0.5 to 5.
- Limits: 2,000 titles per account; 500 log rows and 2,000 episode entries per title; review 5,000 characters; 500 titles per snapshot; 50 active shares.
- Permission `chat.use` for user routes, `settings.manage` for the TMDB token.
- TMDB: fixed host, 6 second timeout, no redirects. Token encrypted, write-only. Show: "This product uses the TMDB API but is not endorsed or certified by TMDB."
- TMDB text is plain text in the UI and fenced as data in tool results.
- UI: read `.agents/skills/ember-frontend-design/SKILL.md` first; shared components come from `libs/citadel_ui`; no reduced-motion query or test; delete dialogs focus Cancel.
- Work on the current branch. Run only the command each task names, once. No commit unless the user asks, except the one final commit in Task 11 (user's standing rule: commit after a change, no push).

---

### Task 1: Stronghold title store and rules

**Files:**
- Create: `apps/stronghold/src/watch/__init__.py` (empty), `apps/stronghold/src/watch/rules.py`, `apps/stronghold/src/watch/store.py`
- Modify: `apps/stronghold/src/schema/catalog.py`, `apps/stronghold/src/schema/models.py`
- Test: `apps/stronghold/tests/test_watch_store.py`

**Interfaces (Produces):**
- `rules.Media = Literal["movie", "series"]`, `rules.Status = Literal["watchlist", "watching", "watched", "dropped"]`
- `rules.WatchError(status: int, message: str)` (exception)
- `rules.average(title) -> float | None`; `rules.view(title) -> dict` (stored fields plus `effective_rating`, `rating_is_average`)
- `WatchStore(docs)`:
  - `add(owner, fields: dict) -> tuple[dict, bool]` (title, created)
  - `get(owner, title_id) -> dict`
  - `all(owner) -> list[dict]`
  - `list(owner, *, media=None, status=None, min_rating=None, genre=None, q=None, sort="updated") -> list[dict]`
  - `patch(owner, title_id, changes: dict, updated_at: str | None) -> dict` (`status`, `rating`, `review`; `rating: None` clears)
  - `set_episode(owner, title_id, season, episode, changes: dict) -> dict`; `remove_episode(owner, title_id, season, episode) -> dict`
  - `add_log(owner, title_id, day: date, season=None, episode=None, note="") -> dict`; `remove_log(owner, title_id, row_id) -> dict`
  - `delete(owner, title_id) -> None`
  - `hidden(owner) -> set[str]`; `hide(owner, media, tmdb_id) -> None`
  - `purge(owner) -> None`

- [ ] **Step 1: Write the failing test**

```python
import asyncio
from datetime import date, timedelta

import pytest
from src.watch import rules
from src.watch.store import WatchStore
from tests.conftest import FakeDbGateway

MOVIE = {"media": "movie", "tmdb_id": 11, "name": "Heat", "year": 1995, "genres": ["Crime"]}
SHOW = {"media": "series", "tmdb_id": 22, "name": "Dark", "year": 2017, "genres": ["Drama"]}


def run(coro):
    return asyncio.run(coro)


def test_adding_twice_returns_the_same_title_and_accounts_are_separate():
    store = WatchStore(FakeDbGateway())
    first, created = run(store.add("u-1", MOVIE))
    again, created_again = run(store.add("u-1", MOVIE))
    assert (created, created_again, again["id"]) == (True, False, first["id"])
    assert first["status"] == "watchlist"
    with pytest.raises(rules.WatchError) as refused:
        run(store.get("u-2", first["id"]))
    assert refused.value.status == 404


def test_rating_and_logging_move_the_status():
    store = WatchStore(FakeDbGateway())
    movie, _ = run(store.add("u-1", MOVIE))
    assert run(store.patch("u-1", movie["id"], {"rating": 9}, movie["updated_at"]))["status"] == "watched"
    show, _ = run(store.add("u-1", SHOW))
    show = run(store.set_episode("u-1", show["id"], 1, 1, {"rating": 8}))
    show = run(store.set_episode("u-1", show["id"], 1, 2, {"rating": 5}))
    seen = rules.view(show)
    assert (seen["status"], seen["effective_rating"], seen["rating_is_average"]) == ("watching", 6.5, True)


def test_refusals():
    store = WatchStore(FakeDbGateway())
    movie, _ = run(store.add("u-1", MOVIE))
    for call, code in (
        (store.patch("u-1", movie["id"], {"rating": 11}, movie["updated_at"]), 422),
        (store.patch("u-1", movie["id"], {"rating": 5}, "2000-01-01T00:00:00Z"), 409),
        (store.add_log("u-1", movie["id"], date.today() + timedelta(days=2)), 422),
        (store.set_episode("u-1", movie["id"], 1, 1, {"rating": 5}), 422),
    ):
        with pytest.raises(rules.WatchError) as refused:
            run(call)
        assert refused.value.status == code


def test_purge_removes_only_that_account():
    docs = FakeDbGateway()
    store = WatchStore(docs)
    run(store.add("u-1", MOVIE))
    run(store.add("u-2", MOVIE))
    run(store.purge("u-1"))
    assert run(store.all("u-1")) == [] and len(run(store.all("u-2"))) == 1
```

- [ ] **Step 2: Implement `rules.py`**

```python
"""Pure rules of the watch record."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal

Media = Literal["movie", "series"]
Status = Literal["watchlist", "watching", "watched", "dropped"]
STATUSES = ("watchlist", "watching", "watched", "dropped")
MAX_TITLES = 2_000
MAX_LOG = 500
MAX_EPISODES = 2_000
REVIEW_MAX = 5_000


class WatchError(Exception):
    """A refusal whose message is safe to show."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def rating(value: Any) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not 1 <= value <= 10:
        raise WatchError(422, "A rating is a whole number from 1 to 10.")
    return value


def review(value: Any) -> str:
    if not isinstance(value, str) or len(value) > REVIEW_MAX:
        raise WatchError(422, f"A review is text of at most {REVIEW_MAX} characters.")
    return value


def watched_on(day: date) -> str:
    # One day of slack: the server runs in UTC and the viewer may be ahead of it.
    if day > date.today() + timedelta(days=1):
        raise WatchError(422, "A watch date cannot be in the future.")
    return day.isoformat()


def average(title: dict[str, Any]) -> float | None:
    rated = [e["rating"] for e in title["episodes"].values() if e.get("rating")]
    return round(sum(rated) / len(rated), 1) if rated else None


def view(title: dict[str, Any]) -> dict[str, Any]:
    own = title.get("rating")
    effective = own if own is not None else average(title)
    return {**{k: v for k, v in title.items() if k not in ("key", "owner")},
            "effective_rating": effective, "rating_is_average": own is None and effective is not None}
```

- [ ] **Step 3: Implement `store.py`.** Collections `watch_titles` (key `f"{owner}:{id}"`, id `uuid4().hex`) and `watch_hidden` (key `owner`, `{"key", "owner", "ids": ["movie:11"]}`). Use one `asyncio.Lock` with the same `shortcut:` comment as `tickets/store.py`. `all` pages `docs.query("watch_titles", {"owner": owner}, limit=500, offset=n)`. Timestamps are `datetime.now(timezone.utc).isoformat()`. `get` raises `WatchError(404, "No such title.")`. The load-change-save path is one method:

```python
    async def _change(self, owner: str, title_id: str, apply, expected: str | None = None) -> dict:
        async with self._lock:
            title = await self.get(owner, title_id)
            if expected is not None and expected != title["updated_at"]:
                raise rules.WatchError(409, "This title changed meanwhile. Reload and try again.")
            apply(title)
            title["updated_at"] = _now()
            await self._docs.put(TITLES, f"{owner}:{title_id}", WatchTitleDoc.model_validate(title).model_dump())
            return title

    async def patch(self, owner, title_id, changes, updated_at):
        def apply(title):
            if "rating" in changes:
                title["rating"] = rules.rating(changes["rating"])
                if title["rating"] is not None and title["media"] == "movie":
                    title["status"] = "watched"
            if "review" in changes:
                title["review"] = rules.review(changes["review"])
            if "status" in changes:
                if changes["status"] not in rules.STATUSES:
                    raise rules.WatchError(422, "Unknown status.")
                title["status"] = changes["status"]
        return await self._change(owner, title_id, apply, updated_at)
```

`set_episode` refuses a movie (422), season 0 to 200 and episode 1 to 5000, merges `name`, `rating`, `review` under key `f"{season}x{episode}"`, enforces `MAX_EPISODES`, and moves `watchlist` to `watching`. `add_log` uses `rules.watched_on`, enforces `MAX_LOG`, row `{"id": uuid4().hex, "date", "season", "episode", "note"}`; a movie becomes `watched`; a series row with an episode moves `watchlist` to `watching`. `add` returns an existing title with the same `media` and non-empty `tmdb_id`, refuses past `MAX_TITLES` (422), and fills `status="watchlist"`, `rating=None`, `review=""`, `episodes={}`, `log=[]`. `list` filters on `effective_rating >= min_rating`, `genre in genres`, `q` as case-folded substring of `name`; `sort` is `updated` (newest first), `name`, `rating` (highest first, unrated last) or `year`.

- [ ] **Step 4: Schema.** In `schema/models.py`:

```python
class WatchTitleDoc(Doc):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    media: Literal["movie", "series"]
    tmdb_id: int | None = None
    name: str = Field(min_length=1, max_length=300)
    year: int | None = None
    genres: list[str] = []
    overview: str = ""
    poster_path: str = ""
    status: Literal["watchlist", "watching", "watched", "dropped"]
    rating: int | None = Field(default=None, ge=1, le=10)
    review: str = Field(default="", max_length=5000)
    episodes: dict[str, dict[str, Any]] = {}
    log: list[dict[str, Any]] = []
    created_at: str
    updated_at: str
```

In `schema/catalog.py` add:

```python
    Collection("watch_titles", "watch", "<owner uid>:<title id>", WatchTitleDoc, "/watch/accounts/{uid}"),
    Collection("watch_hidden", "watch", "<owner uid>", None, "/watch/accounts/{uid}"),
    Collection("watch_shares", "watch", "<share id> or sha256 of the link token", None, "/watch/accounts/{uid}"),
```

- [ ] **Step 5: Run** in `apps/stronghold`: `uv run pytest tests/test_watch_store.py tests/test_schema.py -q`. Expected: pass (`test_schema` may need the purge route from Task 5; if only that fails, note it and rerun in Task 5).

---

### Task 2: TMDB client and token setting

**Files:**
- Create: `apps/stronghold/src/watch/tmdb.py`, `apps/stronghold/src/watch/settings.py`
- Test: `apps/stronghold/tests/test_watch_tmdb.py`

**Interfaces (Produces):**
- `settings.TmdbToken(path: Path, box: SecretBox)`: `get() -> str`, `set(token: str) -> None` (blank deletes), `is_set() -> bool`. Table `watch`, key `tmdb`, value `box.encrypt_map({"token": t})`, through `citadel_auth.settings_store`.
- `tmdb.TmdbError(code: Code)` where `Code` is `src.citadel_auth.failure.Code`
- `tmdb.Tmdb(client: httpx.AsyncClient, token: Callable[[], str])`: `search(q)`, `details(media, tmdb_id)`, `seasons(tmdb_id)`, `episodes(tmdb_id, season)`, `recommendations(media, tmdb_id)`, `check()`.
- A normalized title is `{"media", "tmdb_id", "name", "year", "genres", "overview", "poster_path", "score"}`.

- [ ] **Step 1: Write the failing test**

```python
import asyncio

import httpx
import pytest
from src.citadel_auth.failure import Code
from src.watch.tmdb import Tmdb, TmdbError

GENRES = {"genres": [{"id": 80, "name": "Crime"}]}


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_search_keeps_movies_and_series_and_caches():
    seen = []

    def handler(request):
        seen.append(request.url.path)
        assert request.headers["Authorization"] == "Bearer t0k"
        if "genre" in request.url.path:
            return httpx.Response(200, json=GENRES)
        return httpx.Response(200, json={"results": [
            {"media_type": "movie", "id": 11, "title": "Heat", "release_date": "1995-12-15", "genre_ids": [80],
             "overview": "x", "poster_path": "/a.jpg", "vote_average": 8.0},
            {"media_type": "tv", "id": 22, "name": "Dark", "first_air_date": "", "genre_ids": []},
            {"media_type": "person", "id": 3, "name": "A"}]})

    tmdb = Tmdb(client(handler), lambda: "t0k")
    found = asyncio.run(tmdb.search("heat"))
    assert [(t["media"], t["tmdb_id"], t["year"], t["genres"]) for t in found] == [
        ("movie", 11, 1995, ["Crime"]), ("series", 22, None, [])]
    count = len(seen)
    asyncio.run(tmdb.search("heat"))
    assert len(seen) == count


@pytest.mark.parametrize("token,status,code", [("", 200, Code.DEP_NOT_CONFIGURED), ("x", 401, Code.DEP_AUTH_REJECTED), ("x", 500, Code.DEP_ERROR)])
def test_failures_are_numbered(token, status, code):
    tmdb = Tmdb(client(lambda request: httpx.Response(status, json={})), lambda: token)
    with pytest.raises(TmdbError) as failed:
        asyncio.run(tmdb.search("heat"))
    assert failed.value.code == code
```

- [ ] **Step 2: Implement `tmdb.py`.** Base `https://api.themoviedb.org/3`, header `Authorization: Bearer <token>`, `timeout=6`, `follow_redirects=False`. Core:

```python
    async def _get(self, path: str, ttl: float, **params) -> dict:
        token = self._token()
        if not token:
            raise TmdbError(Code.DEP_NOT_CONFIGURED)
        key = (path, tuple(sorted(params.items())))
        hit = self._cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        try:
            response = await self._client.get(BASE + path, params=params, timeout=6, follow_redirects=False,
                                              headers={"Authorization": f"Bearer {token}"})
        except httpx.TimeoutException:
            raise TmdbError(Code.DEP_TIMEOUT) from None
        except httpx.HTTPError:
            raise TmdbError(Code.DEP_UNAVAILABLE) from None
        if response.status_code in (401, 403):
            raise TmdbError(Code.DEP_AUTH_REJECTED)
        if response.status_code != 200:
            raise TmdbError(Code.DEP_ERROR)
        try:
            body = response.json()
        except ValueError:
            raise TmdbError(Code.DEP_ERROR) from None
        if len(self._cache) >= 500:
            self._cache.pop(next(iter(self._cache)))
        self._cache[key] = (time.monotonic() + ttl, body)
        return body
```

Endpoints: `/search/multi?query=` (ttl 600, drop `include_adult`), `/genre/movie/list` and `/genre/tv/list` (ttl 86400), `/movie/{id}` and `/tv/{id}`, `/tv/{id}/season/{n}` (returns `[{"season", "episode", "name", "air_date"}]`), `/movie/{id}/recommendations` and `/tv/{id}/recommendations`, `/authentication` for `check` (ttl 0). `seasons` returns `[{"season", "name", "episode_count"}]` from `/tv/{id}`. Map `tv` to `series`. Truncate `name` to 300 and `overview` to 2000; accept `poster_path` only if it matches `^/[A-Za-z0-9_.-]+$`.

- [ ] **Step 3: Run** `uv run pytest tests/test_watch_tmdb.py -q`. Expected: pass.

---

### Task 3: Recommendations and statistics

**Files:**
- Create: `apps/stronghold/src/watch/insights.py`
- Test: `apps/stronghold/tests/test_watch_insights.py`

**Interfaces:** Consumes `rules.view`, `Tmdb.recommendations`. Produces `async recommend(titles, hidden: set[str], tmdb) -> {"items": [...], "watchlist": [...], "note": str}` and `stats(titles, today: date) -> dict`.

- [ ] **Step 1: Write the failing test**

```python
import asyncio
from datetime import date

from src.watch import insights


def title(name, tmdb_id, rating=None, status="watched", media="movie", log=()):
    return {"id": f"{tmdb_id:032x}", "media": media, "tmdb_id": tmdb_id, "name": name, "rating": rating,
            "status": status, "genres": ["Crime"], "episodes": {}, "log": list(log), "updated_at": name}


class FakeTmdb:
    async def recommendations(self, media, tmdb_id):
        shared = {"media": "movie", "tmdb_id": 100, "name": "Both", "score": 5.0}
        single = {"media": "movie", "tmdb_id": 101, "name": "One", "score": 9.0}
        seen = {"media": "movie", "tmdb_id": 2, "name": "Seen", "score": 9.9}
        hidden = {"media": "movie", "tmdb_id": 102, "name": "Hidden", "score": 9.9}
        return [shared, single, seen, hidden] if tmdb_id == 1 else [shared]


def test_ranking_and_filtering():
    mine = [title("A", 1, 9), title("B", 2, 8), title("Low", 3, 4), title("Later", 4, status="watchlist")]
    out = asyncio.run(insights.recommend(mine, {"movie:102"}, FakeTmdb()))
    assert [i["name"] for i in out["items"]] == ["Both", "One"]
    assert sorted(out["items"][0]["because"]) == ["A", "B"]
    assert [i["name"] for i in out["watchlist"]] == ["Later"]


def test_no_seeds_says_so():
    out = asyncio.run(insights.recommend([title("Low", 3, 4)], set(), FakeTmdb()))
    assert out["items"] == [] and "Rate" in out["note"]


def test_stats():
    out = insights.stats([title("A", 1, 9, log=[{"date": "2026-11-02"}]), title("B", 2, 6)], date(2026, 12, 5))
    assert out["by_status"]["watched"] == 2 and out["average_rating"] == 7.5
    assert out["ratings"]["9"] == 1 and out["genres"][0] == {"genre": "Crime", "count": 2}
    assert len(out["months"]) == 12 and out["months"][-2] == {"month": "2026-11", "count": 1}
```

- [ ] **Step 2: Implement.** Seeds: `view(t)["effective_rating"] >= 8` and `tmdb_id`, newest `updated_at` first, first 10. Fetch with `asyncio.gather`. Exclude keys `f"{media}:{tmdb_id}"` of every library title (watchlist ones are returned in `watchlist` instead) and hidden keys. Sort by `(len(because), score)` descending, cut to 30. `note` is `"Rate a few titles 4 stars or more to get suggestions."` with no seeds, else `""`. `stats` returns `total`, `by_media`, `by_status`, `average_rating` (1 decimal or `None`), `ratings` (`"1"` to `"10"`, effective rating rounded), `genres` (top 8, status not `watchlist`), `months` (12 entries ending in `today`'s month, counting log rows).

- [ ] **Step 3: Run** `uv run pytest tests/test_watch_insights.py -q`. Expected: pass.

---

### Task 4: Shares

**Files:**
- Create: `apps/stronghold/src/watch/shares.py`
- Test: `apps/stronghold/tests/test_watch_shares.py`

**Interfaces:** Produces `WatchShares(docs)`:
- `create(owner, owner_name, list_title, titles, include_reviews, *, recipient: tuple[str, str] | None, expires_in_days: int | None) -> tuple[dict, str | None]` (share, link token shown once)
- `sent(uid)`, `received(uid) -> list[dict]` (without `rows`)
- `get(uid, share_id) -> dict` (owner or recipient)
- `public(token) -> dict`
- `delete(uid, share_id)`; owner or recipient
- `purge(uid)`; removes sent and received

- [ ] **Step 1: Write the failing test**

```python
import asyncio

import pytest
from src.watch.rules import WatchError
from src.watch.shares import WatchShares
from tests.conftest import FakeDbGateway

ROWS = [{"media": "movie", "tmdb_id": 1, "name": "Heat", "year": 1995, "genres": [], "poster_path": "",
         "status": "watched", "rating": 9, "review": "secret", "episodes": {}, "log": []}]


def run(coro):
    return asyncio.run(coro)


def test_account_share_access_and_reviews_left_out():
    shares = WatchShares(FakeDbGateway())
    share, token = run(shares.create("u-1", "ana", "Mine", ROWS, False, recipient=("u-2", "bo"), expires_in_days=None))
    assert token is None
    got = run(shares.get("u-2", share["id"]))
    assert "review" not in got["rows"][0] and "log" not in got["rows"][0]
    with pytest.raises(WatchError):
        run(shares.get("u-3", share["id"]))


def test_link_expires_and_revokes():
    docs = FakeDbGateway()
    shares = WatchShares(docs)
    share, token = run(shares.create("u-1", "ana", "Mine", ROWS, True, recipient=None, expires_in_days=1))
    assert run(shares.public(token))["rows"][0]["review"] == "secret"
    assert token not in str(docs.records)
    for doc in docs.records.values():
        doc["expires_at"] = "2000-01-01T00:00:00+00:00"
    with pytest.raises(WatchError):
        run(shares.public(token))
    run(shares.delete("u-1", share["id"]))
    assert docs.records == {}
```

- [ ] **Step 2: Implement.** Collection `watch_shares`. A link share's key is `sha256(token)` with `token = secrets.token_urlsafe(32)`; an account share's key is its id. Document: `key, owner, id (uuid4 hex), owner_name, recipient_uid ("" for a link), recipient_name, title (1 to 120), count, rows, include_reviews, created_at, expires_at (or None)`. Row fields are exactly `media, tmdb_id, name, year, genres, poster_path, status, rating` (effective rating) plus `review` when included. Refuse over 500 rows or an empty list (422), 50 unexpired shares sent (422), sharing to oneself (422). Expired shares are treated as missing (404 `"No such share."`) and not counted. `_by_id` queries `{"id": share_id}`.

- [ ] **Step 3: Run** `uv run pytest tests/test_watch_shares.py -q`. Expected: pass.

---

### Task 5: Stronghold routes and wiring

**Files:**
- Create: `apps/stronghold/src/watch/routes.py`
- Modify: `apps/stronghold/src/api.py` (beside `app.state.shares` and the router list), `apps/stronghold/README.md` (route table row for `/watch/...`)
- Test: `apps/stronghold/tests/test_watch_routes.py` (use the client fixture and auth helpers the way `tests/test_templates.py` does)

**Interfaces:** Produces the spec's route table. `app.state.watch`, `app.state.watch_shares`, `app.state.tmdb`, `app.state.tmdb_token`. Routers: `routes.router` (`/watch`), `routes.admin_router` (`/admin/watch-settings`).

Bodies:

| Route | Body | Answer |
|---|---|---|
| `POST /watch/titles` | `{media, tmdb_id?, name?, year?, status?}` | title view; 201 new, 200 existing. With `tmdb_id`, fields come from `tmdb.details`; without, `name` is required |
| `PATCH /watch/titles/{id}` | `{updated_at, status?, rating?, review?}` | title view |
| `PUT .../episodes/{season}/{episode}` | `{name?, rating?, review?}` | title view |
| `POST .../log` | `{date, season?, episode?, note?}` | title view |
| `POST /watch/recommendations/hide` | `{media, tmdb_id}` | 204 |
| `POST /watch/shares` | `{title, ids?, include_reviews, recipient?, link?, expires_in_days?: 1,7,30,null}` | `{share, token}`; `ids` absent means all titles |
| `GET /watch/shares` | | `{sent, received}` |
| `GET, PUT /admin/watch-settings` | `{token}` | `{token_set}` only |
| `POST /admin/watch-settings/test` | | `{ok, message}` |

Rules: `TmdbError` becomes HTTP 503 with `Failure(code, "tmdb").text` as detail; `WatchError` becomes its status. Resolve a recipient with `request.app.state.platform.uid_for_username`; unknown, failed lookup, or a block (`app.state.brain_shares.is_blocked(recipient_uid, sender_uid)`) all answer 404 `"No such recipient."`. `/watch/shares/public/{token}` takes no requester and checks `^[A-Za-z0-9_-]{40,64}$`; check `src/service_auth.py` and `src/api.py` for how `/shares/public/` is exempted and add the same for this path. `DELETE /watch/accounts/{uid}` calls both purges; guard it the way `/templates/accounts/{uid}` is guarded. Register fixed paths before `{id}` paths. Create the TMDB `httpx.AsyncClient` with `trust_env=False` and append it to `clients`.

- [ ] **Step 1: Write the failing tests:** add manual title then list it; second account gets 404 on that id; rating 11 gets 422; search without a token gets 503 with "1001" in the detail; admin GET never returns the token after PUT; purge empties the account; public share readable without a requester.
- [ ] **Step 2: Implement routes and wiring.**
- [ ] **Step 3: Run** `uv run pytest tests/test_watch_routes.py tests/test_schema.py -q`. Expected: pass.

---

### Task 6: Agent tools

**Files:**
- Create: `apps/stronghold/src/mcp_tools/watch_tools.py`
- Modify: `apps/stronghold/src/mcp_tools/server.py`, `apps/legion/agents/ember.json`
- Test: `apps/stronghold/tests/test_mcp_watch_tools.py` (follow `tests/test_mcp_ticket_tools.py`)

**Interfaces:** `WatchTools(store, tmdb)`, methods take `account` first, return `{"ok": bool, "message": str, ...}`. Tools registered with `run_account` wrapped in `guarded("treasury")` (`structured(treasury_account(...))`).

| Tool | Arguments |
|---|---|
| `tool_watch_search` | `query` |
| `tool_watch_list` | `media?`, `status?`, `min_stars?`, `genre?`, `limit=30` |
| `tool_watch_get` | `title_id` |
| `tool_watch_rate` | `title_id?` or `tmdb_id?` + `media`, or `name` + `media` + `year?` (manual); `stars?`, `review?`, `season?`, `episode?`, `watched_on?` |
| `tool_watch_setStatus` | same target arguments, `status` |
| `tool_watch_recommend` | none |
| `tool_watch_stats` | none |
| `tool_watch_remove` | `title_id`, `what: "title" \| "rating" \| "log"`, `row_id?`, `season?`, `episode?` |

Annotations: search, list, get, recommend, stats `readOnlyHint=True`; remove `destructiveHint=True`. `openWorldHint=True` for search and recommend.

Stars conversion, with its test:

```python
def to_rating(stars: float) -> int:
    doubled = stars * 2
    if doubled != int(doubled) or not 1 <= doubled <= 10:
        raise WatchError(422, "Stars run from 0.5 to 5 in halves.")
    return int(doubled)
```

A write never matches by name against the library: `name` always means a new manual title. Every result that carries names, overviews or reviews is fenced with the same `_fence` shape as `ticket_tools.py`, source `"watch record"`. A `TmdbError` answers `Failure(code, "tmdb").text`. `WatchError` answers `{"ok": False, "message": str(error)}`. `recommend` message lists the taste summary (top genres, average stars, five best-rated names), then candidates with "because", then the watchlist.

Docstring of `tool_watch_rate`: "Record the user's own rating, review or watch date for a movie, series or episode. Give title_id or tmdb_id from tool_watch_search. Only pass stars or review text the user stated."

`ember.json`: add `"stronghold__tool_watch_*"` beside `"stronghold__tool_ticket_*"` and append to `instructions`: " For what the user watched, their ratings, watchlist and what to watch next, use the stronghold__tool_watch_* tools; never invent a rating the user did not state." Agents may have saved server copies that hide this file change; check Legion Admin before judging a live test.

- [ ] **Step 1: Write tests:** `to_rating(4.5) == 9` and `to_rating(4.2)` raises; rate by manual name creates a title with stars; `get` of another account answers `ok: False`; names come back fenced.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run** `uv run pytest tests/test_mcp_watch_tools.py -q`. Expected: pass.

---

### Task 7: Portcullis

**Files:**
- Create: `apps/portcullis/src/routes/watch.py`, `apps/portcullis/src/routes/stronghold_watch_settings.py`
- Modify: `apps/portcullis/src/app.py`, `apps/portcullis/src/routes/admin.py` (purge list: add `("watch", "Watch history")`)
- Test: `apps/portcullis/tests/test_watch.py` (follow `tests/test_templates.py`)

**Interfaces:** `watch.router` prefix `/api/watch`; `watch.public_router` prefix `/api/shared-watch`; `watch.page_router` `GET /shared-watch/{token}`.

- Each spec route is declared explicitly with `require_permission(CHAT_USE)` and `pass_on`, as in `routes/templates.py`. Path patterns: ids `^[0-9a-f]{32}$`, season and episode integers. No catch-all route.
- `routes/stronghold_watch_settings.py` copies `stronghold_usage_settings.py`: `/api/admin/stronghold-watch-settings` (GET, PUT, POST `/test`), `SETTINGS_MANAGE`, log action `"settings.watch"` with text "Changed the TMDB token".
- Public read and page copy `routes/shares.py` `_read`, `read_shared_chat` and `shared_chat_page`: same limiter, same token pattern, `no-store`, `noindex`, the same `_PAGE_CSP`, everything through `html.escape`. The page lists name, year, status, stars and review. No posters.
- Check how `/shared/{token}` is listed as public (auth middleware, traffic log redaction of the token) and add the new paths the same way.

- [ ] **Step 1: Write tests:** logged-out gets 401; a title route reaches Stronghold; `DELETE /api/watch/accounts/x` is 404 or 405 and reaches nothing; account deletion sends `DELETE /watch/accounts/<uid>`; public page escapes `<script>` in a title.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run** in `apps/portcullis`: `uv run pytest tests/test_watch.py -q`. Expected: pass.

---

### Task 8: Stronghold Admin "Watched" settings

**Files:**
- Create: `apps/stronghold_admin/src/api/WatchSettingsClient.ts`, `apps/stronghold_admin/src/views/WatchSettingsView.vue`, `apps/stronghold_admin/src/views/WatchSettingsView.test.ts`
- Modify: `apps/stronghold_admin/src/router/pages.ts` and `index.ts` (route `/watch-settings`, label "Watched", `settings.manage`)

**Interfaces:** `watchSettingsClient.get(): Promise<{token_set: boolean}>`, `.save(token: string)`, `.test(): Promise<{ok: boolean; message: string}>`, shaped like `UsageSettingsClient.ts`.

One `SettingsPanel` with `PanelHelp`, a `FieldLabel` + `PasswordInput` for "TMDB API read access token", status text with icon ("Token saved" or "No token"), Save, Test, "Remove token" (confirm, Cancel focused), `ActionMessage` for results, the attribution sentence. Busy buttons keep their size, spinner replaces the icon.

- [ ] **Step 1: Write test:** the view never shows a saved token value; Save sends the typed token and clears the field.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run** in `apps/stronghold_admin`: `pnpm exec vitest run src/views/WatchSettingsView.test.ts src/router`. Expected: pass.

---

### Task 9: Star rating, Ember client and store

**Files:**
- Create: `libs/citadel_ui/src/components/StarRating.vue`; export from `libs/citadel_ui/src/index.ts`
- Create: `apps/ember/src/features/watched/api/WatchedClient.ts`, `apps/ember/src/features/watched/stores/watched.ts`
- Modify: `apps/ember/nginx.conf` (`img-src 'self' data: blob: https://image.tmdb.org`)
- Test: `apps/ember/src/features/watched/StarRating.test.ts`, `apps/ember/src/features/watched/stores/watched.test.ts`

**Interfaces:**
- `<StarRating :model-value="number | null" :readonly="boolean" label="string" @update:model-value>`; value 1 to 10, `null` = unrated.
- `watchedClient` mirrors Task 5 routes under `/api/watch` with `apiRequest`. Types `WatchTitle` (Task 1 view), `Found`, `Recommendation`, `WatchStats`, `WatchShare`.
- `useWatchedStore()`: `titles, loading, error, load(), add(input), save(id, changes), rateEpisode(...), logWatch(...), remove(id)`. A 409 reloads that title and sets `error` to the server text. A response that arrives after a newer request is ignored.

- [ ] **Step 1: Write the failing test**

```ts
import { mount } from "@vue/test-utils";
import { StarRating } from "@citadel/ui";
import { expect, it } from "vitest";

const slider = (value: number | null) => mount(StarRating, { props: { modelValue: value, label: "Rating" } }).get('[role="slider"]');

it("states the value and steps by half a star", async () => {
  const wrapper = mount(StarRating, { props: { modelValue: 7, label: "Rating" } });
  const control = wrapper.get('[role="slider"]');
  expect(control.attributes("aria-valuetext")).toBe("3.5 of 5 stars");
  await control.trigger("keydown", { key: "ArrowRight" });
  await control.trigger("keydown", { key: "Delete" });
  expect(wrapper.emitted("update:modelValue")).toEqual([[8], [null]]);
});

it("says when unrated", () => {
  expect(slider(null).attributes("aria-valuetext")).toBe("Not rated");
});
```

- [ ] **Step 2: Implement `StarRating.vue`:** one focusable `role="slider"` (`aria-valuemin="0"`, `aria-valuemax="10"`), five star SVGs, each with two click halves (touch target 44px tall). ArrowLeft/Down minus 1 (floor 1), ArrowRight/Up plus 1 (cap 10), Home 1, End 10, Delete/Backspace `null`. `readonly` drops tabindex and handlers and uses `role="img"` with `aria-label`. Tokens only for colour and radius.
- [ ] **Step 3: Write store tests** (add inserts at top; 409 reloads), then implement client and store like `features/sharing/`.
- [ ] **Step 4: Run** in `apps/ember`: `pnpm exec vitest run src/features/watched`. Expected: pass.

---

### Task 10: Ember page

**Files:**
- Create in `apps/ember/src/features/watched/`: `WatchedView.vue`, `components/LibraryTab.vue` (also serves Watchlist), `components/TitleCard.vue`, `components/TitleDrawer.vue`, `components/EpisodeList.vue`, `components/AddTitle.vue`, `components/ForYouTab.vue`, `components/StatsTab.vue`, `components/SharedTab.vue`, `components/ShareDialog.vue`
- Modify: `apps/ember/src/router/index.ts`, `apps/ember/src/router/pages.ts` (after Brain: `to: "/watched"`, label "Watched", description "Rate the movies and series you watched and find the next one.", `chat.use`, film icon `["M4 4h16v16H4z", "M8 4v16", "M16 4v16", "M4 12h16"]`)
- Test: `apps/ember/src/features/watched/WatchedView.test.ts`

Read `ember-page-layouts` and `ember-shared-components` first; use `PageLayout`, `RecordDrawer`, `ConfirmModal`, `BaseModal`, `ToggleSwitch`, `ActionMessage`, `StatTile`, `StarRating` from `@citadel/ui`.

Behaviour:
- Tabs Library, Watchlist, For you, Stats, Shared with real tab semantics; the tab is in the query (`?tab=`).
- Library: poster grid (`https://image.tmdb.org/t/p/w342<poster_path>`, `loading="lazy"`, fixed 2:3 box, name placeholder without poster), filters (media, status, stars, genre, search), "Add title" and "Share".
- AddTitle: debounced search (300 ms, stale answers ignored); "Add manually" form; a 503 shows the "TMDB is not configured" text and keeps manual entry.
- TitleDrawer: status, stars, review (draft with Save), watch log with date input (default today), Delete in a danger zone. Series: seasons from TMDB, episode rows load per season; manual series takes season and episode numbers. An average is labelled "episode average".
- Watchlist: "Mark watched" sets status and logs today.
- For you: card with "Because you liked ...", "Add to watchlist", "Hide".
- Stats: `StatTile`s plus plain CSS bars for rating spread and months, each with a text value.
- Shared: received lists (open, add row to watchlist), sent lists and links (revoke). ShareDialog: all or current filter, name, "Include reviews" off, username or link with expiry; the link is shown once with `CopyButton`, built as `<server origin>/shared-watch/<token>` the same way chat share links are.
- Every tab has loading, empty and error states. Footer on Library and For you carries the attribution sentence.
- Below 768px: grid of 2 or 3 columns, drawer full screen, nothing needs hover.

- [ ] **Step 1: Write tests:** tabs switch and set the query; Library renders titles from a mocked client; search failure 503 still offers manual add; delete dialog focuses Cancel.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run** `pnpm exec vitest run src/features/watched src/router`, then `pnpm exec vue-tsc -b`. Expected: pass.

---

### Task 11: Look at it, record, commit

- [ ] Open the page with the Browser pane against the dev server (port 26506) if a Portcullis is reachable; check one desktop width and 375px, light and dark. If none is reachable, say so.
- [ ] Add a "Watched page" row to the pages list in `apps/ember/README.md` if the README lists pages.
- [ ] Commit only the files of this plan: `git add <files> && git commit -m "feat(watched): rate movies and series, with agent tools"`. No push.
- [ ] Report: what changed, tests run, not run (full suites, Docker, live TMDB, installer rebuild). Remind: every Ember change also needs the installer rebuilt and the web app published; ask before doing either.

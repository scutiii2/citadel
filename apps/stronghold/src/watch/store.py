"""Title storage in Treasury documents."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4

from src.document_store import DocumentStore
from src.schema.models import WatchTitleDoc
from src.watch import rules

TITLES = "watch_titles"
HIDDEN = "watch_hidden"
_PAGE = 500


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _effective(title: dict[str, Any]) -> float | None:
    return rules.view(title)["effective_rating"]


def _episode_numbers(season: int, episode: int) -> None:
    if not 0 <= season <= 200:
        raise rules.WatchError(422, "Season must be 0 to 200.")
    if not 1 <= episode <= 5000:
        raise rules.WatchError(422, "Episode must be 1 to 5000.")


# shortcut: one lock per process; add a version field and a retry if Stronghold ever runs more than one replica.
class WatchStore:
    def __init__(self, docs: DocumentStore) -> None:
        self._docs = docs
        self._lock = asyncio.Lock()

    async def add(self, owner: str, fields: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Add a title for the owner. Returns (title, created)."""
        status = fields.get("status") or "watchlist"
        if status not in rules.STATUSES:
            raise rules.WatchError(422, "Unknown status.")
        tmdb_id = int(fields["tmdb_id"]) if fields.get("tmdb_id") else None
        async with self._lock:
            if tmdb_id:
                existing = await self._docs.query(
                    TITLES, {"owner": owner, "media": fields["media"], "tmdb_id": tmdb_id}, limit=1)
                if existing:
                    return existing[0], False
            if len(await self.all(owner)) >= rules.MAX_TITLES:
                raise rules.WatchError(422, f"Maximum {rules.MAX_TITLES} titles reached.")
            title_id = uuid4().hex
            now = _now()
            title = dict(
                key=f"{owner}:{title_id}", id=title_id, owner=owner,
                media=fields["media"], tmdb_id=tmdb_id,
                name=fields.get("name") or "", year=fields.get("year"),
                genres=fields.get("genres") or [], overview=fields.get("overview") or "",
                poster_path=fields.get("poster_path") or "",
                status=status, rating=None, review="", episodes={}, log=[],
                created_at=now, updated_at=now,
            )
            await self._save(title)
            return title, True

    async def _save(self, title: dict[str, Any]) -> None:
        WatchTitleDoc.model_validate(title)
        await self._docs.put(TITLES, title["key"], title)

    async def get(self, owner: str, title_id: str) -> dict[str, Any]:
        doc = await self._docs.get(TITLES, f"{owner}:{title_id}")
        if doc is None:
            raise rules.WatchError(404, "No such title.")
        return doc

    async def all(self, owner: str) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        while True:
            page = await self._docs.query(TITLES, {"owner": owner}, limit=_PAGE, offset=len(result))
            result.extend(page)
            if len(page) < _PAGE:
                return result

    async def list(
        self, owner: str, *, media: str | None = None, status: str | None = None,
        min_rating: float | None = None, genre: str | None = None,
        q: str | None = None, sort: str = "updated"
    ) -> list[dict[str, Any]]:
        titles = await self.all(owner)
        if min_rating is not None:
            titles = [t for t in titles if (_effective(t) or 0) >= min_rating]
        if media:
            titles = [t for t in titles if t["media"] == media]
        if status:
            titles = [t for t in titles if t["status"] == status]
        if genre:
            wanted = genre.casefold()
            titles = [t for t in titles if wanted in (g.casefold() for g in t["genres"])]
        if q:
            wanted = q.casefold()
            titles = [t for t in titles if wanted in t["name"].casefold()]
        if sort == "name":
            return sorted(titles, key=lambda t: t["name"].casefold())
        if sort == "rating":
            return sorted(titles, key=lambda t: _effective(t) or 0, reverse=True)
        if sort == "year":
            return sorted(titles, key=lambda t: t["year"] or 0, reverse=True)
        return sorted(titles, key=lambda t: t["updated_at"], reverse=True)

    async def _change(self, owner: str, title_id: str, apply, expected: str | None = None) -> dict[str, Any]:
        async with self._lock:
            title = await self.get(owner, title_id)
            if expected is not None and expected != title["updated_at"]:
                raise rules.WatchError(409, "This title changed meanwhile. Reload and try again.")
            apply(title)
            title["updated_at"] = _now()
            await self._save(title)
            return title

    async def patch(self, owner: str, title_id: str, changes: dict[str, Any], updated_at: str | None) -> dict[str, Any]:
        def apply(title: dict[str, Any]) -> None:
            if "rating" in changes:
                title["rating"] = rules.rating(changes["rating"])
                if title["media"] == "movie" and title["rating"] is not None:
                    title["status"] = "watched"
            if "review" in changes:
                title["review"] = rules.review(changes["review"])
            if "status" in changes:
                if changes["status"] not in rules.STATUSES:
                    raise rules.WatchError(422, "Unknown status.")
                title["status"] = changes["status"]
        return await self._change(owner, title_id, apply, updated_at)

    async def set_episode(self, owner: str, title_id: str, season: int, episode: int,
                          changes: dict[str, Any]) -> dict[str, Any]:
        def apply(title: dict[str, Any]) -> None:
            if title["media"] != "series":
                raise rules.WatchError(422, "Not a series.")
            _episode_numbers(season, episode)
            key = f"{season}x{episode}"
            data = title["episodes"].get(key) or {"name": "", "rating": None, "review": ""}
            if "name" in changes:
                data["name"] = str(changes["name"] or "")[:300]
            if "rating" in changes:
                data["rating"] = rules.rating(changes["rating"])
                if data["rating"] is not None and title["status"] == "watchlist":
                    title["status"] = "watching"
            if "review" in changes:
                data["review"] = rules.review(changes["review"])
            title["episodes"][key] = data
            if len(title["episodes"]) > rules.MAX_EPISODES:
                raise rules.WatchError(422, f"Maximum {rules.MAX_EPISODES} episodes reached.")
        return await self._change(owner, title_id, apply)

    async def remove_episode(self, owner: str, title_id: str, season: int, episode: int) -> dict[str, Any]:
        def apply(title: dict[str, Any]) -> None:
            if title["episodes"].pop(f"{season}x{episode}", None) is None:
                raise rules.WatchError(404, "No such episode entry.")
        return await self._change(owner, title_id, apply)

    async def add_log(self, owner: str, title_id: str, day: date, season: int | None = None,
                      episode: int | None = None, note: str = "") -> dict[str, Any]:
        def apply(title: dict[str, Any]) -> None:
            watched = rules.watched_on(day)
            if (season is None) != (episode is None):
                raise rules.WatchError(422, "Give both season and episode, or neither.")
            if season is not None:
                if title["media"] != "series":
                    raise rules.WatchError(422, "Not a series.")
                _episode_numbers(season, episode)
            if len(title["log"]) >= rules.MAX_LOG:
                raise rules.WatchError(422, f"Maximum {rules.MAX_LOG} log rows reached.")
            title["log"].append({"id": uuid4().hex, "date": watched, "season": season,
                                 "episode": episode, "note": (note or "")[:500]})
            if title["media"] == "movie":
                title["status"] = "watched"
            elif season is not None and title["status"] == "watchlist":
                title["status"] = "watching"
        return await self._change(owner, title_id, apply)

    async def remove_log(self, owner: str, title_id: str, row_id: str) -> dict[str, Any]:
        def apply(title: dict[str, Any]) -> None:
            kept = [row for row in title["log"] if row["id"] != row_id]
            if len(kept) == len(title["log"]):
                raise rules.WatchError(404, "No such log row.")
            title["log"] = kept
        return await self._change(owner, title_id, apply)

    async def delete(self, owner: str, title_id: str) -> None:
        async with self._lock:
            if not await self._docs.delete(TITLES, f"{owner}:{title_id}"):
                raise rules.WatchError(404, "No such title.")

    async def hidden(self, owner: str) -> set[str]:
        doc = await self._docs.get(HIDDEN, owner)
        return set(doc.get("ids", [])) if doc else set()

    async def hide(self, owner: str, media: str, tmdb_id: int) -> None:
        async with self._lock:
            doc = await self._docs.get(HIDDEN, owner)
            if doc is None:
                doc = {"key": owner, "owner": owner, "ids": []}
                await self._docs.put(HIDDEN, owner, doc)

            key = f"{media}:{tmdb_id}"
            if key not in doc["ids"]:
                doc["ids"].append(key)
                await self._docs.put(HIDDEN, owner, doc)

    async def purge(self, owner: str) -> None:
        """Remove all titles and hidden entries for an owner."""
        async with self._lock:
            for title in await self.all(owner):
                await self._docs.delete(TITLES, title["key"])
            await self._docs.delete(HIDDEN, owner)

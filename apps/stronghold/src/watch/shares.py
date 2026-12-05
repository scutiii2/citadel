"""Watch list sharing: frozen snapshots sent to an account or behind a public link."""

from __future__ import annotations

import asyncio
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from src.document_store import DocumentStore
from src.watch import rules

SHARES = "watch_shares"
_PAGE = 500
MAX_ROWS = 500
MAX_ACTIVE = 50
TITLE_MAX = 120
_ROW = ("media", "tmdb_id", "name", "year", "genres", "poster_path", "status")
# Account uids and the storage key never leave the server.
_PRIVATE = ("key", "owner", "recipient_uid")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _live(doc: dict[str, Any]) -> bool:
    return not doc["expires_at"] or datetime.fromisoformat(doc["expires_at"]) > _now()


def _view(doc: dict[str, Any], *, rows: bool) -> dict[str, Any]:
    hidden = _PRIVATE if rows else (*_PRIVATE, "rows")
    return {**{k: v for k, v in doc.items() if k not in hidden}, "link": not doc["recipient_uid"]}


def _row(title: dict[str, Any], include_reviews: bool) -> dict[str, Any]:
    row = {field: title.get(field) for field in _ROW}
    row["rating"] = rules.view(title)["effective_rating"]
    if include_reviews:
        row["review"] = title.get("review", "")
    return row


# shortcut: one lock per process, like WatchStore.
class WatchShares:
    def __init__(self, docs: DocumentStore) -> None:
        self._docs = docs
        self._lock = asyncio.Lock()

    async def _find(self, **filters: Any) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        while True:
            page = await self._docs.query(SHARES, filters, limit=_PAGE, offset=len(found))
            found.extend(page)
            if len(page) < _PAGE:
                return found

    async def _by_id(self, uid: str, share_id: str) -> dict[str, Any]:
        for doc in await self._find(id=share_id):
            if uid in (doc["owner"], doc["recipient_uid"]):
                return doc
        raise rules.WatchError(404, "No such share.")

    async def create(
        self, owner: str, owner_name: str, list_title: str, titles: list[dict[str, Any]],
        include_reviews: bool, *, recipient: tuple[str, str] | None = None,
        expires_in_days: int | None = None
    ) -> tuple[dict[str, Any], str | None]:
        """Returns (share, link token). The token is shown only here; it is None for an account share."""
        name = list_title.strip()
        if not 1 <= len(name) <= TITLE_MAX:
            raise rules.WatchError(422, f"A list name is 1 to {TITLE_MAX} characters.")
        if not titles:
            raise rules.WatchError(422, "Cannot share an empty list.")
        if len(titles) > MAX_ROWS:
            raise rules.WatchError(422, f"Maximum {MAX_ROWS} titles per snapshot.")
        if recipient and recipient[0] == owner:
            raise rules.WatchError(422, "Cannot share to yourself.")
        async with self._lock:
            if sum(map(_live, await self._find(owner=owner))) >= MAX_ACTIVE:
                raise rules.WatchError(422, f"Maximum {MAX_ACTIVE} active shares.")
            share_id = uuid4().hex
            token = None if recipient else secrets.token_urlsafe(32)
            now = _now()
            doc = {
                "key": hashlib.sha256(token.encode()).hexdigest() if token else share_id,
                "owner": owner, "id": share_id, "owner_name": owner_name,
                "recipient_uid": recipient[0] if recipient else "",
                "recipient_name": recipient[1] if recipient else "",
                "title": name, "count": len(titles), "include_reviews": include_reviews,
                "rows": [_row(t, include_reviews) for t in titles],
                "created_at": now.isoformat(),
                "expires_at": (now + timedelta(days=expires_in_days)).isoformat() if expires_in_days else None,
            }
            await self._docs.put(SHARES, doc["key"], doc)
            return _view(doc, rows=True), token

    async def _listed(self, **filters: Any) -> list[dict[str, Any]]:
        live = [doc for doc in await self._find(**filters) if _live(doc)]
        return [_view(doc, rows=False) for doc in sorted(live, key=lambda d: d["created_at"], reverse=True)]

    async def sent(self, uid: str) -> list[dict[str, Any]]:
        return await self._listed(owner=uid)

    async def received(self, uid: str) -> list[dict[str, Any]]:
        return await self._listed(recipient_uid=uid)

    async def get(self, uid: str, share_id: str) -> dict[str, Any]:
        doc = await self._by_id(uid, share_id)
        if not _live(doc):
            raise rules.WatchError(404, "No such share.")
        return _view(doc, rows=True)

    async def public(self, token: str) -> dict[str, Any]:
        doc = await self._docs.get(SHARES, hashlib.sha256(token.encode()).hexdigest())
        if doc is None or doc["recipient_uid"] or not _live(doc):
            raise rules.WatchError(404, "No such share.")
        return _view(doc, rows=True)

    async def delete(self, uid: str, share_id: str) -> None:
        """The sender revokes; the recipient removes it from their list."""
        async with self._lock:
            doc = await self._by_id(uid, share_id)
            await self._docs.delete(SHARES, doc["key"])

    async def purge(self, uid: str) -> None:
        """Remove everything the account sent and received."""
        async with self._lock:
            for doc in [*await self._find(owner=uid), *await self._find(recipient_uid=uid)]:
                await self._docs.delete(SHARES, doc["key"])

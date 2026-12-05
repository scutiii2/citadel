"""Places and comment storage in Treasury documents."""

from __future__ import annotations

import asyncio
import re
from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4

from src.document_store import DocumentStore
from src.places import rules
from src.places.photos import PhotoFiles, content_type
from src.schema.models import PlaceDoc, PlaceCommentDoc

PLACES = "places"
COMMENTS = "place_comments"
_PAGE = 500


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# shortcut: one lock per process; add a version field and a retry if Stronghold ever runs more than one replica.
class PlaceStore:
    def __init__(self, docs: DocumentStore, photos: PhotoFiles) -> None:
        self._docs = docs
        self._photos = photos
        self._lock = asyncio.Lock()

    async def _put(self, collection: str, model: type, doc: dict[str, Any]) -> None:
        model.model_validate(doc)
        await self._docs.put(collection, doc["key"], doc)

    async def add(self, owner: str, fields: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        osm_ref = rules.text(fields.get("osm_ref") or "", 40, "The OpenStreetMap reference")
        if osm_ref and not re.fullmatch(r"(node|way|relation)/\d{1,20}", osm_ref):
            raise rules.PlaceError(422, "Unknown OpenStreetMap reference.")
        values = dict(
            name=rules.text(fields.get("name"), 200, "A name", required=True),
            category=rules.choice(fields.get("category") or "other", rules.CATEGORIES, "category"),
            tags=rules.tags(fields.get("tags") or []),
            lat=rules.coordinate(fields.get("lat"), 90, "Latitude"),
            lon=rules.coordinate(fields.get("lon"), 180, "Longitude"),
            address=rules.text(fields.get("address") or "", 500, "An address"),
            status=rules.choice(fields.get("status") or "want", rules.STATUSES, "status"),
        )
        async with self._lock:
            if osm_ref:
                found = await self._docs.query(PLACES, {"owner": owner, "osm_ref": osm_ref}, limit=1)
                if found:
                    return found[0], False
            if len(await self._all(PLACES, {"owner": owner})) >= rules.MAX_PLACES:
                raise rules.PlaceError(422, f"Maximum {rules.MAX_PLACES} places reached.")
            pid, now = uuid4().hex, _now()
            place = dict(key=f"{owner}:{pid}", id=pid, owner=owner, osm_ref=osm_ref, rating=None,
                         visits=[], created_at=now, updated_at=now, **values)
            await self._put(PLACES, PlaceDoc, place)
            return place, True

    async def _all(self, collection: str, filters: dict[str, Any]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        while True:
            page = await self._docs.query(collection, filters, limit=_PAGE, offset=len(result))
            result.extend(page)
            if len(page) < _PAGE:
                return result

    async def list(self, owner: str, *, category=None, status=None, min_rating=None, tag=None,
                   q: str | None = None, sort="updated") -> list[dict[str, Any]]:
        places = await self._all(PLACES, {"owner": owner})
        if category:
            places = [p for p in places if p["category"] == category]
        if status:
            places = [p for p in places if p["status"] == status]
        if min_rating is not None:
            places = [p for p in places if (p["rating"] or 0) >= min_rating]
        if tag:
            wanted = tag.casefold()
            places = [p for p in places if wanted in (t.casefold() for t in p["tags"])]
        if q:
            wanted = q.casefold()
            places = [p for p in places
                      if wanted in p["name"].casefold() or wanted in p["address"].casefold()
                      or any(wanted in t.casefold() for t in p["tags"])]
        if sort == "name":
            return sorted(places, key=lambda p: p["name"].casefold())
        if sort == "rating":
            return sorted(places, key=lambda p: p["rating"] or 0, reverse=True)
        return sorted(places, key=lambda p: p["updated_at"], reverse=True)

    async def get(self, owner: str, place_id: str) -> dict[str, Any]:
        doc = await self._docs.get(PLACES, f"{owner}:{place_id}")
        if doc is None:
            raise rules.PlaceError(404, "No such place.")
        return doc

    async def _change(self, owner: str, place_id: str, apply, expected: str | None = None) -> dict[str, Any]:
        async with self._lock:
            place = await self.get(owner, place_id)
            if expected is not None and expected != place["updated_at"]:
                raise rules.PlaceError(409, "This place changed meanwhile. Reload and try again.")
            apply(place)
            place["updated_at"] = _now()
            await self._put(PLACES, PlaceDoc, place)
            return place

    async def patch(self, owner: str, place_id: str, changes: dict[str, Any], updated_at: str | None) -> dict[str, Any]:
        def apply(place: dict[str, Any]) -> None:
            if "name" in changes:
                place["name"] = rules.text(changes["name"], 200, "A name", required=True)
            if "category" in changes:
                place["category"] = rules.choice(changes["category"], rules.CATEGORIES, "category")
            if "tags" in changes:
                place["tags"] = rules.tags(changes["tags"])
            if "lat" in changes:
                place["lat"] = rules.coordinate(changes["lat"], 90, "Latitude")
            if "lon" in changes:
                place["lon"] = rules.coordinate(changes["lon"], 180, "Longitude")
            if "address" in changes:
                place["address"] = rules.text(changes["address"], 500, "An address")
            if "status" in changes:
                place["status"] = rules.choice(changes["status"], rules.STATUSES, "status")
            if "rating" in changes:
                place["rating"] = rules.rating(changes["rating"])
                if place["rating"] is not None:
                    place["status"] = "visited"
        return await self._change(owner, place_id, apply, updated_at)

    async def add_visit(self, owner: str, place_id: str, day: date, note: str = "") -> dict[str, Any]:
        def apply(place: dict[str, Any]) -> None:
            if len(place["visits"]) >= rules.MAX_VISITS:
                raise rules.PlaceError(422, f"Maximum {rules.MAX_VISITS} visits reached.")
            place["visits"].append({"id": uuid4().hex, "date": rules.visited_on(day),
                                    "note": rules.text(note, 1000, "A note")})
            place["status"] = "visited"
        return await self._change(owner, place_id, apply)

    async def remove_visit(self, owner: str, place_id: str, visit_id: str) -> dict[str, Any]:
        def apply(place: dict[str, Any]) -> None:
            kept = [v for v in place["visits"] if v["id"] != visit_id]
            if len(kept) == len(place["visits"]):
                raise rules.PlaceError(404, "No such visit.")
            place["visits"] = kept
        return await self._change(owner, place_id, apply)

    async def comments(self, owner: str, pid: str) -> list[dict[str, Any]]:
        await self.get(owner, pid)
        result = await self._all(COMMENTS, {"owner": owner, "place_id": pid})
        return sorted(result, key=lambda c: c["created_at"], reverse=True)

    async def add_comment(self, owner: str, pid: str, text: str) -> dict[str, Any]:
        async with self._lock:
            await self.get(owner, pid)
            if len(await self._all(COMMENTS, {"owner": owner, "place_id": pid})) >= rules.MAX_COMMENTS:
                raise rules.PlaceError(422, f"Maximum {rules.MAX_COMMENTS} comments reached.")
            cid = uuid4().hex
            now = _now()
            comment = dict(key=f"{owner}:{cid}", id=cid, owner=owner, place_id=pid,
                           text=rules.text(text, 5000, "A comment"), photos=[], created_at=now,
                           updated_at=now)
            await self._put(COMMENTS, PlaceCommentDoc, comment)
            return comment

    async def edit_comment(self, owner: str, pid: str, cid: str, text: str) -> dict[str, Any]:
        async with self._lock:
            comment = await self._comment(owner, pid, cid)
            comment["text"] = rules.text(text, 5000, "A comment")
            comment["updated_at"] = _now()
            await self._put(COMMENTS, PlaceCommentDoc, comment)
            return comment

    async def delete_comment(self, owner: str, pid: str, cid: str) -> None:
        async with self._lock:
            comment = await self._comment(owner, pid, cid)
            for photo in list(comment.get("photos", [])):
                await self._photos.delete(owner, photo["id"])
            if not await self._docs.delete(COMMENTS, f"{owner}:{cid}"):
                raise rules.PlaceError(404, "No such comment.")

    async def _comment(self, owner: str, pid: str, cid: str) -> dict[str, Any]:
        comment = await self._docs.get(COMMENTS, f"{owner}:{cid}")
        if comment is None or comment.get("place_id") != pid:
            raise rules.PlaceError(404, "No such comment.")
        return comment

    async def add_photo(self, owner: str, pid: str, cid: str, data: bytes) -> dict[str, Any]:
        if len(data) > rules.PHOTO_BYTES:
            raise rules.PlaceError(422, "A photo is at most 5 MB.")
        kind = content_type(data)
        async with self._lock:
            comment = await self._comment(owner, pid, cid)
            if len(comment["photos"]) >= rules.MAX_PHOTOS:
                raise rules.PlaceError(422, f"A comment holds at most {rules.MAX_PHOTOS} photos.")
            mine = await self._all(COMMENTS, {"owner": owner})
            if sum(p["bytes"] for c in mine for p in c.get("photos", [])) + len(data) > rules.QUOTA_BYTES:
                raise rules.PlaceError(422, "Your photo storage is full.")
            photo_id = await self._photos.write(owner, data)
            comment["photos"].append({"id": photo_id, "type": kind, "bytes": len(data)})
            comment["updated_at"] = _now()
            try:
                await self._put(COMMENTS, PlaceCommentDoc, comment)
            except BaseException:
                await self._photos.delete(owner, photo_id)
                raise
            return comment

    async def read_photo(self, owner: str, pid: str, cid: str, photo_id: str) -> tuple[bytes, str]:
        comment = await self._comment(owner, pid, cid)
        for photo in comment.get("photos", []):
            if photo["id"] == photo_id:
                return await self._photos.read(owner, photo_id), photo["type"]
        raise rules.PlaceError(404, "No such photo.")

    async def delete_photo(self, owner: str, pid: str, cid: str, photo_id: str) -> dict[str, Any]:
        async with self._lock:
            comment = await self._comment(owner, pid, cid)
            kept = [p for p in comment["photos"] if p["id"] != photo_id]
            if len(kept) == len(comment["photos"]):
                raise rules.PlaceError(404, "No such photo.")
            comment["photos"] = kept
            comment["updated_at"] = _now()
            await self._put(COMMENTS, PlaceCommentDoc, comment)
            await self._photos.delete(owner, photo_id)
            return comment

    async def delete(self, owner: str, place_id: str) -> None:
        async with self._lock:
            for comment in await self.comments(owner, place_id):
                for photo in comment.get("photos", []):
                    await self._photos.delete(owner, photo["id"])
                await self._docs.delete(COMMENTS, comment["key"])
            if not await self._docs.delete(PLACES, f"{owner}:{place_id}"):
                raise rules.PlaceError(404, "No such place.")

    async def purge(self, owner: str) -> None:
        """Remove all places, comments and photos for an owner."""
        async with self._lock:
            for collection in (COMMENTS, PLACES):
                for doc in await self._all(collection, {"owner": owner}):
                    await self._docs.delete(collection, doc["key"])
            await self._photos.purge(owner)

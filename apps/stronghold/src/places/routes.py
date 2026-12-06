"""Places routes: save, rate and comment on restaurants, cafes, bars, shops, sights and lodging."""

from __future__ import annotations

import asyncio
import base64
import re
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from src.places import rules
from src.places.geo import Kind
from src.requester import Requester, current_requester

router = APIRouter(prefix="/places", tags=["places"])

HEX = r"^[0-9a-f]{32}$"
PlaceId = Path(pattern=HEX)
VisitId = Path(pattern=HEX)
CommentId = Path(pattern=HEX)
PhotoId = Path(pattern=HEX)
_UID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlaceIn(Body):
    name: str = Field(max_length=200)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    category: rules.Category | None = None
    tags: list[str] = Field(default=[], max_length=20)
    address: str = Field(default="", max_length=500)
    osm_ref: str = Field(default="", max_length=40)
    status: rules.Status | None = None


class PlacePatch(Body):
    updated_at: str
    name: str | None = Field(default=None, max_length=200)
    category: rules.Category | None = None
    tags: list[str] | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    status: rules.Status | None = None
    rating: StrictInt | None = None


class VisitIn(Body):
    date: date
    note: str = Field(default="", max_length=1000)


class CommentIn(Body):
    text: str = Field(max_length=5000)


class PhotoIn(Body):
    data: str = Field(min_length=1, max_length=(rules.PHOTO_BYTES + 2) // 3 * 4)


def _state(request: Request) -> Any:
    return request.app.state


@router.get("")
async def list_places(request: Request, who: Requester = Depends(current_requester),
                      category: rules.Category | None = None, status: rules.Status | None = None,
                      min_rating: int | None = Query(default=None, ge=1, le=10), tag: str | None = None,
                      q: str | None = None, sort: Literal["updated", "name", "rating"] = "updated") -> list[dict]:
    places = await _state(request).places.list(who.uid, category=category, status=status,
                                                 min_rating=min_rating, tag=tag, q=q, sort=sort)
    return [rules.view(p) for p in places]


@router.post("")
async def add_place(body: PlaceIn, request: Request, response: Response,
                    who: Requester = Depends(current_requester)) -> dict:
    """201 for a new place, 200 when the account already holds this place."""
    state = _state(request)
    place, created = await state.places.add(who.uid, body.model_dump())
    response.status_code = 201 if created else 200
    return rules.view(place)


# Declared before /{place_id}, which would otherwise swallow these two paths.
@router.get("/search")
async def search(request: Request, q: str = Query(min_length=2, max_length=200),
                 who: Requester = Depends(current_requester)) -> list[dict]:
    state = _state(request)
    saved = {p["osm_ref"]: p["id"] for p in await state.places.list(who.uid) if p["osm_ref"]}
    hits = await state.geo.search(q.strip())
    return [{**hit, "saved_id": saved.get(hit["osm_ref"])} for hit in hits]


@router.get("/nearby")
async def nearby(request: Request, kind: Kind, lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
                 who: Requester = Depends(current_requester)) -> list[dict]:
    state = _state(request)
    saved = {p["osm_ref"]: p["id"] for p in await state.places.list(who.uid) if p["osm_ref"]}
    return [{**hit, "saved_id": saved.get(hit["osm_ref"])} for hit in await state.geo.nearby(lat, lon, kind)]


@router.get("/reverse")
async def reverse(request: Request, lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
                  who: Requester = Depends(current_requester)) -> dict | None:
    return await _state(request).geo.reverse(lat, lon)


@router.get("/{place_id}")
async def get_place(request: Request, place_id: str = PlaceId, who: Requester = Depends(current_requester)) -> dict:
    place = await _state(request).places.get(who.uid, place_id)
    return rules.view(place)


@router.patch("/{place_id}")
async def patch_place(body: PlacePatch, request: Request, place_id: str = PlaceId,
                      who: Requester = Depends(current_requester)) -> dict:
    changes = body.model_dump(exclude_unset=True, exclude={"updated_at"})
    place = await _state(request).places.patch(who.uid, place_id, changes, body.updated_at)
    return rules.view(place)


@router.delete("/{place_id}")
async def delete_place(request: Request, place_id: str = PlaceId, who: Requester = Depends(current_requester)) -> Response:
    await _state(request).places.delete(who.uid, place_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{place_id}/visits")
async def add_visit(body: VisitIn, request: Request, place_id: str = PlaceId,
                    who: Requester = Depends(current_requester)) -> dict:
    place = await _state(request).places.add_visit(who.uid, place_id, body.date, body.note)
    return rules.view(place)


@router.delete("/{place_id}/visits/{visit_id}")
async def remove_visit(request: Request, place_id: str = PlaceId, visit_id: str = VisitId,
                       who: Requester = Depends(current_requester)) -> dict:
    place = await _state(request).places.remove_visit(who.uid, place_id, visit_id)
    return rules.view(place)


@router.get("/{place_id}/comments")
async def list_comments(request: Request, place_id: str = PlaceId,
                        who: Requester = Depends(current_requester)) -> list[dict]:
    return [rules.comment_view(c) for c in await _state(request).places.comments(who.uid, place_id)]


@router.post("/{place_id}/comments")
async def add_comment(body: CommentIn, request: Request, place_id: str = PlaceId,
                      who: Requester = Depends(current_requester)) -> dict:
    comment = await _state(request).places.add_comment(who.uid, place_id, body.text)
    return rules.comment_view(comment)


@router.patch("/{place_id}/comments/{comment_id}")
async def edit_comment(body: CommentIn, request: Request, place_id: str = PlaceId,
                       comment_id: str = CommentId, who: Requester = Depends(current_requester)) -> dict:
    comment = await _state(request).places.edit_comment(who.uid, place_id, comment_id, body.text)
    return rules.comment_view(comment)


@router.delete("/{place_id}/comments/{comment_id}")
async def delete_comment(request: Request, place_id: str = PlaceId, comment_id: str = CommentId,
                         who: Requester = Depends(current_requester)) -> Response:
    await _state(request).places.delete_comment(who.uid, place_id, comment_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{place_id}/comments/{comment_id}/photos")
async def add_photo(body: PhotoIn, request: Request, place_id: str = PlaceId, comment_id: str = CommentId,
                    who: Requester = Depends(current_requester)):
    try:
        data = await asyncio.to_thread(base64.b64decode, body.data, None, True)
    except ValueError:  # binascii.Error is a ValueError
        raise HTTPException(422, "The photo is not valid base64.")
    return rules.comment_view(await _state(request).places.add_photo(who.uid, place_id, comment_id, data))


@router.get("/{place_id}/comments/{comment_id}/photos/{photo_id}")
async def get_photo(request: Request, place_id: str = PlaceId, comment_id: str = CommentId, photo_id: str = PhotoId,
                    who: Requester = Depends(current_requester)) -> Response:
    data, kind = await _state(request).places.read_photo(who.uid, place_id, comment_id, photo_id)
    return Response(data, media_type=kind, headers={"X-Content-Type-Options": "nosniff",
                                                    "Cache-Control": "private, max-age=86400"})


@router.delete("/{place_id}/comments/{comment_id}/photos/{photo_id}")
async def delete_photo(request: Request, place_id: str = PlaceId, comment_id: str = CommentId, photo_id: str = PhotoId,
                       who: Requester = Depends(current_requester)) -> dict:
    comment = await _state(request).places.delete_photo(who.uid, place_id, comment_id, photo_id)
    return rules.comment_view(comment)


@router.delete("/accounts/{uid}", status_code=status.HTTP_204_NO_CONTENT)
async def purge_account(uid: str, request: Request) -> Response:
    """A deleted account's places and comments. Portcullis calls it when an administrator deletes the account."""
    if not _UID.fullmatch(uid):
        raise HTTPException(422, "Invalid uid.")
    await _state(request).places.purge(uid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
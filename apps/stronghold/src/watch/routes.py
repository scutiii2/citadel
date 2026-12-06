"""/watch: an account's movies and series. Portcullis serves these as /api/watch after checking chat.use.

GET /watch/shares/public/{token} takes no requester (Portcullis rate-limits it). /admin/watch-settings is served as
/api/admin/stronghold-watch-settings (settings.manage). WatchError and TmdbError are answered by handlers in api.py."""

from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

from src.platform import PlatformError
from src.requester import Requester, current_requester
from src.watch import insights, rules

router = APIRouter(prefix="/watch", tags=["watch"])
admin_router = APIRouter(prefix="/admin/watch-settings", tags=["watch-settings"])

HEX = r"^[0-9a-f]{32}$"
TitleId = Path(pattern=HEX)
RowId = Path(pattern=HEX)
ShareId = Path(pattern=HEX)
Season = Path(ge=0, le=200)  # 0 holds specials
Episode = Path(ge=1, le=5000)
# secrets.token_urlsafe(32) is 43 characters; anything else cannot be a link.
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{40,64}$")
_NO_RECIPIENT = "No such recipient."


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TitleIn(Body):
    media: rules.Media
    tmdb_id: int | None = Field(default=None, ge=1)
    name: str | None = Field(default=None, max_length=300)
    year: int | None = Field(default=None, ge=1870, le=2200)
    status: rules.Status | None = None


class TitlePatch(Body):
    updated_at: str
    status: rules.Status | None = None
    rating: StrictInt | None = None
    review: str | None = None
    favorite: StrictBool = False
    watch_next: StrictBool = False


class PlaylistIn(Body):
    name: str = Field(max_length=120)


class PlaylistTitleIn(Body):
    included: StrictBool


class EpisodeIn(Body):
    name: str | None = Field(default=None, max_length=300)
    rating: StrictInt | None = None
    review: str | None = None


class LogIn(Body):
    date: date
    season: int | None = Field(default=None, ge=0, le=200)
    episode: int | None = Field(default=None, ge=1, le=5000)
    note: str = Field(default="", max_length=500)


class HideIn(Body):
    media: rules.Media
    tmdb_id: int = Field(ge=1)


class ShareIn(Body):
    title: str = Field(max_length=500)
    ids: list[str] | None = Field(default=None, max_length=500)
    include_reviews: bool = False
    recipient: str | None = Field(default=None, min_length=1, max_length=64)
    link: bool = False
    expires_in_days: Literal[1, 7, 30] | None = None

    @model_validator(mode="after")
    def one_target(self) -> ShareIn:
        if (self.recipient is None) != self.link:
            raise ValueError("Name one recipient or ask for a link.")
        return self


class TokenIn(Body):
    token: str = Field(max_length=2000)


def _state(request: Request) -> Any:
    return request.app.state


@router.get("/titles")
async def list_titles(request: Request, who: Requester = Depends(current_requester),
                      media: rules.Media | None = None, status: rules.Status | None = None,
                      min_rating: float | None = Query(default=None, ge=1, le=10), genre: str | None = None,
                      q: str | None = None, sort: Literal["updated", "name", "rating", "year"] = "updated") -> list[dict]:
    found = await _state(request).watch.list(who.uid, media=media, status=status, min_rating=min_rating,
                                             genre=genre, q=q, sort=sort)
    return [rules.view(t) for t in found]


@router.post("/titles")
async def add_title(body: TitleIn, request: Request, response: Response,
                    who: Requester = Depends(current_requester)) -> dict:
    """201 for a new title, 200 when the account already holds this TMDB title."""
    state = _state(request)
    if body.tmdb_id:
        fields = await state.tmdb.details(body.media, body.tmdb_id)
    else:
        name = (body.name or "").strip()
        if not name:
            raise HTTPException(422, "A title needs a name or a TMDB id.")
        fields = {"media": body.media, "name": name, "year": body.year}
    title, created = await state.watch.add(who.uid, {**fields, "status": body.status})
    response.status_code = 201 if created else 200
    return rules.view(title)


@router.get("/titles/{title_id}")
async def get_title(request: Request, title_id: str = TitleId, who: Requester = Depends(current_requester)) -> dict:
    return rules.view(await _state(request).watch.get(who.uid, title_id))


@router.patch("/titles/{title_id}")
async def patch_title(body: TitlePatch, request: Request, title_id: str = TitleId,
                      who: Requester = Depends(current_requester)) -> dict:
    changes = body.model_dump(exclude_unset=True, exclude={"updated_at"})
    return rules.view(await _state(request).watch.patch(who.uid, title_id, changes, body.updated_at))


@router.delete("/titles/{title_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_title(request: Request, title_id: str = TitleId, who: Requester = Depends(current_requester)) -> Response:
    await _state(request).watch.delete(who.uid, title_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/titles/{title_id}/episodes/{season}/{episode}")
async def set_episode(body: EpisodeIn, request: Request, title_id: str = TitleId, season: int = Season,
                      episode: int = Episode, who: Requester = Depends(current_requester)) -> dict:
    changes = body.model_dump(exclude_unset=True)
    return rules.view(await _state(request).watch.set_episode(who.uid, title_id, season, episode, changes))


@router.delete("/titles/{title_id}/episodes/{season}/{episode}")
async def remove_episode(request: Request, title_id: str = TitleId, season: int = Season, episode: int = Episode,
                         who: Requester = Depends(current_requester)) -> dict:
    return rules.view(await _state(request).watch.remove_episode(who.uid, title_id, season, episode))


@router.post("/titles/{title_id}/log")
async def add_log(body: LogIn, request: Request, title_id: str = TitleId,
                  who: Requester = Depends(current_requester)) -> dict:
    return rules.view(await _state(request).watch.add_log(
        who.uid, title_id, body.date, body.season, body.episode, body.note))


@router.delete("/titles/{title_id}/log/{row}")
async def remove_log(request: Request, title_id: str = TitleId, row: str = RowId,
                     who: Requester = Depends(current_requester)) -> dict:
    return rules.view(await _state(request).watch.remove_log(who.uid, title_id, row))


async def _series_tmdb_id(request: Request, uid: str, title_id: str) -> int:
    title = await _state(request).watch.get(uid, title_id)
    if title["media"] != "series" or not title["tmdb_id"]:
        raise HTTPException(422, "Only a series found on TMDB has an episode list.")
    return title["tmdb_id"]


@router.get("/titles/{title_id}/seasons")
async def seasons(request: Request, title_id: str = TitleId, who: Requester = Depends(current_requester)) -> list[dict]:
    return await _state(request).tmdb.seasons(await _series_tmdb_id(request, who.uid, title_id))


@router.get("/titles/{title_id}/seasons/{season}")
async def episodes(request: Request, title_id: str = TitleId, season: int = Season,
                   who: Requester = Depends(current_requester)) -> list[dict]:
    return await _state(request).tmdb.episodes(await _series_tmdb_id(request, who.uid, title_id), season)


@router.get("/search")
async def search(request: Request, q: str = Query(default="", max_length=200),
                 who: Requester = Depends(current_requester)) -> list[dict]:
    if not q.strip():
        return []
    state = _state(request)
    found = await state.tmdb.search(q.strip())
    held = {(t["media"], t["tmdb_id"]) for t in await state.watch.all(who.uid)}
    return [{**item, "in_library": (item["media"], item["tmdb_id"]) in held} for item in found]


@router.get("/recommendations")
async def recommendations(request: Request, who: Requester = Depends(current_requester)) -> dict:
    state = _state(request)
    return await insights.recommend(await state.watch.all(who.uid), await state.watch.hidden(who.uid), state.tmdb)


@router.get("/recommendations/more")
async def more_recommendations(request: Request, shelf: insights.DiscoveryShelf,
                               page: int = Query(default=1, ge=1, le=insights.MAX_DISCOVERY_PAGE),
                               who: Requester = Depends(current_requester)) -> dict:
    state = _state(request)
    return await insights.more(await state.watch.all(who.uid), await state.watch.hidden(who.uid), state.tmdb, shelf, page)


@router.get("/catalog/series/{catalog_id}/latest-season")
async def latest_season(request: Request, catalog_id: int = Path(ge=1), _: Requester = Depends(current_requester)) -> dict | None:
    seasons = await _state(request).tmdb.seasons(catalog_id)
    return max((row for row in seasons if row["season"] > 0), key=lambda row: row["season"], default=None)


@router.get("/playlists")
async def list_playlists(request: Request, who: Requester = Depends(current_requester)) -> list[dict]:
    return await _state(request).watch.playlists(who.uid)


@router.post("/playlists", status_code=status.HTTP_201_CREATED)
async def create_playlist(body: PlaylistIn, request: Request, who: Requester = Depends(current_requester)) -> dict:
    return await _state(request).watch.create_playlist(who.uid, body.name)


@router.put("/playlists/{playlist_id}/titles/{title_id}")
async def set_playlist_title(body: PlaylistTitleIn, request: Request, playlist_id: str = Path(pattern=HEX),
                             title_id: str = TitleId, who: Requester = Depends(current_requester)) -> dict:
    return await _state(request).watch.set_playlist_title(who.uid, playlist_id, title_id, body.included)


@router.delete("/playlists/{playlist_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_playlist(request: Request, playlist_id: str = Path(pattern=HEX),
                          who: Requester = Depends(current_requester)) -> Response:
    await _state(request).watch.delete_playlist(who.uid, playlist_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/recommendations/hide", status_code=status.HTTP_204_NO_CONTENT)
async def hide(body: HideIn, request: Request, who: Requester = Depends(current_requester)) -> Response:
    await _state(request).watch.hide(who.uid, body.media, body.tmdb_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/stats")
async def stats(request: Request, who: Requester = Depends(current_requester)) -> dict:
    return insights.stats(await _state(request).watch.all(who.uid), date.today())


@router.get("/shares")
async def list_shares(request: Request, who: Requester = Depends(current_requester)) -> dict:
    shares = _state(request).watch_shares
    return {"sent": await shares.sent(who.uid), "received": await shares.received(who.uid)}


async def _recipient(request: Request, sender_uid: str, username: str) -> tuple[str, str]:
    """Unknown, unusable and blocking accounts all get the same refusal."""
    state = _state(request)
    try:
        found = await state.platform.uid_for_username(username)
    except PlatformError:
        found = None
    if found is None or await state.brain_shares.is_blocked(found[0], sender_uid):
        raise HTTPException(404, _NO_RECIPIENT)
    return found


@router.post("/shares", status_code=status.HTTP_201_CREATED)
async def create_share(body: ShareIn, request: Request, who: Requester = Depends(current_requester)) -> dict:
    """The response is the only time a link's token is shown."""
    state = _state(request)
    recipient = None if body.link else await _recipient(request, who.uid, body.recipient)
    titles = await state.watch.all(who.uid)
    if body.ids is not None:
        wanted = set(body.ids)
        titles = [t for t in titles if t["id"] in wanted]
    share, token = await state.watch_shares.create(
        who.uid, who.username, body.title, titles, body.include_reviews,
        recipient=recipient, expires_in_days=body.expires_in_days)
    return {"share": share, "token": token}


@router.get("/shares/public/{token}")
async def public_share(token: str, request: Request) -> dict:
    if not _TOKEN.fullmatch(token):
        raise HTTPException(404, "No such share.")
    return await _state(request).watch_shares.public(token)


@router.get("/shares/{share_id}")
async def get_share(request: Request, share_id: str = ShareId, who: Requester = Depends(current_requester)) -> dict:
    return await _state(request).watch_shares.get(who.uid, share_id)


@router.delete("/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_share(request: Request, share_id: str = ShareId, who: Requester = Depends(current_requester)) -> Response:
    await _state(request).watch_shares.delete(who.uid, share_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/accounts/{uid}", status_code=status.HTTP_204_NO_CONTENT)
async def purge_account(uid: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")], request: Request) -> Response:
    """A deleted account's watch history and shares. Portcullis calls it when an administrator deletes the account."""
    await _state(request).watch.purge(uid)
    await _state(request).watch_shares.purge(uid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@admin_router.get("")
async def watch_settings(request: Request) -> dict:
    return {"token_set": _state(request).tmdb_token.is_set()}


@admin_router.put("")
async def set_watch_settings(body: TokenIn, request: Request) -> dict:
    _state(request).tmdb_token.set(body.token.strip())
    return {"token_set": _state(request).tmdb_token.is_set()}


@admin_router.post("/test")
async def test_token(request: Request) -> dict:
    state = _state(request)
    if not state.tmdb_token.is_set():
        return {"ok": False, "message": "No token is saved."}
    ok = await state.tmdb.check()
    return {"ok": ok, "message": "TMDB accepted the token." if ok else "TMDB did not accept the token or could not be reached."}

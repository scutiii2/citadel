"""TMDB client: search, details, seasons, episodes and recommendations.

Calls TMDB over HTTPS with a fixed host, a six second timeout, no redirects,
and an in-memory cache keyed by path plus query params. Missing token answers
`DEP_NOT_CONFIGURED` (1001); timeouts and network failures answer numbered
dependency codes.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from itertools import zip_longest
from typing import Any

import httpx

from src.citadel_auth.failure import Code


class TmdbError(Exception):
    """A numbered refusal from calling TMDB."""

    def __init__(self, code: Code) -> None:
        self.code = code
        super().__init__(code.name)


BASE = "https://api.themoviedb.org/3"


class Tmdb:
    def __init__(self, client: httpx.AsyncClient, token: Callable[[], str]) -> None:
        self._client = client
        self._token = token
        self._cache: dict[tuple[str, tuple[tuple[str, str], ...]], tuple[float, dict[str, Any]]] = {}

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    async def _get(self, path: str, ttl: float, **params) -> dict[str, Any]:
        token = self._token()
        if not token:
            raise TmdbError(Code.DEP_NOT_CONFIGURED)
        key = (path, tuple(sorted(params.items())))
        hit = self._cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        try:
            response = await self._client.get(
                BASE + path, params=params, timeout=6, follow_redirects=False,
                headers=self._headers(token),
            )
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
        if ttl <= 0:
            return body
        if len(self._cache) >= 500:
            self._cache.pop(next(iter(self._cache)))
        self._cache[key] = (time.monotonic() + ttl, body)
        return body

    async def _genre_names(self) -> dict[int, str]:
        movie = await self._get("/genre/movie/list", 86400)
        tv = await self._get("/genre/tv/list", 86400)
        names: dict[int, str] = {}
        for item in movie.get("genres", []) + tv.get("genres", []):
            gid = item.get("id")
            name = item.get("name")
            if gid is not None and name:
                names[int(gid)] = str(name)
        return names

    async def search(self, q: str) -> list[dict[str, Any]]:
        names = await self._genre_names()
        body = await self._get("/search/multi", 600, query=q, include_adult="false")
        results = body.get("results", []) if isinstance(body, dict) else []
        return [_normalize(r, names) for r in results if _is_title(r)]

    async def details(self, media: str, tmdb_id: int) -> dict[str, Any]:
        path = f"/{'movie' if media == 'movie' else 'tv'}/{tmdb_id}"
        body = await self._get(path, 86400)
        return _normalize_title(body, media)

    async def seasons(self, tmdb_id: int) -> list[dict[str, Any]]:
        body = await self._get(f"/tv/{tmdb_id}", 86400)
        return [{"season": s.get("season_number"), "name": s.get("name"),
                 "episode_count": s.get("episode_count")}
                for s in body.get("seasons", [])]

    async def episodes(self, tmdb_id: int, season: int) -> list[dict[str, Any]]:
        body = await self._get(f"/tv/{tmdb_id}/season/{season}", 86400)
        return [{"season": e.get("season_number"), "episode": e.get("episode_number"),
                 "name": e.get("name"), "air_date": e.get("air_date")}
                for e in body.get("episodes", [])]

    async def recommendations(self, media: str, tmdb_id: int) -> list[dict[str, Any]]:
        items, _ = await self.recommendation_page(media, tmdb_id, 1)
        return items

    async def recommendation_page(self, media: str, tmdb_id: int, page: int) -> tuple[list[dict[str, Any]], bool]:
        names = await self._genre_names()
        kind = "movie" if media == "movie" else "tv"
        params = {"page": page} if page > 1 else {}
        body = await self._get(f"/{kind}/{tmdb_id}/recommendations", 86400, **params)
        if not isinstance(body, dict):
            return [], False
        items = [_normalize({**row, "media_type": kind}, names) for row in body.get("results", [])]
        return items, page < body.get("total_pages", page)

    async def discovery_page(self, page: int) -> tuple[list[dict[str, Any]], bool]:
        names = await self._genre_names()
        kinds = ("movie", "tv")
        answers = await asyncio.gather(*(self._get(f"/discover/{kind}", 3600, page=page,
                                                  sort_by="popularity.desc", include_adult="false") for kind in kinds))
        rows = [[_normalize({**row, "media_type": kind}, names) for row in body.get("results", [])]
                for kind, body in zip(kinds, answers)]
        return [row for pair in zip_longest(*rows) for row in pair if row], any(
            page < body.get("total_pages", page) for body in answers)

    async def trending(self) -> list[dict[str, Any]]:
        """Movies and series popular this week."""
        names = await self._genre_names()
        body = await self._get("/trending/all/week", 3600)
        results = body.get("results", []) if isinstance(body, dict) else []
        return [_normalize(r, names) for r in results if _is_title(r)]

    async def check(self) -> bool:
        """Check if the TMDB token is valid. Returns True on success, False on any error."""
        try:
            await self._get("/authentication", 0)
            return True
        except TmdbError:
            return False


def _is_title(result: dict[str, Any]) -> bool:
    return result.get("media_type") in ("movie", "tv")


def _normalize(result: dict[str, Any], names: dict[int, str]) -> dict[str, Any]:
    kind = "series" if result.get("media_type") == "tv" else "movie"
    date = result.get("release_date") or result.get("first_air_date") or ""
    year = int(date[:4]) if date and date[:4].isdigit() else None
    genres = [names.get(gid) for gid in (result.get("genre_ids") or []) if names.get(gid)]
    poster = result.get("poster_path") or ""
    if not _valid_poster(poster):
        poster = ""
    return {
        "media": kind,
        "tmdb_id": int(result.get("id", 0)) if result.get("id") is not None else None,
        "name": str(result.get("title") or result.get("name") or "")[:300],
        "year": year,
        "genres": genres,
        "overview": str(result.get("overview") or "")[:2000],
        "poster_path": poster,
        "score": float(result.get("vote_average") or 0.0),
    }


def _normalize_title(body: dict[str, Any], media: str) -> dict[str, Any]:
    date = body.get("release_date") or body.get("first_air_date") or ""
    year = int(date[:4]) if date and date[:4].isdigit() else None
    genres = [g.get("name") for g in (body.get("genres") or []) if g.get("name")]
    poster = body.get("poster_path") or ""
    if not _valid_poster(poster):
        poster = ""
    return {
        "media": media,
        "tmdb_id": int(body.get("id", 0)) if body.get("id") is not None else None,
        "name": str(body.get("title") or body.get("name") or "")[:300],
        "year": year,
        "genres": genres,
        "overview": str(body.get("overview") or "")[:2000],
        "poster_path": poster,
        "score": float(body.get("vote_average") or 0.0),
    }


def _valid_poster(path: str) -> bool:
    if not path or path[0] != "/":
        return False
    return all(c.isalnum() or c in "_.-" for c in path[1:])

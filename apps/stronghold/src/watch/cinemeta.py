"""Title data without a login: Cinemeta, Stremio's metadata add-on, used while no TMDB token is saved.

It has no published promise to outside apps and may change or refuse at any time. It answers with the same
shapes as `Tmdb`, and its failures are the same `TmdbError` codes, so callers cannot tell the two apart.

A Cinemeta title is known by its IMDb id. It is stored in the `tmdb_id` field as `IMDB_BASE + number`,
far above any TMDB id, so the library needs no second id column.
shortcut: one title added from both sources is two ids; add an IMDb column if both are used on one library.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable
from itertools import chain, zip_longest
from typing import Any
from urllib.parse import quote

import httpx

from src.citadel_auth.failure import Code
from src.watch.tmdb import Tmdb, TmdbError

META = "https://v3-cinemeta.strem.io"
CATALOGS = "https://cinemeta-catalogs.strem.io/top/catalog"
POSTERS = "https://images.metahub.space/poster/small"
IMDB_BASE = 1_000_000_000
_IMDB_ID = re.compile(r"tt(\d{7,8})")
_KIND = {"movie": "movie", "series": "series"}


class Cinemeta:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client
        self._cache: dict[str, tuple[float, Any]] = {}

    async def search(self, q: str) -> list[dict[str, Any]]:
        term = quote(q, safe="")
        return await self._both(lambda kind: f"{META}/catalog/{kind}/top/search={term}.json", 600, 20)

    async def trending(self) -> list[dict[str, Any]]:
        """Movies and series that are popular now."""
        return await self._both(lambda kind: f"{CATALOGS}/{kind}/top.json", 3600, 40)

    async def discovery_page(self, page: int) -> tuple[list[dict[str, Any]], bool]:
        # Include candidates beyond the initial shelf's twenty slots, even if its exclusions differed.
        end = 20 + page * 40
        rows = await self._both(lambda kind: f"{CATALOGS}/{kind}/top.json", 3600, end + 1)
        return rows[end - 40:end], len(rows) > end

    async def details(self, media: str, tmdb_id: int) -> dict[str, Any]:
        found = (await self._meta(media, tmdb_id))["title"]
        return {**found, "tmdb_id": tmdb_id, "media": media}

    async def seasons(self, tmdb_id: int) -> list[dict[str, Any]]:
        counts: dict[int, int] = {}
        for row in (await self._meta("series", tmdb_id))["episodes"]:
            counts[row["season"]] = counts.get(row["season"], 0) + 1
        return [{"season": n, "name": f"Season {n}" if n else "Specials", "episode_count": counts[n]}
                for n in sorted(counts)]

    async def episodes(self, tmdb_id: int, season: int) -> list[dict[str, Any]]:
        rows = (await self._meta("series", tmdb_id))["episodes"]
        return sorted((r for r in rows if r["season"] == season), key=lambda r: r["episode"])

    async def recommendations(self, media: str, tmdb_id: int) -> list[dict[str, Any]]:
        """Cinemeta has no "similar titles", so these are the popular titles of the seed's first genre."""
        rows, _ = await self.recommendation_page(media, tmdb_id, 1)
        return rows

    async def recommendation_page(self, media: str, tmdb_id: int, page: int) -> tuple[list[dict[str, Any]], bool]:
        genres = (await self._meta(media, tmdb_id))["title"]["genres"]
        if not genres:
            return [], False
        url = f"{CATALOGS}/{_KIND[media]}/top/genre={quote(genres[0], safe='')}.json"
        found = await self._get(url, 86400, _titles)
        rows = [t for t in found if t["tmdb_id"] != tmdb_id]
        end = page * 20
        return rows[end - 20:end], len(rows) > end

    async def _both(self, url: Callable[[str], str], ttl: float, limit: int) -> list[dict[str, Any]]:
        """Movies and series asked at once and interleaved, so neither crowds out the other."""
        movies, series = await asyncio.gather(*(self._get(url(kind), ttl, _titles) for kind in _KIND))
        return [t for t in chain.from_iterable(zip_longest(movies, series)) if t][:limit]

    async def _meta(self, media: str, tmdb_id: int) -> dict[str, Any]:
        url = f"{META}/meta/{_KIND[media]}/tt{tmdb_id - IMDB_BASE:07d}.json"
        found = await self._get(url, 86400, _detail)
        if not found["title"]["name"]:
            raise TmdbError(Code.DEP_ERROR)
        return found

    async def _get(self, url: str, ttl: float, reduce: Callable[[dict[str, Any]], Any]) -> Any:
        """The reduced answer is cached, because a series catalog is hundreds of kilobytes."""
        hit = self._cache.get(url)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        response = await self._fetch(url)
        if response.is_redirect:  # Cinemeta hands some titles to a sister host; follow once, only there.
            target = response.url.join(response.headers.get("location", ""))
            if target.scheme != "https" or not target.host.endswith(".strem.io"):
                raise TmdbError(Code.DEP_ERROR)
            response = await self._fetch(str(target))
        if response.status_code != 200:
            raise TmdbError(Code.DEP_ERROR)
        try:
            value = reduce(response.json())
        except (ValueError, TypeError, AttributeError):
            raise TmdbError(Code.DEP_ERROR) from None
        if len(self._cache) >= 500:
            self._cache.pop(next(iter(self._cache)))
        self._cache[url] = (time.monotonic() + ttl, value)
        return value

    async def _fetch(self, url: str) -> httpx.Response:
        try:
            return await self._client.get(url, timeout=6, follow_redirects=False)
        except httpx.TimeoutException:
            raise TmdbError(Code.DEP_TIMEOUT) from None
        except httpx.HTTPError:
            raise TmdbError(Code.DEP_UNAVAILABLE) from None


class TitleSource:
    """TMDB while a token is saved, Cinemeta otherwise. A stored id always goes back to where it came from."""

    def __init__(self, tmdb: Tmdb, cinemeta: Cinemeta, token: Callable[[], str]) -> None:
        self._tmdb = tmdb
        self._cinemeta = cinemeta
        self._token = token

    async def search(self, q: str) -> list[dict[str, Any]]:
        return await self._current().search(q)

    async def trending(self) -> list[dict[str, Any]]:
        return await self._current().trending()

    async def discovery_page(self, page: int) -> tuple[list[dict[str, Any]], bool]:
        return await self._current().discovery_page(page)

    async def details(self, media: str, tmdb_id: int) -> dict[str, Any]:
        return await self._owner(tmdb_id).details(media, tmdb_id)

    async def seasons(self, tmdb_id: int) -> list[dict[str, Any]]:
        return await self._owner(tmdb_id).seasons(tmdb_id)

    async def episodes(self, tmdb_id: int, season: int) -> list[dict[str, Any]]:
        return await self._owner(tmdb_id).episodes(tmdb_id, season)

    async def recommendations(self, media: str, tmdb_id: int) -> list[dict[str, Any]]:
        return await self._owner(tmdb_id).recommendations(media, tmdb_id)

    async def recommendation_page(self, media: str, tmdb_id: int, page: int) -> tuple[list[dict[str, Any]], bool]:
        return await self._owner(tmdb_id).recommendation_page(media, tmdb_id, page)

    async def check(self) -> bool:
        """Whether TMDB accepts the saved token."""
        return await self._tmdb.check()

    def _current(self) -> Tmdb | Cinemeta:
        return self._tmdb if self._token() else self._cinemeta

    def _owner(self, tmdb_id: int) -> Tmdb | Cinemeta:
        return self._cinemeta if tmdb_id >= IMDB_BASE else self._tmdb


def _titles(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [t for t in map(_title, body.get("metas") or []) if t["tmdb_id"] and t["name"]]


def _detail(body: dict[str, Any]) -> dict[str, Any]:
    meta = body.get("meta") or {}
    episodes = []
    for video in meta.get("videos") or []:
        season, number = video.get("season"), video.get("episode") or video.get("number")
        if isinstance(season, int) and isinstance(number, int) and number > 0:
            aired = str(video.get("released") or video.get("firstAired") or "")[:10]
            episodes.append({"season": season, "episode": number, "name": str(video.get("name") or "")[:300],
                             "air_date": aired or None})
    return {"title": _title(meta), "episodes": episodes}


def _title(meta: dict[str, Any]) -> dict[str, Any]:
    imdb = _IMDB_ID.fullmatch(str(meta.get("imdb_id") or meta.get("id") or ""))
    year = str(meta.get("releaseInfo") or meta.get("year") or "")[:4]
    try:
        score = float(meta.get("imdbRating") or 0)
    except ValueError:
        score = 0.0
    return {
        "media": "series" if meta.get("type") == "series" else "movie",
        "tmdb_id": IMDB_BASE + int(imdb[1]) if imdb else None,
        "name": str(meta.get("name") or "")[:300],
        "year": int(year) if year.isdigit() else None,
        "genres": [str(g) for g in (meta.get("genres") or meta.get("genre") or [])][:10],
        "overview": str(meta.get("description") or "")[:2000],
        # The address is built here from the checked id, never copied from the answer.
        "poster_path": f"{POSTERS}/{imdb[0]}/img" if imdb and meta.get("poster") else "",
        "score": score,
    }

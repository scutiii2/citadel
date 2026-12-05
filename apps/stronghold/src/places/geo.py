"""OpenStreetMap search through Nominatim: fixed host, one request per second, cached."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from src.citadel_auth.failure import Code

BASE = "https://nominatim.openstreetmap.org"
_TTL = 86400
_CACHE = 500
_MAX_WAIT = 5.0


class GeoError(Exception):
    """A numbered refusal from calling Nominatim."""

    def __init__(self, code: Code) -> None:
        self.code = code
        super().__init__(code.name)


def _category(group: str, kind: str) -> str:
    if group == "amenity":
        return {"restaurant": "restaurant", "fast_food": "restaurant", "cafe": "cafe",
                "bar": "bar", "pub": "bar"}.get(kind, "other")
    if group == "shop":
        return "shop"
    if group == "tourism":
        return "lodging" if kind in ("hotel", "hostel", "guest_house", "motel") else "attraction"
    return "other"


def _hit(item: Any) -> dict[str, Any] | None:
    try:
        address = str(item["display_name"])[:500]
        return {"name": str(item.get("name") or address.split(",")[0])[:200], "address": address,
                "lat": float(item["lat"]), "lon": float(item["lon"]),
                "osm_ref": f"{item['osm_type']}/{int(item['osm_id'])}",
                "category": _category(str(item.get("category")), str(item.get("type")))}
    except (KeyError, TypeError, ValueError):
        return None


class Nominatim:
    def __init__(self, client: httpx.AsyncClient, gap: float = 1.0) -> None:
        self._client = client
        self._gap = gap
        self._next = 0.0
        self._cache: dict[tuple, tuple[float, Any]] = {}

    async def _get(self, path: str, **params: str) -> Any:
        key = (path, tuple(sorted(params.items())))
        hit = self._cache.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        # A slot is reserved before sleeping, so callers queue without a lock.
        now = time.monotonic()
        slot = max(now, self._next)
        if slot - now > _MAX_WAIT:
            raise GeoError(Code.DEP_UNAVAILABLE)
        self._next = slot + self._gap
        await asyncio.sleep(slot - now)
        try:
            response = await self._client.get(BASE + path, params={**params, "format": "jsonv2"}, timeout=6,
                                              follow_redirects=False, headers={"User-Agent": "Citadel-Places"})
        except httpx.TimeoutException:
            raise GeoError(Code.DEP_TIMEOUT) from None
        except httpx.HTTPError:
            raise GeoError(Code.DEP_UNAVAILABLE) from None
        if response.status_code != 200:
            raise GeoError(Code.DEP_ERROR)
        try:
            body = response.json()
        except ValueError:
            raise GeoError(Code.DEP_ERROR) from None
        if len(self._cache) >= _CACHE:
            self._cache.pop(next(iter(self._cache)))
        self._cache[key] = (time.monotonic() + _TTL, body)
        return body

    async def search(self, q: str) -> list[dict[str, Any]]:
        body = await self._get("/search", q=q, limit="10")
        return [hit for hit in map(_hit, body if isinstance(body, list) else []) if hit]

    async def reverse(self, lat: float, lon: float) -> dict[str, Any] | None:
        return _hit(await self._get("/reverse", lat=f"{lat:.6f}", lon=f"{lon:.6f}", zoom="18"))
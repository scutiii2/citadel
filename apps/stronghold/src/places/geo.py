"""OpenStreetMap lookups through Nominatim: search, reverse and landmarks. Fixed host, paced, cached."""

from __future__ import annotations

import asyncio
import math
import time
from typing import Any

import httpx

from src.citadel_auth.failure import Code

BASE = "https://nominatim.openstreetmap.org"
RADIUS_M = 800
MAX_LANDMARKS = 30
_MAX_SIGHTS = 15
# Nominatim lists one kind per request. Food and sights alternate, so a cut-short lookup still has both.
_KINDS = ("[restaurant]", "[attraction]", "[cafe]", "[museum]", "[fast_food]", "[monument]", "[bar]")
# Portcullis gives up at 30 seconds and one request may take 6, so no new one starts after this.
_NEARBY_BUDGET = 20.0
_AGENT = {"User-Agent": "Citadel-Places"}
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
    if group == "historic":
        return "attraction"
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


def _metres(lat: float, lon: float, hit: dict[str, Any]) -> float:
    """Flat-earth distance; exact enough to order places a few hundred metres apart."""
    east = (hit["lon"] - lon) * math.cos(math.radians(lat))
    return math.hypot(hit["lat"] - lat, east) * 111_320


class Nominatim:
    """Requests are spaced by `gap` seconds for the whole server; answers are cached for a day."""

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
                                              follow_redirects=False, headers=_AGENT)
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

    async def nearby(self, lat: float, lon: float) -> list[dict[str, Any]]:
        """Named sights, then food and drink, about RADIUS_M around, nearest first in each group.

        A failure after something was found returns what there is.
        """
        # About 100 metres: enough to find landmarks, and no exact position leaves the server.
        lat, lon = round(lat, 3), round(lon, 3)
        north = RADIUS_M / 111_320
        east = north / max(math.cos(math.radians(lat)), 0.01)
        box = f"{lon - east:.5f},{lat + north:.5f},{lon + east:.5f},{lat - north:.5f}"
        found: dict[str, dict[str, Any]] = {}
        deadline = time.monotonic() + _NEARBY_BUDGET
        for kind in _KINDS:
            if time.monotonic() > deadline:
                break
            try:
                body = await self._get("/search", q=kind, viewbox=box, bounded="1", limit="40")
            except GeoError:
                if not found:
                    raise
                break
            for item in body if isinstance(body, list) else []:
                hit = _hit(item)
                if hit and item.get("name"):
                    found[hit["osm_ref"]] = hit
        ordered = sorted(found.values(), key=lambda h: _metres(lat, lon, h))
        sights = [h for h in ordered if h["category"] == "attraction"]
        food = [h for h in ordered if h["category"] != "attraction"]
        # Neither group may crowd the other out of the list.
        first = max(_MAX_SIGHTS, MAX_LANDMARKS - len(food))
        return (sights[:first] + food)[:MAX_LANDMARKS]

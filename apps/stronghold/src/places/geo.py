"""OpenStreetMap lookups: search through Nominatim, landmarks through Overpass. Fixed hosts, paced, cached."""

from __future__ import annotations

import asyncio
import math
import time
from typing import Any

import httpx

from src.citadel_auth.failure import Code

BASE = "https://nominatim.openstreetmap.org"
OVERPASS = "https://overpass-api.de/api/interpreter"
RADIUS_M = 800
MAX_LANDMARKS = 30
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


class _Paced:
    """One outside service: requests spaced by `gap` seconds, answers cached for a day."""

    def __init__(self, client: httpx.AsyncClient, gap: float = 1.0) -> None:
        self._client = client
        self._gap = gap
        self._next = 0.0
        self._cache: dict[tuple, tuple[float, Any]] = {}

    async def _fetch(self, url: str, params: dict[str, str], timeout: float) -> Any:
        key = (url, tuple(sorted(params.items())))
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
            response = await self._client.get(url, params=params, timeout=timeout,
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
        # Overpass reports a query it gave up on with 200 and a remark; that answer is not worth keeping.
        if isinstance(body, dict) and "remark" in body and not body.get("elements"):
            raise GeoError(Code.DEP_ERROR)
        self._cache[key] = (time.monotonic() + _TTL, body)
        return body


class Nominatim(_Paced):
    async def _get(self, path: str, **params: str) -> Any:
        return await self._fetch(BASE + path, {**params, "format": "jsonv2"}, 6)

    async def search(self, q: str) -> list[dict[str, Any]]:
        body = await self._get("/search", q=q, limit="10")
        return [hit for hit in map(_hit, body if isinstance(body, list) else []) if hit]

    async def reverse(self, lat: float, lon: float) -> dict[str, Any] | None:
        return _hit(await self._get("/reverse", lat=f"{lat:.6f}", lon=f"{lon:.6f}", zoom="18"))


def _metres(lat: float, lon: float, hit: dict[str, Any]) -> float:
    """Flat-earth distance; exact enough to order places a few hundred metres apart."""
    east = (hit["lon"] - lon) * math.cos(math.radians(lat))
    return math.hypot(hit["lat"] - lat, east) * 111_320


def _landmark(element: Any) -> dict[str, Any] | None:
    try:
        tags = element["tags"]
        point = element if "lat" in element else element["center"]
        if "tourism" in tags:
            category = _category("tourism", tags["tourism"])
        elif "historic" in tags:
            category = "attraction"
        else:
            category = _category("amenity", str(tags.get("amenity")))
        address = " ".join(str(tags[k]) for k in ("addr:housenumber", "addr:street", "addr:city") if k in tags)
        return {"name": str(tags["name"])[:200], "address": address[:500],
                "lat": float(point["lat"]), "lon": float(point["lon"]),
                "osm_ref": f"{element['type']}/{int(element['id'])}", "category": category}
    except (KeyError, TypeError, ValueError):
        return None


class Overpass(_Paced):
    async def nearby(self, lat: float, lon: float) -> list[dict[str, Any]]:
        """Named sights, then food and drink, within RADIUS_M, nearest first in each group."""
        # About 100 metres: enough to find landmarks, and no exact position leaves the server.
        lat, lon = round(lat, 3), round(lon, 3)
        around = f"(around:{RADIUS_M},{lat},{lon})[name]"
        query = (
            "[out:json][timeout:15];"
            f'(nwr{around}[tourism~"^(attraction|museum|viewpoint|gallery|artwork|zoo|theme_park|aquarium)$"];'
            f"nwr{around}[historic];);out center 60;"
            f'nwr{around}[amenity~"^(restaurant|fast_food|cafe|bar|pub)$"];out center 100;'
        )
        # The public server often queues for many seconds; Portcullis gives up at 30.
        body = await self._fetch(OVERPASS, {"data": query}, 22)
        elements = body.get("elements") if isinstance(body, dict) else None
        found = {h["osm_ref"]: h for h in map(_landmark, elements or []) if h}
        ordered = sorted(found.values(), key=lambda h: (h["category"] != "attraction", _metres(lat, lon, h)))
        return ordered[:MAX_LANDMARKS]

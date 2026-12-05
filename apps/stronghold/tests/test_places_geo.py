"""Nominatim client against a fake transport."""

import httpx
import pytest

from src.places.geo import GeoError, Nominatim

ITEM = {"osm_type": "node", "osm_id": 7, "name": "Ramen Ya", "display_name": "Ramen Ya, Manila",
        "lat": "14.5", "lon": "121.0", "category": "amenity", "type": "restaurant"}


def client(handler):
    return Nominatim(httpx.AsyncClient(transport=httpx.MockTransport(handler)), gap=0)


def run(coro):
    import asyncio

    return asyncio.run(coro)


def test_search_normalizes_caches_and_identifies_itself():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[ITEM])

    geo = client(handler)
    hit = {"name": "Ramen Ya", "address": "Ramen Ya, Manila", "lat": 14.5, "lon": 121.0,
           "osm_ref": "node/7", "category": "restaurant"}
    assert run(geo.search("ramen")) == [hit] and run(geo.search("ramen")) == [hit]
    assert len(seen) == 1 and seen[0].headers["user-agent"] == "Citadel-Places"


def test_failures_are_numbered_and_not_cached():
    answers = [httpx.Response(500), httpx.Response(200, json={"error": "Unable to geocode"})]

    def handler(request):
        return answers.pop(0)

    geo = client(handler)
    with pytest.raises(GeoError):
        run(geo.reverse(1, 2))
    assert run(geo.reverse(1, 2)) is None


def test_a_long_queue_is_refused():
    geo = Nominatim(httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[]))),
                    gap=60)
    run(geo.search("a"))
    with pytest.raises(GeoError):
        run(geo.search("b"))
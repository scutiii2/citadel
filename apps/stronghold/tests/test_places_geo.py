"""Nominatim client against a fake transport."""

import httpx
import pytest

from src.places.geo import GeoError, Nominatim, Overpass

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


def test_landmarks_round_the_position_and_list_sights_first():
    seen = []
    cafe = {"type": "node", "id": 1, "lat": 14.5831, "lon": 120.9791, "tags": {"name": "Cafe", "amenity": "cafe"}}
    fort = {"type": "way", "id": 2, "center": {"lat": 14.59, "lon": 120.97},
            "tags": {"name": "Fort", "historic": "fort"}}
    nameless = {"type": "node", "id": 3, "lat": 14.58, "lon": 120.97, "tags": {"amenity": "bar"}}

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"elements": [cafe, fort, nameless]})

    landmarks = Overpass(httpx.AsyncClient(transport=httpx.MockTransport(handler)), gap=0)
    found = run(landmarks.nearby(14.582987, 120.979261))
    assert [(h["name"], h["category"], h["osm_ref"]) for h in found] == [
        ("Fort", "attraction", "way/2"), ("Cafe", "cafe", "node/1")]
    assert "14.583,120.979" in seen[0].url.params["data"] and "14.582987" not in str(seen[0].url)


def test_an_abandoned_landmark_query_is_an_error():
    answer = httpx.Response(200, json={"elements": [], "remark": "runtime error: Query timed out"})
    landmarks = Overpass(httpx.AsyncClient(transport=httpx.MockTransport(lambda r: answer)), gap=0)
    with pytest.raises(GeoError):
        run(landmarks.nearby(1, 2))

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


def place(osm_id, name, category, kind, lat):
    return {"osm_type": "node", "osm_id": osm_id, "name": name, "display_name": f"{name}, Manila",
            "lat": str(lat), "lon": "120.979", "category": category, "type": kind}


def test_landmarks_of_one_kind_round_the_position_and_come_nearest_first():
    seen = []
    items = [place(1, "Far", "amenity", "cafe", 14.59), place(2, "", "amenity", "cafe", 14.58),
             place(3, "Near", "amenity", "cafe", 14.5831)]

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=items)

    found = run(client(handler).nearby(14.582987, 120.979261, "cafe"))
    assert [h["name"] for h in found] == ["Near", "Far"]
    assert seen[0].url.params["q"] == "[cafe]" and seen[0].url.params["bounded"] == "1"
    assert "14.60097" in seen[0].url.params["viewbox"] and "14.582987" not in str(seen[0].url)


def test_a_failed_landmark_lookup_is_an_error():
    with pytest.raises(GeoError):
        run(client(lambda r: httpx.Response(429)).nearby(14.583, 120.979, "bar"))

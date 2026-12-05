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


def test_landmarks_round_the_position_and_list_sights_first():
    seen = []
    answers = {"[restaurant]": [place(1, "Grill", "amenity", "restaurant", 14.5831), place(3, "", "amenity", "bar", 14.58)],
               "[monument]": [place(2, "Statue", "historic", "memorial", 14.59)]}

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=answers.get(request.url.params["q"], []))

    found = run(client(handler).nearby(14.582987, 120.979261))
    assert [(h["name"], h["category"]) for h in found] == [("Statue", "attraction"), ("Grill", "restaurant")]
    assert seen[0].url.params["bounded"] == "1" and "14.59019" in seen[0].url.params["viewbox"]
    assert not any("14.582987" in str(r.url) for r in seen)


def test_many_sights_leave_room_for_food():
    def handler(request):
        q = request.url.params["q"]
        if q == "[monument]":
            return httpx.Response(200, json=[place(i, f"M{i}", "historic", "memorial", 14.583) for i in range(40)])
        if q == "[cafe]":
            return httpx.Response(200, json=[place(100 + i, f"C{i}", "amenity", "cafe", 14.584) for i in range(40)])
        return httpx.Response(200, json=[])

    found = run(client(handler).nearby(14.583, 120.979))
    assert [h["category"] for h in found] == ["attraction"] * 15 + ["cafe"] * 15


def test_a_late_failure_keeps_what_was_found_and_an_early_one_is_an_error():
    answers = [httpx.Response(200, json=[place(1, "Grill", "amenity", "restaurant", 14.583)]), httpx.Response(429)]
    assert [h["name"] for h in run(client(lambda r: answers.pop(0)).nearby(14.583, 120.979))] == ["Grill"]
    with pytest.raises(GeoError):
        run(client(lambda r: httpx.Response(429)).nearby(14.583, 120.979))

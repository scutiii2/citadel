"""/api/places: Portcullis checks login and chat.use and passes to Stronghold."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from tests.conftest import FakeEmailSender, FakeUpstream
from tests.test_admin import login, make_member
from tests.test_registration import as_admin

ID = "a" * 32
PHOTO = f"/api/places/{ID}/comments/{ID}/photos/{ID}"


def places_stronghold(request: httpx.Request) -> httpx.Response:
    if request.method == "GET" and request.url.path.endswith(f"/photos/{ID}"):
        return httpx.Response(200, content=b"\xff\xd8\xff", headers={"content-type": "image/jpeg"})
    return httpx.Response(200, json=[])


def test_logged_out_gets_401(client: TestClient) -> None:
    assert client.get("/api/places").status_code == 401


def test_passthrough_photos_and_closed_purge(client: TestClient, upstream: FakeUpstream, email: FakeEmailSender) -> None:
    upstream.handler = places_stronghold
    as_admin(client)
    assert client.get("/api/places?category=cafe").status_code == 200
    assert upstream.requests[-1].url.path == "/places"
    assert upstream.requests[-1].url.params["category"] == "cafe"
    assert client.get("/api/places/search?q=ramen%26bar").status_code == 200
    assert upstream.requests[-1].url.params["q"] == "ramen&bar"
    assert client.get("/api/places/nearby?lat=1.5&lon=2.5&kind=cafe").status_code == 200
    assert upstream.requests[-1].url.path == "/places/nearby" and upstream.requests[-1].url.params["kind"] == "cafe"
    big = client.post(f"/api/places/{ID}/comments/{ID}/photos", json={"data": "A" * 3_000_000})
    assert big.status_code == 200
    served = client.get(PHOTO)
    assert served.content == b"\xff\xd8\xff" and served.headers["content-type"] == "image/jpeg"
    assert served.headers["x-content-type-options"] == "nosniff"
    assert client.delete(PHOTO).status_code == 200
    seen = len(upstream.requests)
    assert client.delete("/api/places/accounts/u-1").status_code in (404, 405, 422)
    assert not any("/places/accounts/" in r.url.path for r in upstream.requests[seen:])


def test_a_failed_lookup_says_why(client: TestClient, upstream: FakeUpstream, email: FakeEmailSender) -> None:
    upstream.handler = lambda request: httpx.Response(503, json={"detail": "openstreetmap timed out"})
    as_admin(client)
    failed = client.get("/api/places/nearby?lat=1.5&lon=2.5&kind=cafe")
    assert (failed.status_code, failed.json()["detail"]) == (503, "openstreetmap timed out")
    assert client.get("/api/places").status_code == 502

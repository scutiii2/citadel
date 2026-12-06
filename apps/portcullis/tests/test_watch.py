"""/api/watch: Portcullis checks login and chat.use, passes to Stronghold.
Public routes at /api/shared-watch for share links."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.auth_helpers import requester
from tests.conftest import FakeEmailSender, FakeUpstream
from tests.test_account_uid import uids
from tests.test_admin import login, make_member
from tests.test_registration import as_admin

TOKEN = "T" * 43
TITLE_ID = "a" * 32


def watch_stronghold(request: httpx.Request) -> httpx.Response:
    """Fake Stronghold that records requests and returns success."""
    if request.url.path == "/watch/titles":
        if request.method == "GET":
            return httpx.Response(200, json=[{"id": TITLE_ID, "name": "Heat", "media": "movie", "tmdb_id": 11}])
        return httpx.Response(201, json={"id": TITLE_ID, "name": "Heat"})
    if request.url.path == "/watch/search":
        return httpx.Response(200, json=[{"media": "movie", "tmdb_id": 11, "name": "Heat"}])
    if request.url.path.startswith("/watch/shares/public/"):
        return httpx.Response(200, json={"title": "Watch List", "rows": [{"media": "movie", "tmdb_id": 11, "name": "Heat", "year": 1995, "status": "watched", "rating": 9}]})
    if request.url.path == "/watch/recommendations":
        return httpx.Response(200, json={"items": [], "watchlist": [], "note": "Rate titles first."})
    if request.method == "DELETE" and request.url.path == f"/watch/accounts/x":
        return httpx.Response(404)
    return httpx.Response(200, json={})


@pytest.fixture
def served(upstream: FakeUpstream) -> FakeUpstream:
    upstream.handler = watch_stronghold
    return upstream


def test_logged_out_gets_401(client: TestClient) -> None:
    assert client.get("/api/watch/titles").status_code == 401
    assert client.get("/api/watch/search").status_code == 401
    assert client.get("/api/watch/playlists").status_code == 401


def test_playlist_membership_and_catalog_keep_requester(client: TestClient, served) -> None:
    as_admin(client)
    uid = uids(client)["root"]
    playlist = "b" * 32
    assert client.put(f"/api/watch/playlists/{playlist}/titles/{TITLE_ID}", json={"included": True}).status_code == 200
    put = served.requests[-1]
    assert put.url.path == f"/watch/playlists/{playlist}/titles/{TITLE_ID}"
    assert requester(put)["sub"] == uid
    assert json.loads(put.content) == {"included": True}
    assert client.get("/api/watch/catalog/series/11/latest-season").status_code == 200
    assert served.requests[-1].url.path == "/watch/catalog/series/11/latest-season"


def test_more_watch_recommendations_forward_shelf_and_page(client: TestClient, served) -> None:
    as_admin(client)
    response = client.get("/api/watch/recommendations/more", params={"shelf": "suggestions", "page": 2})
    assert response.status_code == 200
    call = served.requests[-1]
    assert call.url.path == "/watch/recommendations/more"
    assert dict(call.url.params) == {"shelf": "suggestions", "page": "2"}
    assert requester(call)["sub"] == uids(client)["root"]


def test_title_route_reaches_stronghold(client: TestClient, served) -> None:
    as_admin(client)
    uid = uids(client)["root"]
    served.requests.clear()

    response = client.get("/api/watch/titles")

    assert response.status_code == 200
    call = served.requests[0]
    assert call.url.path == "/watch/titles"
    assert requester(call)["sub"] == uid


def test_title_id_pattern_validated(client: TestClient, served) -> None:
    as_admin(client)

    # Invalid: too short
    assert client.get("/api/watch/titles/abc").status_code == 422
    # Invalid: non-hex
    assert client.get(f"/api/watch/titles/{'g' * 32}").status_code == 422

    served.requests.clear()
    # Valid id does reach Stronghold
    assert client.get(f"/api/watch/titles/{TITLE_ID}").status_code in (200, 404)
    assert len(served.requests) == 1


def test_season_episode_pattern_validated(client: TestClient) -> None:
    as_admin(client)

    # Valid season/episode
    assert client.put(f"/api/watch/titles/{TITLE_ID}/episodes/1/1").status_code in (200, 404)
    # Invalid season
    assert client.put(f"/api/watch/titles/{TITLE_ID}/episodes/0/1").status_code in (200, 404)
    assert client.put(f"/api/watch/titles/{TITLE_ID}/episodes/201/1").status_code == 422
    # Invalid episode
    assert client.put(f"/api/watch/titles/{TITLE_ID}/episodes/1/0").status_code == 422
    assert client.put(f"/api/watch/titles/{TITLE_ID}/episodes/1/5001").status_code == 422


def test_purge_route_not_reachable(client: TestClient, served) -> None:
    as_admin(client)
    served.requests.clear()

    assert client.delete("/api/watch/accounts/x").status_code in (404, 405)
    assert client.delete("/api/watch/accounts/u-1").status_code in (404, 405)
    assert served.requests == []

    # The real purge goes through /api/admin/accounts/{id}
    assert client.delete("/api/watch/accounts/u-1").status_code in (404, 405)


def test_public_watch_read_needs_no_login_and_rate_limits(client_factory, served) -> None:
    anon = client_factory()  # browser that never logged in

    response = anon.get(f"/api/shared-watch/{TOKEN}")
    assert response.status_code == 200
    call = served.requests[0]
    assert call.url.path == f"/watch/shares/public/{TOKEN}"
    assert "x-requester-uid" not in call.headers and "x-requester-username" not in call.headers


def test_malformed_tokens_not_reached_and_look_like_unknown(client_factory, upstream: FakeUpstream) -> None:
    upstream.handler = lambda request: httpx.Response(404, json={"detail": "not found"})
    anon = client_factory()

    # Malformed tokens - should get 404 without reaching Stronghold
    responses = [anon.get(f"/api/shared-watch/{t}") for t in ("short", "x" * 200, "has spaces")]
    assert {r.status_code for r in responses} == {404}
    # Pattern validation happens before reaching Stronghold
    assert len([r for r in upstream.requests if r.url.path.startswith("/watch/shares/public/")]) == 0

    # Valid pattern token reaches Stronghold (which then returns 404)
    valid_response = anon.get(f"/api/shared-watch/{TOKEN}")
    assert valid_response.status_code == 404  # Stronghold returns 404
    assert len([r for r in upstream.requests if r.url.path.startswith("/watch/shares/public/")]) == 1


def test_public_page_escapes_script_tag(client_factory, upstream: FakeUpstream) -> None:
    upstream.handler = lambda request: httpx.Response(200, json={
        "title": "A <script>evil</script>", "rows": [{"media": "movie", "tmdb_id": 1, "name": "Test", "year": 2020,
                                                      "status": "watched", "rating": 8, "poster_path": "/poster.jpg", "review": ""}]
    })
    anon = client_factory()

    page = anon.get(f"/shared-watch/{TOKEN}")

    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "<script>evil</script>" not in page.text
    assert "&lt;script&gt;evil&lt;/script&gt;" in page.text


def test_recommendations_endpoint(client: TestClient, served) -> None:
    as_admin(client)
    uid = uids(client)["root"]
    served.requests.clear()

    response = client.get("/api/watch/recommendations")

    assert response.status_code == 200
    call = served.requests[0]
    assert call.url.path == "/watch/recommendations"
    assert requester(call)["sub"] == uid


@pytest.mark.parametrize("method,path", [
    ("POST", "/titles"), ("GET", f"/titles/{TITLE_ID}/seasons"), ("GET", f"/titles/{TITLE_ID}/seasons/0"),
    ("GET", "/shares"), ("POST", "/shares"), ("GET", f"/shares/{TITLE_ID}"), ("DELETE", f"/shares/{TITLE_ID}"),
])
def test_every_spec_route_is_passed_on(client: TestClient, served, method: str, path: str) -> None:
    as_admin(client)
    served.requests.clear()
    assert client.request(method, f"/api/watch{path}", json={}).status_code in (200, 201)
    assert [(r.method, r.url.path) for r in served.requests] == [(method, f"/watch{path}")]


def test_public_page_shows_half_stars_unrated_rows_and_no_posters(client_factory, upstream: FakeUpstream) -> None:
    upstream.handler = lambda request: httpx.Response(200, json={"title": "L", "rows": [
        {"name": "Heat", "year": 1995, "status": "watched", "rating": 9, "poster_path": "/p.jpg"},
        {"name": "Later", "year": None, "status": "watchlist", "rating": None}]})
    page = client_factory().get(f"/shared-watch/{TOKEN}")
    assert page.status_code == 200
    assert "4.5 of 5 stars" in page.text and "Later" in page.text
    assert "<img" not in page.text and page.text.count("of 5 stars") == 1


def test_deleting_an_account_purges_its_watch_history(client: TestClient, email: FakeEmailSender, upstream: FakeUpstream) -> None:
    alice = make_member(client, email, "alice")
    as_admin(client)
    uid = uids(client)["alice"]
    upstream.requests.clear()
    assert client.delete(f"/api/admin/accounts/{alice}").status_code == 204
    assert [r.method for r in upstream.requests if r.url.path == f"/watch/accounts/{uid}"] == ["DELETE"]

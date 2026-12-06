"""/watch: an account's movies and series, the shares and the TMDB token."""

import httpx

from tests.auth_helpers import identity
from tests.helpers import login

MOVIE = {"media": "movie", "name": "Heat", "year": 1995}


def add(client, **body):
    return client.post("/watch/titles", json={**MOVIE, **body})


def test_titles_are_private_and_answers_carry_no_owner(client):
    login(client, "alice")
    made = add(client)
    assert made.status_code == 201
    title = made.json()
    assert "owner" not in title and "key" not in title and title["effective_rating"] is None
    url = f"/watch/titles/{title['id']}"
    assert client.patch(url, json={"updated_at": title["updated_at"], "rating": 11}).status_code == 422
    rated = client.patch(url, json={"updated_at": title["updated_at"], "rating": 9})
    assert rated.json()["status"] == "watched"
    assert client.patch(url, json={"updated_at": title["updated_at"], "review": "x"}).status_code == 409
    logged = client.post(f"{url}/log", json={"date": "2026-01-02"}).json()
    assert client.delete(f"{url}/log/{logged['log'][0]['id']}").json()["log"] == []
    login(client, "bob")
    assert client.get(url).status_code == 404 and client.get("/watch/titles").json() == []
    assert client.delete(url).status_code == 404


def test_episodes_and_bad_input(client):
    show = add(client, media="series", name="Dark").json()
    url = f"/watch/titles/{show['id']}/episodes/1/1"
    assert client.put(url, json={"rating": 8}).json()["effective_rating"] == 8
    assert client.delete(url).json()["episodes"] == {}
    assert client.delete(url).status_code == 404
    assert client.post("/watch/titles", json={"media": "movie"}).status_code == 422
    assert client.post(f"/watch/titles/{show['id']}/log", json={"date": "soon"}).status_code == 422
    assert client.get(f"/watch/titles/{show['id']}/seasons").status_code == 422
    assert client.get("/watch/stats").json()["total"] == 1


def test_favorite_requires_a_rating_and_a_saved_review_and_watch_next_keeps_status(client):
    title = add(client, status="watched").json()
    url = f"/watch/titles/{title['id']}"
    assert client.patch(url, json={"updated_at": title["updated_at"], "favorite": True, "review": "New"}).status_code == 422
    blank = client.patch(url, json={"updated_at": title["updated_at"], "review": "  "}).json()
    assert client.patch(url, json={"updated_at": blank["updated_at"], "favorite": True}).status_code == 422
    reviewed = client.patch(url, json={"updated_at": blank["updated_at"], "review": "Memorable."}).json()
    assert client.patch(url, json={"updated_at": reviewed["updated_at"], "favorite": True}).status_code == 422
    reviewed = client.patch(url, json={"updated_at": reviewed["updated_at"], "rating": 9}).json()
    saved = client.patch(url, json={"updated_at": reviewed["updated_at"], "favorite": True, "watch_next": True}).json()
    assert saved["favorite"] is True and saved["watch_next"] is True
    assert saved["status"] == "watched"


def test_private_playlist_membership_and_removal(client, db_gateway):
    login(client, "alice")
    title = add(client).json()
    assert client.post("/watch/playlists", json={"name": " watch NEXT "}).status_code == 422
    made = client.post("/watch/playlists", json={"name": " Weekend "})
    assert made.status_code == 201 and made.json()["name"] == "Weekend"
    assert client.post("/watch/playlists", json={"name": "WEEKEND"}).status_code == 409
    playlist_id = made.json()["id"]
    member = f"/watch/playlists/{playlist_id}/titles/{title['id']}"
    for _ in range(2):
        assert client.put(member, json={"included": True}).json()["title_ids"] == [title["id"]]
    login(client, "bob")
    assert client.get("/watch/playlists").json() == []
    assert client.put(member, json={"included": True}).status_code == 404
    assert client.delete(f"/watch/playlists/{playlist_id}").status_code == 404
    login(client, "alice")
    assert client.delete(f"/watch/titles/{title['id']}").status_code == 204
    assert client.get("/watch/playlists").json()[0]["title_ids"] == []
    assert client.delete("/watch/accounts/uid-alice").status_code == 204
    assert ("watch_playlists", "uid-alice") not in db_gateway.records


def test_catalog_latest_season_excludes_specials(client, monkeypatch):
    async def seasons(catalog_id):
        assert catalog_id == 11
        return [{"season": 2, "episode_count": 8}, {"season": 0, "episode_count": 3}, {"season": 1, "episode_count": 9}]

    monkeypatch.setattr(client.app.state.tmdb, "seasons", seasons)
    assert client.get("/watch/catalog/series/11/latest-season").json() == {"season": 2, "episode_count": 8}


def test_more_recommendations_validates_and_forwards_page(client, monkeypatch):
    async def discover(page):
        assert page == 2
        return [{"name": "More", "media": "movie", "tmdb_id": 42}], True

    monkeypatch.setattr(client.app.state.tmdb, "discovery_page", discover)
    result = client.get("/watch/recommendations/more", params={"shelf": "suggestions", "page": 2})
    assert result.status_code == 200
    assert result.json()["items"][0]["name"] == "More"
    assert result.json()["next_page"] == 3
    assert client.get("/watch/recommendations/more?shelf=library").status_code == 422
    assert client.get("/watch/recommendations/more?shelf=suggestions&page=0").status_code == 422


def test_without_a_token_search_uses_cinemeta_and_tmdb_ids_are_refused(client):
    row = {"imdb_id": "tt0113277", "type": "movie", "name": "Heat"}
    client.app.state.cinemeta._client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json={"metas": [row]})))
    assert client.get("/watch/search?q=heat").json()[0]["tmdb_id"] == 1_000_113_277
    refused = add(client, tmdb_id=11)
    assert refused.status_code == 503 and "1001" in refused.json()["detail"]
    assert client.get("/watch/recommendations").json()["popular"]


def test_the_token_is_write_only(client):
    assert client.get("/admin/watch-settings").json() == {"token_set": False}
    saved = client.put("/admin/watch-settings", json={"token": "very-secret"})
    assert saved.json() == {"token_set": True}
    assert "very-secret" not in client.get("/admin/watch-settings").text
    assert b"very-secret" not in (client.app.state.settings.data_dir / "settings.db").read_bytes()
    assert client.put("/admin/watch-settings", json={"token": ""}).json() == {"token_set": False}


def test_shares_links_and_purge(client, db_gateway):
    login(client, "alice")
    add(client)
    assert client.post("/watch/shares", json={"title": "x"}).status_code == 422
    assert client.post("/watch/shares", json={"title": "x", "recipient": "nobody"}).status_code == 404
    sent = client.post("/watch/shares", json={"title": "For Bob", "recipient": "bob"}).json()
    assert sent["token"] is None
    token = client.post("/watch/shares", json={"title": "Public", "link": True, "expires_in_days": 7}).json()["token"]
    read = client.get(f"/watch/shares/public/{token}", headers=identity(uid=""))
    assert read.status_code == 200 and read.json()["rows"][0]["name"] == "Heat" and "uid-alice" not in read.text
    assert len(client.get("/watch/shares").json()["sent"]) == 2
    client.headers.update(identity("u-2", "bob", "bob@example.com"))
    assert [s["title"] for s in client.get("/watch/shares").json()["received"]] == ["For Bob"]
    assert client.get(f"/watch/shares/{sent['share']['id']}").json()["rows"]
    assert client.delete("/watch/accounts/uid-alice").status_code == 204
    assert not [key for key in db_gateway.records if key[0].startswith("watch_")]

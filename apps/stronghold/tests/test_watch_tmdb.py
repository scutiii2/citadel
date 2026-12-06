"""Tests for the TMDB client and token setting."""

import asyncio

import httpx
import pytest
from cryptography.fernet import Fernet
from src.citadel_auth.failure import Code
from src.watch.tmdb import Tmdb, TmdbError
from src.watch.settings import TmdbToken
from src.secret_box import SecretBox
from pathlib import Path


GENRES = {"genres": [{"id": 80, "name": "Crime"}]}


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_search_keeps_movies_and_series_and_caches():
    seen = []

    def handler(request):
        seen.append(request.url.path)
        assert request.headers["Authorization"] == "Bearer t0k"
        if "genre" in request.url.path:
            return httpx.Response(200, json=GENRES)
        return httpx.Response(200, json={"results": [
            {"media_type": "movie", "id": 11, "title": "Heat", "release_date": "1995-12-15", "genre_ids": [80],
             "overview": "x", "poster_path": "/a.jpg", "vote_average": 8.0},
            {"media_type": "tv", "id": 22, "name": "Dark", "first_air_date": "", "genre_ids": []},
            {"media_type": "person", "id": 3, "name": "A"}]})

    tmdb = Tmdb(client(handler), lambda: "t0k")
    found = asyncio.run(tmdb.search("heat"))
    assert [(t["media"], t["tmdb_id"], t["year"], t["genres"]) for t in found] == [
        ("movie", 11, 1995, ["Crime"]), ("series", 22, None, [])]
    count = len(seen)
    asyncio.run(tmdb.search("heat"))
    assert len(seen) == count


@pytest.mark.parametrize("token,status,code", [("", 200, Code.DEP_NOT_CONFIGURED), ("x", 401, Code.DEP_AUTH_REJECTED), ("x", 500, Code.DEP_ERROR)])
def test_failures_are_numbered(token, status, code):
    tmdb = Tmdb(client(lambda request: httpx.Response(status, json={})), lambda: token)
    with pytest.raises(TmdbError) as failed:
        asyncio.run(tmdb.search("heat"))
    assert failed.value.code == code


def test_details_and_episodes():
    def handler(request):
        assert request.headers["Authorization"] == "Bearer t0k"
        if request.url.path.endswith("/11"):
            return httpx.Response(200, json={"id": 11, "title": "Heat", "release_date": "1995-12-15",
                "genres": [{"name": "Crime"}], "overview": "x", "poster_path": "/a.jpg", "vote_average": 8.0})
        if request.url.path.endswith("/22"):
            return httpx.Response(200, json={"id": 22, "name": "Dark", "first_air_date": "2017-12-01",
                "genres": [{"name": "Drama"}], "overview": "y", "poster_path": "/b.jpg", "vote_average": 8.5,
                "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 10}]})
        if "/season/1" in request.url.path:
            return httpx.Response(200, json={"episodes": [
                {"season_number": 1, "episode_number": 1, "name": "Ep1", "air_date": "2017-12-01"},
                {"season_number": 1, "episode_number": 2, "name": "Ep2", "air_date": "2017-12-08"}]})
        return httpx.Response(404, json={})

    tmdb = Tmdb(client(handler), lambda: "t0k")
    movie = asyncio.run(tmdb.details("movie", 11))
    assert (movie["media"], movie["tmdb_id"], movie["year"], movie["genres"]) == ("movie", 11, 1995, ["Crime"])
    series = asyncio.run(tmdb.details("series", 22))
    assert (series["media"], series["tmdb_id"], series["year"], series["genres"]) == ("series", 22, 2017, ["Drama"])
    seasons = asyncio.run(tmdb.seasons(22))
    assert seasons == [{"season": 1, "name": "Season 1", "episode_count": 10}]
    episodes = asyncio.run(tmdb.episodes(22, 1))
    assert episodes == [{"season": 1, "episode": 1, "name": "Ep1", "air_date": "2017-12-01"},
                        {"season": 1, "episode": 2, "name": "Ep2", "air_date": "2017-12-08"}]


def test_recommendations_and_check():
    def handler(request):
        assert request.headers["Authorization"] == "Bearer t0k"
        if "genre" in request.url.path:
            return httpx.Response(200, json=GENRES)
        if request.url.path.endswith("/recommendations"):
            return httpx.Response(200, json={"results": [
                {"media_type": "movie", "id": 100, "title": "Rec", "release_date": "2020-01-01", "genre_ids": [80],
                 "overview": "z", "poster_path": "/c.jpg", "vote_average": 7.5}]})
        if "authentication" in request.url.path:
            return httpx.Response(200, json={})
        return httpx.Response(404, json={})

    tmdb = Tmdb(client(handler), lambda: "t0k")
    recs = asyncio.run(tmdb.recommendations("movie", 11))
    assert recs == [{"media": "movie", "tmdb_id": 100, "name": "Rec", "year": 2020, "genres": ["Crime"],
                     "overview": "z", "poster_path": "/c.jpg", "score": 7.5}]
    ok = asyncio.run(tmdb.check())
    assert ok is True


def test_check_false_on_401():
    tmdb = Tmdb(client(lambda request: httpx.Response(401, json={})), lambda: "x")
    ok = asyncio.run(tmdb.check())
    assert ok is False


def test_extra_catalog_pages_keep_media_and_pagination():
    def handler(request):
        path = request.url.path
        if "genre" in path:
            return httpx.Response(200, json=GENRES)
        assert request.url.params["page"] == "2"
        if path.endswith("/recommendations"):
            return httpx.Response(200, json={"total_pages": 2, "results": [{"id": 10, "name": "Series"}]})
        assert request.url.params["sort_by"] == "popularity.desc"
        return httpx.Response(200, json={"total_pages": 3, "results": [{"id": 11, "name": "Popular"}]})

    tmdb = Tmdb(client(handler), lambda: "token")
    personal, more = asyncio.run(tmdb.recommendation_page("series", 1, 2))
    assert [item["media"] for item in personal] == ["series"] and not more
    popular, more = asyncio.run(tmdb.discovery_page(2))
    assert [item["media"] for item in popular] == ["movie", "series"] and more


def test_no_redirects():
    """TMDB client must not follow redirects."""
    def handler(request):
        if "Location" in request.headers:
            return httpx.Response(404, json={})
        return httpx.Response(302, headers={"Location": "http://evil.com"}, json={})

    tmdb = Tmdb(client(handler), lambda: "t0k")
    with pytest.raises(TmdbError) as exc:
        asyncio.run(tmdb.search("test"))
    assert exc.value.code == Code.DEP_ERROR


def test_truncation_and_validation():
    def handler(request):
        if "genre" in request.url.path:
            return httpx.Response(200, json=GENRES)
        return httpx.Response(200, json={"results": [
            {"media_type": "movie", "id": 1, "title": "x" * 400, "release_date": "2020-01-01", "genre_ids": [],
             "overview": "y" * 3000, "poster_path": "/valid.jpg", "vote_average": 5.0}]})

    tmdb = Tmdb(client(handler), lambda: "t0k")
    found = asyncio.run(tmdb.search("x"))
    assert len(found[0]["name"]) == 300
    assert len(found[0]["overview"]) == 2000
    assert found[0]["poster_path"] == "/valid.jpg"

    # Invalid poster path rejected
    def handler2(request):
        if "genre" in request.url.path:
            return httpx.Response(200, json=GENRES)
        return httpx.Response(200, json={"results": [
            {"media_type": "movie", "id": 1, "title": "A", "release_date": "2020-01-01", "genre_ids": [],
             "overview": "x", "poster_path": "http://evil.com/x.jpg", "vote_average": 5.0}]})

    tmdb2 = Tmdb(client(handler2), lambda: "t0k")
    found2 = asyncio.run(tmdb2.search("a"))
    assert found2[0]["poster_path"] == ""


def test_settings_token(tmp_path):
    key = base64_key()
    box = SecretBox(key)
    path = tmp_path / "settings.db"
    token_store = TmdbToken(path, box)

    assert token_store.is_set() is False
    token_store.set("my-token")
    assert token_store.is_set() is True
    assert token_store.get() == "my-token"
    token_store.set("")
    assert token_store.is_set() is False


def test_settings_token_persists(tmp_path):
    key = base64_key()
    box = SecretBox(key)
    path = tmp_path / "settings.db"
    token_store = TmdbToken(path, box)
    token_store.set("persist-me")

    token_store2 = TmdbToken(path, box)
    assert token_store2.get() == "persist-me"


def base64_key():
    """Generate a valid Fernet key for testing."""
    return Fernet.generate_key().decode("ascii")


def test_cache_cap_eviction():
    """Cache evicts oldest when over 500 entries."""
    request_count = 0

    def handler(request):
        nonlocal request_count
        request_count += 1
        if "genre" in request.url.path:
            return httpx.Response(200, json=GENRES)
        return httpx.Response(200, json={"results": [{"media_type": "movie", "id": request_count,
            "title": f"M{request_count}", "release_date": "2020-01-01", "genre_ids": [], "overview": "",
            "poster_path": "", "vote_average": 5.0}]})

    tmdb = Tmdb(client(handler), lambda: "t0k")
    for i in range(510):
        asyncio.run(tmdb.search(f"q{i}"))
    # 500 cache entries, but we make 510 search + 2 genre calls (first search) = 514 total
    assert request_count == 514
    assert len(tmdb._cache) == 500  # Cache capped at 500


def test_genre_mapping_cached():
    genre_calls = []

    def handler(request):
        if "genre" in request.url.path:
            genre_calls.append(1)
            return httpx.Response(200, json=GENRES)
        return httpx.Response(200, json={"results": [
            {"media_type": "movie", "id": 11, "title": "Heat", "release_date": "1995-12-15", "genre_ids": [80],
             "overview": "x", "poster_path": "/a.jpg", "vote_average": 8.0}]})

    tmdb = Tmdb(client(handler), lambda: "t0k")
    asyncio.run(tmdb.search("heat"))
    asyncio.run(tmdb.search("heat2"))
    # Two genre endpoints (movie and TV) cached for 24 hours
    assert len(genre_calls) == 2


def test_tv_to_series_mapping():
    def handler(request):
        return httpx.Response(200, json={"results": [
            {"media_type": "tv", "id": 22, "name": "Dark", "first_air_date": "", "genre_ids": []}]})

    tmdb = Tmdb(client(handler), lambda: "t0k")
    found = asyncio.run(tmdb.search("dark"))
    assert found[0]["media"] == "series"


def test_timeout_raises():
    tmdb = Tmdb(client(lambda request: (_ for _ in ()).throw(httpx.TimeoutException("timeout"))), lambda: "t0k")
    with pytest.raises(TmdbError) as exc:
        asyncio.run(tmdb.search("x"))
    assert exc.value.code == Code.DEP_TIMEOUT


def test_network_error_raises():
    tmdb = Tmdb(client(lambda request: (_ for _ in ()).throw(httpx.ConnectError("refused", request=None))), lambda: "t0k")
    with pytest.raises(TmdbError) as exc:
        asyncio.run(tmdb.search("x"))
    assert exc.value.code == Code.DEP_UNAVAILABLE


def test_invalid_json_raises():
    tmdb = Tmdb(client(lambda request: httpx.Response(200, text="not json")), lambda: "t0k")
    with pytest.raises(TmdbError) as exc:
        asyncio.run(tmdb.search("x"))
    assert exc.value.code == Code.DEP_ERROR

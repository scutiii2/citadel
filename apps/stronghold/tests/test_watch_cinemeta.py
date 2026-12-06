"""The no-login title source and the choice between it and TMDB. No real network."""

import asyncio

import httpx
import pytest

from src.watch.cinemeta import IMDB_BASE, Cinemeta, TitleSource
from src.watch.tmdb import Tmdb, TmdbError

HEAT = IMDB_BASE + 113277
SHOW = IMDB_BASE + 903747


def answer(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if "/catalog/" in url:
        kind = "series" if "/series/" in url else "movie"
        row = {"imdb_id": "tt0903747" if kind == "series" else "tt0113277", "type": kind,
               "name": "Show" if kind == "series" else "Heat", "releaseInfo": "2008–2013", "poster": "https://evil.test/x"}
        return httpx.Response(200, json={"metas": [row, {"id": "kitsu:1", "name": "Other"}]})
    if url.endswith("tt9999999.json"):
        return httpx.Response(307, headers={"location": "https://evil.test/meta.json"})
    if "v3-cinemeta" in url:
        return httpx.Response(307, headers={"location": url.replace("v3-cinemeta", "cinemeta-live")})
    videos = [{"season": 1, "episode": 2, "name": "Two", "released": "2008-01-28T05:00:00.000Z"},
              {"season": 1, "number": 1, "name": "Pilot"}, {"season": 0, "episode": 1}]
    return httpx.Response(200, json={"meta": {"imdb_id": "tt0903747", "type": "series", "name": "Show",
                                              "genres": ["Crime"], "videos": videos}})


def source(token: str = "") -> TitleSource:
    client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return TitleSource(Tmdb(client, lambda: token), Cinemeta(client), lambda: token)


def test_search_and_popular_mix_both_kinds_and_build_posters():
    found = asyncio.run(source().search("heat"))
    assert [(t["tmdb_id"], t["media"], t["year"]) for t in found] == [(HEAT, "movie", 2008), (SHOW, "series", 2008)]
    assert found[0]["poster_path"] == "https://images.metahub.space/poster/small/tt0113277/img"
    assert len(asyncio.run(source().trending())) == 2


def test_extra_cinemeta_titles_continue_through_the_cached_catalog():
    def handler(request):
        if "/catalog/" not in request.url.path:
            return answer(request)
        kind = "series" if "/series/" in request.url.path else "movie"
        start = 2_000_000 if kind == "series" else 1_000_000
        return httpx.Response(200, json={"metas": [
            {"imdb_id": f"tt{start + index}", "type": kind, "name": f"{kind} {index}"} for index in range(35)
        ]})

    catalog = Cinemeta(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    first, has_more = asyncio.run(catalog.discovery_page(1))
    assert [item["name"] for item in first[:2]] == ["movie 10", "series 10"]
    assert len(first) == 40 and has_more
    last, has_more = asyncio.run(catalog.discovery_page(2))
    assert len(last) == 10 and not has_more
    similar, has_more = asyncio.run(catalog.recommendation_page("series", SHOW, 2))
    assert [item["name"] for item in similar[:1]] == ["series 20"] and not has_more


def test_series_details_follow_one_strem_redirect():
    one = source()
    assert [s["name"] for s in asyncio.run(one.seasons(SHOW))] == ["Specials", "Season 1"]
    rows = asyncio.run(one.episodes(SHOW, 1))
    assert [(r["episode"], r["air_date"]) for r in rows] == [(1, None), (2, "2008-01-28")]
    assert asyncio.run(one.details("series", SHOW))["tmdb_id"] == SHOW


def test_a_redirect_elsewhere_and_a_tmdb_id_without_token_are_refused():
    with pytest.raises(TmdbError, match="DEP_ERROR"):
        asyncio.run(source().details("movie", IMDB_BASE + 9999999))
    with pytest.raises(TmdbError, match="DEP_NOT_CONFIGURED"):
        asyncio.run(source().details("movie", 11))

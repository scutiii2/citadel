"""Tests for recommendations and statistics."""

import asyncio
from datetime import date

from src.citadel_auth.failure import Code
from src.watch import insights
from src.watch.tmdb import TmdbError


def title(name, tmdb_id, rating=None, status="watched", media="movie", log=()):
    return {"id": f"{tmdb_id:032x}", "media": media, "tmdb_id": tmdb_id, "name": name, "rating": rating,
            "status": status, "genres": ["Crime"], "episodes": {}, "log": list(log), "updated_at": name}


class FakeTmdb:
    async def trending(self):
        return [{"media": "movie", "tmdb_id": i, "name": name} for i, name in ((100, "Both"), (2, "Seen"), (102, "Hidden"), (103, "Hot"))]

    async def recommendations(self, media, tmdb_id):
        shared = {"media": "movie", "tmdb_id": 100, "name": "Both", "score": 5.0}
        single = {"media": "movie", "tmdb_id": 101, "name": "One", "score": 9.0}
        seen = {"media": "movie", "tmdb_id": 2, "name": "Seen", "score": 9.9}
        hidden = {"media": "movie", "tmdb_id": 102, "name": "Hidden", "score": 9.9}
        return [shared, single, seen, hidden] if tmdb_id == 1 else [shared]


def test_ranking_and_filtering():
    mine = [title("A", 1, 9), title("B", 2, 8), title("Low", 3, 4), title("Later", 4, status="watchlist")]
    out = asyncio.run(insights.recommend(mine, {"movie:102"}, FakeTmdb()))
    assert [i["name"] for i in out["items"]] == ["Both", "One"]
    assert sorted(out["items"][0]["because"]) == ["A", "B"]
    assert [i["name"] for i in out["watchlist"]] == ["Later"]
    assert [i["name"] for i in out["popular"]] == ["Hot"]


def test_no_seeds_says_so():
    out = asyncio.run(insights.recommend([title("Low", 3, 4)], set(), FakeTmdb()))
    assert out["items"] == [] and "rate a title" in out["note"] and "unavailable" not in out["note"]
    assert [i["name"] for i in out["popular"]] == ["Both", "Seen", "Hidden", "Hot"]


def test_popular_failure_leaves_the_rest():
    class Broken(FakeTmdb):
        async def trending(self):
            raise TmdbError(Code.DEP_TIMEOUT)

    out = asyncio.run(insights.recommend([title("A", 1, 9)], set(), Broken()))
    assert out["popular"] == [] and out["items"] and "did not answer" in out["note"]


def test_extra_batches_use_the_right_sources_and_exclusions():
    class Paged(FakeTmdb):
        async def discovery_page(self, page):
            assert page == 2
            trending = await self.trending()
            return [*trending, trending[-1]], False

        async def recommendation_page(self, media, tmdb_id, page):
            assert page == 3
            return await self.recommendations(media, tmdb_id), True

    library = [title("A", 1, 9), title("Seen", 2, 8)]
    suggestions = asyncio.run(insights.more(library, {"movie:102"}, Paged(), "suggestions", 2))
    assert [item["name"] for item in suggestions["items"]] == ["Both", "Hot"]
    assert suggestions["next_page"] is None
    personal = asyncio.run(insights.more(library, {"movie:102"}, Paged(), "for-you", 2))
    assert [item["name"] for item in personal["items"]] == ["Both", "One"]
    assert personal["next_page"] == 3
    assert asyncio.run(insights.more([], set(), Paged(), "for-you", 1)) == {"items": [], "next_page": None}


def test_stats():
    out = insights.stats([title("A", 1, 9, log=[{"date": "2026-11-02"}]), title("B", 2, 6)], date(2026, 12, 5))
    assert out["by_status"]["watched"] == 2 and out["average_rating"] == 7.5
    assert out["ratings"]["9"] == 1 and out["genres"][0] == {"genre": "Crime", "count": 2}
    assert len(out["months"]) == 12 and out["months"][-2] == {"month": "2026-11", "count": 1}

def test_months_follow_the_calendar():
    months = [m["month"] for m in insights.stats([], date(2027, 3, 1))["months"]]
    assert months[0] == "2026-04" and months[-2:] == ["2027-02", "2027-03"] and len(set(months)) == 12

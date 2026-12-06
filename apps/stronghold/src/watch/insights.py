"""Recommendations and statistics for watched titles."""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import date
from typing import Any, Literal

from src.watch import rules
from src.watch.tmdb import TmdbError

DiscoveryShelf = Literal["for-you", "suggestions"]
MAX_DISCOVERY_PAGE = 499


async def recommend(
    titles: list[dict[str, Any]], hidden: set[str], tmdb
) -> dict[str, Any]:
    """Generate recommendations based on rated titles.

    Seeds: up to 10 titles rated 8 or higher (4 stars), newest first.
    For each seed, fetch TMDB recommendations.
    Exclude titles already in library (non-watchlist status) and hidden.
    Rank by number of seeds that suggest a title, then by TMDB score.
    Return up to 30 items with "because" lists, plus what is popular this week.
    """
    seeds = _seeds(titles)
    watchlist = [rules.view(t) for t in titles if t["status"] == "watchlist"]
    # Everything already in the library is excluded; watchlist titles are listed apart.
    skip = hidden | _known(titles)

    if not seeds:
        popular, problem = await _popular(tmdb, skip)
        note = f"Personal suggestions start once you rate a title 4 stars or more. {problem}".strip()
        return {"items": [], "popular": popular, "watchlist": watchlist, "note": note}

    results = await asyncio.gather(*[tmdb.recommendations(s["media"], s["tmdb_id"]) for s in seeds])

    items = _rank(seeds, results, skip)
    popular, problem = await _popular(tmdb, skip | {_key(item) for item in items})
    return {"items": items, "popular": popular, "watchlist": watchlist, "note": problem}


async def more(titles: list[dict[str, Any]], hidden: set[str], tmdb, shelf: DiscoveryShelf, page: int) -> dict[str, Any]:
    """Get one extra batch for the requested shelf. Page 1 is the first extra batch."""
    skip = hidden | _known(titles)
    if shelf == "suggestions":
        rows, has_more = await tmdb.discovery_page(page)
        items = [_candidate(row) for row in _fresh(rows, skip)]
    else:
        seeds = _seeds(titles)
        answers = await asyncio.gather(*(tmdb.recommendation_page(seed["media"], seed["tmdb_id"], page + 1) for seed in seeds))
        items = _rank(seeds, [rows for rows, _ in answers], skip)
        has_more = any(available for _, available in answers)
    return {"items": items, "next_page": page + 1 if has_more and page < MAX_DISCOVERY_PAGE else None}


def _key(item: dict[str, Any]) -> str:
    return f"{item['media']}:{item['tmdb_id']}"


def _known(titles: list[dict[str, Any]]) -> set[str]:
    return {_key(title) for title in titles if title.get("tmdb_id")}


def _seeds(titles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rated = [title for title in titles if title.get("tmdb_id") and (rules.view(title)["effective_rating"] or 0) >= 8]
    return sorted(rated, key=lambda title: title["updated_at"], reverse=True)[:10]


def _fresh(rows: list[dict[str, Any]], skip: set[str]) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row["tmdb_id"] is not None and (key := _key(row)) not in skip:
            found.setdefault(key, row)
    return list(found.values())


def _rank(seeds: list[dict[str, Any]], results: list[list[dict[str, Any]]], skip: set[str]) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for seed, recs in zip(seeds, results):
        for rec in _fresh(recs, skip):
            item = found.setdefault(_key(rec), _candidate(rec))
            if seed["name"] not in item["because"]:
                item["because"].append(seed["name"])

    return sorted(found.values(), key=lambda item: (len(item["because"]), item["score"]), reverse=True)[:30]


def _candidate(found: dict[str, Any]) -> dict[str, Any]:
    return {
        "media": found["media"], "tmdb_id": found["tmdb_id"], "name": found["name"], "year": found.get("year"),
        "genres": found.get("genres", []), "overview": found.get("overview", ""),
        "poster_path": found.get("poster_path", ""), "score": found.get("score", 0), "because": [],
    }


async def _popular(tmdb, skip: set[str]) -> tuple[list[dict[str, Any]], str]:
    """Up to 20 titles popular this week, needing no ratings. Extra to the answer, so a failing
    title source leaves the list empty and returns why."""
    try:
        found = await tmdb.trending()
    except TmdbError:
        return [], "Popular titles are unavailable: the title service did not answer."
    return [_candidate(row) for row in _fresh(found, skip)[:20]], ""


def stats(titles: list[dict[str, Any]], today: date) -> dict[str, Any]:
    """Counts by type and status, average and spread of effective ratings, top genres, watches per month."""
    ratings = [r for t in titles if (r := rules.view(t)["effective_rating"]) is not None]
    spread = Counter(str(int(r + 0.5)) for r in ratings)
    genres = Counter(g for t in titles if t["status"] != "watchlist" for g in t.get("genres", []))
    watched = Counter(row.get("date", "")[:7] for t in titles for row in t.get("log", []))
    months = []
    for back in range(11, -1, -1):
        year, month = divmod(today.year * 12 + today.month - 1 - back, 12)
        key = f"{year}-{month + 1:02d}"
        months.append({"month": key, "count": watched[key]})
    return {
        "total": len(titles),
        "by_media": dict(Counter(t["media"] for t in titles)),
        "by_status": dict(Counter(t["status"] for t in titles)),
        "average_rating": round(sum(ratings) / len(ratings), 1) if ratings else None,
        "ratings": {str(i): spread[str(i)] for i in range(1, 11)},
        "genres": [{"genre": g, "count": c} for g, c in genres.most_common(8)],
        "months": months,
    }

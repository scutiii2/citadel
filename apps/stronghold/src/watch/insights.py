"""Recommendations and statistics for watched titles."""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import date
from typing import Any

from src.watch import rules


async def recommend(
    titles: list[dict[str, Any]], hidden: set[str], tmdb
) -> dict[str, Any]:
    """Generate recommendations based on rated titles.

    Seeds: up to 10 titles rated 8 or higher (4 stars), newest first.
    For each seed, fetch TMDB recommendations.
    Exclude titles already in library (non-watchlist status) and hidden.
    Rank by number of seeds that suggest a title, then by TMDB score.
    Return up to 30 items with "because" lists.
    """
    # Get seeds: titles with effective_rating >= 8, sorted by updated_at descending
    seeds = []
    for t in titles:
        eff = rules.view(t)["effective_rating"]
        if eff is not None and eff >= 8 and t.get("tmdb_id"):
            seeds.append(t)
    seeds = sorted(seeds, key=lambda t: t["updated_at"], reverse=True)[:10]

    watchlist = [rules.view(t) for t in titles if t["status"] == "watchlist"]
    # Everything already in the library is excluded; watchlist titles are listed apart.
    known = {f"{t['media']}:{t['tmdb_id']}" for t in titles if t.get("tmdb_id")}

    if not seeds:
        return {"items": [], "watchlist": watchlist, "note": "Rate a few titles 4 stars or more to get suggestions."}

    results = await asyncio.gather(*[tmdb.recommendations(s["media"], s["tmdb_id"]) for s in seeds])

    found: dict[str, dict[str, Any]] = {}
    for seed, recs in zip(seeds, results):
        for rec in recs:
            key = f"{rec['media']}:{rec['tmdb_id']}"
            if rec["tmdb_id"] is None or key in hidden or key in known:
                continue
            item = found.setdefault(key, {
                "media": rec["media"], "tmdb_id": rec["tmdb_id"], "name": rec["name"], "year": rec.get("year"),
                "genres": rec.get("genres", []), "overview": rec.get("overview", ""),
                "poster_path": rec.get("poster_path", ""), "score": rec.get("score", 0), "because": [],
            })
            if seed["name"] not in item["because"]:
                item["because"].append(seed["name"])

    items = sorted(found.values(), key=lambda c: (len(c["because"]), c["score"]), reverse=True)
    return {"items": items[:30], "watchlist": watchlist, "note": ""}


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

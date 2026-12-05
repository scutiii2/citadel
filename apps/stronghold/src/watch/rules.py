"""Pure rules of the watch record."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal

Media = Literal["movie", "series"]
Status = Literal["watchlist", "watching", "watched", "dropped"]
STATUSES = ("watchlist", "watching", "watched", "dropped")
MAX_TITLES = 2_000
MAX_LOG = 500
MAX_EPISODES = 2_000
REVIEW_MAX = 5_000


class WatchError(Exception):
    """A refusal whose message is safe to show."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def rating(value: Any) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not 1 <= value <= 10:
        raise WatchError(422, "A rating is a whole number from 1 to 10.")
    return value


def review(value: Any) -> str:
    if not isinstance(value, str) or len(value) > REVIEW_MAX:
        raise WatchError(422, f"A review is text of at most {REVIEW_MAX} characters.")
    return value


def watched_on(day: date) -> str:
    # One day of slack: the server runs in UTC and the viewer may be ahead of it.
    if day > date.today() + timedelta(days=1):
        raise WatchError(422, "A watch date cannot be in the future.")
    return day.isoformat()


def average(title: dict[str, Any]) -> float | None:
    rated = [e["rating"] for e in title["episodes"].values() if e.get("rating")]
    return round(sum(rated) / len(rated), 1) if rated else None


def view(title: dict[str, Any]) -> dict[str, Any]:
    own = title.get("rating")
    effective = own if own is not None else average(title)
    return {**{k: v for k, v in title.items() if k not in ("key", "owner")},
            "effective_rating": effective, "rating_is_average": own is None and effective is not None}
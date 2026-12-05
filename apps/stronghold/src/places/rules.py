"""Pure rules of the places record."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal

Category = Literal["restaurant", "cafe", "bar", "shop", "attraction", "lodging", "other"]
Status = Literal["want", "visited"]
CATEGORIES = ("restaurant", "cafe", "bar", "shop", "attraction", "lodging", "other")
STATUSES = ("want", "visited")
MAX_PLACES = 2_000
MAX_VISITS = 500
MAX_COMMENTS = 500
MAX_PHOTOS = 6
PHOTO_BYTES = 5 * 1024 * 1024
QUOTA_BYTES = 500 * 1024 * 1024


class PlaceError(Exception):
    """A refusal whose message is safe to show."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def text(value: Any, limit: int, what: str, *, required: bool = False) -> str:
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise PlaceError(422, f"{what} is text of {'1 to' if required else 'at most'} {limit} characters.")
    return value.strip() if required else value


def rating(value: Any) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not 1 <= value <= 10:
        raise PlaceError(422, "A rating is a whole number from 1 to 10.")
    return value


def choice(value: Any, allowed: tuple[str, ...], what: str) -> str:
    if value not in allowed:
        raise PlaceError(422, f"Unknown {what}.")
    return value


def coordinate(value: Any, limit: int, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not -limit <= value <= limit:
        raise PlaceError(422, f"{what} runs from -{limit} to {limit}.")
    return float(value)


def tags(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > 20:
        raise PlaceError(422, "Give at most 20 tags.")
    cleaned = [text(item, 40, "A tag", required=True) for item in value]
    return list(dict.fromkeys(cleaned))


def visited_on(day: date) -> str:
    # One day of slack: the server runs in UTC and the viewer may be ahead of it.
    if day > date.today() + timedelta(days=1):
        raise PlaceError(422, "A visit date cannot be in the future.")
    return day.isoformat()


def view(doc: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in doc.items() if k not in ("key", "owner")}


comment_view = view

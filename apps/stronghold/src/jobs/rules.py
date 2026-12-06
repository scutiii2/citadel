"""Pure rules for the Jobs page: label a job's employment type, score it against a profile, key it."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from typing import Literal

Employment = Literal["full_time", "part_time", "contract", "freelance", "internship", "unknown"]
State = Literal["new", "seen", "saved", "applied", "hidden"]
SOURCE_TYPES = ("FULLTIME", "PARTTIME", "CONTRACTOR", "INTERN")

_FREELANCE = re.compile(r"\b(freelanc\w*|project[- ]based|per[- ]project|gig|independent contractor)\b", re.I)
_PART = re.compile(r"\bpart[- ]time\b", re.I)
_CONTRACT = re.compile(r"\b(contract|b2b|fixed[- ]term|temporary)\b", re.I)
_INTERN = re.compile(r"\b(intern|internship|ojt)\b", re.I)
_FULL = re.compile(r"\b(full[- ]time|permanent|regular (employment|position|staff))\b", re.I)
_SINGLE = {"FULLTIME": "full_time", "PARTTIME": "part_time", "INTERN": "internship"}


class JobsError(Exception):
    """A refused request; api.py answers it with `status` and `message`."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


_FAMILIES = (("freelance", _FREELANCE), ("part_time", _PART), ("contract", _CONTRACT),
             ("internship", _INTERN), ("full_time", _FULL))


def _found(text: str) -> list[str]:
    return [label for label, pattern in _FAMILIES if pattern.search(text)]


def classify(title: str, description: str, source_types: Iterable[str]) -> Employment:
    """The title decides first. Then a source type. Then the description, but only when it names one
    kind of work: a post that lists full-time, part-time and freelance together says nothing."""
    types = {t.upper() for t in source_types}
    in_title = _found(title)
    if in_title:
        return in_title[0]  # type: ignore[return-value]
    if types == {"CONTRACTOR"}:
        return "contract"
    if len(types) == 1 and next(iter(types)) in _SINGLE:
        return _SINGLE[next(iter(types))]  # type: ignore[return-value]
    in_text = _found(description[:2000])
    return in_text[0] if len(in_text) == 1 else "unknown"  # type: ignore[return-value]


def match(skills: Iterable[str], title: str, description: str) -> int | None:
    wanted = [s.strip().lower() for s in skills if s.strip()][:100]
    if not wanted:
        return None
    text = f"{title}\n{description}".lower()
    hits = sum(1 for s in wanted if re.search(rf"(?<!\w){re.escape(s)}(?!\w)", text))
    return min(100, round(100 * hits / min(len(wanted), 8)))


def job_key(title: str, company: str, location: str) -> str:
    norm = "|".join(re.sub(r"\s+", " ", part.strip().lower()) for part in (title, company, location))
    return hashlib.sha1(norm.encode()).hexdigest()[:32]

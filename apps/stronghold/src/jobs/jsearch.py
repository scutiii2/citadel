"""JSearch (RapidAPI) client: Philippine job search, answers normalized for the Jobs page."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from urllib.parse import urlparse

import httpx

URL = "https://jsearch.p.rapidapi.com/search-v2"
HOST = "jsearch.p.rapidapi.com"


class JSearchError(Exception):
    def __init__(self, message: str, *, not_configured: bool = False) -> None:
        super().__init__(message)
        self.not_configured = not_configured


def _money(low, high, currency) -> str:
    if not low and not high:
        return ""
    span = f"{int(low):,} - {int(high):,}" if low and high else f"{int(low or high):,}"
    return f"{currency} {span}".strip()


def normalize(raw: dict) -> dict:
    title, company = (raw.get("job_title") or "").strip(), (raw.get("employer_name") or "").strip()
    link = (raw.get("job_apply_link") or "").strip()
    if not title or not company or urlparse(link).scheme not in {"http", "https"}:
        return {}
    place = ", ".join(p for p in (raw.get("job_city"), raw.get("job_state"), raw.get("job_country")) if p)
    types = raw.get("job_employment_types") or ([raw["job_employment_type"]] if raw.get("job_employment_type") else [])
    return {
        "title": title[:300], "company": company[:200], "location": place[:200], "url": link[:2000],
        "publisher": (raw.get("job_publisher") or "")[:100],
        "posted_at": raw.get("job_posted_at_datetime_utc") or "",
        "description": (raw.get("job_description") or "")[:4000],
        "salary": _money(raw.get("job_min_salary"), raw.get("job_max_salary"), raw.get("job_salary_currency") or ""),
        "remote": bool(raw.get("job_is_remote")) or bool(re.search(r"\bremote\b", title, re.I)), "types": [str(t).upper() for t in types],
    }


class JSearch:
    def __init__(self, key: Callable[[], str], *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._key, self._transport = key, transport

    async def search(self, query: str, *, remote: bool | None, types: Sequence[str]) -> list[dict]:
        key = self._key()
        if not key:
            raise JSearchError("JSearch is not configured", not_configured=True)
        params = {"query": query, "page": "1", "num_pages": "1", "country": "ph", "date_posted": "week"}
        if remote is not None:
            params["work_from_home"] = "true" if remote else "false"
        if types:
            params["employment_types"] = ",".join(types)
        headers = {"X-RapidAPI-Key": key, "X-RapidAPI-Host": HOST}
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=False, transport=self._transport) as client:
                response = await client.get(URL, params=params, headers=headers)
        except httpx.HTTPError as error:
            raise JSearchError("JSearch could not be reached") from error
        if response.status_code != 200:
            raise JSearchError(f"JSearch answered {response.status_code}")
        try:
            data = response.json().get("data") or []
            if isinstance(data, dict):  # search-v2 answers {"jobs": [...], "cursor": ...}
                data = data.get("jobs") or []
        except ValueError as error:
            raise JSearchError("JSearch sent an unreadable answer") from error
        return [row for row in map(normalize, data) if row]

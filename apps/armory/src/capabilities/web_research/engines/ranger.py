"""Ranger, Armory's own web search, read and crawl service (runs in its own container).

Ranger HTTP API, every call sends ``Authorization: Bearer <token>`` where the
token is read from a file when it is used - never logged, never in an error.

  POST /api/search {query, limit, topic, timeout} -> {query, results: [{title, url, snippet}]}
      502 search failed, 503 search not set up
  POST /api/read  {url, timeout} -> {url, title, status, markdown, engine, tried}
      400 refused, 404 page missing, 502 every engine failed
  POST /api/crawl {url, limit, timeout} -> 202 {id}; 429 queue full
  GET  /api/crawl/{id} -> {status: queued|running|done|failed|cancelled,
      complete, pages: [{url, title, status, markdown}], error}
  DELETE /api/crawl/{id}
"""

from __future__ import annotations

import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import quote

from src.capabilities.web_research.engines.base import (
    Crawl, Engine, EngineError, Hit, Page, PageMissing, json_request,
)
from src.citadel_auth.failure import Code

# The timeout Ranger is told to use is a few seconds shorter than the engine's
# own budget, so its answer arrives before the chain's deadline.
_REQUEST_TRIM_SECONDS = 5.0
# How long to wait between crawl polls, and the longest a single poll may take.
POLL_SECONDS = 2.0
MIN_REQUEST_SECONDS = 5.0


class RangerEngine(Engine):
    """Armory's own Ranger service: search, read and crawl."""

    name = "Ranger"
    operations = frozenset({"read", "crawl", "search"})
    timeout = 60.0

    def __init__(self, base_url: str, token_file: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._token_file = Path(token_file)

    def configured(self) -> bool:
        return bool(self._base_url) and bool(self._token())

    def _token(self) -> str | None:
        """Read the token from the file when it is needed; never cache it."""
        try:
            return self._token_file.read_text(encoding="utf-8").strip()
        except OSError:
            return None

    def search(self, query: str, max_results: int, topic: str, timeout: float) -> list[Hit]:
        body = {"query": query, "limit": max_results, "topic": topic, "timeout": _send_timeout(timeout)}
        # Any error status, a 404 from an older Ranger included, moves on to the next engine.
        data = self._request("POST", "/api/search", body, timeout)
        return [Hit(r.get("title") or "", r.get("url") or "", r.get("snippet") or "", 0) for r in data.get("results", [])]

    def read(self, url: str, timeout: float) -> Page:
        try:
            data = self._request("POST", "/api/read", {"url": url, "timeout": _send_timeout(timeout)}, timeout)
        except EngineError as error:
            # Only a read's 404 is about the page; on the job routes it is about the job.
            if getattr(error.__cause__, "code", None) == 404:
                raise PageMissing(404) from error
            raise
        return Page(url, data.get("markdown") or "", data.get("title") or "")

    def crawl(self, url: str, limit: int, timeout: float) -> Crawl:
        deadline = time.monotonic() + timeout
        body = {"url": url, "limit": limit, "timeout": _send_timeout(timeout)}
        data = self._request("POST", "/api/crawl", body, timeout)
        job_id = data.get("id")
        if not job_id:
            raise EngineError(Code.DEP_ERROR, f"{self.name} did not return a crawl id")
        path = f"/api/crawl/{quote(str(job_id), safe='')}"
        pages: list[dict] = []
        complete = False
        job_status: str | None = None
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                state = self._request("GET", path, None, min(remaining, MIN_REQUEST_SECONDS))
                job_status = state.get("status")
                pages = state.get("pages") or pages
                complete = bool(state.get("complete"))
                if job_status in ("done", "failed", "cancelled"):
                    break
                time.sleep(min(POLL_SECONDS, max(0.0, deadline - time.monotonic())))
        except EngineError:
            self._cancel(path)
            raise
        if job_status in ("failed", "cancelled"):
            self._cancel(path)
            raise EngineError(Code.DEP_ERROR, f"{self.name} crawl {job_status}")
        if job_status != "done":
            # Timed out before the crawl completed: stop paying for the job.
            self._cancel(path)
        return Crawl(self._pages(pages)[:limit], complete)

    @staticmethod
    def _pages(items: list[dict]) -> tuple[Page, ...]:
        pages = []
        for item in items or []:
            code = item.get("status")
            text = item.get("markdown") or ""
            if text.strip() and not (isinstance(code, int) and code >= 400):
                pages.append(Page(item.get("url") or "(unknown address)", text, item.get("title") or ""))
        return tuple(pages)

    def _cancel(self, path: str) -> None:
        # Best effort: a gone job is already cancelled.
        with suppress(Exception):
            self._request("DELETE", path, None, MIN_REQUEST_SECONDS)

    def _request(self, method: str, path: str, body: dict | None, timeout: float) -> dict:
        token = self._token()
        if not token:
            raise EngineError(Code.DEP_NOT_CONFIGURED, f"{self.name} has no token")
        return json_request(self.name, method, self._base_url + path, token, body, timeout)


def _send_timeout(timeout: float) -> float:
    """The timeout sent to Ranger: a few seconds shorter than the engine's own."""
    return max(timeout - _REQUEST_TRIM_SECONDS, 1.0)

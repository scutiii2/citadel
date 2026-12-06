"""The Jobs background refresh: due searches, one at a time, paused."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from src.jobs.jsearch import JSearchError
from src.jobs.rules import classify, job_key, match
from src.jobs.store import JobsStore

logger = logging.getLogger(__name__)

_TICK = 900  # 15 minutes


class JobsService:
    def __init__(self, store: JobsStore, jsearch, budget) -> None:
        self._store = store
        self._jsearch = jsearch
        self._budget = budget

    async def run_search(self, owner: str, search_id: str) -> int:
        """One JSearch call for one search, upserted and recorded. Returns the new-job count;
        never raises: an empty budget or a failing search records `last_error` and raises nothing."""
        doc = await self._store.get_search(owner, search_id)
        if not self._budget.take():
            return await self._record(owner, search_id, error="Monthly request budget reached") or 0
        try:
            rows = await self._jsearch.search(doc["query"], remote=doc.get("remote"),
                                              types=doc.get("types") or [])
        except JSearchError as error:
            return await self._record(owner, search_id, error=str(error)) or 0
        new = await self._upsert(owner, search_id, rows)
        await self._store.record_run(owner, search_id, new=new, error="")
        return new

    async def _record(self, owner: str, search_id: str, *, error: str, new: int = 0) -> int:
        await self._store.record_run(owner, search_id, new=new, error=error)
        return new

    async def _upsert(self, owner: str, search_id: str, rows: list[dict]) -> int:
        profile = await self._store.profile(owner)
        prepared = []
        for row in rows:
            prepared.append({
                **row,
                "id": job_key(row["title"], row["company"], row["location"]),
                "employment": classify(row["title"], row["description"], row["types"]),
                "employment_by": "rule",
                "match": match(profile.get("skills") or [], row["title"], row["description"]),
            })
        return await self._store.upsert(owner, search_id, prepared)

    async def run_due(self, now: datetime | None = None) -> int:
        """Run every due search, oldest first, one at a time. Returns how many ran."""
        ran = 0
        for owner, search in await self._store.due(now or datetime.now(timezone.utc)):
            try:
                await self.run_search(owner, search["id"])
            except Exception:
                logger.exception("Jobs refresh for %s/%s failed", owner, search["id"])
            ran += 1
            await asyncio.sleep(2.0)  # one search at a time, 2 second pause
        return ran


class JobsRefresher:
    """One background task, started with Stronghold: every tick, run the due searches."""

    def __init__(self, service: JobsService, *, tick: int = _TICK, pause: float = 2.0) -> None:
        self._service = service
        self._tick = tick
        self._pause = pause

    async def run(self) -> None:
        while True:
            await asyncio.sleep(self._tick)
            try:
                await self._service.run_due()
            except Exception:
                logger.exception("Jobs refresher tick failed")

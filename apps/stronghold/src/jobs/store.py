"""Jobs storage in Treasury documents: profile, searches, listings."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from src.document_store import DocumentStore
from src.jobs.rules import JobsError
from src.schema.models import JobListingDoc, JobProfileDoc, JobSearchDoc

PROFILES = "job_profile"
SEARCHES = "job_searches"
LISTINGS = "job_listings"
MAX_SEARCHES = 5
MAX_LISTINGS = 1_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _naive(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed


# shortcut: one lock per process; add a version field and a retry if Stronghold ever runs more than one replica.
class JobsStore:
    def __init__(self, docs: DocumentStore) -> None:
        self._docs = docs
        self._lock = asyncio.Lock()

    # -- profile ------------------------------------------------------------

    async def profile(self, owner: str) -> dict[str, Any]:
        doc = await self._docs.get(PROFILES, owner)
        if doc is None:
            return {"resume_name": "", "resume_text": "", "skills": [], "ats": None, "updated_at": ""}
        return {k: doc[k] for k in ("resume_name", "resume_text", "skills", "ats", "updated_at")}

    async def save_profile(self, owner: str, resume_name: str, resume_text: str,
                           skills: list[str], ats: dict | None = None) -> dict[str, Any]:
        doc = {
            "key": owner, "owner": owner, "resume_name": resume_name[:200],
            "resume_text": resume_text[:30000],
            "skills": [s.strip().lower()[:60] for s in skills if s.strip()][:100],
            "ats": ats,
            "updated_at": _now(),
        }
        JobProfileDoc.model_validate(doc)
        await self._docs.put(PROFILES, owner, doc)
        return doc

    async def delete_profile(self, owner: str) -> None:
        await self._docs.delete(PROFILES, owner)

    # -- searches -----------------------------------------------------------

    async def searches(self, owner: str) -> list[dict[str, Any]]:
        docs = await self._docs.query(SEARCHES, {"owner": owner})
        return sorted(docs, key=lambda d: d["created_at"])

    async def get_search(self, owner: str, search_id: str) -> dict[str, Any]:
        doc = await self._docs.get(SEARCHES, f"{owner}:{search_id}")
        if doc is None:
            raise JobsError(404, "No such search.")
        return doc

    async def add_search(self, owner: str, fields: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            if len(await self.searches(owner)) >= MAX_SEARCHES:
                raise JobsError(409, f"Maximum {MAX_SEARCHES} searches reached.")
            search_id = uuid4().hex
            now = _now()
            doc = dict(
                key=f"{owner}:{search_id}", id=search_id, owner=owner,
                name=(fields.get("name") or "")[:80],
                query=(fields.get("query") or "")[:200],
                remote=fields.get("remote"), types=list(fields.get("types") or []),
                interval_hours=int(fields.get("interval_hours") or 6),
                enabled=bool(fields.get("enabled", True)),
                last_run=None, last_error="", last_new=0,
                created_at=now, updated_at=now,
            )
            JobSearchDoc.model_validate(doc)
            await self._docs.put(SEARCHES, doc["key"], doc)
            return doc

    async def patch_search(self, owner: str, search_id: str, changes: dict[str, Any],
                           updated_at: str) -> dict[str, Any]:
        async with self._lock:
            doc = await self.get_search(owner, search_id)
            if updated_at != doc["updated_at"]:
                raise JobsError(409, "This search changed meanwhile. Reload and try again.")
            if "name" in changes:
                doc["name"] = (changes["name"] or "")[:80]
            if "query" in changes:
                doc["query"] = (changes["query"] or "")[:200]
            if "remote" in changes:
                doc["remote"] = changes["remote"]
            if "types" in changes:
                doc["types"] = list(changes["types"] or [])
            if "interval_hours" in changes:
                doc["interval_hours"] = int(changes["interval_hours"])
            if "enabled" in changes:
                doc["enabled"] = bool(changes["enabled"])
            doc["updated_at"] = _now()
            JobSearchDoc.model_validate(doc)
            await self._docs.put(SEARCHES, doc["key"], doc)
            return doc

    async def delete_search(self, owner: str, search_id: str) -> None:
        async with self._lock:
            if not await self._docs.delete(SEARCHES, f"{owner}:{search_id}"):
                raise JobsError(404, "No such search.")

    async def record_run(self, owner: str, search_id: str, *, new: int, error: str = "") -> dict[str, Any]:
        """Save the run's outcome. Three errors in a row disable the search; a success resets the count."""
        async with self._lock:
            doc = await self.get_search(owner, search_id)
            doc["last_run"] = _now()
            doc["last_new"] = new
            if error:
                doc["last_error"] = error[:1000]
                doc["error_streak"] = int(doc.get("error_streak", 0)) + 1
                if doc["error_streak"] >= 3:
                    doc["enabled"] = False
            else:
                doc["last_error"] = ""
                doc["error_streak"] = 0
            doc["updated_at"] = _now()
            JobSearchDoc.model_validate(doc)
            await self._docs.put(SEARCHES, doc["key"], doc)
            return doc

    # -- listings -----------------------------------------------------------

    async def _all_listings(self, owner: str) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        while True:
            page = await self._docs.query(LISTINGS, {"owner": owner}, limit=500, offset=len(result))
            result.extend(page)
            if len(page) < 500:
                return result

    async def listings(self, owner: str, *, state: str | None = None, employment: str | None = None,
                       search: str | None = None, min_match: int | None = None, q: str | None = None,
                       sort: str = "match") -> list[dict[str, Any]]:
        docs = await self._all_listings(owner)
        if state:
            docs = [d for d in docs if d["state"] == state]
        if employment:
            docs = [d for d in docs if d["employment"] == employment]
        if search:
            docs = [d for d in docs if search in d.get("search_ids", [])]
        if min_match is not None:
            docs = [d for d in docs if d.get("match") is not None and d["match"] >= min_match]
        if q:
            wanted = q.casefold()
            docs = [d for d in docs if wanted in d["title"].casefold() or wanted in d["company"].casefold()]
        if sort == "posted":
            return sorted(docs, key=lambda d: d["posted_at"] or "", reverse=True)
        if sort == "seen":
            return sorted(docs, key=lambda d: d.get("first_seen", ""), reverse=True)
        return sorted(docs, key=lambda d: d.get("match") if d.get("match") is not None else -1, reverse=True)

    async def upsert(self, owner: str, search_id: str, jobs: list[dict[str, Any]]) -> int:
        """Save one refresh's jobs. Returns how many were new. Keeps an existing job's state,
        its manual or triage label and its first_seen; refreshes search_ids, match and source fields."""
        async with self._lock:
            existing_docs = {d["key"]: d for d in await self._all_listings(owner)}
            new_count = 0
            # First, write all new/updated jobs
            for job in jobs:
                job_id = job["id"]
                key = f"{owner}:{job_id}"
                exp = existing_docs.get(key)
                if exp:
                    # Preserve state, first_seen, and manual/triage employment label
                    if exp["employment_by"] in ("manual", "triage"):
                        empl, empby = exp["employment"], exp["employment_by"]
                    else:
                        empl, empby = job.get("employment"), job.get("employment_by", "rule")
                    new_doc = {
                        "key": key, "owner": owner, "id": job_id,
                        "title": job["title"][:300], "company": job["company"][:200],
                        "location": job["location"][:200], "url": job["url"][:2000],
                        "publisher": job.get("publisher", "")[:100],
                        "posted_at": job.get("posted_at", ""),
                        "description": job.get("description", "")[:4000],
                        "salary": job.get("salary", ""), "remote": bool(job.get("remote")),
                        "employment": empl, "employment_by": empby,
                        "match": job.get("match"),
                        "state": exp["state"], "first_seen": exp["first_seen"],
                        "updated_at": _now(),
                        "search_ids": sorted(set(exp.get("search_ids", [])) | {search_id}),
                    }
                else:
                    new_count += 1
                    new_doc = {
                        "key": key, "owner": owner, "id": job_id,
                        "title": job["title"][:300], "company": job["company"][:200],
                        "location": job["location"][:200], "url": job["url"][:2000],
                        "publisher": job.get("publisher", "")[:100],
                        "posted_at": job.get("posted_at", ""),
                        "description": job.get("description", "")[:4000],
                        "salary": job.get("salary", ""), "remote": bool(job.get("remote")),
                        "employment": job.get("employment"), "employment_by": job.get("employment_by", "rule"),
                        "match": job.get("match"),
                        "state": "new", "first_seen": _now(), "updated_at": _now(),
                        "search_ids": [search_id],
                    }
                existing_docs[key] = new_doc
                await self._docs.put(LISTINGS, key, new_doc)

            # Prune: delete oldest hidden then seen rows to get to limit
            over = len(existing_docs) - MAX_LISTINGS
            if over > 0:
                prunable = sorted(
                    (d for d in existing_docs.values() if d["state"] in ("hidden", "seen")),
                    key=lambda d: (d["state"] != "hidden", d["first_seen"])
                )
                for doc in prunable[:over]:
                    del existing_docs[doc["key"]]
                    await self._docs.delete(LISTINGS, doc["key"])
            return new_count

    async def get_listing(self, owner: str, job_id: str) -> dict[str, Any]:
        doc = await self._docs.get(LISTINGS, f"{owner}:{job_id}")
        if doc is None:
            raise JobsError(404, "No such job.")
        return doc

    async def patch_listing(self, owner: str, job_id: str, changes: dict[str, Any],
                            updated_at: str) -> dict[str, Any]:
        async with self._lock:
            doc = await self.get_listing(owner, job_id)
            if updated_at != doc["updated_at"]:
                raise JobsError(409, "This job changed meanwhile. Reload and try again.")
            if "state" in changes:
                doc["state"] = changes["state"]
            if "employment" in changes:
                doc["employment"] = changes["employment"]
                doc["employment_by"] = "manual"
            doc["updated_at"] = _now()
            await self._docs.put(LISTINGS, doc["key"], doc)
            return doc

    async def set_employment(self, owner: str, job_id: str, label: str) -> None:
        """Triage's answer; never overwrites a manual label."""
        async with self._lock:
            doc = await self.get_listing(owner, job_id)
            if doc["employment_by"] != "manual":
                doc["employment"], doc["employment_by"] = label, "triage"
                doc["updated_at"] = _now()
                await self._docs.put(LISTINGS, doc["key"], doc)

    async def mark_all_seen(self, owner: str) -> int:
        async with self._lock:
            docs = await self._docs.query(LISTINGS, {"owner": owner, "state": "new"})
            for doc in docs:
                doc["state"] = "seen"
                doc["updated_at"] = _now()
                await self._docs.put(LISTINGS, doc["key"], doc)
            return len(docs)

    async def summary(self, owner: str) -> dict[str, Any]:
        docs = await self._all_listings(owner)
        new_count = sum(1 for d in docs if d["state"] == "new")
        last_run = max((s["last_run"] or "" for s in await self.searches(owner)), default="")
        return {"new": new_count, "last_run": last_run}

    async def unknown(self, owner: str, limit: int = 20) -> list[dict[str, Any]]:
        return (await self._docs.query(LISTINGS, {"owner": owner, "employment": "unknown"}))[:limit]

    # -- background loop ----------------------------------------------------

    async def due(self, now: datetime) -> list[tuple[str, dict[str, Any]]]:
        """(owner uid, search) for every enabled search past its interval, oldest last_run first."""
        docs = await self._docs.query(SEARCHES, {"enabled": True})
        result = []
        for doc in docs:
            if doc.get("last_run"):
                elapsed = (now - _naive(doc["last_run"])).total_seconds()
                if elapsed < doc["interval_hours"] * 3600:
                    continue
            result.append((doc["owner"], doc))
        return sorted(result, key=lambda pair: pair[1].get("last_run") or "")

    async def purge(self, owner: str) -> None:
        """Remove an owner's profile, searches and listings."""
        async with self._lock:
            for collection in (PROFILES, SEARCHES, LISTINGS):
                for doc in await self._docs.query(collection, {"owner": owner}):
                    await self._docs.delete(collection, doc["key"])
            await self._docs.delete(PROFILES, owner)

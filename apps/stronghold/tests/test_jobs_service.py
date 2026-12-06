"""Tests for the Jobs refresh service and refresher loop."""

import asyncio
from datetime import datetime, timedelta

from src.jobs.service import JobsRefresher, JobsService
from src.jobs.settings import Budget
from src.jobs.store import JobsStore
from tests.conftest import FakeDbGateway


class FakeJSearch:
    def __init__(self, results_per_query: dict[str, list[dict]] | None = None, error: str | None = None) -> None:
        self.results = results_per_query or {}
        self.error = error
        self.calls: list[tuple[str, bool | None, list[str]]] = []

    async def search(self, query: str, *, remote: bool | None, types: list[str]) -> list[dict]:
        self.calls.append((query, remote, types))
        if self.error:
            from src.jobs.jsearch import JSearchError
            raise JSearchError(self.error)
        return self.results.get(query, [])


def _job(types=("CONTRACTOR",), title="Python Dev", description="python"):
    return {"title": title, "company": "Acme", "location": "Makati", "url": "https://x.test/1",
            "publisher": "P", "posted_at": "", "description": description, "salary": "",
            "remote": False, "types": list(types)}


def _search(store, owner="u1", query="python"):
    return asyncio.run(store.add_search(owner, {"name": "py", "query": query, "remote": None,
                                                "types": [], "interval_hours": 6, "enabled": True}))


def test_run_search_stores_a_labelled_scored_job_once(tmp_path):
    store, budget = JobsStore(FakeDbGateway()), Budget(tmp_path / "s.db")
    asyncio.run(store.save_profile("u1", "cv.pdf", "Python dev", ["python"]))
    search = _search(store)
    fake = FakeJSearch({"python": [_job()]})
    service = JobsService(store, fake, budget)
    assert asyncio.run(service.run_search("u1", search["id"])) == 1
    assert asyncio.run(service.run_search("u1", search["id"])) == 0
    job = asyncio.run(store.listings("u1"))[0]
    assert (job["employment"], job["employment_by"], job["match"], job["state"]) == ("contract", "rule", 100, "new")
    assert budget.used() == 2
    assert len(fake.calls) == 2


def test_budget_exhausted_records_error_and_does_not_call_jsearch(tmp_path):
    store, budget = JobsStore(FakeDbGateway()), Budget(tmp_path / "s.db")
    budget.set_limit(0)
    search = _search(store)
    fake = FakeJSearch({"python": [_job()]})
    service = JobsService(store, fake, budget)
    assert asyncio.run(service.run_search("u1", search["id"])) == 0
    assert fake.calls == []
    saved = asyncio.run(store.get_search("u1", search["id"]))
    assert "budget" in saved["last_error"].lower()


def test_jsearch_failure_records_error_and_keeps_search_enabled(tmp_path):
    store, budget = JobsStore(FakeDbGateway()), Budget(tmp_path / "s.db")
    search = _search(store)
    fake = FakeJSearch(error="JSearch answered 429")
    service = JobsService(store, fake, budget)
    assert asyncio.run(service.run_search("u1", search["id"])) == 0
    saved = asyncio.run(store.get_search("u1", search["id"]))
    assert "429" in saved["last_error"] and saved["enabled"] is True
    assert budget.used() == 1  # the request still counted


def test_refresher_runs_only_overdue_searches(tmp_path):
    store, budget = JobsStore(FakeDbGateway()), Budget(tmp_path / "s.db")
    fresh = _search(store, query="fresh")
    asyncio.run(store.record_run("u1", fresh["id"], new=0))  # just ran
    due = _search(store, owner="u2", query="due")
    # Backdate the due search's last_run.
    doc = asyncio.run(store.get_search("u2", due["id"]))
    old = (datetime(2026, 12, 6, 12, 0, 0) - timedelta(hours=7)).isoformat()
    asyncio.run(store._docs.put("job_searches", doc["key"], {**doc, "last_run": old}))

    fake = FakeJSearch({"fresh": [_job(title="F", description="fresh work")],
                        "due": [_job(title="D", description="due work")]})
    service = JobsService(store, fake, budget)
    ran = asyncio.run(service.run_due(datetime(2026, 12, 6, 12, 0, 0)))
    assert ran == 1
    assert [c[0] for c in fake.calls] == ["due"]


def test_refresher_loop_ticks_and_survives_cancel():
    ran = []

    class FakeService:
        async def run_due(self):
            ran.append(1)

    loop = JobsRefresher(FakeService(), tick=0.01, pause=0.0)
    task = asyncio.run(_run_cancelled(loop))
    assert not task.cancelled() is None and len(ran) >= 1


async def _run_cancelled(loop):
    task = asyncio.create_task(loop.run())
    await asyncio.sleep(0.05)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    return task

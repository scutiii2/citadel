"""Tests for the jobs store: profile, searches, listings, purge, prune, due."""

import asyncio
from datetime import datetime, timedelta

import pytest
from src.jobs import rules
from src.jobs.store import JobsStore
from tests.conftest import FakeDbGateway

JOB = {
    "id": "a" * 32, "title": "Python Dev", "company": "Acme", "location": "Makati",
    "url": "https://x.test/1", "publisher": "P", "posted_at": "",
    "description": "python", "salary": "", "remote": False, "types": ["CONTRACTOR"],
    "employment": "contract", "employment_by": "rule", "match": 100,
}


def run(coro):
    return asyncio.run(coro)


def test_sixth_search_refused():
    store = JobsStore(FakeDbGateway())
    for i in range(5):
        run(store.add_search("u1", {"name": f"s{i}", "query": "q", "remote": None,
                                    "types": [], "interval_hours": 6, "enabled": True}))
    with pytest.raises(rules.JobsError) as refused:
        run(store.add_search("u1", {"name": "sixth", "query": "q", "remote": None,
                                    "types": [], "interval_hours": 6, "enabled": True}))
    assert refused.value.status == 409


def test_upsert_counts_new_and_keeps_saved_state_and_manual_label():
    store = JobsStore(FakeDbGateway())
    run(store.save_profile("u1", "cv.pdf", "Python dev", ["python"]))
    search = run(store.add_search("u1", {"name": "py", "query": "python", "remote": None,
                                         "types": [], "interval_hours": 6, "enabled": True}))
    assert run(store.upsert("u1", search["id"], [JOB])) == 1
    assert run(store.upsert("u1", search["id"], [JOB])) == 0
    job = run(store.listings("u1"))[0]
    assert job["state"] == "new" and job["employment"] == "contract" and job["employment_by"] == "rule"

    # A manual label and a saved state survive a second upsert.
    saved = run(store.patch_listing("u1", JOB["id"], {"state": "saved", "employment": "full_time"},
                                    job["updated_at"]))
    assert run(store.upsert("u1", search["id"], [{**JOB, "employment": "contract"}])) == 0
    job2 = run(store.get_listing("u1", JOB["id"]))
    assert job2["state"] == "saved" and job2["employment"] == "full_time" and job2["employment_by"] == "manual"
    assert saved["first_seen"] == job2["first_seen"]


def test_accounts_are_separate():
    store = JobsStore(FakeDbGateway())
    run(store.save_profile("u1", "cv1.pdf", "Python", ["python"]))
    run(store.save_profile("u2", "cv2.pdf", "Java", ["java"]))
    search1 = run(store.add_search("u1", {"name": "py", "query": "python", "remote": None,
                                          "types": [], "interval_hours": 6, "enabled": True}))
    run(store.upsert("u1", search1["id"], [JOB]))
    assert run(store.listings("u2")) == []
    with pytest.raises(rules.JobsError):
        run(store.get_listing("u2", JOB["id"]))


def test_prune_keeps_saved_and_applied_and_drops_oldest_hidden_first(monkeypatch):
    """Over limit, prune oldest hidden then seen before saved or applied."""
    from src.jobs import store as store_module
    monkeypatch.setattr(store_module, "MAX_LISTINGS", 3)
    store = JobsStore(FakeDbGateway())
    search = run(store.add_search("u1", {"name": "s", "query": "q", "remote": None,
                                         "types": [], "interval_hours": 6, "enabled": True}))

    def mk(n):
        return {**JOB, "id": f"{n:032x}", "title": f"Job {n}",
                "employment": "unknown", "employment_by": "rule", "match": None}

    run(store.upsert("u1", search["id"], [mk(1), mk(2), mk(3), mk(4), mk(5)]))
    # Set states through the store: 1 saved, 2 hidden, 3 seen; 4 and 5 stay new.
    for n, state in ((1, "saved"), (2, "hidden"), (3, "seen")):
        doc = run(store.get_listing("u1", mk(n)["id"]))
        run(store.patch_listing("u1", doc["id"], {"state": state}, doc["updated_at"]))

    # New jobs are never pruned, so the over-count is only relieved on a refresh that
    # touches the prunable rows: re-upsert the hidden and seen jobs.
    run(store.upsert("u1", search["id"], [mk(2), mk(3)]))

    remaining = run(store.listings("u1"))
    titles = {d["title"] for d in remaining}
    # Over by 2: the hidden job (oldest prunable class) and the seen job go; saved and new stay.
    assert len(titles) == 3
    assert titles == {"Job 1", "Job 4", "Job 5"}


def test_record_run_disables_after_three_errors_and_resets_on_success():
    store = JobsStore(FakeDbGateway())
    search = run(store.add_search("u1", {"name": "s", "query": "q", "remote": None,
                                         "types": [], "interval_hours": 6, "enabled": True}))
    for _ in range(2):
        run(store.record_run("u1", search["id"], new=0, error="JSearch answered 429"))
    assert run(store.get_search("u1", search["id"]))["enabled"] is True
    run(store.record_run("u1", search["id"], new=0, error="JSearch answered 429"))
    disabled = run(store.get_search("u1", search["id"]))
    assert disabled["enabled"] is False and "429" in disabled["last_error"]
    run(store.patch_search("u1", search["id"], {"enabled": True}, disabled["updated_at"]))
    run(store.record_run("u1", search["id"], new=2, error=""))
    fixed = run(store.get_search("u1", search["id"]))
    assert fixed["enabled"] is True and fixed["last_error"] == "" and fixed["last_new"] == 2


def test_due_returns_only_enabled_overdue_searches():
    store = JobsStore(FakeDbGateway())
    now = datetime(2026, 12, 6, 12, 0, 0)
    # Fresh: just ran, not overdue
    fresh = run(store.add_search("u1", {"name": "fresh", "query": "q", "remote": None,
                                        "types": [], "interval_hours": 6, "enabled": True}))
    run(store.record_run("u1", fresh["id"], new=0))
    # Disabled: won't run
    disabled = run(store.add_search("u2", {"name": "off", "query": "q", "remote": None,
                                           "types": [], "interval_hours": 6, "enabled": False}))
    # Overdue: last_run older than interval
    overdue = run(store.add_search("u3", {"name": "due", "query": "q", "remote": None,
                                          "types": [], "interval_hours": 6, "enabled": True}))
    # Backdate its last_run beyond the interval via direct store write
    old_time = (now - timedelta(hours=7)).isoformat()
    # Use the docs directly to set last_run
    docs = store._docs
    asyncio.run(docs.put("job_searches", f"u3:{overdue['id']}", {**overdue, "last_run": old_time}))

    due = run(store.due(now))
    due_uids = [u for u, _ in due]
    assert "u1" not in due_uids  # just ran
    assert "u2" not in due_uids  # disabled
    assert "u3" in due_uids  # overdue


def test_purge_empties_all_three_collections():
    docs = FakeDbGateway()
    store = JobsStore(docs)
    run(store.save_profile("u1", "cv.pdf", "Python", ["python"]))
    search = run(store.add_search("u1", {"name": "s", "query": "q", "remote": None,
                                         "types": [], "interval_hours": 6, "enabled": True}))
    run(store.upsert("u1", search["id"], [JOB]))
    run(store.purge("u1"))
    assert not [key for key in docs.records if key[0].startswith("job_")]
    # Another account's data stays.
    run(store.save_profile("u2", "other.pdf", "Go", ["go"]))
    run(store.purge("u1"))
    assert run(store.profile("u2"))["resume_name"] == "other.pdf"
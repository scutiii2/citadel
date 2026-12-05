"""Tests for watch shares."""

import asyncio

import pytest
from src.watch.rules import WatchError
from src.watch.shares import WatchShares
from tests.conftest import FakeDbGateway

ROWS = [{"media": "movie", "tmdb_id": 1, "name": "Heat", "year": 1995, "genres": [], "poster_path": "",
         "status": "watched", "rating": 9, "review": "secret", "episodes": {}, "log": []}]


def run(coro):
    return asyncio.run(coro)


def test_account_share_access_and_reviews_left_out():
    shares = WatchShares(FakeDbGateway())
    share, token = run(shares.create("u-1", "ana", "Mine", ROWS, False, recipient=("u-2", "bo"), expires_in_days=None))
    assert token is None
    got = run(shares.get("u-2", share["id"]))
    assert "review" not in got["rows"][0] and "log" not in got["rows"][0]
    with pytest.raises(WatchError):
        run(shares.get("u-3", share["id"]))


def test_link_expires_and_revokes():
    docs = FakeDbGateway()
    shares = WatchShares(docs)
    share, token = run(shares.create("u-1", "ana", "Mine", ROWS, True, recipient=None, expires_in_days=1))
    assert run(shares.public(token))["rows"][0]["review"] == "secret"
    assert token not in str(docs.records)
    for doc in docs.records.values():
        doc["expires_at"] = "2000-01-01T00:00:00+00:00"
    with pytest.raises(WatchError):
        run(shares.public(token))
    run(shares.delete("u-1", share["id"]))
    assert docs.records == {}

def test_lists_reviews_limit_and_purge(monkeypatch):
    docs = FakeDbGateway()
    shares = WatchShares(docs)
    sent, _ = run(shares.create("u-1", "ana", "Mine", ROWS, True, recipient=("u-2", "bo")))
    link, _ = run(shares.create("u-1", "ana", "Link", ROWS, False))
    listed = run(shares.sent("u-1"))
    assert {s["id"] for s in listed} == {sent["id"], link["id"]} and all("rows" not in s for s in listed)
    assert run(shares.get("u-2", sent["id"]))["rows"][0]["review"] == "secret"
    assert run(shares.get("u-1", link["id"]))["link"] is True
    assert "u-2" not in str(run(shares.received("u-2")))
    monkeypatch.setattr("src.watch.shares.MAX_ACTIVE", 2)
    with pytest.raises(WatchError):
        run(shares.create("u-1", "ana", "Third", ROWS, False))
    run(shares.purge("u-1"))
    assert docs.records == {}


def test_purge_removes_received_and_series_average_is_shared():
    docs = FakeDbGateway()
    shares = WatchShares(docs)
    show = dict(ROWS[0], media="series", rating=None, episodes={"1x1": {"rating": 8}, "1x2": {"rating": 5}})
    share, _ = run(shares.create("u-1", "ana", "Mine", [show], False, recipient=("u-2", "bo")))
    assert share["rows"][0]["rating"] == 6.5
    run(shares.purge("u-2"))
    assert docs.records == {}

"""Tests for the watch title store and rules."""

import asyncio
from datetime import date, timedelta

import pytest
from src.watch import rules
from src.watch.store import WatchStore
from tests.conftest import FakeDbGateway

MOVIE = {"media": "movie", "tmdb_id": 11, "name": "Heat", "year": 1995, "genres": ["Crime"]}
SHOW = {"media": "series", "tmdb_id": 22, "name": "Dark", "year": 2017, "genres": ["Drama"]}


def run(coro):
    return asyncio.run(coro)


def test_adding_twice_returns_the_same_title_and_accounts_are_separate():
    store = WatchStore(FakeDbGateway())
    first, created = run(store.add("u-1", MOVIE))
    again, created_again = run(store.add("u-1", MOVIE))
    assert (created, created_again, again["id"]) == (True, False, first["id"])
    assert first["status"] == "watchlist"
    with pytest.raises(rules.WatchError) as refused:
        run(store.get("u-2", first["id"]))
    assert refused.value.status == 404


def test_rating_and_logging_move_the_status():
    store = WatchStore(FakeDbGateway())
    movie, _ = run(store.add("u-1", MOVIE))
    assert run(store.patch("u-1", movie["id"], {"rating": 9}, movie["updated_at"]))["status"] == "watched"
    show, _ = run(store.add("u-1", SHOW))
    show = run(store.set_episode("u-1", show["id"], 1, 1, {"rating": 8}))
    show = run(store.set_episode("u-1", show["id"], 1, 2, {"rating": 5}))
    seen = rules.view(show)
    assert (seen["status"], seen["effective_rating"], seen["rating_is_average"]) == ("watching", 6.5, True)


def test_refusals():
    store = WatchStore(FakeDbGateway())
    movie, _ = run(store.add("u-1", MOVIE))
    for call, code in (
        (store.patch("u-1", movie["id"], {"rating": 11}, movie["updated_at"]), 422),
        (store.patch("u-1", movie["id"], {"rating": 5}, "2000-01-01T00:00:00Z"), 409),
        (store.add_log("u-1", movie["id"], date.today() + timedelta(days=2)), 422),
        (store.set_episode("u-1", movie["id"], 1, 1, {"rating": 5}), 422),
    ):
        with pytest.raises(rules.WatchError) as refused:
            run(call)
        assert refused.value.status == code


def test_purge_removes_only_that_account():
    docs = FakeDbGateway()
    store = WatchStore(docs)
    run(store.add("u-1", MOVIE))
    run(store.add("u-2", MOVIE))
    run(store.purge("u-1"))
    assert run(store.all("u-1")) == [] and len(run(store.all("u-2"))) == 1


def test_documents_fit_the_schema_and_episodes_can_be_removed():
    docs = FakeDbGateway()
    store = WatchStore(docs)
    show, _ = run(store.add("u-1", SHOW))
    assert show["key"] == f"u-1:{show['id']}"
    show = run(store.set_episode("u-1", show["id"], 0, 1, {"review": "special"}))
    assert show["status"] == "watchlist"
    assert run(store.remove_episode("u-1", show["id"], 0, 1))["episodes"] == {}
    with pytest.raises(rules.WatchError) as refused:
        run(store.delete("u-1", "0" * 32))
    assert refused.value.status == 404


def test_limits_and_listing_see_past_one_page(monkeypatch):
    monkeypatch.setattr(rules, "MAX_TITLES", 502)
    store = WatchStore(FakeDbGateway())
    for n in range(502):
        run(store.add("u-1", {"media": "movie", "name": f"M{n}"}))
    assert len(run(store.all("u-1"))) == 502
    with pytest.raises(rules.WatchError):
        run(store.add("u-1", {"media": "movie", "name": "one more"}))
    run(store.purge("u-1"))
    assert run(store.all("u-1")) == []

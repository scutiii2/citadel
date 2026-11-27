"""The pure rules: which reset is spent, what a boost does, what expires."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.usage.allowance import Allowance, AllowanceError, ResetNotFound

NOW = datetime(2026, 3, 15, 10, 0, 0)
DAY = timedelta(days=1)


def holding(*kinds: str, auto: bool = True) -> Allowance:
    allowance = Allowance("u", auto_use=auto)
    for kind in kinds:
        allowance.grant(kind, 1, None, NOW)
    return allowance


@pytest.mark.parametrize("held, blocked, spent", [
    (("six_hour", "both"), {"six_hour"}, ["six_hour"]),
    (("both",), {"six_hour"}, ["both"]),
    (("weekly",), {"six_hour"}, []),
    (("weekly", "both"), {"weekly"}, ["weekly"]),
    (("six_hour", "weekly", "both"), {"six_hour", "weekly"}, ["both"]),
    (("six_hour", "weekly"), {"six_hour", "weekly"}, ["six_hour", "weekly"]),
    (("six_hour",), {"six_hour", "weekly"}, []),
    (("both",), set(), []),
])
def test_which_resets_unblock_an_account(held, blocked, spent) -> None:
    assert [r.kind for r in holding(*held).plan(blocked, NOW)] == spent


def test_the_soonest_expiry_goes_first_and_an_expired_reset_is_ignored() -> None:
    allowance = Allowance("u")
    allowance.grant("six_hour", 1, None, NOW)
    allowance.grant("six_hour", 1, NOW + 2 * DAY, NOW)
    allowance.grant("six_hour", 1, NOW + DAY, NOW)

    assert allowance.plan({"six_hour"}, NOW)[0].expires_at == NOW + DAY
    assert allowance.plan({"six_hour"}, NOW + DAY)[0].expires_at == NOW + 2 * DAY
    assert len(allowance.live_resets(NOW + 3 * DAY)) == 1


def test_using_a_reset_clears_its_windows_and_removes_it() -> None:
    allowance = holding("both")
    reset = allowance.live_resets(NOW)[0]

    allowance.use(reset.id, NOW)

    assert allowance.cleared == {"six_hour": NOW, "weekly": NOW} and not allowance.resets
    with pytest.raises(ResetNotFound):
        allowance.use(reset.id, NOW)


def test_an_account_holds_at_most_100_resets() -> None:
    allowance = Allowance("u")
    allowance.grant("weekly", 100, None, NOW)

    with pytest.raises(AllowanceError):
        allowance.grant("weekly", 1, None, NOW)
    assert len(allowance.resets) == 100


def test_the_highest_active_boost_applies_and_unlimited_stays_unlimited() -> None:
    allowance = Allowance("u")
    allowance.add_boost(("six_hour",), 50, NOW + DAY, NOW)
    allowance.add_boost(("six_hour", "weekly"), 20, NOW + 2 * DAY, NOW)

    assert allowance.limit("six_hour", 100, NOW) == 150
    assert allowance.limit("weekly", 100, NOW) == 120
    assert allowance.limit("six_hour", 100, NOW + DAY) == 120
    assert allowance.limit("six_hour", 0, NOW) == 0
    assert allowance.limit("six_hour", 100, NOW + 2 * DAY) == 100


def test_the_document_round_trips_and_pruning_drops_what_ended() -> None:
    allowance = holding("six_hour")
    allowance.grant("weekly", 1, NOW + DAY, NOW)
    allowance.add_boost(("weekly",), 10, NOW + DAY, NOW)
    allowance.clear(("weekly",), NOW)

    again = Allowance.from_doc("u", allowance.to_doc())
    assert again == allowance
    again.prune(NOW + DAY)
    assert [r.kind for r in again.resets] == ["six_hour"] and not again.boosts
    assert Allowance.from_doc("u", None) == Allowance("u")

import asyncio
from dataclasses import replace

import pytest

from src.agents import agent_spec
from src.agents.roles.router import router_service
from src.agents.roles.router.router_contract import RouterPolicy
from src.runtime import internal_auth


def _router_spec(names=("laya", "jev")):
    base = agent_spec.current()
    llm = replace(base.llm, provider="decision", gateway=names[0],
                  fallback_gateways=tuple(agent_spec.GatewayChoice(name, None) for name in names[1:]))
    return replace(base, role="router", llm=llm, decision=RouterPolicy())


def _listing(monkeypatch, listed):
    monkeypatch.setattr(router_service.decision_gateway, "saved_gateways", lambda: listed)


def test_readiness_distinguishes_a_running_laya_service_and_unavailable_fallback(monkeypatch):
    spec = _router_spec()
    monkeypatch.setattr(agent_spec, "current", lambda: spec)
    _listing(monkeypatch, {"laya": True, "jev": False})
    summary = router_service.status_summary()
    assert summary["local_status"] == "loaded"
    assert summary["fallback_available"] is False
    assert "thresholds" not in summary


@pytest.mark.parametrize(("names", "listed", "fallback_available"), [
    (("laya",), {}, True), (("laya", "jev"), {"jev": None}, True), (("laya", "jev"), {"laya": True}, False),
])
def test_fallback_readiness_follows_the_list(monkeypatch, names, listed, fallback_available):
    spec = _router_spec(names)
    monkeypatch.setattr(agent_spec, "current", lambda: spec)
    _listing(monkeypatch, listed)
    summary = router_service.status_summary()
    assert summary["fallback_available"] is fallback_available and "strategy" not in summary


@pytest.mark.parametrize("listed", [{"laya": False}, {"jev": True}, {}])
def test_an_unreachable_or_missing_laya_service_publishes_degraded_state(monkeypatch, listed):
    """Down, not saved, or the gateway listing empty: never reported as loaded."""
    spec = _router_spec()
    monkeypatch.setattr(agent_spec, "current", lambda: spec)
    _listing(monkeypatch, listed)
    assert router_service.status_summary()["local_status"] == "unavailable"


def test_failed_attempts_remain_in_trace_without_becoming_billable_usage():
    from src.agents.roles.router.router_client import usage_row
    from src.agents.roles.router.router_contract import VoterUsage
    row = usage_row(VoterUsage(provider_id="jev", model="jev-latest", started_at="2026-10-21T00:00:00+00:00",
        duration_ms=10, ok=False, reason="backend_failed"), "r")
    assert row["agent_id"] == "router" and row["total_tokens"] is None
    assert row["routing"]["reason"] == "backend_failed"

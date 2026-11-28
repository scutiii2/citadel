"""A decision agent's ordered model list, and the retired strategy values read as one."""

import json

import pytest

from src.agents import agent_spec
from src.agents.agent_spec import AgentSpecError

ROUTER = {"port": 9117, "role": "router", "entry": False, "delegable": False, "plan_tool": False,
          "tools": {"allow": [], "deny": ["*"]}}


def load(tmp_path, llm, **extra):
    path = tmp_path / "t.json"
    path.write_text(json.dumps({"port": 9111, "role": "specialist", "llm": llm, **extra}), encoding="utf-8")
    return agent_spec.load_file(path)


@pytest.mark.parametrize("llm,names", [
    ({}, ("laya", "jev")),
    ({"strategy": "both"}, ("laya", "jev")),
    ({"strategy": "laya-only"}, ("laya",)),
    ({"strategy": "jev-only"}, ("jev",)),
    ({"gateway": "jev"}, ("jev",)),
    ({"fallback_gateways": ["jev"]}, ("laya", "jev")),
    ({"gateway": "freellmapi", "fallback_gateways": [{"gateway": "jev"}]}, ("freellmapi", "jev")),
    ({"strategy": "laya-only", "gateway": "jev"}, ("jev",)),
])
def test_a_decision_agent_has_a_model_list(tmp_path, llm, names):
    assert load(tmp_path, {"provider": "decision", **llm}).llm.gateway_names == names


@pytest.mark.parametrize("llm,field", [
    ({"strategy": "sometimes"}, "strategy"),
    ({"model": "x"}, "model"),
    ({"gateway": "laya", "fallback_gateways": [{"gateway": "jev", "model": "x"}]}, "model"),
    ({"gateway": "jev", "fallback_gateways": ["jev"]}, "duplicates"),
])
def test_a_bad_decision_list_names_the_field(tmp_path, llm, field):
    with pytest.raises(AgentSpecError, match=field):
        load(tmp_path, {"provider": "decision", **llm})


def test_the_routers_decision_strategy_wins_and_is_dropped(tmp_path):
    spec = load(tmp_path, {"provider": "decision", "strategy": "laya-only"},
                **{**ROUTER, "decision": {"strategy": "jev-only", "deadline_seconds": 7}})
    assert spec.llm.gateway_names == ("jev",) and spec.decision.deadline_seconds == 7


def test_upgrade_writes_only_the_new_form():
    data = {"role": "router", "llm": {"provider": "decision", "strategy": "both"}, "decision": {"strategy": "both"}}
    assert agent_spec.upgrade_decision(data) == {
        "role": "router", "llm": {"provider": "decision", "gateway": "laya", "fallback_gateways": ["jev"]}, "decision": {}}
    chat = {"llm": {"provider": "anthropic", "gateway": "claude"}}
    assert agent_spec.upgrade_decision(chat) == chat


def test_a_decision_agent_reports_no_usage_gateway(tmp_path):
    assert load(tmp_path, {"provider": "decision"}).effective_gateway() is None

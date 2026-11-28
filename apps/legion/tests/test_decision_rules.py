"""A decision agent's list: untrusted models first, trusted last, and the checker trusted only."""

import asyncio

import pytest

from src import gateway
from src.agents import agent_store
from src.agents.agent_store import AgentStoreError
from src.gateway import routes
from src.providers.decision import rules
from tests.roster import write_roster

TRUSTED = {"laya", "jev"}


@pytest.mark.parametrize("names,allowed", [
    (("freellmapi", "laya", "jev"), True), (("laya", "jev"), True), (("jev",), True),
    (("laya", "freellmapi"), False), (("freellmapi",), False), ((), False),
])
def test_untrusted_models_come_first_and_one_is_trusted(names, allowed):
    assert (rules.order_problem("triage", names, TRUSTED.__contains__) is None) is allowed


def test_the_checker_takes_trusted_models_only():
    assert "trusted models only" in rules.order_problem("confidentiality-checker", ("freellmapi", "jev"), TRUSTED.__contains__)
    assert rules.order_problem("confidentiality-checker", ("jev",), TRUSTED.__contains__) is None


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(gateway, "_database", lambda: tmp_path / "settings.db")
    for name in ("_chat", "_chat_store", "_decision", "_decision_store"):
        monkeypatch.setattr(gateway, name, None)
    for name in ("freellmapi", "spare"):  # two untrusted gateways
        gateway.decision_store().put(name, {"kind": "freellmapi", "url": "http://host.docker.internal:29652", "api_key": "k"})
    write_roster(tmp_path)
    return tmp_path


def _agent(*names):
    return {"role": "specialist", "label": "T", "port": 9140, "tools": {"allow": [], "deny": ["*"]},
            "llm": {"provider": "decision", "gateway": names[0], "fallback_gateways": list(names[1:])}}


def test_saving_a_wrong_or_unknown_list_is_refused(store):
    for names, message in ((("jev", "freellmapi"), "untrusted models first"), (("freellmapi",), "at least one trusted"),
                           (("nowhere", "jev"), "not a decision gateway")):
        with pytest.raises(AgentStoreError, match=message):
            agent_store.create_agent("t", _agent(*names), store)
    agent_store.create_agent("t", _agent("freellmapi", "jev"), store)


def test_a_trust_change_or_delete_that_breaks_a_list_names_the_agent(store):
    agent_store.create_agent("t", _agent("freellmapi", "jev"), store)
    assert "t" in agent_store.agents_breaking_order("jev", False, store)
    assert "t" in agent_store.agents_breaking_order("jev", None, store)
    assert "t" not in agent_store.agents_breaking_order("jev", True, store)
    assert "t" not in agent_store.agents_breaking_order("freellmapi", True, store)  # both trusted: still in order
    assert "t" not in agent_store.agents_breaking_order("freellmapi", None, store)
    agent_store.create_agent("u", {**_agent("freellmapi", "spare", "jev"), "port": 9141}, store)
    assert "u" in agent_store.agents_breaking_order("freellmapi", True, store)  # trusted before untrusted
    assert "u" not in agent_store.agents_breaking_order("spare", True, store)


def test_the_route_works_out_the_new_trust_before_asking(store, monkeypatch):
    asked = []
    monkeypatch.setattr(agent_store, "agents_breaking_order", lambda gid, trusted: asked.append((gid, trusted)) or [])
    asyncio.run(routes._decision_agents_broken("freellmapi", {"trusted": True}))
    asyncio.run(routes._decision_agents_broken("freellmapi", {"url": "http://x"}))
    asyncio.run(routes._decision_agents_broken("freellmapi", None))
    assert asked == [("freellmapi", True), ("freellmapi", False), ("freellmapi", None)]


def test_the_catalog_says_which_decision_gateways_are_trusted(store):
    entries = {g["id"]: g["trusted"] for g in agent_store.gateway_catalog(saved_only=True)["decision"]}
    assert entries == {"freellmapi": False, "spare": False}

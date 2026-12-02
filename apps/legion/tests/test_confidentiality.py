"""Trusted gateways and the confidential-data check."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from src import gateway
from src.agents import agent_registry, agent_store
from src.agents.agent_store import AgentStoreError
from src.agents.roles.orchestrator import delegation
from src.gateway import trust
from src.gateway.conversation.store import GatewayStore
from src.providers import cooldown, gateway_client
from src.providers.gateway_failover import GatewayRoute, NoTrustedGateway
from src.runtime import confidentiality
from src.runtime.confidentiality import is_confidential as real_is_confidential  # conftest patches the module's name
from tests.roster import write_roster


@pytest.fixture(autouse=True)
def _no_cooldowns():
    cooldown.reset()
    confidentiality._public.clear()
    yield
    cooldown.reset()


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(gateway, "_database", lambda: tmp_path / "settings.db")
    for name in ("_chat", "_chat_store", "_decision", "_decision_store"):
        monkeypatch.setattr(gateway, name, None)
    return gateway.chat_store()


def test_defaults_trust_the_named_hosted_models_and_local_services():
    assert all(trust.conversation(name) for name in ("claude", "gpt", "gemini", "ollama"))
    assert trust.conversation("minicpm", {"provider": "scuti"})
    assert not any(trust.conversation(name) for name in ("omniroute", "openrouter", "freellmapi", "bedrock"))
    assert trust.decision("jev") and trust.decision("laya") and trust.decision("x", {"kind": "ollama"})
    assert not trust.decision("freellmapi", {"kind": "freellmapi"})


def test_a_saved_flag_beats_the_default_and_is_listed(store):
    entry = {"provider": "openai", "base_url": "http://host.docker.internal:29652/v1", "model": "m"}
    assert store.put("freellmapi", entry)["trusted"] is False
    assert store.put("freellmapi", {**entry, "trusted": True})["trusted"] is True
    assert store.put("claude", {"provider": "anthropic", "api_key": "k", "model": "m", "trusted": False})["trusted"] is False
    with pytest.raises(ValueError, match="trusted"):
        store.put("x", {**entry, "trusted": "yes"})
    assert gateway_client.is_trusted("freellmapi") is True and gateway_client.is_trusted("claude") is False


def _route(has=lambda name: True):
    return GatewayRoute.for_turn("anthropic", "omniroute", ["openrouter", "claude"], has)


def test_a_confidential_turn_moves_to_the_trusted_gateway_and_stays_there():
    route = _route()
    assert route.current == "omniroute"
    switch = route.require_trusted(lambda name: name == "claude")
    assert (switch.from_gateway, switch.to_gateway, switch.reason) == ("omniroute", "claude", "confidential")
    assert route.current == "claude" and route.require_trusted(lambda name: name == "claude") is None


def test_no_trusted_gateway_available_refuses_instead_of_using_an_untrusted_one():
    with pytest.raises(NoTrustedGateway):
        _route(has=lambda name: name != "claude").require_trusted(lambda name: name == "claude")


def test_failover_after_a_confidential_mark_never_picks_an_untrusted_gateway():
    from src.providers.gateway_client import GatewayCallError

    route = GatewayRoute.for_turn("anthropic", "claude", ["openrouter"], lambda name: True)
    route.require_trusted(lambda name: name == "claude")
    assert route.advance(GatewayCallError(503, "gateway_unavailable", "down", kind="unavailable")) is None


def _checker(monkeypatch, answer=None, error=None):
    monkeypatch.setattr(agent_registry, "reload", lambda: None)
    monkeypatch.setattr(agent_registry, "get_agent", lambda agent_id: {"url": "http://checker"})
    reply = AsyncMock(side_effect=error) if error else AsyncMock(return_value={"response": json.dumps({"answers": {"verdict": answer}})})
    monkeypatch.setattr(delegation, "_call_tool", reply)
    return reply


def test_the_check_asks_jev_through_the_checker_agent_and_reads_a_public_verdict(monkeypatch):
    reply = _checker(monkeypatch, {"choice": "public", "answer_confidence": 0.95, "uncertain": False})
    assert asyncio.run(real_is_confidential("what is the capital of France?")) is False
    request = json.loads(reply.call_args.args[2]["question"])
    assert set(request["questions"]["verdict"]["criteria"]) == {"confidential", "public"}


@pytest.mark.parametrize("answer", [{"choice": "confidential", "uncertain": False}, {"choice": "public", "uncertain": True}])
def test_a_confidential_or_unsure_verdict_counts_as_confidential(monkeypatch, answer):
    _checker(monkeypatch, answer)
    assert asyncio.run(real_is_confidential("my password is hunter2")) is True


def test_the_check_fails_closed(monkeypatch):
    _checker(monkeypatch, error=RuntimeError("down"))
    assert asyncio.run(real_is_confidential("hello")) is True
    monkeypatch.setattr(agent_registry, "get_agent", lambda agent_id: None)  # checker missing or disabled
    assert asyncio.run(real_is_confidential("hello")) is True
    assert asyncio.run(real_is_confidential("   ")) is False


def test_a_long_text_is_read_whole_and_a_public_part_is_asked_once(monkeypatch):
    reply = _checker(monkeypatch, {"choice": "public", "uncertain": False})
    text = "".join(f"line {number}\n" for number in range(1500))
    assert 12_000 < len(text) < 15_200
    assert asyncio.run(real_is_confidential(text)) is False
    sent = [json.loads(call.args[2]["question"])["text"] for call in reply.call_args_list]
    assert len(sent) == 4 and all(f"line {number}\n" in "".join(sent) for number in (0, 700, 1499))
    assert asyncio.run(real_is_confidential(text, "a new message")) is False
    assert reply.await_count == 5


def test_a_secret_in_the_middle_is_found_and_a_text_too_long_to_read_is_not_sent(monkeypatch):
    async def answer(url, name, arguments):
        secret = "hunter2" in json.loads(arguments["question"])["text"]
        verdict = {"choice": "confidential" if secret else "public", "uncertain": False}
        return {"response": json.dumps({"answers": {"verdict": verdict}})}

    reply = _checker(monkeypatch)
    reply.side_effect = answer
    assert asyncio.run(real_is_confidential("a " * 4000 + "password hunter2 " + "b " * 4000)) is True
    reply.reset_mock()
    assert asyncio.run(real_is_confidential("x" * (confidentiality.MAX_CHARS + 1))) is True
    reply.assert_not_awaited()


def test_tool_results_are_checked_only_while_an_untrusted_gateway_could_get_them(monkeypatch):
    check = AsyncMock(return_value=True)
    monkeypatch.setattr(confidentiality, "is_confidential", check)
    trusted_only = lambda name: name in ("claude", "gpt")
    monkeypatch.setattr(gateway_client, "is_trusted", trusted_only)
    all_trusted = GatewayRoute.for_turn("anthropic", "claude", ["gpt"], lambda name: True)
    assert asyncio.run(confidentiality.protect_round(all_trusted, ["secret"])) is None
    check.assert_not_awaited()
    route = _route()
    token = confidentiality.bind(False)
    try:
        switch = asyncio.run(confidentiality.protect_round(route, ["ssn 123-45-6789"]))
        assert switch.to_gateway == "claude" and confidentiality.current() is False  # bound to this call's context copy
    finally:
        confidentiality.reset(token)
    assert route.trusted_only is not None
    check.assert_awaited_once()


def test_a_public_tool_result_leaves_the_route_alone(monkeypatch):
    monkeypatch.setattr(confidentiality, "is_confidential", AsyncMock(return_value=False))
    monkeypatch.setattr(gateway_client, "is_trusted", lambda name: name == "claude")
    route = _route()
    assert asyncio.run(confidentiality.protect_round(route, ["weather: sunny"])) is None and route.trusted_only is None


def _agent(port, *gateways, enabled=True):
    names = list(gateways)
    return {"role": "specialist", "label": "X", "port": port, "enabled": enabled,
            "llm": {"provider": "anthropic", "gateway": names[0], "fallback_gateways": names[1:]}}


def test_an_agent_needs_a_trusted_gateway_to_be_saved(tmp_path, store):
    write_roster(tmp_path)
    with pytest.raises(AgentStoreError) as error:
        agent_store.create_agent("calc", _agent(9103, "omniroute", "openrouter"), tmp_path)
    assert error.value.status == 409 and "trusted" in str(error.value)
    agent_store.create_agent("calc", _agent(9103, "omniroute", "claude"), tmp_path)
    agent_store.create_agent("off", _agent(9104, "omniroute", enabled=False), tmp_path)  # a disabled agent is not checked


def test_untrusting_or_deleting_a_gateway_names_the_agents_that_would_have_none(tmp_path, store):
    write_roster(tmp_path)
    agent_store.create_agent("calc", _agent(9103, "omniroute", "claude"), tmp_path)
    assert "calc" in agent_store.agents_losing_trust("claude", tmp_path)
    assert "calc" not in agent_store.agents_losing_trust("omniroute", tmp_path)


def _agent_spec(monkeypatch, *gateways):
    from dataclasses import replace

    from src.agents import agent_spec
    from tests.roster import write_roster  # noqa: F401

    base = agent_spec.current()
    llm = replace(base.llm, provider="anthropic", gateway=gateways[0], fallback_gateways=tuple(
        agent_spec.GatewayChoice(name, None) for name in gateways[1:]))
    monkeypatch.setattr(agent_spec, "_current", replace(base, llm=llm))


def test_the_turn_is_checked_only_when_the_agent_has_an_untrusted_gateway(monkeypatch):
    check = AsyncMock(return_value=True)
    monkeypatch.setattr(confidentiality, "is_confidential", check)
    token = confidentiality.bind(False)
    try:
        _agent_spec(monkeypatch, "claude", "gpt")
        asyncio.run(confidentiality.protect_turn("my card number is 4111"))
        assert check.await_count == 0 and not confidentiality.current()
        _agent_spec(monkeypatch, "omniroute", "claude")

        async def run():
            await confidentiality.protect_turn("my card number is 4111")
            return confidentiality.current()

        assert asyncio.run(run()) is True and check.await_count == 1
    finally:
        confidentiality.reset(token)


def test_a_single_completion_marked_confidential_keeps_the_mark_for_its_caller(monkeypatch):
    monkeypatch.setattr(confidentiality, "is_confidential", AsyncMock(return_value=True))
    token = confidentiality.bind(False)
    try:
        _agent_spec(monkeypatch, "omniroute", "claude")
        confidentiality.protect_text_sync("my card number is 4111")  # a plain thread: no running loop
        assert confidentiality.current() is True
    finally:
        confidentiality.reset(token)


def test_a_confidential_turn_skips_untrusted_decision_gateways_and_refuses_when_none_is_left(monkeypatch):
    from src.providers.decision import gateway_client as decision_client, strategy
    from src.providers.decision.contract import DecisionError, DecisionRequest

    class Fake:
        local = False

        def __init__(self, name):
            self.name, self.calls = name, 0

        def available(self):
            return True

        def ask(self, request, limit):
            self.calls += 1
            return None

    laya, jev = Fake("laya"), Fake("jev")
    monkeypatch.setattr(decision_client, "is_trusted", lambda name: name == "laya")
    request = DecisionRequest("t", {"q": {"type": "choice", "instructions": "x", "criteria": {"a": "a", "b": "b"}}})
    token = confidentiality.bind(True)
    try:
        try:
            strategy.run(("laya", "jev"), request, gateways={"laya": laya, "jev": jev})
        except DecisionError:
            pass
        assert laya.calls == 1 and jev.calls == 0
        with pytest.raises(DecisionError, match="no trusted decision gateway"):
            strategy.run(("jev",), request, gateways={"laya": laya, "jev": jev})
    finally:
        confidentiality.reset(token)


@pytest.mark.parametrize("note,history,expected", [
    ("note: my bank pin is 1234", [], True),
    ("note: I like tea", [], False),
    ("note: I like tea", [{"role": "user", "content": "my bank pin is 1234"},
                          {"role": "assistant", "content": "ok"}, {"role": "user", "content": "thanks"},
                          {"role": "assistant", "content": "welcome"}], True),
])
def test_recalled_notes_and_older_messages_mark_the_turn_only_when_they_hold_a_secret(monkeypatch, note, history, expected):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from src.agents import agent_config
    from src.agents.roles.orchestrator import memory_recall

    _agent_spec(monkeypatch, "omniroute", "claude")
    monkeypatch.setattr(confidentiality, "is_confidential",
                        AsyncMock(side_effect=lambda *texts: any("bank pin" in text for text in texts)))
    monkeypatch.setattr(memory_recall, "with_recall", AsyncMock(return_value=f"{note}\n\nquestion"))
    monkeypatch.setattr(agent_config.agent_spec, "_current", __import__("dataclasses").replace(agent_config.agent_spec.current(), memory_recall=True))
    seen = []

    async def run_chat(question, history, model, request_id, depth, **kw):
        seen.append(confidentiality.current())
        return SimpleNamespace(response="ok", delegated_usage=[], model_tier=None, model_note=None, reasoning_effort=None,
                               effort_note=None, private_extension_errors=[])

    monkeypatch.setattr(agent_config, "_PROVIDER_MODULE", SimpleNamespace(run_chat=run_chat, DEFAULT_MODEL="m"))
    monkeypatch.setattr(agent_config.router_routing, "route_turn", AsyncMock(return_value=(None, None, "")))
    asyncio.run(agent_config.run_chat("question", history))
    assert seen == [expected]


def test_the_checkers_own_turn_is_bound_to_trusted_gateways(monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace

    from src.agents import agent_config, agent_spec

    monkeypatch.setattr(agent_spec, "_current", replace(agent_spec.current(), id=confidentiality.AGENT_ID,
                                                        memory_recall=False, skill_recall=False))
    seen = []

    async def run_chat(question, history, model, request_id, depth, **kw):
        seen.append(confidentiality.current())
        return SimpleNamespace(response="ok", delegated_usage=[], model_tier=None, model_note=None, reasoning_effort=None,
                               effort_note=None, private_extension_errors=[])

    monkeypatch.setattr(agent_config, "_PROVIDER_MODULE", SimpleNamespace(run_chat=run_chat, DEFAULT_MODEL="m"))
    monkeypatch.setattr(agent_config.router_routing, "route_turn", AsyncMock(return_value=(None, None, "")))
    asyncio.run(agent_config.run_chat("question", []))
    assert seen == [True]

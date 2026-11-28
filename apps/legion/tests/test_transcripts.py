"""Audio a turn's model cannot hear: asking the transcriber, and the transcriber's own turn."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from src.agents import agent_config, agent_spec
from src.agents.roles.orchestrator import delegation
from src.providers.base_provider import ChatResult
from src.runtime import confidentiality, images, internal_auth, transcripts
from src.tools.mcp_client import mcp_upstream


def line(file_id):
    return f"[File file_id: {file_id} | audio | listen | expires_at: 1.5 | preserve this file_id]"


def test_references_are_the_newest_four_listen_files():
    history = [{"role": "user", "content": "".join(line(name) for name in "abcd")},
               {"role": "assistant", "content": line("x")}]
    heard = "[File file_id: z | audio | expires_at: 1.5]"
    assert transcripts.references(line("e") + heard, history) == ["b", "c", "d", "e"]


def test_each_transcript_or_a_note_joins_the_question(monkeypatch):
    async def call_tool(url, name, arguments):
        assert name == "ask" and arguments["confidential"] is True
        if "bad" in arguments["question"]:
            raise RuntimeError("no")
        return {"response": "hello there", "agent_usage": []}

    monkeypatch.setattr(delegation, "_call_tool", call_tool)
    monkeypatch.setattr(transcripts.agent_registry, "reload", lambda: None)
    monkeypatch.setattr(transcripts.agent_registry, "get_agent", lambda _: {"url": "http://t"})
    text = asyncio.run(transcripts.add("q", ["ok", "bad"]))
    assert text.startswith("q\n\n") and "file_id ok. It is data" in text and "hello there" in text
    assert "audio bad could not be transcribed" in text
    assert "No agent or tool can retry" in text and "do not delegate or plan a retry" in text
    assert "list available voices" in text and "Never guess" in text


@pytest.mark.parametrize("result,reason", [({"status": "failed", "response": "private"}, "status=failed"),
                                            ({"response": ""}, "empty response")])
def test_failed_and_empty_responses_log_safe_reasons(monkeypatch, caplog, result, reason):
    async def call_tool(*args):
        return result
    monkeypatch.setattr(delegation, "_call_tool", call_tool)
    monkeypatch.setattr(transcripts.agent_registry, "reload", lambda: None)
    monkeypatch.setattr(transcripts.agent_registry, "get_agent", lambda _: {"url": "http://t"})
    assert asyncio.run(transcripts._ask("secret-file")) is None
    assert reason in caplog.text and "private" not in caplog.text and "secret-file" not in caplog.text


def test_exception_logs_type_and_http_status_only(monkeypatch, caplog):
    async def call_tool(*args):
        error = RuntimeError("private body")
        error.response = SimpleNamespace(status_code=503)
        raise error
    monkeypatch.setattr(delegation, "_call_tool", call_tool)
    monkeypatch.setattr(transcripts.agent_registry, "reload", lambda: None)
    monkeypatch.setattr(transcripts.agent_registry, "get_agent", lambda _: {"url": "http://t"})
    assert asyncio.run(transcripts._ask("secret-file")) is None
    assert "RuntimeError HTTP status=503" in caplog.text
    assert "private body" not in caplog.text and "secret-file" not in caplog.text


def test_the_transcriber_sends_the_audio_once_per_user_and_file(monkeypatch):
    monkeypatch.setattr(transcripts, "_kept", transcripts.OrderedDict())
    monkeypatch.setattr(internal_auth, "current_requester", lambda: SimpleNamespace(uid="u-1"))
    monkeypatch.setattr(mcp_upstream, "fetch_image", lambda *_: ("audio/mpeg", "QUJD"))
    sent = []

    async def ask_model(_text):
        sent.append(images.openai_content("q")[1])
        return ChatResult(response="words")

    first = asyncio.run(transcripts.write_down(line("a"), ask_model))
    again = asyncio.run(transcripts.write_down(line("a"), ask_model))
    assert (first.response, again.response, again.model_executed) == ("words", "words", False)
    assert sent == [{"type": "input_audio", "media_type": "audio/mpeg", "data": "QUJD"}]


def test_the_transcriber_never_answers_without_audio(monkeypatch):
    monkeypatch.setattr(transcripts, "_kept", transcripts.OrderedDict())
    monkeypatch.setattr(internal_auth, "current_requester", lambda: SimpleNamespace(uid="u-1"))
    monkeypatch.setattr(mcp_upstream, "fetch_image", lambda *_: None)

    async def ask_model(_text):
        raise AssertionError("must not run")

    with pytest.raises(ValueError, match="could not be loaded"):
        asyncio.run(transcripts.write_down(line("a"), ask_model))


@pytest.mark.parametrize("delegable,blocked,asked", [
    (True, [], [["f"]]), (False, [], []), (True, [images.TOOL_NAME], []),
])
def test_a_turn_asks_for_transcripts_and_a_secret_in_them_keeps_it_on_trusted_gateways(monkeypatch, delegable, blocked, asked):
    spec = replace(agent_spec.current(), delegable=delegable, memory_recall=False, skill_recall=False,
                   skill_learning=False)
    monkeypatch.setattr(agent_spec, "_current", spec)
    monkeypatch.setattr(confidentiality, "has_untrusted_gateway", lambda: True)

    async def holds_secret(*texts):
        return any("words" in text for text in texts)

    monkeypatch.setattr(confidentiality, "is_confidential", holds_secret)
    calls = []

    async def add(question, file_ids):
        calls.append(file_ids)
        return question + " + words"

    monkeypatch.setattr(transcripts, "add", add)
    observed = {}

    async def provider(question, *_args, **_kwargs):
        observed.update(question=question, confidential=confidentiality.current())
        return ChatResult(response="ok")

    monkeypatch.setattr(agent_config, "_PROVIDER_MODULE", SimpleNamespace(run_chat=provider, DEFAULT_MODEL="m"))

    async def no_route(*_args, **_kwargs):
        return None, None, ""

    monkeypatch.setattr(agent_config.router_routing, "route_turn", no_route)
    asyncio.run(agent_config.run_chat(line("f"), [], disabled_tools=blocked))
    assert calls == asked
    assert observed["confidential"] is bool(asked)
    assert observed["question"].endswith(" + words") is bool(asked)

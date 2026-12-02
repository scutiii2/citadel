"""history_for_agent and render_messages with tool steps."""

import asyncio

import pytest

from src.turns import step_digest, summarization
from src.triage.questions import AskOutcome


@pytest.mark.parametrize(("text", "cut"), [
    ("- /repo list: repos are Citad", True), ("It went on,", True), ("All done.", False), ("Used `f_1`", False),
])
def test_a_summary_that_stops_inside_a_word_looks_cut(text, cut):
    assert summarization.looks_cut(text) is cut


def test_the_summary_prompt_keeps_secret_values_out():
    assert "never copy a secret" in summarization.build_prompt("x")


async def test_a_cut_summary_is_asked_for_again():
    replies = iter(["The user ran /repo list: repos are Citad", "The user ran /repo list."])

    class Gateway:
        async def interpret(self, url, caller, prompt):
            return {"response": next(replies)}

    done = await summarization.summarize(Gateway(), "u", None, [{"role": "user", "content": "hi"}])

    assert done.messages[0]["content"] == "The user ran /repo list."
    assert len(done.results) == 2


def tool_step(tool="search", result="found 3"):
    return {"tool": tool, "arguments": {"q": "x"}, "ok": True, "result": result}


def answer(text, steps=None):
    message = {"role": "assistant", "content": text}
    if steps is not None:
        message["steps"] = steps
    return message


@pytest.mark.parametrize(("choice", "uncertain", "expected"), [
    ("keep_2", False, 4), ("all", False, 6), ("wait", False, None), ("all", True, None),
])
async def test_compaction_only_cuts_at_an_offered_user_turn(choice, uncertain, expected):
    class Triage:
        async def ask(self, caller, kind, text, question, options):
            assert kind == "choice"
            assert {option.title for option in options} == {"wait", "all", "keep_2"}
            assert "raw log" not in text and "latest request" in text
            return AskOutcome({"choice": choice, "uncertain": uncertain, "confidence": 0.95}, {})

    earlier = [
        {"role": "assistant", "kind": summarization.SUMMARY, "content": "summary"},
        {"role": "assistant", "kind": summarization.LOG_ATTACHMENT, "content": "raw log"},
        {"role": "user", "content": "old request"}, answer("old response"),
        {"role": "user", "content": "active request"}, answer("active response"),
    ]
    cut, _ = await summarization.choose_summary_cut(Triage(), None, earlier, {"content": "latest request"})
    assert cut == expected


def test_history_is_unchanged_without_steps():
    history = summarization.history_for_agent(
        [
            {"role": "user", "content": "q1"},
            answer("a1"),
            {"role": "assistant", "kind": "log_attachment", "content": "raw"},
        ]
    )
    assert history == [{"role": "user", "content": "q1"}, {"role": "assistant", "content": "a1"}]


def test_an_answer_with_steps_gets_the_digest_appended():
    history = summarization.history_for_agent([{"role": "user", "content": "q"}, answer("a1", [tool_step()])])
    assert history[0] == {"role": "user", "content": "q"}
    assert history[1]["content"] == (
        "a1\n\n" + step_digest.digest([tool_step()], full=True)
    )
    assert "found 3" in history[1]["content"]


def test_local_tool_steps_add_nothing():
    history = summarization.history_for_agent([answer("a1", [tool_step("update_plan")])])
    assert history == [{"role": "assistant", "content": "a1"}]


def test_only_the_newest_tool_using_answers_get_full_lines():
    count = step_digest.RECENT_FULL_MESSAGES + 2
    messages = []
    for i in range(count):
        messages += [{"role": "user", "content": f"q{i}"}, answer(f"a{i}", [tool_step(result=f"result{i}")])]
    contents = [m["content"] for m in summarization.history_for_agent(messages) if m["role"] == "assistant"]
    older, recent = contents[:2], contents[2:]
    for i, text in enumerate(older):
        assert "Tools used: search" in text and f"result{i}" not in text
    for i, text in enumerate(recent, start=2):
        assert f"-> result{i}" in text


def test_answers_without_steps_do_not_use_up_the_recent_slots():
    messages = [answer("old", [tool_step(result="old result")])]
    messages += [answer(f"plain{i}") for i in range(10)]
    assert "old result" in summarization.history_for_agent(messages)[0]["content"]


def test_render_messages_default_ignores_steps():
    text = summarization.render_messages([{"role": "user", "content": "q"}, answer("a", [tool_step()])])
    assert text == "--- user ---\nq\n\n--- assistant ---\na\n"


def test_render_messages_can_include_steps():
    text = summarization.render_messages([answer("a", [tool_step()])], include_steps=True)
    assert text == "--- assistant ---\na\n\n" + step_digest.digest([tool_step()], full=True) + "\n"


def test_summary_prompt_sees_steps_but_the_log_does_not():
    class Gateway:
        def __init__(self):
            self.prompts = []

        async def interpret(self, url, caller, text):
            self.prompts.append(text)
            return {"response": "S", "total_tokens": 1}

    gateway = Gateway()
    messages = [{"role": "user", "content": "q"}, answer("a", [tool_step(result="secret-value-17")])]
    outcome = asyncio.run(summarization.summarize(gateway, "url", None, messages))
    assert "secret-value-17" in gateway.prompts[0]
    log = outcome.messages[1]
    assert log["kind"] == summarization.LOG_ATTACHMENT
    assert "secret-value-17" not in log["content"]
    assert "--- assistant ---\na\n" in log["content"]


def test_compaction_timeout_preserves_input(monkeypatch):
    class SlowGateway:
        async def interpret(self, *args):
            await asyncio.sleep(1)

    messages = [{"role": "user", "content": "Keep /exact/path and id-123."}]
    monkeypatch.setattr(summarization, "COMPACTION_TIMEOUT_SECONDS", .01)
    with pytest.raises(summarization.SummarizeError, match="timed out"):
        asyncio.run(summarization.summarize(SlowGateway(), "helper-url", None, messages))
    assert messages == [{"role": "user", "content": "Keep /exact/path and id-123."}]


def test_compaction_folds_prior_summary_and_preserves_cumulative_log():
    class Gateway:
        def __init__(self):
            self.prompts = []

        async def interpret(self, url, caller, text):
            self.prompts.append(text)
            return {"response": "Combined summary", "agent_usage": [{"agent_id": "context-summarizer", "total_tokens": 9}]}

    gateway = Gateway()
    messages = [
        {"role": "assistant", "kind": "summary", "content": "Earlier: preserve /exact/path."},
        {"role": "assistant", "kind": "log_attachment", "content": "ORIGINAL RAW LOG\n"},
        {"role": "user", "content": "Now investigate id-123."},
    ]
    outcome = asyncio.run(summarization.summarize(gateway, "helper-url", None, messages))
    assert "Mode: compact" in gateway.prompts[0]
    assert "Earlier: preserve /exact/path." in gateway.prompts[0]
    assert "Now investigate id-123." in gateway.prompts[0]
    assert "ORIGINAL RAW LOG" not in gateway.prompts[0]
    assert outcome.messages[1]["content"] == "ORIGINAL RAW LOG\n--- user ---\nNow investigate id-123.\n"
    assert outcome.results[0]["agent_usage"][0]["agent_id"] == "context-summarizer"


@pytest.mark.parametrize("tool", [
    "stronghold__tool_stack_list", "stronghold__tool_brain_read", "stronghold__tool_skill_search",
])
def test_memory_tool_arguments_and_results_are_excluded_from_later_prompts(tool):
    from src.turns.summarization import history_for_agent, render_messages

    messages = [{"role": "assistant", "content": "Answer", "steps": [{
        "tool": tool, "arguments": {}, "ok": True, "result": "example stack text",
    }]}]
    assert history_for_agent(messages) == [{"role": "assistant", "content": "Answer"}]
    assert "example stack text" not in render_messages(messages, include_steps=True)

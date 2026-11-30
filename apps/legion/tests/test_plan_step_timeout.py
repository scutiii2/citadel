"""Whole architect steps have more time than individual pipeline units."""

import asyncio
import json

import pytest

from src.agents.agent_spec import ArchitectLimits
from src.agents.roles.architect.types import NodeResult, Plan, Step
from src.agents.roles.orchestrator import catalog, plan_runner


def test_item_text_removes_metadata_and_truncates_at_word_boundary():
    brief = 'Please retry  transcription\n[[ATTACHMENT filename="voice.wav" chars="0" truncated="false"]]\n[File file_id: secret | audio | listen]\n[table_id: secret | preview]\n' + 'words ' * 80 + '[[/ATTACHMENT]]'
    text = plan_runner._item_text(brief)
    assert text.startswith('Please retry transcription words ')
    assert 'secret' not in text and 'ATTACHMENT' not in text
    assert len(text) <= 300 and text.endswith('words…')


def test_plan_step_timeout_is_separate_from_architect_unit_timeout(monkeypatch):
    async def exercise(seconds):
        loop = asyncio.get_running_loop()
        now = [loop.time()]
        calls = []

        async def fake_sleep(delay):
            now[0] += delay
            for _ in range(3):
                await asyncio.sleep(0)

        async def worker(*args, **kwargs):
            calls.append(seconds)
            await fake_sleep(seconds)
            return NodeResult("done", output="assembled")

        with monkeypatch.context() as patch:
            patch.setattr(loop, "time", lambda: now[0])
            patch.setattr(plan_runner, "call_worker", worker)
            session = plan_runner.PlanSession(catalog.Catalog("", frozenset({"code-architect"})))
            submitted = Plan((Step("s1", "code-architect", "Build the requested functions.", effect="read"),))
            results = await session._execute(submitted, 0, None, None)
        assert calls == [seconds]
        return results["s1"]

    assert ArchitectLimits().unit_timeout_seconds == 120
    completed = asyncio.run(exercise(180))
    assert completed.status == "done" and completed.output == "assembled"
    expired = asyncio.run(exercise(271))
    assert expired.status == "failed" and expired.error == "node timed out"
    assert plan_runner.PLAN_STEP_TIMEOUT_SECONDS == 270
    assert ArchitectLimits().unit_timeout_seconds == 120


def test_a_reserved_review_is_not_reported_as_skipped(monkeypatch):
    from src.runtime import tool_filter

    session = plan_runner.PlanSession(catalog.Catalog("", frozenset({"task-architect"})))
    monkeypatch.setattr(plan_runner.PlanSession, "_execute", lambda *a: asyncio.sleep(0, {}))
    arguments = {"steps": [{"id": "s1", "architect": "task-architect", "brief": "Add up the attached order rows."}]}

    def instruction() -> str:
        session.closed = False
        return asyncio.run(session.handle("submit_plan", arguments, 0, None, None))[0]

    assert "independent review" not in instruction()
    token = tool_filter.bind({tool_filter.REVIEW_RESERVED})
    try:
        assert "runs after your reply" in instruction()
    finally:
        tool_filter.reset(token)


@pytest.mark.parametrize("reserved,brief,deps,extra,removed", [
    (True, "Verify all gathered information.", ["a", "b"], [], True),
    (True, "CROSS CHECK all gathered information.", ["a", "b"], [], True),
    (False, "Verify all gathered information.", ["a", "b"], [], False),
    (True, "Verify all gathered information.", ["a"], [], False),
    (True, "Verify all gathered information.", ["a", "b"], ["verify"], False),
    (True, "Summarize all gathered information.", ["a", "b"], [], False),
])
def test_only_reserved_terminal_verification_is_removed(monkeypatch, reserved, brief, deps, extra, removed):
    from src.runtime import tool_filter

    async def execute(self, submitted, *args):
        return {step.id: NodeResult("done") for step in submitted.steps}

    monkeypatch.setattr(plan_runner.PlanSession, "_execute", execute)
    session = plan_runner.PlanSession(catalog.Catalog("", frozenset({"task-architect"})))
    steps = [dict(id=key, architect="task-architect", brief="Gather the requested information.") for key in "ab"]
    steps.append(dict(id="verify", architect="task-architect", brief=brief, depends_on=deps))
    if extra:
        steps.append(dict(steps[0], id="followup", depends_on=extra))
    token = tool_filter.bind({tool_filter.REVIEW_RESERVED} if reserved else set())
    try:
        text, ok = asyncio.run(session.handle("submit_plan", {"steps": steps}, 0, None, None))
    finally:
        tool_filter.reset(token)
    result = json.loads(text)
    assert ok and session.failures == 0
    assert ("verify" not in result["steps"]) == removed
    assert ("was removed because the independent review runs after your reply" in result["instruction"]) == removed

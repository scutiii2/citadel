import asyncio
import threading
import time

import pytest

from src.agents.roles.orchestrator import plan
from src.providers.turn_guard import TurnGuard, TurnStopped
from src.runtime import approvals, tool_batch
from src.runtime.tool_batch import NOT_CONFIGURED_HINT, Call, ToolRound
from src.tools.mcp_client.mcp_upstream import FailedToolText, NumberedFailureText

READ_ONLY = {"read_a", "read_b", "read_c"}


@pytest.fixture(autouse=True)
def read_only(monkeypatch):
    monkeypatch.setattr(tool_batch, "is_read_only_builtin", lambda name: name in READ_ONLY)


def make_round(dispatch, events=None, guard=None):
    used, records = [], []

    async def on_event(event):
        if events is not None:
            events.append(event)

    runner = ToolRound(guard=guard or TurnGuard(), dispatch=dispatch, labels={}, depth=0, request_id=None,
                       on_event=on_event, planning=None, checklist=plan.Checklist(), tools_used=used, tool_calls=records)
    return runner, used, records


def test_read_only_calls_run_at_the_same_time_and_results_keep_call_order():
    barrier = threading.Barrier(2, timeout=3)  # passes only when both calls are running together

    def dispatch(name, arguments, depth):
        barrier.wait()
        if name == "read_a":
            time.sleep(0.1)
        return f"{name} done"

    runner, used, records = make_round(dispatch)
    outcomes = asyncio.run(runner.run([Call("1", "read_a", {}), Call("2", "read_b", {})]))
    assert [o.text for o in outcomes] == ["read_a done", "read_b done"]
    assert used == ["read_a", "read_b"] and [r.name for r in records] == ["read_a", "read_b"]


def test_a_write_runs_alone_and_splits_the_reads_around_it():
    log, running = [], []
    lock = threading.Lock()

    def dispatch(name, arguments, depth):
        with lock:
            running.append(name)
            log.append(("start", name, len(running)))
        time.sleep(0.05)
        with lock:
            running.remove(name)
        return name

    runner, _, _ = make_round(dispatch)
    calls = [Call("1", "read_a", {}), Call("2", "write_x", {}), Call("3", "read_b", {}), Call("4", "read_c", {})]
    asyncio.run(runner.run(calls))
    starts = [entry for entry in log if entry[0] == "start"]
    assert [name for _, name, _ in starts] == ["read_a", "write_x", "read_b", "read_c"]
    assert dict((name, count) for _, name, count in starts)["write_x"] == 1  # nothing ran beside the write
    assert dict((name, count) for _, name, count in starts)["read_a"] == 1  # a lone read is not a group


def test_a_call_needing_approval_is_not_run_beside_others(monkeypatch):
    policy = approvals.ApprovalPolicy(mode="ask", allowed_tools={"read_a"})
    token = approvals.bind(policy)
    asked = []

    async def review(request_id, step_id, tool, label, arguments, on_event):
        if approvals.current().needs_approval(tool):
            asked.append(tool)
        return None

    monkeypatch.setattr(approvals, "review", review)
    peak, now, lock = [0], [0], threading.Lock()

    def dispatch(name, arguments, depth):
        with lock:
            now[0] += 1
            peak[0] = max(peak[0], now[0])
        time.sleep(0.05)
        with lock:
            now[0] -= 1
        return name

    try:
        runner, _, _ = make_round(dispatch)
        asyncio.run(runner.run([Call("1", "read_a", {}), Call("2", "read_b", {})]))
    finally:
        approvals.reset(token)
    assert asked == ["read_b"] and peak[0] == 1


def test_describe_failure_step_and_log_do_not_expose_error_data(caplog):
    events = []
    def dispatch(name, arguments, depth):
        raise RuntimeError("private file content")
    runner, _, _ = make_round(dispatch, events)
    asyncio.run(runner.run([Call("1", "tool_tables_describe", {"table_id": "f_private"})]))
    step = next(event for event in events if event["type"] == "step_end")
    assert "tool_tables_describe" in step["result"] and "file_id" in step["result"]
    assert "tool_tables_describe" in caplog.text and "file_id" in caplog.text
    assert "private" not in caplog.text and "private" not in step["result"]


@pytest.mark.parametrize("failure, expected", [
    (FailedToolText("Table not found or expired. private content"), "Table not found or expired"),
    (FailedToolText("[1003] DEP_TIMEOUT private timed out"), "[1003] DEP_TIMEOUT"),
    (FailedToolText("private unknown error"), "unrecognized upstream error"),
])
def test_describe_diagnostic_preserves_safe_reason_only(failure, expected, caplog):
    events = []
    runner, _, _ = make_round(lambda *args: failure, events)
    asyncio.run(runner.run([Call("1", "tool_tables_describe", {"table_id": "table-private"})]))
    shown = next(event["result"] for event in events if event["type"] == "step_end")
    assert expected in shown and expected in caplog.text
    assert "table_id" in shown and "private" not in shown and "private" not in caplog.text


def test_a_failing_call_is_reported_and_does_not_stop_its_neighbour():
    def dispatch(name, arguments, depth):
        if name == "read_a":
            raise RuntimeError("boom")
        return "fine"

    events = []
    runner, _, records = make_round(dispatch, events)
    outcomes = asyncio.run(runner.run([Call("1", "read_a", {}), Call("2", "read_b", {})]))
    assert [(o.text, o.ok) for o in outcomes] == [("Tool 'read_a' failed: boom", False), ("fine", True)]
    assert sorted(e["id"] for e in events if e["type"] == "step_start") == ["1", "2"]
    assert sorted(e["id"] for e in events if e["type"] == "step_end") == ["1", "2"]
    assert [r.result for r in records] == ["Tool 'read_a' failed: boom", "fine"]
    assert [r.ok for r in records] == [False, True]


def test_an_unconfigured_tool_tells_the_model_not_to_call_it_again():
    failure = "[1001] DEP_NOT_CONFIGURED web not configured"
    events = []
    runner, _, records = make_round(lambda *args: NumberedFailureText(failure), events)
    outcome = asyncio.run(runner.run([Call("1", "read_a", {"q": "x"})]))[0]

    assert outcome.ok is False
    assert outcome.text == f"{failure}\n{NOT_CONFIGURED_HINT}" == records[0].result
    assert next(event["result"] for event in events if event["type"] == "step_end") == failure


def test_the_guard_stops_the_round_before_any_tool_runs():
    ran = []
    runner, used, _ = make_round(lambda *a: ran.append(a) or "x", guard=TurnGuard())
    same = [Call(str(i), "read_a", {"q": 1}) for i in range(3)]
    with pytest.raises(TurnStopped):
        asyncio.run(runner.run(same))
    assert ran == [] and used == []


def test_polling_builtin_repeats_but_non_polling_stops(monkeypatch):
    from types import SimpleNamespace
    from src.tools.mcp_client import mcp_upstream

    def tool(name, polls, read_only=True):
        return SimpleNamespace(name=name, meta={"polls": polls},
                               annotations=SimpleNamespace(read_only_hint=read_only))
    tools = [tool("main__poll", True), tool("main__ordinary", False),
             tool("main__write", True, False), tool("main__extension__poll", True),
             tool("private__poll", True), tool("other__poll", True)]
    monkeypatch.setattr(mcp_upstream, "_read_only_builtins", frozenset())
    monkeypatch.setattr(mcp_upstream, "_polling_builtins", frozenset())
    mcp_upstream._remember_read_only(tools)
    assert mcp_upstream.is_polling_builtin("main__poll")
    assert all(not mcp_upstream.is_polling_builtin(t.name) for t in tools[1:])
    runner, _, records = make_round(lambda *args: "running")
    for i in range(5):
        asyncio.run(runner.run([Call(str(i), "main__poll", {"job_id": "j"})]))
    assert len(records) == 5
    runner, _, _ = make_round(lambda *args: "running")
    for i in range(2):
        asyncio.run(runner.run([Call(str(i), "main__ordinary", {})]))
    with pytest.raises(TurnStopped, match="repeated the same arguments"):
        asyncio.run(runner.run([Call("2", "main__ordinary", {})]))


def test_non_retryable_failure_stops_polling(monkeypatch):
    monkeypatch.setattr(tool_batch, "is_polling_builtin", lambda name: True)
    runner, _, _ = make_round(lambda *args: NumberedFailureText("[1004] DEP_AUTH_REJECTED treasury rejected the service token"))
    call = Call("1", "main__poll", {"job_id": "j"})
    asyncio.run(runner.run([call]))
    with pytest.raises(TurnStopped, match="1004"):
        asyncio.run(runner.run([call]))


def test_a_tool_that_reports_an_error_ends_its_step_as_failed_without_feeding_the_guard():
    lookalike = "[1004] DEP_AUTH_REJECTED treasury rejected the service token"

    def dispatch(name, arguments, depth):
        return FailedToolText(lookalike)

    events = []
    runner, _, _ = make_round(dispatch, events)
    for step in ("1", "2"):  # a numbered failure from Citadel would stop the second round
        outcome = asyncio.run(runner.run([Call(step, "read_a", {})]))[0]
        assert (outcome.ok, outcome.text) == (False, lookalike)
    assert [e["ok"] for e in events if e["type"] == "step_end"] == [False, False]

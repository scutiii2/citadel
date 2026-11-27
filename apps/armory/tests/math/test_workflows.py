"""Progress and table workflows share existing ownership and batch guarantees."""

from __future__ import annotations

import asyncio

import pytest

from src.capabilities.math.domain import MathDesk
from src.capabilities.math.utils.runner import ProcessRunner
from src.capabilities.tables.utils.tables import ParsedTable, TableRegistry


@pytest.mark.asyncio
async def test_progress_delivers_complete_indexed_rows_before_batch_returns():
    runner = ProcessRunner()
    events = []
    async def progress(event):
        events.append(event)
        await asyncio.sleep(0)
    try:
        result = await MathDesk(runner).batch("y=2*x", [{"data": [{"type": "constant", "name": "x", "value": n}]} for n in (2, 3)], progress=progress)
        assert [event.completed for event in events] == [1, 2]
        assert {event.record.index for event in events} == {0, 1}
        assert all(event.record.result.solutions for event in events)
        assert result.progress_delivered == 2
    finally:
        await runner.close()


@pytest.mark.asyncio
async def test_broken_progress_consumer_does_not_abort_calculations():
    runner = ProcessRunner()
    async def progress(event):
        raise RuntimeError("consumer disconnected")
    try:
        result = await MathDesk(runner).batch("x=2", [{"data": []}], progress=progress)
        assert result.success_count == 1
        assert result.progress_errors == 1
    finally:
        await runner.close()


@pytest.mark.asyncio
async def test_stalled_progress_does_not_consume_calculation_deadline():
    class ImmediateRunner:
        async def run(self, request):
            await asyncio.sleep(0)
            return {"status": "unique", "completeness": "complete", "message": "Complete."}
    async def progress(event):
        await asyncio.Event().wait()
    result = await MathDesk(ImmediateRunner(), batch_timeout=0.05).batch("x=1", [{"data": []} for _ in range(5)], progress=progress)
    assert result.success_count == 5 and result.failure_count == 0
    assert result.progress_errors == 5


def table(registry, owner="alice"):
    return registry.add(owner, "values.csv", ParsedTable(columns=["Input", "Time"], kinds=["number", "number"],
                        data=[[1.23456789012345, 2, None], [1, 2, 3]], row_count=3, sheet=None, notes=[]), size_bytes=100)


@pytest.mark.asyncio
async def test_table_pages_preserve_cell_precision_and_ownership():
    registry = TableRegistry()
    attached = table(registry)
    runner = ProcessRunner()
    try:
        desk = MathDesk(runner)
        result = await desk.table("y=x", {"table_id": attached.id, "columns": {"x": "Input"}, "limit": 2}, registry=registry, owner="alice")
        assert result.records[0].result.solutions[0].values["y"].exact == "24691357802469/20000000000000"
        assert result.source.next_offset == 2
        assert result.source.total_rows == 3
        denied = await desk.table("y=x", {"table_id": attached.id, "columns": {"x": "Input"}}, registry=registry, owner="bob")
        unknown = await desk.table("y=x", {"table_id": "unknown", "columns": {"x": "Input"}}, registry=registry, owner="alice")
        assert denied.status == unknown.status == "invalid"
        assert denied.message == unknown.message
    finally:
        await runner.close()


@pytest.mark.asyncio
async def test_missing_cell_stays_local_and_empty_page_starts_no_work():
    registry = TableRegistry()
    attached = table(registry)
    runner = ProcessRunner()
    try:
        desk = MathDesk(runner)
        result = await desk.table("y=x", {"table_id": attached.id, "columns": {"x": "Input"}, "offset": 2}, registry=registry, owner="alice")
        assert result.records[0].result.status == "invalid"
        assert result.source.next_offset is None
        empty = await desk.table("y=x", {"table_id": attached.id, "columns": {"x": "Input"}, "offset": 10}, registry=registry, owner="alice")
        assert empty.status == "completed"
        assert empty.records == []
    finally:
        await runner.close()


@pytest.mark.asyncio
async def test_a_table_total_is_the_exact_sum_of_the_pages_row_values():
    registry = TableRegistry()
    attached = table(registry)
    runner = ProcessRunner()
    try:
        desk = MathDesk(runner)
        page = {"table_id": attached.id, "columns": {"x": "Input", "t": "Time"}, "limit": 2, "total": True}
        # An equality names its result; a bare expression is the result.
        for equation in ("r = x * t", "x * t"):
            result = await desk.table(equation, page, registry=registry, owner="alice")
            assert result.total.value.exact == "104691357802469/20000000000000", equation
            assert result.total.rows == 2 and "2 of 3" in result.total.message
        with_unit = await desk.table({"expression": "r = d / s", "units": {"d": "m", "s": "s"}},
                                     {**page, "columns": {"d": "Input", "s": "Time"}}, registry=registry, owner="alice")
        assert with_unit.total.value.unit == with_unit.records[0].result.solutions[0].values["r"].unit
        unasked = await desk.table("x * t", {**page, "total": False}, registry=registry, owner="alice")
        assert unasked.total is None
    finally:
        await runner.close()


@pytest.mark.asyncio
async def test_a_table_total_is_refused_when_any_row_has_no_single_value():
    registry = TableRegistry()
    attached = table(registry)  # the third Input cell is empty
    runner = ProcessRunner()
    try:
        desk = MathDesk(runner)
        data = {"table_id": attached.id, "columns": {"x": "Input"}, "total": True}
        missing = await desk.table("y = x", data, registry=registry, owner="alice")
        assert missing.total.value is None and "1 of 3" in missing.total.message
        branches = await desk.table("y**2 = x", {**data, "limit": 2}, registry=registry, owner="alice")
        assert branches.total.value is None
    finally:
        await runner.close()

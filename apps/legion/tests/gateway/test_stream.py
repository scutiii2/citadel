"""The bridge that pulls a service's stream from the gateways' own event loop."""

import asyncio
import threading

import pytest

from src import gateway


def test_a_cancelled_stream_reports_the_cancel_and_closes_its_service_generator():
    closed = threading.Event()

    async def items():
        try:
            yield "first"
            await asyncio.sleep(30)  # a model that stopped answering
        finally:
            await asyncio.sleep(0)  # closing a real stream awaits too
            closed.set()

    async def run():
        async with asyncio.timeout(0.2):
            async for _ in gateway.stream(items()):
                pass

    with pytest.raises(TimeoutError):
        asyncio.run(run())
    assert closed.wait(2)

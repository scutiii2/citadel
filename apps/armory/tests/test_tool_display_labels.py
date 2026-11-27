"""Regression: every tool declares `meta["display_label"]`, used by chat_app's live tool-call trace (docs/superpowers/specs/2026-09-13-live-agent-trace-streaming-design.md).
Uses the real `src.server.mcp`; importing each tool module runs its @mcp.tool() decorator."""

from __future__ import annotations

import pytest

from src.capabilities.server_manager import tool as server_manager_tool  # noqa: F401
from src.capabilities.generator import tool as generator_tool  # noqa: F401
from src.capabilities.web_research import tool as web_research_tool  # noqa: F401
from src.capabilities.repo_reader import tool as repo_reader_tool  # noqa: F401
from src.capabilities.tables import tool as tables_tool  # noqa: F401
from src.capabilities.email import tool as email_tool  # noqa: F401
from src.capabilities.media_downloader import tool as video_tool  # noqa: F401
from src.capabilities.math import tool as math_tool  # noqa: F401
from src.server import mcp


@pytest.mark.anyio
async def test_every_tool_has_a_display_label():
    """Every tool must have a display_label in meta."""
    tools = await mcp.list_tools()
    by_name = {t.name: t for t in tools}

    # Tools: they have keywords in their meta
    keyworded_tools = {
        name: tool for name, tool in by_name.items()
        if (tool.meta or {}).get("keywords")
    }

    assert keyworded_tools, "no tools registered"

    missing = [
        name for name, tool in keyworded_tools.items()
        if not (tool.meta or {}).get("display_label")
    ]

    assert missing == [], f"tools missing display_label: {missing}"


@pytest.mark.anyio
async def test_every_math_tool_has_a_display_label():
    """The math tools are checked by name: one without meta has no keywords either."""
    math_tools = [t for t in await mcp.list_tools() if t.name.startswith("tool_math_")]

    assert math_tools, "no math tools registered"
    assert [t.name for t in math_tools if not (t.meta or {}).get("display_label")] == []

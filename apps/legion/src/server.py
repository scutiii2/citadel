"""ai_agent entry point - an MCP server exposing ask/status/cancel
tools to chat_app, backed by one pinned LLM provider (agent_config.py)
that itself talks to mcp_server as an MCP client (mcp_upstream.py).

Run with:
    python -m src.supervisor   (starts one python -m src.server child per agent file)
    python -m src.server --mcp-url http://127.0.0.1:29600/mcp   (with AI_AGENT_FILE set)
"""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict, replace
import json
import logging
import os
import sys
import traceback
from uuid import uuid4
from pathlib import Path
from src import ready
from src.gateway import routes as model_gateway_routes
from src.providers import gateway_client
from contextlib import asynccontextmanager, suppress
from src.citadel_auth import settings_store, advertised_url
from src.citadel_auth.treasury import register_instance
from src.runtime.service_catalog import catalog
from src.runtime import budgets, config_files, counters, connection_probe, outside_origins, treasury_bootstrap, tuning_overrides
from src.tools.mcp_client import config as mcp_config
from typing import Any
from urllib.parse import urlsplit

_parser = argparse.ArgumentParser(add_help=False)
_parser.add_argument(
    "--mcp-url",
    help=(
        "Override the mcp_server URL this agent connects to as an MCP "
        "client (the 'main' server in Legion's settings database), e.g. "
        "http://127.0.0.1:29600/mcp to point at a different host/port. "
        "Takes precedence over saved main URL and the catalog. Set before mcp_upstream.connect() "
        "runs in main() below."
    ),
)
_args, _ = _parser.parse_known_args()

# A supervised child (see supervisor.py) gets its agent file in
# AI_AGENT_FILE. Its provider/gateway/model must reach the env vars before
# agent_config is imported (the providers resolve them at import time), so
# this runs first. agent_spec imports nothing from this project.
from src.agents import agent_spec

try:
    agent_spec.apply_to_environ(agent_spec.current())
except agent_spec.AgentSpecError as _exc:
    sys.stderr.write(f"\nai_agent cannot start - agent file error:\n  {_exc}\n\n")
    sys.exit(1)

import uvicorn
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from starlette.requests import Request
from starlette.responses import JSONResponse

# agent_config resolves provider/key/role/config files at import time and
# raises on a bad value; show that as one clean line instead of a traceback.
# Anything else (a real bug, ImportError...) still propagates untouched.
_CONFIG_ERROR_NAMES = {"AgentConfigError", "AgentRoleError", "ConfigError", "AgentSpecError"}
try:
    from src.agents import agent_config, agent_events, agent_registry, agent_store
    from src.agents.roles.orchestrator import delegation
    from src.runtime import approvals, elicitations, internal_auth, questions, usage_log
    from src.tools.mcp_client import mcp_upstream
    from src.providers.base_provider import ChatCancelled, ChatResult
    from src.providers import model_tiers
    from src.providers import reasoning_effort as effort_limits
    from src.providers.model_limits import context_window_for

    # Parsed here so a malformed `models` block is a clean one-line exit.
    _OWN_TIERS = model_tiers.as_records(model_tiers.own_tiers())
    _OWN_EFFORTS = list(effort_limits.own_efforts())
except Exception as _exc:
    if not (isinstance(_exc, (FileNotFoundError, ValueError)) or type(_exc).__name__ in _CONFIG_ERROR_NAMES):
        raise
    sys.stderr.write(f"\nai_agent cannot start - configuration error:\n  {_exc}\n\n")
    sys.exit(1)

HOST = os.getenv("AI_AGENT_HOST", "127.0.0.1")
PORT = int(os.getenv("AI_AGENT_PORT", "29603"))



def _agent_url(host: str, port: int, advertise: str | None) -> str:
    """The URL this instance registers under (see register()/deregister()
    below): one a peer can actually connect to. AI_AGENT_ADVERTISE_URL
    ("http://10.0.0.5", no path) names it when peers are on another machine;
    without a port in it this instance's own port is added, so one value
    serves every supervised agent. Without it HOST is used, and a bind-all
    address (0.0.0.0), which isn't itself reachable, falls back to loopback.
    Raises ValueError for an advertise value that is not an http(s) origin."""
    if advertise:
        value = advertise.strip()
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.netloc or parts.path not in ("", "/") or parts.query or parts.fragment:
            raise ValueError(
                f"AI_AGENT_ADVERTISE_URL must be an http(s) address with no path, like http://10.0.0.5; got {advertise!r}"
            )
        origin = f"{parts.scheme}://{parts.netloc}"
        return f"{origin}/mcp" if parts.port else f"{origin}:{port}/mcp"
    return f"http://{host if host not in ('0.0.0.0', '') else '127.0.0.1'}:{port}/mcp"


SPEC = agent_spec.current()
_AGENT_ID = SPEC.id
_AGENT_LABEL = SPEC.label
try:
    # The agent file's own `url` wins over the host/port/env derived one.
    _AGENT_URL = SPEC.url or _agent_url(HOST, PORT, os.getenv("AI_AGENT_ADVERTISE_URL"))
except ValueError as _exc:
    sys.stderr.write(f"\nai_agent cannot start - configuration error:\n  {_exc}\n\n")
    sys.exit(1)

# `ask` carries the whole chat history; the SDK's 4 MiB default would refuse long chats.
MAX_REQUEST_BYTES = 32 * 1024 * 1024

mcp = MCPServer(
    name=f"ai-agent-{_AGENT_ID}",
    instructions=(
        f"Chat agent backed by {agent_config.PROVIDER_ID} "
        f"({agent_config.MODEL or 'provider default'}), with tool access to "
        "mcp_server. Call ask() with a question."
    ),
)


def _request_headers(ctx: Context | None) -> Any:
    """The HTTP headers of the request this tool call arrived on, or None
    (no ctx, or a transport without HTTP requests)."""
    if ctx is None:
        return None
    try:
        request = ctx.request_context.request
    except ValueError:
        return None
    return getattr(request, "headers", None)


def _cancelled_result() -> dict[str, Any]:
    """Same shape ask() returns for a normal turn, so chat_app's client
    doesn't need a separate code path - just a "⏹️ Cancelled." response
    with no tool activity. This is a normal (non-error) structured
    result: the user hitting Stop is an expected action, not a failure,
    matching chat_app's own pre-migration ChatCancelled handling."""
    return {
        "response": "⏹️ Cancelled.",
        "tools_used": [],
        "tool_calls": [],
        "total_tokens": None,
        "context_tokens": None,
        "context_window": agent_config.status()["context_window"],
        "provider_id": agent_config.PROVIDER_ID,
        "model": agent_config.MODEL or agent_config.status()["model"],
        "cancelled": True,
    }


def _log_failed_ask(error: BaseException, request_id: str | None, depth: int) -> None:
    """Record why a turn failed: Stronghold drops the reason once a chat has read memory. Message text can hold the
    user's data, so only error types, a gateway's status and code, and where the root error was raised are logged."""
    kinds: list[str] = []
    root = error
    cause: BaseException | None = error
    while cause is not None and len(kinds) < 6:
        root = cause
        detail = (f" status={cause.status} code={cause.code}"
                  if isinstance(cause, gateway_client.GatewayCallError) else "")
        kinds.append(type(cause).__name__ + detail)
        # A task group wraps the real failure; follow its first member.
        cause = (cause.exceptions[0] if isinstance(cause, BaseExceptionGroup)
                 else cause.__cause__ or cause.__context__)
    # No source lines: reading them is file I/O on the event loop, and file and line are enough.
    frames = traceback.StackSummary.extract(traceback.walk_tb(root.__traceback__), lookup_lines=False)[-8:]
    logging.getLogger(__name__).error(
        "agent %s: ask %s (depth %d) failed: %s; raised at %s", _AGENT_ID, request_id, depth, " from ".join(kinds),
        " > ".join(f"{Path(frame.filename).name}:{frame.lineno} {frame.name}" for frame in frames))


@mcp.tool()
async def ask(
    question: str,
    history: list[dict[str, Any]] | None = None,
    request_id: str | None = None,
    depth: int = 0,
    caveman: bool = False,
    approval_mode: str = "off",
    allowed_tools: list[str] | None = None,
    delegated_by: str | None = None,
    disabled_tools: list[str] | None = None,
    private_extensions: list[dict[str, Any]] | None = None,
    model_tier: str | None = None,
    reasoning_effort: str | None = None,
    ask_user: bool = False,
    plan: bool = True,
    plan_lean: bool = True,
    allow_read_only: bool = False,
    exact_context: bool = False,
    limits: dict[str, int] | None = None,
    chat_id: str | None = None,
    confidential: bool = False,
    elicit: bool = False,
    ctx: Context | None = None,
) -> dict[str, Any]:
    """Ask this agent a question. Runs its own tool-calling loop against
    mcp_server (up to max_tool_rounds from config_tuning.json) before returning a final answer.
    request_id, if given, can be passed to cancel() to stop this turn
    cooperatively before its next round. depth is set only by a
    delegating peer's own delegate_to_agent call (see delegation.py) -
    chat_app never sets it, so it defaults to 0 for every top-level call.
    caveman appends terse-reply instructions to the system prompt for this
    turn only.
    approval_mode: "off" (default), "ask" (the user answers, through
    decide(), before each tool not in allowed_tools runs) or "deny" (such
    tools are refused; a delegate without a channel back to the user gets this).
    delegated_by: the orchestrator's agent id when another agent delegated
    this question (see delegation.py); recorded in usage rows.
    disabled_tools: mcp_server tool names the asking user switched off for
    their own chats; this turn neither offers nor runs them (core/tool_filter.py).
    private_extensions: the user's own MCP servers for this turn,
    `[{id, label, url, headers}]`; see src/private_extensions/.
    model_tier: the strength of model to run this turn on ("light",
    "standard" or "heavy"), set by a delegating orchestrator. This agent
    resolves it against its own gateway tiers and min_tier/max_tier, so a
    request outside the cap runs on the nearest allowed tier; the result
    then carries `model_tier` and, when changed, `model_note`.
    reasoning_effort: how hard to reason this turn ("off", "low", "medium"
    or "high"), set by a delegating orchestrator. It is capped at this
    agent's llm.max_effort, so a request above the cap runs at the cap; the
    result then carries `reasoning_effort` and, when changed, `effort_note`.
    ask_user: the caller can show the user clickable questions and send their
    answers back through answer_question(); only then is the ask_user tool
    offered (top-level turns only).
    plan: the chat allows the update_plan checklist tool (default on); it is
    offered only when this agent's plan_tool is on too. plan_lean: ask the
    model to update the checklist only when an item changes status.
    limits: the asking user's own output-token and tool-round caps; lower only.
    chat_id: the chat for Stronghold's tools, used only as a selection hint.
    confidential: the request is known to hold confidential data (a delegating agent found it so): only this
    agent's trusted gateways are used (runtime/confidentiality.py).

    exact_context: count what fills the context window with the provider's own
    token counter; the result's `context_breakdown_exact` says whether that worked.
    elicit: the caller can show a server's own questions (`elicitation_request` events) and send
    answers back through answer_elicitation(); a delegating agent passes it to its specialists.
    ctx, if the MCP client requested it, is the MCP server's injected Context -
    used below only to relay run_chat's live step/token events as MCP
    progress notifications; chat_app's own tool call never needs to pass
    it explicitly, the MCP server supplies it automatically per request."""

    if SPEC.internal_role == "router":
        raise ValueError("Router is internal; ask is unavailable")

    # Without a progress token, pass no event sink so approval-gated tools fail immediately.
    meta = ctx.request_context.meta if ctx is not None else None
    streaming = meta is not None and meta.get("progress_token") is not None

    async def on_event(event: dict[str, Any]) -> None:
        if ctx is not None:
            # Use 0 and no total because the client consumes events, not a percentage.
            await ctx.report_progress(0, None, json.dumps(agent_events.stamp(event, _AGENT_ID, _AGENT_LABEL)))

    # The asking user, from portcullis's / chat_app's identity headers; every
    # mcp_server tool this turn calls carries it on (see internal_auth.py).
    started_at = agent_events.now_iso()
    requester_token = internal_auth.bind_requester(
        replace(internal_auth.current_requester(), chat_id=chat_id or ""))
    from src.agents.roles.architect.pipeline import ArchitectError

    asking = internal_auth.current_requester()
    user = asking.email or asking.username or None
    try:
        # A used-up daily budget refuses the turn before any model is called. The user's budget is checked on the
        # turn they asked, not on the specialists it delegates to, so a plan that started can finish.
        budgets.check(user if depth == 0 else None, _AGENT_ID)
        tier_args = {"model_tier": model_tier} if model_tier else {}
        if reasoning_effort:
            tier_args["reasoning_effort"] = reasoning_effort
        private_args = {"private_extensions": private_extensions} if private_extensions else {}
        limit_args = {"limits": limits} if limits else {}
        if SPEC.role == "architect":
            tier_args["delegated_by"] = delegated_by
        result = await agent_config.run_chat(
            question, history or [], request_id, depth,
            on_event=on_event if streaming else None, caveman=caveman,
            approval_mode=approval_mode, allowed_tools=allowed_tools,
            disabled_tools=disabled_tools, ask_user=ask_user, plan=plan, plan_lean=plan_lean,
            allow_read_only=allow_read_only, exact_context=exact_context,
            **tier_args, **private_args, **limit_args, **({"confidential": True} if confidential else {}),
            **({"elicit": True} if elicit else {}),
        )
    except ChatCancelled as error:
        reply = _cancelled_result()
        if SPEC.role == "architect":
            reply["agent_usage"] = getattr(error, "agent_usage", [])
        return reply
    except ArchitectError as error:
        result = ChatResult(response=str(error), status="failed", model_executed=False,
                            delegated_usage=error.agent_usage, provider_id=SPEC.llm.provider)
    except gateway_client.GatewayCallError as error:
        _log_failed_ask(error, request_id, depth)
        # The SDK hides any other exception's text; this one is scrubbed by the gateway and says why the turn failed.
        raise ToolError(str(error)) from error
    except Exception as error:
        _log_failed_ask(error, request_id, depth)
        raise
    finally:
        internal_auth.reset_requester(requester_token)
    # A tier model has its own window, not the pinned model's.
    window = context_window_for(result.model) if result.model_tier else agent_config.status()["context_window"]
    own_usage = usage_log.own_row(
        result, agent_id=_AGENT_ID, agent_label=_AGENT_LABEL, gateway=result.gateway or SPEC.effective_gateway(),
        started_at=started_at, finished_at=agent_events.now_iso(), delegated_by=delegated_by,
        model_tier=result.model_tier, reasoning_effort=result.reasoning_effort, context_window=window,
    )
    if result.model_executed:
        budgets.record(user, _AGENT_ID, result.total_tokens)
    own_rows = [{**own_usage, "request_id": request_id, "depth": depth,
                 "prompt": usage_log.prompt_messages(history or [], question)}] if result.model_executed else []
    if result.model_executed:
        await usage_log.append({**own_usage, "request_id": request_id, "depth": depth})
    reply = {
        "response": result.response,
        "tools_used": result.tools_used,
        "tool_calls": [
            {"name": c.name, "arguments": c.arguments, "result": c.result, "ok": c.ok} for c in result.tool_calls
        ],
        "delegated_tool_calls": result.delegated_tool_calls,
        "total_tokens": result.total_tokens,
        # Own usage first, then every delegated agent's, so callers can
        # break tokens down per agent (who, which provider/gateway, when).
        "agent_usage": [*own_rows, *result.delegated_usage],
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "context_tokens": result.context_tokens,
        "context_breakdown": result.context_breakdown,
        "context_breakdown_exact": result.context_breakdown_exact,
        "context_window": window,
        "provider_id": result.provider_id,
        "model": result.model,
        "cancelled": False,
    }
    if result.model_tier:
        reply["model_tier"] = result.model_tier
    if result.model_note:
        reply["model_note"] = result.model_note
    if result.reasoning_effort:
        reply["reasoning_effort"] = result.reasoning_effort
    if result.effort_note:
        reply["effort_note"] = result.effort_note
    errors = getattr(result, "private_extension_errors", None)
    if errors:
        reply["private_extension_errors"] = errors
    if result.no_answer:
        reply["no_answer"] = True
    if result.status is not None:
        reply.update(status=result.status, units=result.units)
    return reply


@mcp.custom_route("/health", methods=["GET"])
async def health(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


@mcp.custom_route("/ready", methods=["GET"])
async def readiness(_request: Request) -> JSONResponse:
    return JSONResponse(await ready.probe.check(ready.dependencies()))


@mcp.custom_route("/registry", methods=["GET"])
async def registry(_request: Request) -> JSONResponse:
    """The agent registry (the same JSON as .data/agent_registry.json), so
    portcullis can find agents by URL instead of by file path, plus `defined`:
    every agent in agents/ (running or not, from agent_definitions.json). Behind the
    internal token like /mcp (see internal_auth.PROTECTED_PATHS)."""
    await asyncio.to_thread(agent_registry.reload)
    defined = await asyncio.to_thread(agent_registry.read_definitions)
    return JSONResponse({"agents": agent_registry.all_agents(), "defined": defined})


def _store_error(error: agent_store.AgentStoreError) -> JSONResponse:
    return JSONResponse({"error": str(error)}, status_code=error.status)


async def _json_object(request: Request) -> dict[str, Any] | None:
    try:
        body = await request.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


@mcp.custom_route("/agents/gateways", methods=["GET"])
async def agent_gateways(_request: Request) -> JSONResponse:
    """Providers and their set-up gateways, for the admin UI's pickers."""
    try:
        return JSONResponse({"providers": await asyncio.to_thread(agent_store.gateway_catalog, True)})
    except agent_store.AgentStoreError as error:
        return _store_error(error)


@mcp.custom_route("/agents/files", methods=["GET"])
async def agent_files_list(_request: Request) -> JSONResponse:
    """Every agents/<id>.json. The supervisor applies changes within seconds."""
    return JSONResponse({"agents": await asyncio.to_thread(agent_store.list_agents)})


@mcp.custom_route("/agents/files", methods=["POST"])
async def agent_files_create(request: Request) -> JSONResponse:
    """Body: {"id": "...", "config": {...agent file...}}."""
    body = await _json_object(request)
    config = body.get("config") if body else None
    if body is None or not isinstance(config, dict):
        return JSONResponse({"error": "body must be {\"id\": ..., \"config\": {...}}"}, status_code=400)
    try:
        created = await asyncio.to_thread(agent_store.create_agent, body.get("id"), config)
    except agent_store.AgentStoreError as error:
        return _store_error(error)
    return JSONResponse(created, status_code=201)


@mcp.custom_route("/agents/files/{agent_id}", methods=["GET"])
async def agent_files_get(request: Request) -> JSONResponse:
    try:
        return JSONResponse(await asyncio.to_thread(agent_store.get_agent, request.path_params["agent_id"]))
    except agent_store.AgentStoreError as error:
        return _store_error(error)


@mcp.custom_route("/agents/files/{agent_id}", methods=["PUT"])
async def agent_files_update(request: Request) -> JSONResponse:
    """Body: the whole agent file (replaces the old one)."""
    config = await _json_object(request)
    if config is None:
        return JSONResponse({"error": "body must be a JSON object"}, status_code=400)
    try:
        return JSONResponse(await asyncio.to_thread(agent_store.update_agent, request.path_params["agent_id"], config))
    except agent_store.AgentStoreError as error:
        return _store_error(error)


@mcp.custom_route("/agents/files/{agent_id}", methods=["DELETE"])
async def agent_files_delete(request: Request) -> JSONResponse:
    try:
        await asyncio.to_thread(agent_store.delete_agent, request.path_params["agent_id"])
    except agent_store.AgentStoreError as error:
        return _store_error(error)
    return JSONResponse({"deleted": request.path_params["agent_id"]})


@mcp.custom_route("/agents/files/{agent_id}/reset", methods=["POST"])
async def agent_files_reset(request: Request) -> JSONResponse:
    """Drop this machine's override of an agent; its tracked file applies again."""
    try:
        return JSONResponse(await asyncio.to_thread(agent_store.reset_agent, request.path_params["agent_id"]))
    except agent_store.AgentStoreError as error:
        return _store_error(error)


@mcp.custom_route("/agents/prompts", methods=["GET"])
async def agent_prompts_get(_request: Request) -> JSONResponse:
    """The shared prompt texts every agent's system prompt is built from."""
    return JSONResponse(await asyncio.to_thread(agent_store.get_prompts))


@mcp.custom_route("/agents/prompts", methods=["PUT"])
async def agent_prompts_put(request: Request) -> JSONResponse:
    """Body: {key: text | null}; null (or blank) resets a text to its default.
    The supervisor restarts every agent to apply it."""
    changes = await _json_object(request)
    if changes is None:
        return JSONResponse({"error": "body must be a JSON object"}, status_code=400)
    try:
        return JSONResponse(await asyncio.to_thread(agent_store.set_prompts, changes))
    except agent_store.AgentStoreError as error:
        return _store_error(error)


@mcp.custom_route("/agents/prompt-preview", methods=["POST"])
async def agent_prompt_preview(request: Request) -> JSONResponse:
    """Body: {"id": ..., "config": {...draft agent file...}, "caveman": false}
    -> {"prompt": the assembled system prompt}."""
    body = await _json_object(request)
    config = body.get("config") if body else None
    if body is None or not isinstance(config, dict):
        return JSONResponse({"error": "body must be {\"id\": ..., \"config\": {...}}"}, status_code=400)
    try:
        prompt = await asyncio.to_thread(
            agent_store.preview_prompt, body.get("id"), config, body.get("caveman") is True
        )
    except agent_store.AgentStoreError as error:
        return _store_error(error)
    return JSONResponse({"prompt": prompt})


def _tuning_overlay() -> Path:
    return tuning_overrides.PATH


model_gateway_routes.register(mcp)


@mcp.custom_route("/agents/servers/{server_id}/test", methods=["POST"])
async def servers_test(request: Request) -> JSONResponse:
    """Does each saved address of this MCP server answer? Changes nothing."""
    entry = (await asyncio.to_thread(settings_store.read_all, config_files.SETTINGS_DB, "servers")).get(request.path_params["server_id"])
    if entry is None:
        return JSONResponse({"error": "unknown server"}, status_code=404)
    return JSONResponse(await connection_probe.probe_server(mcp_config.server_credentials(entry)))


@mcp.custom_route("/agents/servers", methods=["GET"])
async def servers_get(_request: Request) -> JSONResponse:
    """The MCP servers Legion connects to, as stored; an origin also shows its current address. Edits apply at the next start."""
    servers = await asyncio.to_thread(settings_store.read_all, config_files.SETTINGS_DB, "servers")
    return JSONResponse({"servers": {server_id: outside_origins.server_view(entry)
                                     for server_id, entry in servers.items()}})


@mcp.custom_route("/agents/servers/lookup", methods=["POST"])
async def servers_lookup(request: Request) -> JSONResponse:
    """Is this address already in Treasury's outside catalog? Body {address}; changes nothing."""
    body = await _json_object(request)
    if body is None or not isinstance(body.get("address"), str):
        return JSONResponse({"error": "body must be {address}"}, status_code=400)
    try:
        return JSONResponse(await outside_origins.lookup(body["address"]))
    except outside_origins.OutsideError as error:
        return JSONResponse({"error": str(error)}, status_code=error.status)


@mcp.custom_route("/agents/servers/{server_id}", methods=["PUT"])
async def servers_put(request: Request) -> JSONResponse:
    """Body: one server entry (transport, url or command or addresses, optional auth). Checked before it is saved."""
    entry = await _json_object(request)
    if entry is None:
        return JSONResponse({"error": "body must be a JSON object"}, status_code=400)
    server_id = request.path_params["server_id"]
    auth = entry.get("auth")
    keep_parent = isinstance(auth, dict) and auth.get("type") == "header" and not auth.get("header_value")
    previous = None
    if "addresses" in entry or keep_parent:
        previous = (await asyncio.to_thread(settings_store.read_all, config_files.SETTINGS_DB, "servers")).get(server_id)
    if previous:
        previous = mcp_config.server_credentials(previous)
    if keep_parent and previous:
        old = previous.get("auth")
        if isinstance(old, dict) and old.get("type") == "header" and old.get("header_value"):
            entry["auth"] = {**auth, "header_value": old["header_value"]}
    if "origins" in entry or "service_id" in entry:
        return JSONResponse({"error": "send addresses to register outside origins"}, status_code=400)
    try:
        if "addresses" in entry:
            # Check local fields before creating any Treasury record.
            draft = {**entry, "service_id": "pending", "path": "/mcp", "origins": [{"origin_id": "pending"}]}
            mcp_config.validate_server(server_id, draft)
            entry = await outside_origins.entry_from_addresses(entry, previous)
        mcp_config.validate_server(server_id, entry)
    except outside_origins.OutsideError as error:
        return JSONResponse({"error": str(error)}, status_code=error.status)
    except mcp_config.ConfigError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    await asyncio.to_thread(settings_store.put, config_files.SETTINGS_DB, "servers", server_id,
                            mcp_config.server_credentials(entry, encrypt=True))
    if any(outside_origins.origin_address(ref["origin_id"]) is None for ref in entry.get("origins", [])):
        with suppress(TimeoutError):
            async with asyncio.timeout(20):
                await catalog.refresh()
    return JSONResponse({"saved": server_id, "applies": "next start"})


@mcp.custom_route("/agents/servers/{server_id}", methods=["DELETE"])
async def servers_delete(request: Request) -> JSONResponse:
    server_id = request.path_params["server_id"]
    await asyncio.to_thread(settings_store.delete, config_files.SETTINGS_DB, "servers", server_id)
    return JSONResponse({"deleted": server_id, "applies": "next start"})


@mcp.custom_route("/agents/insights", methods=["GET"])
async def insights_get(request: Request) -> JSONResponse:
    """Daily counters of the last `days` days (1 to 30): routing, confidentiality, batching and tokens per user and agent."""
    try:
        days = int(request.query_params.get("days", "7"))
    except ValueError:
        days = 7
    days = min(max(days, 1), 30)
    return JSONResponse({"days": days, "history": await asyncio.to_thread(counters.history, days),
                         "budgets": asdict(budgets.current())})


@mcp.custom_route("/agents/tuning", methods=["GET"])
async def tuning_get(_request: Request) -> JSONResponse:
    """The editable tuning values: the file's, the admin's changes, and the two merged."""
    return JSONResponse(await asyncio.to_thread(config_files.tuning_view, config_files.TUNING_PATH))


@mcp.custom_route("/agents/tuning", methods=["PUT"])
async def tuning_put(request: Request) -> JSONResponse:
    """Body: {"token_limits.default.max_tool_rounds": 20, ...}; null puts a path back to the
    file's value. Nothing is saved if any change is refused. Each agent process picks the
    edit up at the start of its next turn."""
    changes = await _json_object(request)
    if changes is None:
        return JSONResponse({"error": "body must be a JSON object"}, status_code=400)
    try:
        await asyncio.to_thread(tuning_overrides.save, changes, _tuning_overlay())
    except tuning_overrides.TuningError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    tuning_overrides.poll(_tuning_overlay())
    return JSONResponse(await asyncio.to_thread(config_files.tuning_view, config_files.TUNING_PATH))






@mcp.tool()
def interpret(text: str, request_id: str | None = None, delegated_by: str | None = None) -> dict[str, Any]:
    """One completion over `text` - no tool-calling loop, no tool calls
    offered. Used by chat_app's summarization (see services/summarization.py)
    for a plain prompt-in, text-out step; `ask()` remains what a free-form
    chat question goes through, tool selection and all."""
    if SPEC.internal_role == "router":
        raise ValueError("Router is internal; interpret is unavailable")
    started_at = agent_events.now_iso()
    result = agent_config.run_interpret(text)
    own_usage = usage_log.own_row(
        result, agent_id=_AGENT_ID, agent_label=_AGENT_LABEL, gateway=result.gateway or SPEC.effective_gateway(),
        started_at=started_at, finished_at=agent_events.now_iso(), delegated_by=delegated_by,
    )
    # This runs in the helper process, before replying: a caller timing out
    # must not erase the usage of a completion that still finished upstream.
    usage_log.append_sync({**own_usage, "request_id": request_id or uuid4().hex, "depth": 0})
    return {
        "response": result.response,
        "provider_id": result.provider_id,
        "model": result.model,
        "total_tokens": result.total_tokens,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        # Same shape as ask(), so the caller books this call under this agent.
        "agent_usage": [own_usage],
        "context_tokens": result.context_tokens,
        "context_window": agent_config.status()["context_window"],
    }


@mcp.tool()
def status() -> dict[str, Any]:
    """Live availability of this agent's pinned provider. `tool_approval`
    says ask() understands approval_mode, so a caller that needs tools asked
    about can refuse an agent that would ignore it; `tool_filter` says the same
    of disabled_tools; `user_questions` says ask() understands ask_user;
    `plan_toggle` says ask() understands plan and plan_lean;
    `private_extensions` says ask() understands private_extensions;
    `read_only_approval` says ask() understands allow_read_only;
    `exact_context` says ask() understands exact_context.
    `user_limits` says ask() understands limits.
    `user_elicitations` says ask() understands elicit."""
    role_info = {}
    if SPEC.role == "architect":
        role_info = {"kind": SPEC.kind, "workers": list(SPEC.workers)}
    if SPEC.internal_role == "router":
        from src.agents.roles.router import router_service

        role_info = {"internal_role": "router", "decision": router_service.status_summary()}
    return {
        **agent_config.status(),
        **role_info,
        "tool_approval": True,
        "tool_filter": True,
        "tool_filter_all": True,
        "user_questions": True,
        "user_elicitations": True,
        "plan_toggle": True,
        "read_only_approval": True,
        "exact_context": True,
        "user_limits": True,
        # laya answers typed questions locally and never lists tools through mcp_upstream.
        "private_extensions": agent_config.PROVIDER_ID != "decision",
    }


@mcp.tool()
async def probe_extension(url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    """Connect once to the MCP server at `url` (with `headers`, which may carry
    a secret) and report `{status, error, tools}`. Used by portcullis when a user
    adds or edits a private extension. Never raises; the error is short and
    never contains a header value."""
    return await mcp_upstream.probe_private(url, headers)


@mcp.tool()
async def decide(request_id: str, step_id: str, decision: str) -> dict[str, Any]:
    """Answers a tool-approval request an ask() call in "ask" mode raised
    (an `approval_request` event): decision is "allow", "always" (allow, and
    stop asking for this tool for the rest of the turn) or "deny". Returns
    {"decided": False} when nothing is waiting for that request and step -
    unknown, already answered, or the turn ended. Only the account that started
    the turn can answer, including when the question came from a delegate."""
    if approvals.BROKER.decide(request_id, step_id, decision):
        return {"decided": True}
    relay = approvals.relay_for(request_id, step_id, internal_auth.current_requester().uid)
    if relay is None:
        return {"decided": False}
    result = await delegation.answer_approval(relay.url, relay.request_id, relay.step_id, decision)
    if decision == "always" and result.get("decided"):
        relay.policy.allowed_tools.add(relay.tool)
    return result


@mcp.tool()
async def answer_question(
    request_id: str,
    step_id: str,
    answers: list[dict[str, Any]] | None = None,
    skipped: bool = False,
) -> dict[str, Any]:
    """Answers the questions an ask() call raised with a `question_request`
    event: `answers` has one entry per question, in order, each
    {"selected": [option labels], "other": typed text or null}; or pass
    skipped=True to decline. Returns {"answered": False} when nothing is
    waiting for that request and step - unknown, already answered, or the
    turn ended."""
    return {"answered": questions.BROKER.answer(request_id, step_id, answers or [], skipped)}


@mcp.tool()
async def answer_elicitation(
    request_id: str,
    id: str,
    action: str,
    content: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Answers a server's question an ask() call raised with an `elicitation_request` event:
    action is "accept", "decline" or "cancel"; content holds a form's values. Only the account
    that asked can answer. {"answered": false, "problem": "..."} means the content was refused
    and the question stays open; without a problem, nothing is waiting under that id."""
    uid = internal_auth.current_requester().uid
    answered = elicitations.BROKER.answer(request_id, id, uid, action, content)
    if answered is not None:
        return answered
    relay = elicitations.relay_for(request_id, id, uid)
    if relay is None:
        return {"answered": False, "problem": None}
    return await delegation.answer_elicitation(relay.url, relay.request_id, id, action, content)


@mcp.tool()
def cancel(request_id: str) -> dict[str, Any]:
    """Cooperatively cancel an in-flight ask() call with this request_id
    on this agent instance. Best-effort: an unknown/already-finished id
    is not an error, just a no-op (cancelled: False)."""
    return {"cancelled": agent_config.cancel(request_id)}


async def route(request: dict[str, Any], ctx: Context | None = None) -> dict[str, Any]:
    """Internal routing contract; never exposed to assistant tool catalogs or browser proxy."""
    from src.agents.roles.router import router_service

    return await router_service.route(request, _request_headers(ctx))


if SPEC.internal_role == "router":
    mcp.tool()(route)


@asynccontextmanager
async def _register_with_treasury():
    """Register in the serving loop and release both background tasks on shutdown."""
    registration = asyncio.create_task(register_instance(
        internal_auth.keyring, treasury_bootstrap.treasury_address(), treasury_bootstrap.INSTANCE, [treasury_bootstrap.CONNECTION]))
    parts = urlsplit(_AGENT_URL)
    origin = f"{parts.scheme}://{parts.netloc}"
    catalog.start("legion" if SPEC.entry else None,
                  advertised_url(HOST, PORT, origin) if SPEC.entry else None)
    try:
        yield
    finally:
        await catalog.stop()
        registration.cancel()
        await asyncio.gather(registration, return_exceptions=True)


def main() -> None:
    asyncio.run(internal_auth.keyring.ensure_identity())
    role_info = {}
    if SPEC.role == "architect":
        role_info = {"kind": SPEC.kind, "workers": list(SPEC.workers)}
    decision = agent_config.PROVIDER_ID == "decision"
    router = SPEC.internal_role == "router"
    if decision and not router:
        role_info["provider"] = agent_config.PROVIDER_ID  # architects must write its steps as JSON

    def register_agent() -> None:
        agent_registry.register(
            _AGENT_ID, _AGENT_LABEL, _AGENT_URL,
            entry=SPEC.entry, role=SPEC.role, focus=SPEC.focus,
            tiers=_OWN_TIERS, efforts=_OWN_EFFORTS, tool_allow=list(SPEC.tools.allow),
            delegable=SPEC.delegable,
            **role_info,
        )

    def prepare_dependencies() -> None:
        if router:
            from src.agents.roles.router import router_service

            role_info["decision"] = router_service.status_summary()
        elif decision:
            from src.providers.decision import provider

            provider.prepare()
        if not decision:
            if _args.mcp_url:
                mcp_upstream.connect(_args.mcp_url)
            else:
                mcp_upstream.connect()
            mcp_upstream.warn_unmatched_tool_globs()
        if router or decision:
            register_agent()

    async def initialize() -> None:
        try:
            await asyncio.to_thread(prepare_dependencies)
        except Exception as error:
            logging.getLogger(__name__).warning("Legion dependency initialization failed (%s)", type(error).__name__)

    if not router and not decision:
        register_agent()
    try:
        # Same app, host, port and log level mcp.run(transport="streamable-http")
        # would use, built explicitly so middleware can be added here. No CORS:
        # only servers call this agent (chat_app directly, ember_web's browser
        # via portcullis's proxy), never a browser - which is also why /mcp
        # can require the shared internal token (once one is configured).
        internal_auth.install_mcp(mcp)
        app = mcp.streamable_http_app(host=HOST, max_request_body_size=MAX_REQUEST_BYTES)
        internal_auth.install_auth(app)
        previous_lifespan = app.router.lifespan_context

        @asynccontextmanager
        async def lifespan(application):
            async with previous_lifespan(application), _register_with_treasury():
                initialization = asyncio.create_task(initialize(), name="Legion dependencies")
                try:
                    yield
                finally:
                    # The MCP connection thread owns its sessions. Let initialization
                    # finish before main closes that thread.
                    await initialization

        app.router.lifespan_context = lifespan
        uvicorn.run(app, host=HOST, port=PORT, log_level=mcp.settings.log_level.lower())
    finally:
        agent_registry.deregister(_AGENT_ID)
        if not decision:
            mcp_upstream.close()


if __name__ == "__main__":
    main()

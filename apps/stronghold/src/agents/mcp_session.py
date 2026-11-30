"""One MCP client session over Streamable HTTP, with portcullis's headers.

Shared by the agent gateway (ai_agent) and the server tools (mcp_server):
both open a session per unit of work, like chat_app, carrying the
requesting account's signed requester token and fresh per-request service assertions.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import jwt
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from src.citadel_auth import AuthError, ServiceAuth, current_requester_token
from src import service_auth


class _McpServiceAuth(ServiceAuth):
    async def async_auth_flow(self, request):
        async for signed in super().async_auth_flow(request):
            header = "X-Citadel-Requester"
            if signed.headers.get(header):
                token = current_requester_token() or signed.headers[header]
                # One-shot callers outside a turn can supply a token directly.
                try:
                    jwt.decode(token, options={"verify_signature": False, "verify_exp": True, "require": ["exp"]})
                except (jwt.PyJWTError, TypeError, OverflowError):
                    raise AuthError("invalid or expired requester token") from None
                signed.headers[header] = token
            yield signed


@asynccontextmanager
async def mcp_session(url: str, headers: dict[str, str], timeout: httpx.Timeout, keyring=None) -> AsyncIterator[ClientSession]:
    """An initialized session. Raise nothing inside the block that should
    reach the caller as itself: the SDK's task groups wrap it in an
    ExceptionGroup - collect results inside, decide outside."""
    async with (
        create_mcp_http_client(headers=headers, timeout=timeout, auth=_McpServiceAuth(keyring or service_auth.keyring, "legion")) as http_client,
        streamable_http_client(url, http_client=http_client) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


def root_cause(error: BaseException) -> str:
    """The first real error inside anyio's ExceptionGroup wrappers."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return str(error) or type(error).__name__

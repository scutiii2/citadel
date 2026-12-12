"""Service routes. `/api/admin/service-routes` (settings.manage) edits the table; `/api/svc/<slug>/...` relays a
logged-in account's request to that service's web UI.

Only fixed headers cross, the browser's cookies never do, and the target comes only from the table. The relay streams
(SSE works); WebSockets are not relayed. A UI that links to absolute paths (`/assets/...`) cannot work under a prefix."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from src.deps import current_account, get_log_writer, require_permission
from src.models import Account
from src.models.service_route import ServiceRoute
from src.services.log_service import LogWriter
from src.services.permissions import ALL_PERMISSIONS, SETTINGS_MANAGE

admin_router = APIRouter(prefix="/api/admin/service-routes", tags=["service-routes"])
router = APIRouter(prefix="/api/svc", tags=["service-routes"])
require_manage = require_permission(SETTINGS_MANAGE)

_SLUG = re.compile(r"^[a-z0-9-]{1,32}$")
_HASHED = re.compile(r"(^|/)assets/[^/]+-[A-Za-z0-9_-]{8}\.(js|mjs|css|woff2?|png|svg)$")
_REQUEST_HEADERS = ("content-type", "accept", "accept-language", "range", "if-none-match", "last-event-id")
_RESPONSE_HEADERS = ("content-type", "cache-control", "etag", "content-disposition", "content-range", "accept-ranges")


class RouteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str
    name: str
    target: str
    permission: str = ""
    enabled: bool = True
    rewrite_paths: bool = False


class RoutePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str | None = None
    name: str | None = None
    target: str | None = None
    permission: str | None = None
    enabled: bool | None = None
    rewrite_paths: bool | None = None


def _check(fields: dict[str, Any]) -> None:
    if "slug" in fields and not _SLUG.match(fields["slug"]):
        raise HTTPException(400, "Slug: 1 to 32 lowercase letters, digits or dashes.")
    if "name" in fields and not 1 <= len(fields["name"].strip()) <= 60:
        raise HTTPException(400, "Name: 1 to 60 characters.")
    if "target" in fields:
        parts = urlsplit(fields["target"])
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.path not in ("", "/") or parts.query:
            raise HTTPException(400, "Target must look like http://host:port, with no path.")
    if fields.get("permission") and fields["permission"] not in ALL_PERMISSIONS:
        raise HTTPException(400, "Unknown permission.")


def _view(r: ServiceRoute) -> dict[str, Any]:
    return {"id": r.id, "slug": r.slug, "name": r.name, "target": r.target, "permission": r.permission,
            "enabled": r.enabled, "rewrite_paths": r.rewrite_paths, "created_at": r.created_at, "url": f"/api/svc/{r.slug}/"}


async def _session(request: Request):
    async with request.app.state.database.sessions() as session:
        yield session


async def _found(session, route_id: int) -> ServiceRoute:
    found = await session.get(ServiceRoute, route_id)
    if found is None:
        raise HTTPException(404, "No such route.")
    return found


@admin_router.get("")
async def list_routes(session=Depends(_session), account: Account = Depends(require_manage)) -> Any:
    rows = (await session.scalars(select(ServiceRoute).order_by(ServiceRoute.slug))).all()
    return {"routes": [_view(r) for r in rows], "permissions": sorted(ALL_PERMISSIONS)}


@admin_router.post("", status_code=201)
async def create_route(body: RouteIn, session=Depends(_session), account: Account = Depends(require_manage),
                       logs: LogWriter = Depends(get_log_writer)) -> Any:
    fields = body.model_dump()
    _check(fields)
    if await session.scalar(select(ServiceRoute).where(ServiceRoute.slug == body.slug)):
        raise HTTPException(400, "That slug is taken.")
    route = ServiceRoute(**fields)
    session.add(route)
    await session.commit()
    await logs.action(account, "service_route.create", f"Added service route {route.slug} -> {route.target}")
    return _view(route)


@admin_router.patch("/{route_id}")
async def update_route(route_id: int, body: RoutePatch, session=Depends(_session),
                       account: Account = Depends(require_manage), logs: LogWriter = Depends(get_log_writer)) -> Any:
    route = await _found(session, route_id)
    changes = body.model_dump(exclude_unset=True)
    _check(changes)
    if "slug" in changes and changes["slug"] != route.slug and await session.scalar(
            select(ServiceRoute).where(ServiceRoute.slug == changes["slug"])):
        raise HTTPException(400, "That slug is taken.")
    for key, value in changes.items():
        setattr(route, key, value)
    await session.commit()
    await logs.action(account, "service_route.update", f"Changed service route {route.slug}: {', '.join(changes) or 'nothing'}")
    return _view(route)


@admin_router.delete("/{route_id}", status_code=204)
async def delete_route(route_id: int, session=Depends(_session), account: Account = Depends(require_manage),
                       logs: LogWriter = Depends(get_log_writer)) -> None:
    route = await _found(session, route_id)
    slug = route.slug
    await session.delete(route)
    await session.commit()
    await logs.action(account, "service_route.delete", f"Removed service route {slug}")


@router.api_route("/{slug}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
@router.api_route("/{slug}/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def relay(request: Request, slug: str, path: str = "", session=Depends(_session),
                account: Account = Depends(current_account)) -> Response:
    route = await session.scalar(select(ServiceRoute).where(ServiceRoute.slug == slug))
    # One answer for "missing", "off" and "not allowed", so a slug cannot be probed.
    if (route is None or not route.enabled or not account.email_verified
            or (route.permission and route.permission not in account.permission_names)):
        raise HTTPException(404, "No such service.")
    if not path and not request.url.path.endswith("/"):
        # Relative, so it works under /s/ and /api/svc/ alike; the page's own relative links need the slash.
        return RedirectResponse(f"{slug}/", status_code=308)
    client: httpx.AsyncClient = request.app.state.svc_client
    headers = {n: request.headers[n] for n in _REQUEST_HEADERS if n in request.headers}
    url = f"{route.target.rstrip('/')}/{path}"
    try:
        upstream = await client.send(
            client.build_request(request.method, url, params=request.query_params, headers=headers,
                                 content=request.stream() if request.method in ("POST", "PUT", "PATCH") else None),
            stream=True)
    except httpx.HTTPError as error:
        raise HTTPException(502, f"{route.name} did not answer ({type(error).__name__}).") from error
    out = {n: upstream.headers[n] for n in _RESPONSE_HEADERS if n in upstream.headers}
    # A file with a content hash in its name never changes: let the browser keep it instead of asking through the relay.
    if upstream.status_code == 200 and "cache-control" not in out and _HASHED.search(path):
        out["cache-control"] = "private, max-age=31536000, immutable"
    if route.rewrite_paths and out.get("content-type", "").startswith("text/html"):
        try:
            page = (await upstream.aread()).decode(upstream.encoding or "utf-8", errors="replace")
        finally:
            await upstream.aclose()
        # shortcut: only src/href/action/poster in the HTML; paths built in scripts or CSS stay as they are.
        # nginx names its /s/ mapping in X-Svc-Prefix; anything else gets the /api/svc/ path.
        prefix = ("/s/" if request.headers.get("x-svc-prefix") == "/s/" else "/api/svc/") + route.slug
        pattern = re.compile(rf"""(\b(?:src|href|action|poster)\s*=\s*["'])/(?!/|{re.escape(prefix.lstrip("/"))}/)""", re.I)
        return Response(pattern.sub(lambda m: f"{m.group(1)}{prefix}/", page), status_code=upstream.status_code, headers=out)

    async def body():
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
        finally:
            await upstream.aclose()

    return StreamingResponse(body(), status_code=upstream.status_code, headers=out)

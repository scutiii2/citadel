"""/api/admin/stronghold-watch-settings: Stronghold's watch (ratings) settings.
Needs settings.manage. Also provides a POST /test endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from src.deps import get_log_writer, get_stronghold, require_permission
from src.models import Account
from src.routes.stronghold import pass_on
from src.services.log_service import LogWriter
from src.services.permissions import SETTINGS_MANAGE
from src.services.stronghold_forwarder import StrongholdForwarder

router = APIRouter(prefix="/api/admin", tags=["watch-settings"])
require_manage = require_permission(SETTINGS_MANAGE)


@router.get("/stronghold-watch-settings")
async def watch_settings(request: Request, account: Account = Depends(require_manage),
                         stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/admin/watch-settings")


@router.put("/stronghold-watch-settings")
async def set_watch_settings(request: Request, account: Account = Depends(require_manage),
                             stronghold: StrongholdForwarder = Depends(get_stronghold),
                             logs: LogWriter = Depends(get_log_writer)) -> Response:
    answer = await pass_on(request, stronghold, account, "/admin/watch-settings")
    if answer.status_code < 300:
        await logs.action(account, "settings.watch", "Changed the TMDB token")
    return answer


@router.post("/stronghold-watch-settings/test")
async def test_watch_settings(request: Request, account: Account = Depends(require_manage),
                              stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/admin/watch-settings/test")

"""/api/admin/stronghold-jobs-settings: Stronghold's Jobs settings (JSearch key and monthly budget).
Needs settings.manage. Also provides a POST /test endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from src.deps import get_log_writer, get_stronghold, require_permission
from src.models import Account
from src.routes.stronghold import pass_on
from src.services.log_service import LogWriter
from src.services.permissions import SETTINGS_MANAGE
from src.services.stronghold_forwarder import StrongholdForwarder

router = APIRouter(prefix="/api/admin", tags=["jobs-settings"])
require_manage = require_permission(SETTINGS_MANAGE)


@router.get("/stronghold-jobs-settings")
async def jobs_settings(request: Request, account: Account = Depends(require_manage),
                        stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/admin/jobs-settings")


@router.put("/stronghold-jobs-settings")
async def set_jobs_settings(request: Request, account: Account = Depends(require_manage),
                            stronghold: StrongholdForwarder = Depends(get_stronghold),
                            logs: LogWriter = Depends(get_log_writer)) -> Response:
    answer = await pass_on(request, stronghold, account, "/admin/jobs-settings")
    if answer.status_code < 300:
        await logs.action(account, "settings.jobs", "Changed the JSearch settings")
    return answer


@router.post("/stronghold-jobs-settings/test")
async def test_jobs_settings(request: Request, account: Account = Depends(require_manage),
                             stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/admin/jobs-settings/test")

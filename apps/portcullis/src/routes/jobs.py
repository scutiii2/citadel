"""/api/jobs: the logged-in account's jobs data (resume profile, saved searches, listings),
passed to Stronghold. The per-account purge route stays admin-only."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Request, Response

from src.deps import get_stronghold, require_permission
from src.models import Account
from src.routes.stronghold import pass_on
from src.services.permissions import CHAT_USE
from src.services.stronghold_forwarder import StrongholdForwarder

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

require_chat = require_permission(CHAT_USE)

# Search and job ids: 32 hex, so /jobs/accounts/<uid> stays out of reach.
HEX = r"^[0-9a-f]{32}$"
SearchId = Path(pattern=HEX)
JobId = Path(pattern=HEX)


@router.api_route("/profile", methods=["GET", "PUT"])
async def profile(request: Request, account: Account = Depends(require_chat),
                  stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/jobs/profile")


@router.api_route("/profile", methods=["DELETE"])
async def delete_profile(request: Request, account: Account = Depends(require_chat),
                         stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/jobs/profile")


@router.post("/profile/resume")
async def upload_resume(request: Request, account: Account = Depends(require_chat),
                        stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/jobs/profile/resume")


@router.post("/resume/structure")
async def resume_structure(request: Request, account: Account = Depends(require_chat),
                           stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/jobs/resume/structure")


@router.post("/resume/improve")
async def resume_improve(request: Request, account: Account = Depends(require_chat),
                         stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/jobs/resume/improve")


@router.api_route("/searches", methods=["GET", "POST"])
async def searches(request: Request, account: Account = Depends(require_chat),
                   stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/jobs/searches")


@router.api_route("/searches/{search_id}", methods=["PATCH", "DELETE"])
async def search(request: Request, search_id: str = SearchId, account: Account = Depends(require_chat),
                 stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/jobs/searches/{search_id}")


@router.post("/searches/{search_id}/run")
async def run_search(request: Request, search_id: str = SearchId, account: Account = Depends(require_chat),
                     stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/jobs/searches/{search_id}/run")


@router.get("/listings")
async def listings(request: Request, account: Account = Depends(require_chat),
                   stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/jobs/listings")


@router.post("/listings/seen")
async def mark_seen(request: Request, account: Account = Depends(require_chat),
                    stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/jobs/listings/seen")


@router.patch("/listings/{job_id}")
async def patch_listing(request: Request, job_id: str = JobId, account: Account = Depends(require_chat),
                        stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/jobs/listings/{job_id}")


@router.post("/classify")
async def classify(request: Request, account: Account = Depends(require_chat),
                   stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/jobs/classify")


@router.get("/summary")
async def summary(request: Request, account: Account = Depends(require_chat),
                  stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/jobs/summary")

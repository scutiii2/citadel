"""/jobs: an account's resume profile, saved searches and job listings. Portcullis serves these as /api/jobs after checking chat.use.

/admin/jobs-settings is served as /api/admin/stronghold-jobs-settings (settings.manage). JobsError is answered by a handler in api.py."""

from __future__ import annotations

import base64
import binascii
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError

from src.agents.gateway import Caller
from src.attachments.extraction import ExtractionError, extract_text_async
from src.jobs import ats, vocabulary
from src.jobs.resume_schema import ResumeData
from src.jobs.rules import Employment, JobsError, State
from src.requester import Requester, current_requester

router = APIRouter(prefix="/jobs", tags=["jobs"])
admin_router = APIRouter(prefix="/admin/jobs-settings", tags=["jobs-settings"])

HEX = r"^[0-9a-f]{32}$"
SearchId = Path(pattern=HEX)
JobId = Path(pattern=HEX)

RESUME_MAX_BYTES = 5 * 1024 * 1024


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileIn(Body):
    resume_name: str = Field(default="", max_length=200)
    resume_text: str = Field(default="", max_length=30000)
    skills: list[str] = Field(default=[], max_length=100)


class ResumeIn(Body):
    filename: str = Field(min_length=1, max_length=255)
    data: str = Field(min_length=1, max_length=RESUME_MAX_BYTES * 4 // 3 + 8)


class SearchIn(Body):
    name: str = Field(min_length=1, max_length=80)
    query: str = Field(min_length=1, max_length=200)
    remote: StrictBool | None = None
    types: list[Literal["FULLTIME", "PARTTIME", "CONTRACTOR", "INTERN"]] = Field(default=[], max_length=4)
    interval_hours: Literal[6, 12, 24] = 6
    enabled: StrictBool = True


class SearchPatch(Body):
    updated_at: str
    name: str | None = Field(default=None, min_length=1, max_length=80)
    query: str | None = Field(default=None, min_length=1, max_length=200)
    remote: StrictBool | None = None
    types: list[Literal["FULLTIME", "PARTTIME", "CONTRACTOR", "INTERN"]] | None = None
    interval_hours: Literal[6, 12, 24] | None = None
    enabled: StrictBool | None = None


class ListingPatch(Body):
    updated_at: str
    state: State | None = None
    employment: Employment | None = None


class ResumeStructureIn(Body):
    text: str | None = Field(default=None, max_length=30000)
    filename: str | None = Field(default=None, min_length=1, max_length=255)  # a PDF/DOCX/text file as base64 `data`
    data: str | None = Field(default=None, min_length=1, max_length=RESUME_MAX_BYTES * 4 // 3 + 8)


class ResumeImproveIn(Body):
    resume: dict = Field(...)  # ResumeData shape


def _state(request: Request) -> Any:
    return request.app.state


def _view(doc: dict[str, Any]) -> dict[str, Any]:
    """Answers carry no internal fields."""
    return {k: v for k, v in doc.items() if k not in ("key", "owner")}


async def _file_text(filename: str, data: str, keep_bytes: bool = False) -> Any:
    """Decodes a base64 resume file and extracts its text; answers the text, or (bytes, text) with keep_bytes."""
    try:
        content = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as error:
        raise JobsError(400, "data must be base64") from error
    if len(content) > RESUME_MAX_BYTES:
        raise JobsError(413, "The resume file is larger than 5 MB.")
    try:
        extracted = await extract_text_async(filename, content)
    except ExtractionError as error:
        raise JobsError(422, str(error)) from error
    return (content, extracted) if keep_bytes else extracted


@router.get("/profile")
async def get_profile(request: Request, who: Requester = Depends(current_requester)) -> dict:
    profile = _view(await _state(request).jobs.profile(who.uid))
    if profile.get("resume_text") and not profile.get("ats"):
        profile["ats"] = ats.check(None, None, profile["resume_text"])  # a resume saved before the check existed
    return profile


@router.put("/profile")
async def put_profile(body: ProfileIn, request: Request,
                      who: Requester = Depends(current_requester)) -> dict:
    state = _state(request)
    # Run ATS check on the text
    ats_result = ats.check(None, None, body.resume_text)
    saved = await state.jobs.save_profile(who.uid, body.resume_name, body.resume_text, body.skills,
                                          ats=ats_result)
    return {**_view(saved), "suggested": vocabulary.suggest(saved["resume_text"])}


@router.post("/profile/resume")
async def upload_resume(body: ResumeIn, request: Request, who: Requester = Depends(current_requester)) -> dict:
    """The file arrives as base64 JSON, like attachments: Portcullis forwards JSON bodies only."""
    state = _state(request)
    content, extracted = await _file_text(body.filename, body.data, keep_bytes=True)
    # Run ATS check on the uploaded file
    ats_result = ats.check(body.filename, content, extracted.text)
    current = await state.jobs.profile(who.uid)
    saved = await state.jobs.save_profile(who.uid, body.filename[:200],
                                          extracted.text[:30000], current.get("skills") or [],
                                          ats=ats_result)
    return {**_view(saved), "suggested": vocabulary.suggest(saved["resume_text"])}


@router.delete("/profile", status_code=status.HTTP_204_NO_CONTENT)
async def delete_profile(request: Request, who: Requester = Depends(current_requester)) -> Response:
    await _state(request).jobs.delete_profile(who.uid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/resume/structure")
async def structure_resume(body: ResumeStructureIn, request: Request,
                           who: Requester = Depends(current_requester)) -> dict:
    """Structure raw resume text into structured data via the resume-writer agent."""
    state = _state(request)
    profile = await state.jobs.profile(who.uid)

    text = body.text
    if body.data is not None:
        if not body.filename:
            raise JobsError(422, "filename is required with data")
        text = (await _file_text(body.filename, body.data)).text
        if not text.strip():
            raise JobsError(422, "No text could be read from the file.")
    # Use stored text if nothing was sent
    text = text or profile.get("resume_text", "")
    if not text:
        raise JobsError(422, "No resume text available. Upload a resume file or save text in your profile first.")

    caller = Caller(who.username, who.email, who.uid)
    structured, truncated = await state.jobs_resume_writer.structure(caller, text)
    return {"resume": structured, "truncated": truncated}


@router.post("/resume/improve")
async def improve_resume(body: ResumeImproveIn, request: Request,
                         who: Requester = Depends(current_requester)) -> dict:
    """Improve resume wording via the resume-improver agent."""
    try:
        resume = ResumeData.model_validate(body.resume).model_dump(exclude_none=True)
    except ValidationError as error:
        raise JobsError(422, "The resume data is not valid.") from error
    caller = Caller(who.username, who.email, who.uid)
    changes = await request.app.state.jobs_resume_improver.improve(caller, resume)
    return {"changes": changes}


@router.get("/searches")
async def list_searches(request: Request, who: Requester = Depends(current_requester)) -> list[dict]:
    return [_view(doc) for doc in await _state(request).jobs.searches(who.uid)]


@router.post("/searches", status_code=status.HTTP_201_CREATED)
async def add_search(body: SearchIn, request: Request,
                     who: Requester = Depends(current_requester)) -> dict:
    return _view(await _state(request).jobs.add_search(who.uid, body.model_dump()))


@router.patch("/searches/{search_id}")
async def patch_search(body: SearchPatch, request: Request, search_id: str = SearchId,
                       who: Requester = Depends(current_requester)) -> dict:
    changes = body.model_dump(exclude_unset=True, exclude={"updated_at"})
    return _view(await _state(request).jobs.patch_search(who.uid, search_id, changes, body.updated_at))


@router.delete("/searches/{search_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_search(request: Request, search_id: str = SearchId,
                        who: Requester = Depends(current_requester)) -> Response:
    await _state(request).jobs.delete_search(who.uid, search_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/searches/{search_id}/run")
async def run_search(request: Request, search_id: str = SearchId,
                     who: Requester = Depends(current_requester)) -> dict:
    new = await _state(request).jobs_service.run_search(who.uid, search_id)
    return {"new": new}


@router.get("/listings")
async def list_listings(request: Request, who: Requester = Depends(current_requester),
                        state: State | None = None,
                        employment: Employment | None = None,
                        search: Annotated[str | None, Query(pattern=HEX)] = None,
                        min_match: int | None = Query(default=None, ge=0, le=100),
                        q: str | None = None,
                        sort: Literal["match", "posted", "seen"] = "match") -> list[dict]:
    return [_view(doc) for doc in await _state(request).jobs.listings(
        who.uid, state=state, employment=employment, search=search,
        min_match=min_match, q=q, sort=sort)]


@router.patch("/listings/{job_id}")
async def patch_listing(body: ListingPatch, request: Request, job_id: str = JobId,
                        who: Requester = Depends(current_requester)) -> dict:
    changes = body.model_dump(exclude_unset=True, exclude={"updated_at"})
    return _view(await _state(request).jobs.patch_listing(who.uid, job_id, changes, body.updated_at))


@router.post("/listings/seen")
async def mark_seen(request: Request, who: Requester = Depends(current_requester)) -> dict:
    return {"marked": await _state(request).jobs.mark_all_seen(who.uid)}


@router.post("/classify")
async def classify_unknown(request: Request, who: Requester = Depends(current_requester)) -> dict:
    """Labels up to 20 unknown jobs through Triage with the requester's identity; answers the counts."""
    state = _state(request)
    jobs = await state.jobs.unknown(who.uid, limit=20)
    classified, failed = 0, 0
    for job in jobs:
        try:
            label = await state.jobs_classifier.label(
                Caller(who.username, who.email, who.uid), job)
        except Exception:
            failed += 1
            continue
        if label:
            await state.jobs.set_employment(who.uid, job["id"], label)
            classified += 1
        else:
            failed += 1
    return {"classified": classified, "remaining": max(0, len(jobs) - classified)}


@router.get("/summary")
async def summary(request: Request, who: Requester = Depends(current_requester)) -> dict:
    state = _state(request)
    base = await state.jobs.summary(who.uid)
    return {**base, "used": state.jobs_budget.used(), "limit": state.jobs_budget.limit()}


@router.delete("/accounts/{uid}", status_code=status.HTTP_204_NO_CONTENT)
async def purge_account(uid: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")], request: Request) -> Response:
    """A deleted account's profile, searches and listings. Portcullis calls it when it deletes an account."""
    await _state(request).jobs.purge(uid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- admin routes ----------------------------------------------------------

class KeyIn(Body):
    key: str | None = Field(default=None, max_length=500)
    limit: StrictInt | None = Field(default=None, ge=0)


@admin_router.get("")
async def jobs_settings(request: Request) -> dict:
    state = _state(request)
    return {"key_set": state.jobs_key.is_set(), "limit": state.jobs_budget.limit(),
            "used": state.jobs_budget.used()}


@admin_router.put("")
async def set_jobs_settings(body: KeyIn, request: Request) -> dict:
    state = _state(request)
    if body.key is not None:
        state.jobs_key.set(body.key.strip())
    if body.limit is not None:
        state.jobs_budget.set_limit(body.limit)
    return {"key_set": state.jobs_key.is_set(), "limit": state.jobs_budget.limit(),
            "used": state.jobs_budget.used()}


@admin_router.post("/test")
async def test_key(request: Request) -> dict:
    """One JSearch search for `developer`; the answer never contains the key."""
    state = _state(request)
    if not state.jobs_key.is_set():
        return {"ok": False, "message": "No JSearch key is saved."}
    try:
        rows = await state.jobs_client.search("developer", remote=None, types=[])
    except Exception as error:
        return {"ok": False, "message": str(error) or "JSearch could not be reached."}
    return {"ok": True, "count": len(rows)}

"""/api/places: the logged-in account's places, passed to Stronghold."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query, Request, Response

from src.deps import get_stronghold, require_permission
from src.models import Account
from src.routes.stronghold import pass_on
from src.services.permissions import CHAT_USE
from src.services.stronghold_forwarder import StrongholdForwarder

router = APIRouter(prefix="/api/places", tags=["places"])

require_chat = require_permission(CHAT_USE)

# Place, visit, comment and photo ids: 32 hex, so /places/accounts/<uid> stays out of reach.
HEX = r"^[0-9a-f]{32}$"
PlaceId = Path(pattern=HEX)
CommentId = Path(pattern=HEX)
PhotoId = Path(pattern=HEX)


@router.api_route("", methods=["GET", "POST"])
async def places(request: Request, account: Account = Depends(require_chat),
                 stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/places")


@router.get("/search")
async def search(request: Request, q: str = Query(min_length=2, max_length=200),
                 account: Account = Depends(require_chat),
                 stronghold: StrongholdForwarder = Depends(get_stronghold)):
    return await pass_on(request, stronghold, account, "/places/search")


@router.get("/nearby")
async def nearby(request: Request, lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
                 account: Account = Depends(require_chat),
                 stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/places/nearby")


@router.get("/reverse")
async def reverse(request: Request, lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180),
                  account: Account = Depends(require_chat),
                  stronghold: StrongholdForwarder = Depends(get_stronghold)):
    return await pass_on(request, stronghold, account, "/places/reverse")


@router.get("/{place_id}")
async def get_place(request: Request, place_id: str = PlaceId, account: Account = Depends(require_chat),
                    stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}")


@router.patch("/{place_id}")
async def patch_place(request: Request, place_id: str = PlaceId, account: Account = Depends(require_chat),
                      stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}")


@router.delete("/{place_id}")
async def delete_place(request: Request, place_id: str = PlaceId, account: Account = Depends(require_chat),
                       stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}")


@router.post("/{place_id}/visits")
async def add_visit(request: Request, place_id: str = PlaceId, account: Account = Depends(require_chat),
                    stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}/visits")


@router.delete("/{place_id}/visits/{visit_id}")
async def remove_visit(request: Request, place_id: str = PlaceId, visit_id: str = Path(pattern=HEX),
                       account: Account = Depends(require_chat),
                       stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}/visits/{visit_id}")


@router.get("/{place_id}/comments")
async def list_comments(request: Request, place_id: str = PlaceId, account: Account = Depends(require_chat),
                        stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}/comments")


@router.post("/{place_id}/comments")
async def add_comment(request: Request, place_id: str = PlaceId, account: Account = Depends(require_chat),
                      stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}/comments")


@router.patch("/{place_id}/comments/{comment_id}")
async def edit_comment(request: Request, place_id: str = PlaceId, comment_id: str = CommentId,
                       account: Account = Depends(require_chat),
                       stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}/comments/{comment_id}")


@router.delete("/{place_id}/comments/{comment_id}")
async def delete_comment(request: Request, place_id: str = PlaceId, comment_id: str = CommentId,
                         account: Account = Depends(require_chat),
                         stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}/comments/{comment_id}")


@router.post("/{place_id}/comments/{comment_id}/photos")
async def add_photo(request: Request, place_id: str = PlaceId, comment_id: str = CommentId,
                    account: Account = Depends(require_chat),
                    stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}/comments/{comment_id}/photos")


@router.get("/{place_id}/comments/{comment_id}/photos/{photo_id}")
async def get_photo(request: Request, place_id: str = PlaceId, comment_id: str = CommentId, photo_id: str = PhotoId,
                    account: Account = Depends(require_chat),
                    stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    response = await pass_on(request, stronghold, account, f"/places/{place_id}/comments/{comment_id}/photos/{photo_id}")
    # as_response drops upstream headers.
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, max-age=86400" if response.status_code == 200 else "no-store"
    return response


@router.delete("/{place_id}/comments/{comment_id}/photos/{photo_id}")
async def delete_photo(request: Request, place_id: str = PlaceId, comment_id: str = CommentId, photo_id: str = PhotoId,
                       account: Account = Depends(require_chat),
                       stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/places/{place_id}/comments/{comment_id}/photos/{photo_id}")

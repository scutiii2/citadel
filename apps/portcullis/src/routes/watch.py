"""/api/watch: the logged-in account's watch history (movies and series), passed to Stronghold.
Public routes at /api/shared-watch for share links."""

from __future__ import annotations

import html
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response, status
from fastapi.responses import HTMLResponse

from src.deps import get_share_limiter, get_stronghold, require_permission
from src.models import Account
from src.routes.stronghold import as_response, pass_on
from src.services.permissions import CHAT_USE
from src.routes.shares import _PAGE_CSP
from src.services.public_rate_limiter import PublicReadLimiter
from src.security import client_ip
from src.services.stronghold_forwarder import StrongholdForwarder

router = APIRouter(prefix="/api/watch", tags=["watch"])
public_router = APIRouter(prefix="/api/shared-watch", tags=["watch"])
page_router = APIRouter(tags=["watch"])

require_chat = require_permission(CHAT_USE)

# Title, log row and share ids: 32 hex, so /watch/accounts/<uid> stays out of reach.
HEX = r"^[0-9a-f]{32}$"
TitleId = Path(pattern=HEX)
ShareId = Path(pattern=HEX)

# Season 0 holds specials.
Season = Path(ge=0, le=200)
Episode = Path(ge=1, le=5000)

# Token pattern: 40-64 alphanumeric with underscore and dash
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{40,64}$")


@router.api_route("/titles", methods=["GET", "POST"])
async def titles(request: Request, account: Account = Depends(require_chat),
                 stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/watch/titles")


@router.get("/titles/{title_id}/seasons")
async def seasons(request: Request, title_id: str = TitleId, account: Account = Depends(require_chat),
                  stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/titles/{title_id}/seasons")


@router.get("/titles/{title_id}/seasons/{season}")
async def season_episodes(request: Request, title_id: str = TitleId, season: int = Season,
                          account: Account = Depends(require_chat),
                          stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/titles/{title_id}/seasons/{season}")


@router.get("/titles/{title_id}")
async def get_title(request: Request, title_id: str = TitleId, account: Account = Depends(require_chat),
                    stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/titles/{title_id}")


@router.patch("/titles/{title_id}")
async def patch_title(request: Request, title_id: str = TitleId, account: Account = Depends(require_chat),
                      stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/titles/{title_id}")


@router.put("/titles/{title_id}/episodes/{season}/{episode}")
async def update_episode(request: Request, title_id: str = TitleId, season: int = Season, episode: int = Episode,
                         account: Account = Depends(require_chat),
                         stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/titles/{title_id}/episodes/{season}/{episode}")


@router.delete("/titles/{title_id}/episodes/{season}/{episode}")
async def delete_episode(request: Request, title_id: str = TitleId, season: int = Season, episode: int = Episode,
                         account: Account = Depends(require_chat),
                         stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/titles/{title_id}/episodes/{season}/{episode}")


@router.post("/titles/{title_id}/log")
async def add_log(request: Request, title_id: str = TitleId, account: Account = Depends(require_chat),
                  stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/titles/{title_id}/log")


@router.delete("/titles/{title_id}/log/{row}")
async def remove_log(request: Request, title_id: str = TitleId, row: str = Path(pattern=HEX),
                     account: Account = Depends(require_chat),
                     stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/titles/{title_id}/log/{row}")


@router.delete("/titles/{title_id}")
async def delete_title(request: Request, title_id: str = TitleId, account: Account = Depends(require_chat),
                       stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/titles/{title_id}")


@router.get("/search")
async def search(request: Request, account: Account = Depends(require_chat),
                 stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/watch/search")


@router.get("/recommendations")
async def recommendations(request: Request, account: Account = Depends(require_chat),
                          stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/watch/recommendations")


@router.get("/recommendations/more")
async def more_recommendations(request: Request, account: Account = Depends(require_chat),
                               stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/watch/recommendations/more")


@router.get("/catalog/series/{catalog_id}/latest-season")
async def latest_season(request: Request, catalog_id: int = Path(ge=1), account: Account = Depends(require_chat),
                        stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/catalog/series/{catalog_id}/latest-season")


@router.api_route("/playlists", methods=["GET", "POST"])
async def playlists(request: Request, account: Account = Depends(require_chat),
                    stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/watch/playlists")


@router.put("/playlists/{playlist_id}/titles/{title_id}")
async def set_playlist_title(request: Request, playlist_id: str = Path(pattern=HEX), title_id: str = TitleId,
                             account: Account = Depends(require_chat),
                             stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/playlists/{playlist_id}/titles/{title_id}")


@router.delete("/playlists/{playlist_id}")
async def delete_playlist(request: Request, playlist_id: str = Path(pattern=HEX), account: Account = Depends(require_chat),
                          stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/playlists/{playlist_id}")


@router.post("/recommendations/hide")
async def hide_recommendation(request: Request, account: Account = Depends(require_chat),
                              stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/watch/recommendations/hide")


@router.get("/stats")
async def stats(request: Request, account: Account = Depends(require_chat),
                stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/watch/stats")


@router.api_route("/shares", methods=["GET", "POST"])
async def shares(request: Request, account: Account = Depends(require_chat),
                 stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, "/watch/shares")


@router.api_route("/shares/{share_id}", methods=["GET", "DELETE"])
async def share(request: Request, share_id: str = ShareId, account: Account = Depends(require_chat),
                stronghold: StrongholdForwarder = Depends(get_stronghold)) -> Response:
    return await pass_on(request, stronghold, account, f"/watch/shares/{share_id}")


# --- PUBLIC SHARE READ ------------------------------------------------------------


async def _read(token: str, request: Request, stronghold: StrongholdForwarder, limiter: PublicReadLimiter) -> Response:
    """A shared watch list from a token, or 429/404."""
    wait = limiter.retry_after(client_ip(request))
    if wait is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests - wait a moment", headers={"Retry-After": str(wait)}
        )
    if not _TOKEN_PATTERN.fullmatch(token):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Shared list not found")
    answer = await stronghold.forward("GET", f"/watch/shares/public/{token}", None)
    if answer.status != 200:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Shared list not found")
    return answer


@public_router.get("/{token}")
async def read_shared_watch(token: str, request: Request,
                            stronghold: StrongholdForwarder = Depends(get_stronghold),
                            limiter: PublicReadLimiter = Depends(get_share_limiter)) -> Response:
    """No login required. A shared watch list behind a token."""
    response = as_response(await _read(token, request, stronghold, limiter))
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


# --- THE PAGE A SHARE LINK OPENS -----------------------------------------------
# Plain HTML, escaped, no script and no posters, under the same policy as a shared chat.

_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>{title}</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ font: 16px/1.5 system-ui, sans-serif; margin: 0 auto; max-width: 46rem; padding: 1.5rem 1rem 3rem; }}
h1 {{ font-size: 1.3rem; margin: 0 0 .25rem; }}
.meta {{ opacity: .65; font-size: .85rem; }}
.card {{ margin: 0 0 1rem; padding: .75rem 1rem; border-radius: .75rem; border: 1px solid #8884; overflow-wrap: anywhere; }}
.review {{ white-space: pre-wrap; margin: .5rem 0 0; }}
</style></head><body>
<h1>{title}</h1>
<p class="meta">A shared watch list, read only.</p>
{cards}
</body></html>"""


def _card(row: dict) -> str:
    year = f" ({row['year']})" if row.get("year") else ""
    facts = [row.get("status") or ""]
    if row.get("rating") is not None:
        facts.append(f"{row['rating'] / 2:g} of 5 stars")
    review = f'<p class="review">{html.escape(row["review"])}</p>' if row.get("review") else ""
    return (f'<div class="card"><strong>{html.escape(str(row.get("name") or "") + year)}</strong>'
            f'<div class="meta">{html.escape(" · ".join(filter(None, facts)))}</div>{review}</div>')


@page_router.get("/shared-watch/{token}", response_class=HTMLResponse)
async def shared_watch_page(token: str, request: Request,
                            stronghold: StrongholdForwarder = Depends(get_stronghold),
                            limiter: PublicReadLimiter = Depends(get_share_limiter)) -> HTMLResponse:
    data = json.loads((await _read(token, request, stronghold, limiter)).body)
    cards = "\n".join(map(_card, data.get("rows", []))) or "<p>No titles in this list.</p>"
    page = _PAGE.format(title=html.escape(data.get("title") or "Shared watch list"), cards=cards)
    return HTMLResponse(page, headers={
        "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Content-Security-Policy": _PAGE_CSP})

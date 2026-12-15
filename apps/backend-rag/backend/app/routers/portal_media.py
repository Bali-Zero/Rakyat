"""Portal Media Router — authenticated short-lived presigned explainers."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend.app.routers.portal import get_current_client
from backend.app.utils.logging_utils import get_logger
from backend.services.portal.portal_media_service import (
    PortalMediaNotFoundError,
    PortalMediaUnavailableError,
    list_portal_video_guides,
    presign_portal_video,
)

logger = get_logger(__name__)

router = APIRouter(prefix="/api/portal/media", tags=["portal-media"])


@router.get("/guides")
async def get_portal_video_guides(
    response: Response,
    category: str | None = Query(
        default=None,
        pattern="^(onboarding|documents|visa|company|compliance|tax|billing|property|support)$",
    ),
    _client: dict = Depends(get_current_client),
) -> dict[str, Any]:
    """List allowlisted milestone explainer guides for authenticated portal clients."""
    guides = list_portal_video_guides(category=category)
    response.headers["Cache-Control"] = "private, max-age=300"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return {
        "success": True,
        "data": {
            "items": guides,
            "total": len(guides),
        },
    }


@router.get("/guides/{video_id}/play")
async def play_portal_video_guide(
    video_id: str,
    response: Response,
    _client: dict = Depends(get_current_client),
) -> dict[str, Any]:
    """Mint short-lived SigV4 URLs for a single private portal explainer video."""
    try:
        signed = presign_portal_video(video_id)
    except PortalMediaNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Video guide not found") from exc
    except PortalMediaUnavailableError as exc:
        logger.warning("Portal media signing unavailable: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Portal video guides are temporarily unavailable",
        ) from exc

    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return {"success": True, "data": signed}

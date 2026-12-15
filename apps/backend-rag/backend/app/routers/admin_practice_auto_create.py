"""
Admin Auto-Practice Creation Router

POST /api/admin/practice/auto-create

Triggers auto-creation of KITAS extension practices for visas expiring in 0 to 60 days.
OFF by default (Q38): unless PRACTICE_AUTO_CREATE_ENABLED is explicitly truthy
("1", "true", "yes", "on", read at each run), nothing is created and the route
answers 200 with every counter at 0 and enabled=false.
Access: Requires X-API-Key (== NUZANTARA_API_KEY) or X-Debug-Key (== ADMIN_API_KEY).
"""

import hmac
import os

import asyncpg
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from backend.app.core.config import settings
from backend.app.dependencies import get_database_pool
from backend.app.utils.logging_utils import get_logger
from backend.jobs.auto_practice_creator import (
    practice_auto_create_enabled,
    run_auto_practice_creator,
)

logger = get_logger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin-practice"])


def verify_api_key(
    x_api_key: str | None = Header(default=None, alias="x-api-key", convert_underscores=False),
    x_debug_key: str | None = Header(default=None, alias="x-debug-key", convert_underscores=False),
) -> bool:
    """Verify via X-API-Key or X-Debug-Key."""
    if x_api_key and hmac.compare_digest(x_api_key, os.environ.get("NUZANTARA_API_KEY", "")):
        return True
    if settings.admin_api_key and x_debug_key == settings.admin_api_key:
        return True
    raise HTTPException(status_code=401, detail="Invalid API key")


def pool_when_enabled(request: Request) -> asyncpg.Pool | None:
    """The database pool, or None while the job is off: off answers 200 without one."""
    return get_database_pool(request) if practice_auto_create_enabled() else None


@router.post("/practice/auto-create")
async def trigger_auto_practice_creation(
    _: bool = Depends(verify_api_key),
    db_pool=Depends(pool_when_enabled),
):
    """Trigger KITAS extension practice creation when PRACTICE_AUTO_CREATE_ENABLED is truthy.

    Off by default (Q38): answers 200 with zeroed stats and enabled=false without
    touching the database, also when no database pool exists. When on, answers 200
    with enabled=true, 500 with the full stats if any creation errored, or 503
    without a pool.
    """
    logger.info("admin_auto_practice_creation_triggered")
    stats = await run_auto_practice_creator(db_pool)
    if stats["errors"] > 0:
        return JSONResponse(status_code=500, content=stats)
    return stats

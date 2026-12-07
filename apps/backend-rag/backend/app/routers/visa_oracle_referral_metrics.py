"""Receive allowlisted referral actions without recording answers or transport identifiers."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, model_validator

from backend.app.dependencies import get_optional_database_pool
from backend.app.routers.visa_oracle_evaluate import StrictEvaluateJsonRoute
from backend.middleware.visa_oracle_privacy import VISA_ORACLE_REFERRAL_PATH
from backend.services.visa_engine.idempotency import hash_idempotency_key

logger = logging.getLogger(__name__)


class ReferralEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: Literal["displayed", "channel_corrected", "supported", "whatsapp_opened"]
    reason: Literal["filing_channel", "activity_boundary", "human_review", "other_no_path"]
    referral_key: UUID
    outcome_key: UUID | None = None

    @model_validator(mode="after")
    def check_outcome(self) -> ReferralEvent:
        if self.event == "supported":
            if self.outcome_key is None or self.outcome_key == self.referral_key:
                raise ValueError("a subsequent evaluation is required")
        elif "outcome_key" in self.model_fields_set:
            raise ValueError("only a supported event takes an outcome key")
        return self


class ReferralRoute(StrictEvaluateJsonRoute):
    """Reuse the public evaluation endpoint's bounded, strict JSON parser."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        downstream = super().get_route_handler()

        async def handler(request: Request) -> Response:
            if (
                os.environ.get("VISA_ORACLE_REFERRAL_METRICS_ENABLED") != "true"
                or request.url.query
            ):
                return Response(status_code=204)
            try:
                return await downstream(request)
            except HTTPException as exc:
                if exc.status_code not in (400, 413, 415, 422):
                    raise
                return Response(status_code=204)

        return handler


router = APIRouter(tags=["visa"], route_class=ReferralRoute)


@router.post(VISA_ORACLE_REFERRAL_PATH, status_code=204, response_class=Response)
async def referral_event(
    body: ReferralEvent, pool: asyncpg.Pool | None = Depends(get_optional_database_pool)
) -> Response:
    if pool is not None:
        try:
            # Bound pool acquisition as well as execution under peak traffic.
            async with asyncio.timeout(3):
                await pool.fetchval(
                    "SELECT public.record_visa_referral_metric($1, $2, $3, $4)",
                    hash_idempotency_key(str(body.referral_key)),
                    hash_idempotency_key(str(body.outcome_key)) if body.outcome_key else None,
                    body.event,
                    body.reason,
                    timeout=3,
                )
            return Response(status_code=204)
        except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError):
            logger.warning("Visa Oracle referral counters unavailable")
    return Response(status_code=503, headers={"Retry-After": "5", "Cache-Control": "no-store"})

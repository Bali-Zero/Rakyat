"""Channel health endpoint for Cell-side heartbeat bridge.

Sprint 1.B (2026-05-02) — exposes per-channel health for Cell's
channel_sensor to poll. Cell on Pro then writes sidecar files to
~/.organism/last_seen/channel.{name}.json which genome_aggregator_sensor
consumes.

Spec: docs/superpowers/specs/2026-05-01-post-agentic-injection-design.md §3.3.5

Status thresholds (mirror of ChannelSensor):
- ok:        queue_depth <= 20
- degraded:  21 <= queue_depth <= 100
- fail:      queue_depth > 100

WhatsApp also requires a fresh broker heartbeat and a working reply path.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from backend.app.dependencies import get_optional_database_pool

router = APIRouter(prefix="/api/channels", tags=["channels", "health"])

KNOWN_CHANNELS: frozenset[str] = frozenset({"whatsapp", "telegram", "instagram", "web"})

_OK_CEILING = 20
_DEGRADED_CEILING = 100

# A stopped broker leaves the breaker closed. Check its independent poll time
# even on quiet days. Keep the public response free of per-thread details.
_WHATSAPP_REPLIES_OK = """
    SELECT EXISTS (
        SELECT 1 FROM wa_broker_gauge
        WHERE id = 1 AND breaker_state = 'closed' AND consecutive_failures < 3
          AND broker_last_seen_at BETWEEN NOW() - INTERVAL '90 seconds' AND NOW()
    ) AND NOT EXISTS (
        SELECT 1 FROM wa_outbox
        WHERE needs_generation AND status IN ('pending', 'claimed', 'generating')
          AND created_at <= NOW() - INTERVAL '3 minutes'
    ) AND NOT EXISTS (
        SELECT 1 FROM wa_outbox o
        JOIN meta_inbox_messages m ON m.id = o.message_id
        WHERE o.needs_generation AND o.created_at >= NOW() - INTERVAL '15 minutes'
          AND (o.status = 'failed' OR m.status = 'failed')
          AND COALESCE(o.generation_fall_off_reason, '') NOT IN (
              'aborted_human_takeover', 'aborted_human_takeover_pre_send',
              'stand_down_drift', 'superseded_by_coalescing'
          )
          AND COALESCE(m.error, '') NOT IN (
              'aborted_human_takeover', 'aborted_human_takeover_pre_send',
              'aborted_human_takeover_codex_drift', 'superseded_by_coalescing'
          )
    )
"""


def _classify(queue_depth: int) -> str:
    if queue_depth <= _OK_CEILING:
        return "ok"
    if queue_depth <= _DEGRADED_CEILING:
        return "degraded"
    return "fail"


@router.get("/{name}/health")
async def channel_health(
    name: str,
    db_pool: Any = Depends(get_optional_database_pool),
    quote_check: bool = False,
) -> dict[str, Any]:
    """Return current health for a known channel name.

    Args:
        name: one of whatsapp/telegram/instagram/web.

    Returns:
        {status, ts, channel, queue_depth, last_event_seen_at, metadata}.

    Raises:
        404: if name not in KNOWN_CHANNELS.
    """
    if name not in KNOWN_CHANNELS:
        raise HTTPException(status_code=404, detail=f"unknown channel: {name}")

    queue_depth = 0
    last_event_seen_at: float | None = None
    replies_ok = name != "whatsapp"

    if db_pool is not None:
        async with db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT
                    COUNT(*) FILTER (WHERE processed_at IS NULL) AS pending,
                    EXTRACT(EPOCH FROM MAX(received_at)) AS last_ts
                FROM inbound_webhooks
                WHERE channel = $1 AND received_at >= NOW() - INTERVAL '60 minutes'
                """,
                name,
            )
            if row is not None:
                queue_depth = int(row["pending"] or 0)
                last_event_seen_at = float(row["last_ts"]) if row["last_ts"] is not None else None
                if name == "whatsapp":
                    try:
                        replies_ok = await conn.fetchval(_WHATSAPP_REPLIES_OK, timeout=2) is True
                    except (TimeoutError, OSError):
                        replies_ok = False

    metadata: dict[str, Any] = {
        "thresholds": {"ok": _OK_CEILING, "degraded": _DEGRADED_CEILING},
        "window_minutes": 60,
    }
    if name == "whatsapp" and quote_check:
        from backend.services.integrations.wa_price_evidence import (
            quote_self_check,
            requirement_self_check,
        )

        metadata["quote_check"] = quote_self_check()
        metadata["requirement_check"] = requirement_self_check()

    return {
        "status": _classify(queue_depth) if replies_ok else "fail",
        "ts": time.time(),
        "channel": name,
        "queue_depth": queue_depth,
        "last_event_seen_at": last_event_seen_at,
        "metadata": metadata,
    }

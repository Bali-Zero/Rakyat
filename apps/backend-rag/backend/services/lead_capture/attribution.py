"""Optional first-party attribution. A browser session is never an identity."""

import asyncio
import hashlib
import json
import logging
import re
from typing import Any
from uuid import UUID

import asyncpg
from fastapi import Request

from backend.services.common.background import spawn

logger = logging.getLogger(__name__)
_SESSION = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


def _session(request: Request) -> str | None:
    value = request.cookies.get("bz_session")
    return value if isinstance(value, str) and _SESSION.fullmatch(value) else None


def handoff_context(request: Request, context: dict[str, Any]) -> dict[str, Any]:
    """Keep the anonymous join key out of the WhatsApp URL and inside the size cap."""
    clean = context.copy()
    clean.pop("funnel_session_sha256", None)
    sid = _session(request)
    if sid:
        clean["funnel_session_sha256"] = hashlib.sha256(sid.encode()).hexdigest()
        if len(json.dumps(clean)) > 8192:
            clean.pop("funnel_session_sha256")
    return clean


async def claim_session(pool: asyncpg.Pool, sid: str, client: str) -> dict[str, bool]:
    """Serialize writers on the session and commit the link and event together."""
    if re.fullmatch(r"[1-9][0-9]{0,9}", client):
        crm_id = int(client)
        if crm_id > 2147483647:
            return {"ok": False}
        crm_uuid = None
    else:
        crm_id = None
        try:
            crm_uuid = UUID(client)
        except ValueError:
            return {"ok": False}

    async with pool.acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            """
            SELECT c.uuid AS target,
                   -- A visit is deleted at 90 days and a returning browser opens a new
                   -- one with the same id. Its earlier link still counts, once.
                   COALESCE(s.converted_to_client_id, (
                       SELECT a.client_id FROM funnel_attributions a
                        WHERE a.session_id = s.session_id LIMIT 1
                   )) AS converted_to_client_id
              FROM funnel_sessions s
              JOIN clients c ON (c.id = $2::integer OR c.uuid = $3::uuid)
             WHERE s.session_id = $1 AND s.expires_at > now()
               AND c.deleted_at IS NULL AND c.uuid IS NOT NULL
               -- Older journeys stored the last funnel only. Do not invent
               -- their entry channel when they were touched more than once.
               AND (s.step_state ? 'first_funnel' OR s.first_touched_at = s.last_touched_at)
             FOR UPDATE OF s
            """,
            sid,
            crm_id,
            crm_uuid,
        )
        if not row:
            return {"ok": False}
        if row["converted_to_client_id"] is not None:
            if row["converted_to_client_id"] == row["target"]:
                return {"ok": True, "already_linked": True}
            return {"ok": False}

        await conn.execute(
            """
            WITH claimed AS (
                UPDATE funnel_sessions
                   SET converted_to_client_id = $2
                 WHERE session_id = $1
             RETURNING session_id, converted_to_client_id, first_touched_at,
                       COALESCE((step_state->>'first_funnel')::funnel_type_enum, funnel) AS entry
            )
            INSERT INTO funnel_attributions (session_id, client_id, first_funnel, first_touch_at)
            SELECT session_id, converted_to_client_id, entry, first_touched_at FROM claimed
            """,
            sid,
            row["target"],
        )
        return {"ok": True, "already_linked": False}


async def purge_old_sessions(pool: asyncpg.Pool, *, limit: int = 500) -> int:
    """Delete at most `limit` visits at the end of their 90 days (`expires_at`, set at the first touch).

    A day early: the privacy pages promise 90 days at the latest and a turn may be late.
    The link with a client, when there is one, stays in `funnel_attributions`.
    """
    result = await pool.execute(
        """
        DELETE FROM funnel_sessions
         WHERE session_id IN (
               SELECT session_id FROM funnel_sessions
                WHERE expires_at < NOW() + INTERVAL '1 day'
                LIMIT $1
         )
        """,
        limit,
    )
    return int(result.split()[-1])


async def _record(pool: asyncpg.Pool, sid: str, client: str) -> None:
    try:
        async with asyncio.timeout(3):
            await claim_session(pool, sid, client)
    except Exception:
        # No error details here. Database diagnostics may include row data.
        logger.warning("Optional sign-in attribution unavailable")


def record_signin(request: Request, claims: dict[str, Any], pool: asyncpg.Pool) -> None:
    """Called only after successful portal authentication with the issued claims."""
    if claims.get("role") != "client" or not claims.get("client_id"):
        return
    sid = _session(request)
    if sid:
        spawn(_record(pool, sid, str(claims["client_id"])), name="portal-attribution")

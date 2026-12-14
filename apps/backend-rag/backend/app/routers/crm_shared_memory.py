"""
ZANTARA CRM - Shared Memory Router
Team-wide memory access for AI and team members
Enables queries like "clients with upcoming renewals", "active practices for John Smith", etc.

Refactored: Migrated to asyncpg with connection pooling (2025-12-07)
"""

from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Path, Query

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps.crm_access import get_crm_user_filter
from backend.app.utils.error_handlers import handle_database_error
from backend.app.utils.logging_utils import get_logger
from backend.core.cache import cached

logger = get_logger(__name__)

router = APIRouter(prefix="/api/crm/shared-memory", tags=["crm-shared-memory"])

# Constants
MAX_LIMIT = 100
DEFAULT_LIMIT = 20
CACHE_TTL_STATS_SECONDS = 300  # 5 minutes
CACHE_TTL_RENEWALS_SECONDS = 600  # 10 minutes
DEFAULT_RENEWAL_LOOKAHEAD_DAYS = 90
MAX_RENEWAL_LOOKAHEAD_DAYS = 365
DEFAULT_EXPIRY_WARNING_DAYS = 90  # Days before expiry to show in renewal queries
DEFAULT_RECENT_DAYS = 7  # Default days for "recent" queries
MAX_RECENT_DAYS = 30  # Maximum days for "recent" queries
RENEWALS_DASHBOARD_DAYS = 30  # Days for dashboard renewals overview


async def _get_practice_codes(conn: asyncpg.Connection) -> list[str]:
    """
    Get practice type codes from database

    Args:
        conn: Database connection

    Returns:
        List of practice type codes (e.g., ['KITAS', 'KITAP', 'PT_PMA'])
    """
    try:
        rows = await conn.fetch("SELECT code FROM practice_types WHERE active = true")
        return [row["code"] for row in rows]
    except Exception as exc:
        # If table doesn't exist or query fails, return empty list.
        # UU PDP audit: log so stale CRM memory reads are traceable.
        logger.warning(
            "crm_shared_memory.practice_codes_query_failed",
            extra={"error_type": type(exc).__name__, "error": str(exc)[:200]},
        )
        return []


# ================================================
# ENDPOINTS
# ================================================


@router.get("/search")
async def search_shared_memory(
    q: str = Query(..., description="Natural language query"),
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """
    Natural language search across CRM data

    Examples:
    - "clients with KITAS expiring soon"
    - "active practices for John Smith"
    - "recent interactions with antonello@balizero.com"
    - "urgent practices"
    - "PT PMA practices in progress"

    Returns relevant results from clients, practices, and interactions
    """
    assigned_filter: list[str] | None = get_crm_user_filter(current_user)
    try:
        async with db_pool.acquire() as conn:
            query_lower = q.lower()
            results = {
                "query": q,
                "clients": [],
                "practices": [],
                "interactions": [],
                "interpretation": [],
            }

            # Detect intent and search accordingly

            # 1. Renewal/Expiry queries
            if any(word in query_lower for word in ["expir", "renewal", "renew", "scaden"]):
                results["interpretation"].append("Detected: Renewal/Expiry query")

                base_sql = """
                    SELECT
                        c.full_name as client_name,
                        c.email,
                        c.phone,
                        pt.name as practice_type,
                        pt.code as practice_code,
                        p.expiry_date,
                        p.expiry_date - CURRENT_DATE as days_until_expiry,
                        p.assigned_to,
                        p.id as practice_id
                    FROM practices p
                    JOIN clients c ON p.client_id = c.id
                    JOIN practice_types pt ON p.practice_type_id = pt.id
                    WHERE p.expiry_date IS NOT NULL
                    AND p.expiry_date > CURRENT_DATE
                    AND p.expiry_date <= CURRENT_DATE + INTERVAL '1 day' * $2
                    AND p.status = 'completed'
                """
                params: list = [limit, DEFAULT_EXPIRY_WARNING_DAYS]
                if assigned_filter is not None:
                    base_sql += " AND LOWER(c.assigned_to) = ANY($3::text[])"
                    params.append(assigned_filter)
                base_sql += " ORDER BY p.expiry_date ASC LIMIT $1"
                rows = await conn.fetch(base_sql, *params)

                results["practices"] = [dict(row) for row in rows]

            # 2. Client name search
            if not results["practices"]:  # If not a renewal query, try client search
                # Extract potential names (words that are capitalized)
                words = q.split()
                name_parts = [w for w in words if w[0].isupper() and len(w) > 2]

                if name_parts:
                    results["interpretation"].append(
                        f"Detected: Client search for '{' '.join(name_parts)}'",
                    )

                    search_pattern = f"%{' '.join(name_parts)}%"

                    # Search clients — RBAC: non-admins see only assigned clients
                    client_sql = """
                        SELECT
                            c.*,
                            COUNT(DISTINCT p.id) as total_practices,
                            COUNT(DISTINCT CASE WHEN p.status IN ('inquiry', 'waiting_documents', 'sending_invoice', 'on_process') THEN p.id END) as active_practices
                        FROM clients c
                        LEFT JOIN practices p ON c.id = p.client_id
                        WHERE (c.full_name ILIKE $1 OR c.email ILIKE $2)
                    """
                    client_params: list = [search_pattern, search_pattern, limit]
                    if assigned_filter is not None:
                        client_sql += " AND LOWER(c.assigned_to) = ANY($4::text[])"
                        client_params.append(assigned_filter)
                    client_sql += " GROUP BY c.id LIMIT $3"
                    client_rows = await conn.fetch(client_sql, *client_params)

                    results["clients"] = [dict(row) for row in client_rows]

                    # Get practices for found clients
                    if results["clients"]:
                        client_ids = [c["id"] for c in results["clients"]]

                        practice_rows = await conn.fetch(
                            """
                            SELECT
                                p.*,
                                pt.name as practice_type_name,
                                pt.code as practice_type_code,
                                c.full_name as client_name
                            FROM practices p
                            JOIN practice_types pt ON p.practice_type_id = pt.id
                            JOIN clients c ON p.client_id = c.id
                            WHERE p.client_id = ANY($1)
                            ORDER BY p.created_at DESC
                            """,
                            client_ids,
                        )

                        results["practices"] = [dict(row) for row in practice_rows]

            # 3. Practice type search - retrieved from database
            # TABULA RASA: No hardcoded practice codes - all practice types come from database
            practice_codes = await _get_practice_codes(conn)  # Retrieved from database at runtime
            detected_practice_type = None

            for code in practice_codes:
                if code.replace("_", " ").lower() in query_lower or code.lower() in query_lower:
                    detected_practice_type = code
                    break

            if detected_practice_type and not results["practices"]:
                results["interpretation"].append(
                    f"Detected: Practice type search for '{detected_practice_type}'",
                )

                # Determine status filter
                status_filter = []
                if "active" in query_lower or "in progress" in query_lower:
                    status_filter = [
                        "inquiry",
                        "waiting_documents",
                        "sending_invoice",
                        "on_process",
                    ]
                elif "completed" in query_lower:
                    status_filter = ["completed"]
                else:
                    status_filter = [
                        "inquiry",
                        "waiting_documents",
                        "sending_invoice",
                        "on_process",
                    ]  # default to active

                practice_sql = """
                    SELECT
                        p.*,
                        pt.name as practice_type_name,
                        pt.code as practice_type_code,
                        c.full_name as client_name,
                        c.email as client_email,
                        c.phone as client_phone
                    FROM practices p
                    JOIN practice_types pt ON p.practice_type_id = pt.id
                    JOIN clients c ON p.client_id = c.id
                    WHERE pt.code = $1
                    AND p.status = ANY($2)
                """
                practice_params: list = [detected_practice_type, status_filter, limit]
                if assigned_filter is not None:
                    practice_sql += " AND LOWER(c.assigned_to) = ANY($4::text[])"
                    practice_params.append(assigned_filter)
                practice_sql += " ORDER BY p.created_at DESC LIMIT $3"
                practice_rows = await conn.fetch(practice_sql, *practice_params)

                results["practices"] = [dict(row) for row in practice_rows]

            # 4. Urgency/Priority search
            if any(word in query_lower for word in ["urgent", "priority", "asap", "quickly"]):
                results["interpretation"].append("Detected: Urgency/Priority filter")

                urgency_sql = """
                    SELECT
                        p.*,
                        pt.name as practice_type_name,
                        c.full_name as client_name,
                        c.email as client_email
                    FROM practices p
                    JOIN practice_types pt ON p.practice_type_id = pt.id
                    JOIN clients c ON p.client_id = c.id
                    WHERE p.priority IN ('high', 'urgent')
                    AND p.status IN ('inquiry', 'waiting_documents', 'sending_invoice', 'on_process')
                """
                urgency_params: list = [limit]
                if assigned_filter is not None:
                    urgency_sql += " AND LOWER(c.assigned_to) = ANY($2::text[])"
                    urgency_params.append(assigned_filter)
                urgency_sql += """
                    ORDER BY
                        CASE p.priority
                            WHEN 'urgent' THEN 1
                            WHEN 'high' THEN 2
                            ELSE 3
                        END,
                        p.created_at DESC
                    LIMIT $1
                """
                practice_rows = await conn.fetch(urgency_sql, *urgency_params)

                results["practices"] = [dict(row) for row in practice_rows]

            # 5. Recent interactions
            if any(
                word in query_lower
                for word in ["recent", "last", "latest", "interaction", "communication"]
            ):
                results["interpretation"].append("Detected: Recent interactions query")

                # Extract days if mentioned ("last 7 days", "last week", etc.)
                days: int = DEFAULT_RECENT_DAYS  # default
                if "30" in q or "month" in query_lower:
                    days = MAX_RECENT_DAYS
                elif "week" in query_lower:
                    days = DEFAULT_RECENT_DAYS
                elif "today" in query_lower:
                    days = 1

                interaction_sql = """
                    SELECT
                        i.*,
                        c.full_name as client_name,
                        c.email as client_email
                    FROM interactions i
                    JOIN clients c ON i.client_id = c.id
                    WHERE i.interaction_date >= NOW() - INTERVAL '1 day' * $1
                """
                interaction_params: list = [days, limit]
                if assigned_filter is not None:
                    interaction_sql += " AND (LOWER(c.assigned_to) = ANY($3::text[]) OR LOWER(i.team_member) = ANY($3::text[]))"
                    interaction_params.append(assigned_filter)
                interaction_sql += " ORDER BY i.interaction_date DESC LIMIT $2"
                interaction_rows = await conn.fetch(interaction_sql, *interaction_params)

                results["interactions"] = [dict(row) for row in interaction_rows]

            # Summary
            results["summary"] = {
                "clients_found": len(results["clients"]),
                "practices_found": len(results["practices"]),
                "interactions_found": len(results["interactions"]),
            }

            return results

    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e)


@router.get("/upcoming-renewals")
@cached(ttl=CACHE_TTL_RENEWALS_SECONDS, prefix="crm_upcoming_renewals")
async def get_upcoming_renewals(
    days: int = Query(
        DEFAULT_RENEWAL_LOOKAHEAD_DAYS,
        ge=1,
        le=MAX_RENEWAL_LOOKAHEAD_DAYS,
        description="Look ahead days",
    ),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Get all practices with upcoming renewal dates

    Default: next 90 days

    Performance: Cached for 10 minutes to reduce database load.
    """
    assigned_filter: list[str] | None = get_crm_user_filter(current_user)
    try:
        async with db_pool.acquire() as conn:
            renewal_sql = """
                SELECT
                    c.full_name as client_name,
                    c.email,
                    c.phone,
                    c.whatsapp,
                    pt.name as practice_type,
                    pt.code as practice_code,
                    p.expiry_date,
                    p.expiry_date - CURRENT_DATE as days_until_expiry,
                    p.assigned_to,
                    p.id as practice_id,
                    p.status
                FROM practices p
                JOIN clients c ON p.client_id = c.id
                JOIN practice_types pt ON p.practice_type_id = pt.id
                WHERE p.expiry_date IS NOT NULL
                AND p.expiry_date > CURRENT_DATE
                AND p.expiry_date <= CURRENT_DATE + INTERVAL '1 day' * $1
            """
            params: list = [days]
            if assigned_filter is not None:
                renewal_sql += " AND LOWER(c.assigned_to) = ANY($2::text[])"
                params.append(assigned_filter)
            renewal_sql += " ORDER BY p.expiry_date ASC"
            rows = await conn.fetch(renewal_sql, *params)

            renewals = [dict(row) for row in rows]

            return {"total_renewals": len(renewals), "days_ahead": days, "renewals": renewals}

    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e)


@router.get("/client/{client_id}/full-context")
async def get_client_full_context(
    client_id: int = Path(..., gt=0, description="Client ID"),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Get complete context for a client
    Everything the AI needs to know about this client

    Returns:
    - Client info
    - All practices (active + completed)
    - Recent interactions (last 20)
    - Upcoming renewals
    - Action items
    """
    assigned_filter: list[str] | None = get_crm_user_filter(current_user)
    try:
        async with db_pool.acquire() as conn:
            # Client info
            client_row = await conn.fetchrow(
                """SELECT id, uuid, full_name, email, phone, whatsapp, nationality, status,
                   client_type, assigned_to, first_contact_date, last_interaction_date,
                   tags, created_at, updated_at FROM clients WHERE id = $1""",
                client_id,
            )

            if not client_row:
                raise HTTPException(status_code=404, detail="Client not found")

            client = dict(client_row)

            # RBAC Check
            if (
                assigned_filter is not None
                and (client["assigned_to"] or "").lower() not in assigned_filter
            ):
                raise HTTPException(status_code=403, detail="You don't have access to this client")

            # Practices
            practice_rows = await conn.fetch(
                """
                SELECT
                    p.*,
                    pt.name as practice_type_name,
                    pt.code as practice_type_code
                FROM practices p
                JOIN practice_types pt ON p.practice_type_id = pt.id
                WHERE p.client_id = $1
                ORDER BY p.created_at DESC
                """,
                client_id,
            )
            practices = [dict(row) for row in practice_rows]

            # Recent interactions
            interaction_rows = await conn.fetch(
                """
                SELECT id, client_id, practice_id, conversation_id, interaction_type, channel,
                       subject, summary, full_content, sentiment, team_member, direction,
                       duration_minutes, extracted_entities, action_items, interaction_date, created_at
                FROM interactions
                WHERE client_id = $1
                ORDER BY interaction_date DESC
                LIMIT 20
                """,
                client_id,
            )
            interactions = [dict(row) for row in interaction_rows]

            # Upcoming renewals
            renewal_rows = await conn.fetch(
                """
                SELECT
                    p.*,
                    pt.name as practice_type_name,
                    p.expiry_date - CURRENT_DATE as days_until_expiry
                FROM practices p
                JOIN practice_types pt ON p.practice_type_id = pt.id
                WHERE p.client_id = $1
                AND p.expiry_date > CURRENT_DATE
                ORDER BY p.expiry_date ASC
                """,
                client_id,
            )
            renewals = [dict(row) for row in renewal_rows]

            # Aggregate action items from interactions
            action_items = []
            for interaction in interactions:
                if interaction.get("action_items"):
                    action_items.extend(interaction["action_items"])

            return {
                "client": client,
                "practices": {
                    "total": len(practices),
                    "active": len(
                        [
                            p
                            for p in practices
                            if p["status"]
                            in ["inquiry", "waiting_documents", "sending_invoice", "on_process"]
                        ],
                    ),
                    "completed": len([p for p in practices if p["status"] == "completed"]),
                    "list": practices,
                },
                "interactions": {"total": len(interactions), "recent": interactions},
                "renewals": renewals,
                "action_items": action_items[:10],  # top 10
                "summary": {
                    "first_contact": client.get("first_contact_date"),
                    "last_interaction": client.get("last_interaction_date"),
                    "total_practices": len(practices),
                    "total_interactions": len(interactions),
                    "upcoming_renewals": len(renewals),
                },
            }

    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e)


@router.get("/team-overview")
@cached(ttl=CACHE_TTL_STATS_SECONDS, prefix="crm_team_overview")
async def get_team_overview(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """
    Get team-wide CRM overview

    Perfect for dashboard or team queries like:
    - "How many active practices do we have?"
    - "What's our workload distribution?"
    - "Recent activity summary"

    Performance: Cached for 5 minutes to reduce database load.
    """
    assigned_filter: list[str] | None = get_crm_user_filter(current_user)
    try:
        async with db_pool.acquire() as conn:
            overview = {}

            # Total clients
            clients_query = "SELECT COUNT(*) as count FROM clients WHERE status = 'active'"
            clients_params: list = []
            if assigned_filter is not None:
                clients_query += " AND LOWER(assigned_to) = ANY($1::text[])"
                clients_params.append(assigned_filter)
            total_clients_row = await conn.fetchrow(clients_query, *clients_params)
            overview["total_active_clients"] = (
                total_clients_row["count"] if total_clients_row else 0
            )

            # Total practices by status
            status_query = """
                SELECT p.status, COUNT(*) as count
                FROM practices p
                JOIN clients c ON p.client_id = c.id
            """
            params = []
            if assigned_filter is not None:
                status_query += " WHERE LOWER(c.assigned_to) = ANY($1::text[])"
                params.append(assigned_filter)

            status_query += " GROUP BY p.status"
            status_rows = await conn.fetch(status_query, *params)
            overview["practices_by_status"] = {row["status"]: row["count"] for row in status_rows}

            # Practices by team member
            team_member_query = """
                SELECT assigned_to, COUNT(*) as count
                FROM practices
                WHERE assigned_to IS NOT NULL
                AND status IN ('inquiry', 'waiting_documents', 'sending_invoice', 'on_process')
                GROUP BY assigned_to
                ORDER BY count DESC
                """
            team_member_params: list = []
            if assigned_filter is not None:
                team_member_query = """
                    SELECT p.assigned_to AS assigned_to, COUNT(*) as count
                    FROM practices p
                    JOIN clients c ON c.id = p.client_id
                    WHERE p.assigned_to IS NOT NULL
                    AND p.status IN ('inquiry', 'waiting_documents', 'sending_invoice', 'on_process')
                    AND LOWER(c.assigned_to) = ANY($1::text[])
                    GROUP BY p.assigned_to
                    ORDER BY count DESC
                    """
                team_member_params.append(assigned_filter)
            team_member_rows = await conn.fetch(team_member_query, *team_member_params)
            overview["active_practices_by_team_member"] = [dict(row) for row in team_member_rows]

            # Upcoming renewals (next N days)
            renewals_query = """
                SELECT COUNT(*) as count
                FROM practices
                WHERE expiry_date IS NOT NULL
                AND expiry_date > CURRENT_DATE
                AND expiry_date <= CURRENT_DATE + INTERVAL '1 day' * $1
                """
            renewals_params: list = [RENEWALS_DASHBOARD_DAYS]
            if assigned_filter is not None:
                renewals_query = """
                    SELECT COUNT(*) as count
                    FROM practices p
                    JOIN clients c ON c.id = p.client_id
                    WHERE p.expiry_date IS NOT NULL
                    AND p.expiry_date > CURRENT_DATE
                    AND p.expiry_date <= CURRENT_DATE + INTERVAL '1 day' * $1
                    AND LOWER(c.assigned_to) = ANY($2::text[])
                    """
                renewals_params.append(assigned_filter)
            renewals_row = await conn.fetchrow(renewals_query, *renewals_params)
            overview["renewals_next_30_days"] = renewals_row["count"] if renewals_row else 0

            # Recent interactions (last N days)
            interactions_query = """
                SELECT COUNT(*) as count
                FROM interactions
                WHERE interaction_date >= NOW() - INTERVAL '1 day' * $1
                """
            interactions_params: list = [DEFAULT_RECENT_DAYS]
            if assigned_filter is not None:
                interactions_query += (
                    " AND (LOWER(team_member) = ANY($2::text[]) OR client_id IN"
                    " (SELECT id FROM clients WHERE LOWER(assigned_to) = ANY($2::text[])))"
                )
                interactions_params.append(assigned_filter)
            interactions_row = await conn.fetchrow(interactions_query, *interactions_params)
            overview["interactions_last_7_days"] = (
                interactions_row["count"] if interactions_row else 0
            )

            # Practice types distribution
            type_query = """
                SELECT
                    pt.code,
                    pt.name,
                    COUNT(p.id) as count
                FROM practices p
                JOIN practice_types pt ON p.practice_type_id = pt.id
                WHERE p.status IN ('inquiry', 'waiting_documents', 'sending_invoice', 'on_process')
                GROUP BY pt.code, pt.name
                ORDER BY count DESC
                """
            type_params: list = []
            if assigned_filter is not None:
                type_query = """
                    SELECT
                        pt.code,
                        pt.name,
                        COUNT(p.id) as count
                    FROM practices p
                    JOIN practice_types pt ON p.practice_type_id = pt.id
                    JOIN clients c ON c.id = p.client_id
                    WHERE p.status IN ('inquiry', 'waiting_documents', 'sending_invoice', 'on_process')
                    AND LOWER(c.assigned_to) = ANY($1::text[])
                    GROUP BY pt.code, pt.name
                    ORDER BY count DESC
                    """
                type_params.append(assigned_filter)
            type_rows = await conn.fetch(type_query, *type_params)
            overview["active_practices_by_type"] = [dict(row) for row in type_rows]

            return overview

    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e)

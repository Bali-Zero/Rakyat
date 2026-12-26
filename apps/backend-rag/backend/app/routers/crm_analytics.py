"""
CRM Client Analytics Router

Provides comprehensive analytics for client management:
- Client overview metrics
- Team performance analytics
- Revenue statistics
- Process/case analytics
- Temporal trends

Refactored: 2026-02-19
"""

from datetime import datetime, timedelta, timezone
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, Query

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps.crm_access import get_crm_user_filter
from backend.app.utils.error_handlers import handle_database_error
from backend.app.utils.logging_utils import get_logger, log_success
from backend.services.accounting.reconcile_service import STANDING_CONFIRMATION_SQL

logger = get_logger(__name__)

router = APIRouter(prefix="/api/crm/analytics", tags=["crm-analytics"])


# ================================================
# DATE HELPERS
# ================================================


def _months_ago(n: int) -> datetime:
    """Return first day of month N months ago (UTC)."""
    now = datetime.now(tz=timezone.utc)
    month = now.month - n
    year = now.year
    while month <= 0:
        month += 12
        year -= 1
    return datetime(year, month, 1, tzinfo=timezone.utc)


def _next_month_start(dt: datetime) -> datetime:
    """Return first day of month after dt."""
    if dt.month == 12:
        return datetime(dt.year + 1, 1, 1, tzinfo=timezone.utc)
    return datetime(dt.year, dt.month + 1, 1, tzinfo=timezone.utc)


# ================================================
# PYDANDIC MODELS
# ================================================


class ClientOverviewMetrics:
    """Client overview statistics."""

    total_clients: int
    new_this_month: int
    new_this_week: int
    by_status: dict[str, int]
    by_nationality: dict[str, int]


class TeamPerformanceMetrics:
    """Team member performance analytics."""

    member_email: str
    total_clients: int
    active_clients: int
    completed_clients: int
    conversion_rate: float
    avg_response_time_hours: float
    revenue_generated: float


class RevenueMetrics:
    """Revenue statistics."""

    total_quoted: float
    total_actual: float
    total_paid: float
    total_outstanding: float
    avg_per_client: float
    by_month: dict[str, dict[str, float]]


class ProcessTypeMetrics:
    """Process/case type analytics."""

    practice_type_code: str
    practice_type_name: str
    total_cases: int
    active_cases: int
    completed_cases: int
    avg_completion_days: float
    total_revenue: float


class ClientTrendPoint:
    """Single point in client acquisition trend."""

    period: str
    new_clients: int
    active_clients: int
    completed_cases: int
    revenue: float


# ================================================
# ENDPOINTS
# ================================================


@router.get("/clients/overview", response_model=dict[str, Any])
async def get_client_overview(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Get client overview metrics.

    Returns:
        Total clients, new this month/week, breakdown by status and nationality.
    """
    try:
        async with db_pool.acquire() as conn:
            # Check permissions
            assigned_filter = get_crm_user_filter(current_user)

            # Base query conditions
            where_clause = ""
            params = []
            if assigned_filter:
                where_clause = "WHERE assigned_to = ANY($1::text[])"
                params = [assigned_filter]

            # Total clients
            total_query = f"SELECT COUNT(*) FROM clients {where_clause}"
            total_clients = await conn.fetchval(total_query, *params) or 0

            # New this month
            month_start = datetime.now(tz=timezone.utc).replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )
            # Index follows the optional assigned-filter param ($1). Hardcoding
            # $2 here 503s for admins (no filter → param is $1, not $2).
            date_idx = len(params) + 1
            new_month_query = f"""
                SELECT COUNT(*) FROM clients
                {where_clause}
                {"AND" if where_clause else "WHERE"} created_at >= ${date_idx}
            """
            month_params = [*params, month_start]
            new_this_month = await conn.fetchval(new_month_query, *month_params) or 0

            # New this week
            week_start = datetime.now(tz=timezone.utc) - timedelta(
                days=datetime.now(tz=timezone.utc).weekday()
            )
            week_start = week_start.replace(hour=0, minute=0, second=0, microsecond=0)
            new_week_query = f"""
                SELECT COUNT(*) FROM clients
                {where_clause}
                {"AND" if where_clause else "WHERE"} created_at >= ${date_idx}
            """
            week_params = [*params, week_start]
            new_this_week = await conn.fetchval(new_week_query, *week_params) or 0

            # By status
            status_query = f"""
                SELECT status, COUNT(*) as count
                FROM clients
                {where_clause}
                GROUP BY status
            """
            status_rows = await conn.fetch(status_query, *params)
            by_status = {row["status"]: row["count"] for row in status_rows}

            # By nationality (top 10)
            nat_query = f"""
                SELECT nationality, COUNT(*) as count
                FROM clients
                {where_clause}
                GROUP BY nationality
                ORDER BY count DESC
                LIMIT 10
            """
            nat_rows = await conn.fetch(nat_query, *params)
            by_nationality = {row["nationality"] or "Unknown": row["count"] for row in nat_rows}

            log_success(logger, "Fetched client overview", user=current_user.get("email", ""))

            return {
                "total_clients": total_clients,
                "new_this_month": new_this_month,
                "new_this_week": new_this_week,
                "by_status": by_status,
                "by_nationality": by_nationality,
            }

    except Exception as e:
        logger.error("Failed to fetch client overview: %s", e, exc_info=True)
        raise handle_database_error(e)


@router.get("/team/performance", response_model=list[dict[str, Any]])
async def get_team_performance(
    period_days: int = 30,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """
    Get team member performance metrics.

    Args:
        period_days: Analysis period in days (default 30)

    Returns:
        List of team members with performance metrics.

    Performance: single aggregate SQL query with GROUP BY replaces the
    previous N+1 pattern (4 queries × N team members).
    """
    try:
        async with db_pool.acquire() as conn:
            assigned_filter = get_crm_user_filter(current_user)

            # RBAC: non-admin sees only their own row; admin sees all members.
            if assigned_filter:
                where_clause = "WHERE c.assigned_to = ANY($1::text[])"
                params: list[Any] = [assigned_filter]
            else:
                where_clause = ""
                params = []

            # Single aggregate query — replaces the per-member loop.
            query = f"""
                SELECT
                    c.assigned_to                                          AS member_email,
                    COUNT(DISTINCT c.id)                                   AS total_clients,
                    COUNT(DISTINCT c.id) FILTER (WHERE c.status = 'active') AS active_clients,
                    COUNT(DISTINCT p.id) FILTER (WHERE p.status = 'completed') AS completed_cases,
                    COALESCE(
                        SUM(p.actual_price) FILTER (
                            WHERE p.payment_status = 'paid'
                            AND p.status IS DISTINCT FROM 'cancelled'
                        ),
                        0
                    )                                                      AS revenue_generated
                FROM clients c
                LEFT JOIN practices p ON p.client_id = c.id
                {where_clause}
                GROUP BY c.assigned_to
                ORDER BY revenue_generated DESC
            """

            rows = await conn.fetch(query, *params)

            results = []
            for row in rows:
                if not row["member_email"]:
                    continue
                total = row["total_clients"] or 0
                active = row["active_clients"] or 0
                conversion_rate = (active / total * 100) if total > 0 else 0
                results.append(
                    {
                        "member_email": row["member_email"],
                        "total_clients": total,
                        "active_clients": active,
                        "completed_cases": row["completed_cases"] or 0,
                        "conversion_rate": round(conversion_rate, 1),
                        "revenue_generated": float(row["revenue_generated"] or 0),
                    },
                )

            return results

    except Exception as e:
        logger.error("Failed to fetch team performance: %s", e, exc_info=True)
        raise handle_database_error(e)


@router.get("/revenue/summary", response_model=dict[str, Any])
async def get_revenue_summary(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Get revenue summary metrics.

    Returns:
        Total quoted, actual, paid, outstanding, and monthly breakdown.
    """
    try:
        async with db_pool.acquire() as conn:
            assigned_filter = get_crm_user_filter(current_user)

            where_clause = ""
            params = []
            if assigned_filter:
                where_clause = "WHERE c.assigned_to = ANY($1::text[])"
                params = [assigned_filter]

            # Total metrics, with the rule of the /clients strip (crm_practices stats): a cancelled
            # practice is not money, and what is left to collect is net of partial payments.
            totals_query = f"""
                SELECT
                    COALESCE(SUM(p.quoted_price), 0) as total_quoted,
                    COALESCE(SUM(p.actual_price), 0) as total_actual,
                    COALESCE(SUM(CASE WHEN p.payment_status = 'paid' THEN p.actual_price ELSE 0 END), 0) as total_paid,
                    COALESCE(SUM(CASE WHEN p.payment_status IN ('unpaid', 'partial') THEN p.actual_price - COALESCE(p.paid_amount, 0) ELSE 0 END), 0) as total_outstanding
                FROM practices p
                JOIN clients c ON p.client_id = c.id
                {where_clause}
                {"AND" if where_clause else "WHERE"} p.status IS DISTINCT FROM 'cancelled'
            """
            row = await conn.fetchrow(totals_query, *params)

            total_quoted = float(row["total_quoted"] or 0)
            total_actual = float(row["total_actual"] or 0)
            total_paid = float(row["total_paid"] or 0)
            total_outstanding = float(row["total_outstanding"] or 0)

            # Monthly breakdown (last 6 months): the money received in each month, by the date
            # the transfer landed, read from the imported bank statements. A client transfer
            # counts once staff reconcile it: confirmed as a payment ('matched') or linked to a
            # payment already recorded ('manual'). Transfers still in the inbox ('unmatched') are
            # counted apart, so a month is never shown as complete while they wait; 'ignored'
            # rows are not client money. A month with no imported statement has no figure.
            window_start = _months_ago(5).date()
            window_end = _next_month_start(_months_ago(0)).date()
            bank_params: list[Any] = [window_start, window_end]
            collected_sql = "bt.amount_idr"
            payments_scope_sql = ""
            if assigned_filter:
                scope_idx = len(bank_params) + 1
                # Scoped, a transfer counts the parts of it applied inside the scope: its
                # closing part when it closed on a scoped case (what is left of it after the
                # parts applied elsewhere), plus every standing part of it on a scoped case
                # that is not the closing one. A transfer is a payment of the scope when any
                # part of it is in scope.
                collected_sql = f"""(
                    CASE WHEN EXISTS (
                        SELECT 1 FROM practices sp JOIN clients sc ON sc.id = sp.client_id
                        WHERE sp.id = bt.matched_practice_id
                          AND sc.assigned_to = ANY(${scope_idx}::text[])
                    ) THEN GREATEST(bt.amount_idr - COALESCE((
                        SELECT SUM(r.amount_applied_idr) FROM reconciliation_log r
                        WHERE r.bank_txn_id = bt.id AND {STANDING_CONFIRMATION_SQL}
                          AND r.practice_id IS DISTINCT FROM bt.matched_practice_id
                    ), 0), 0)
                    ELSE 0 END
                    + COALESCE((
                        SELECT SUM(r.amount_applied_idr) FROM reconciliation_log r
                        WHERE r.bank_txn_id = bt.id AND {STANDING_CONFIRMATION_SQL}
                          AND r.practice_id IS DISTINCT FROM bt.matched_practice_id
                          AND EXISTS (
                              SELECT 1 FROM practices rp JOIN clients rc ON rc.id = rp.client_id
                              WHERE rp.id = r.practice_id
                                AND rc.assigned_to = ANY(${scope_idx}::text[])
                          )
                    ), 0)
                )"""
                payments_scope_sql = f" AND ({collected_sql}) > 0"
                bank_params.append(assigned_filter)
            month_rows = await conn.fetch(
                f"""
                SELECT to_char(date_trunc('month', bt.txn_date), 'YYYY-MM') AS period,
                       COALESCE(SUM({collected_sql}) FILTER (
                           WHERE bt.direction = 'credit'
                             AND bt.reconciled_status IN ('matched', 'manual')
                       ), 0) AS collected,
                       COUNT(*) FILTER (
                           WHERE bt.direction = 'credit'
                             AND bt.reconciled_status IN ('matched', 'manual')
                             {payments_scope_sql}
                       ) AS payments,
                       COUNT(*) FILTER (
                           WHERE bt.direction = 'credit' AND bt.reconciled_status = 'unmatched'
                       ) AS to_reconcile
                FROM bank_transactions bt
                WHERE bt.txn_date >= $1 AND bt.txn_date < $2
                GROUP BY 1
                """,
                *bank_params,
            )
            in_bank = {row["period"]: row for row in month_rows}
            months = []
            for i in range(5, -1, -1):
                label = _months_ago(i).strftime("%Y-%m")
                row = in_bank.get(label)
                if row is None:
                    months.append(
                        {
                            "period": label,
                            "status": "no_statement",
                            "collected": None,
                            "payments": None,
                            "to_reconcile": 0,
                        }
                    )
                    continue
                to_reconcile = int(row["to_reconcile"])
                months.append(
                    {
                        "period": label,
                        "status": "partial" if to_reconcile else "complete",
                        "collected": float(row["collected"]),
                        "payments": int(row["payments"]),
                        "to_reconcile": to_reconcile,
                    }
                )

            # Average per client
            client_count = (
                await conn.fetchval(f"SELECT COUNT(*) FROM clients c {where_clause}", *params) or 1
            )  # Avoid division by zero

            avg_per_client = total_actual / client_count

            return {
                "total_quoted": total_quoted,
                "total_actual": total_actual,
                "total_paid": total_paid,
                "total_outstanding": total_outstanding,
                "avg_per_client": round(avg_per_client, 2),
                "by_month": months,
            }

    except Exception as e:
        logger.error("Failed to fetch revenue summary: %s", e, exc_info=True)
        raise handle_database_error(e)


@router.get("/processes/by-type", response_model=list[dict[str, Any]])
async def get_processes_by_type(
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """
    Get process/case analytics grouped by type.

    Returns:
        List of practice types with metrics.
    """
    try:
        async with db_pool.acquire() as conn:
            assigned_filter = get_crm_user_filter(current_user)

            where_clause = ""
            params = []
            if assigned_filter:
                where_clause = "WHERE c.assigned_to = ANY($1::text[])"
                params = [assigned_filter]

            query = f"""
                SELECT
                    pt.code as practice_type_code,
                    pt.name as practice_type_name,
                    COUNT(*) as total_cases,
                    COUNT(CASE WHEN p.status NOT IN ('completed', 'cancelled') THEN 1 END) as active_cases,
                    COUNT(CASE WHEN p.status = 'completed' THEN 1 END) as completed_cases,
                    COALESCE(
                        SUM(p.actual_price) FILTER (WHERE p.status IS DISTINCT FROM 'cancelled'), 0
                    ) as total_revenue
                FROM practices p
                JOIN practice_types pt ON p.practice_type_id = pt.id
                JOIN clients c ON p.client_id = c.id
                {where_clause}
                GROUP BY pt.code, pt.name
                ORDER BY total_cases DESC
            """

            rows = await conn.fetch(query, *params)

            results = []
            for row in rows:
                results.append(
                    {
                        "practice_type_code": row["practice_type_code"],
                        "practice_type_name": row["practice_type_name"],
                        "total_cases": row["total_cases"],
                        "active_cases": row["active_cases"],
                        "completed_cases": row["completed_cases"],
                        "total_revenue": float(row["total_revenue"] or 0),
                    },
                )

            return results

    except Exception as e:
        logger.error("Failed to fetch processes by type: %s", e, exc_info=True)
        raise handle_database_error(e)


@router.get("/clients/trend", response_model=list[dict[str, Any]])
async def get_client_trend(
    months: int = Query(6, ge=1, le=60),
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """
    Get client acquisition trend over time.

    Args:
        months: Number of months to analyze (default 6)

    Returns:
        List of monthly data points.
    """
    try:
        async with db_pool.acquire() as conn:
            assigned_filter = get_crm_user_filter(current_user)

            where_clause = ""
            client_params = []
            practice_params = []

            if assigned_filter:
                where_clause = "WHERE assigned_to = ANY($1::text[])"
                client_params = [assigned_filter]
                practice_params = [assigned_filter]

            results = []
            for i in range(months - 1, -1, -1):
                month_start = _months_ago(i)
                month_end = _next_month_start(month_start)
                month_label = month_start.strftime("%b %Y")

                # Placeholder indices follow the optional assigned-filter param;
                # hardcoded $2/$3 503s for admins (no filter → date params start
                # at $1). See revenue/summary for the same class of bug.
                c_start = len(client_params) + 1
                c_end = len(client_params) + 2
                # New clients
                new_clients_query = f"""
                    SELECT COUNT(*) FROM clients
                    {where_clause}
                    {"AND" if where_clause else "WHERE"} created_at >= ${c_start} AND created_at < ${c_end}
                """
                new_params = [*client_params, month_start, month_end]
                new_clients = await conn.fetchval(new_clients_query, *new_params) or 0

                # Revenue
                p_start = len(practice_params) + 1
                p_end = len(practice_params) + 2
                revenue_query = f"""
                    SELECT COALESCE(SUM(p.actual_price), 0)
                    FROM practices p
                    JOIN clients c ON p.client_id = c.id
                    {where_clause.replace("WHERE", "WHERE c.") if where_clause else ""}
                    {"AND" if where_clause else "WHERE"} p.created_at >= ${p_start} AND p.created_at < ${p_end}
                    AND p.status IS DISTINCT FROM 'cancelled'
                """
                rev_params = [*practice_params, month_start, month_end]
                revenue = await conn.fetchval(revenue_query, *rev_params) or 0

                results.append(
                    {
                        "period": month_label,
                        "new_clients": new_clients,
                        "revenue": float(revenue),
                    },
                )

            return results

    except Exception as e:
        logger.error("Failed to fetch client trend: %s", e, exc_info=True)
        raise handle_database_error(e)

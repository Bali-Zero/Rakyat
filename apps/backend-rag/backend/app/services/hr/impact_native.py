"""Read-only, cohort-specific queries. Return aggregates and opaque digests, never identities."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

import asyncpg

from backend.app.services.hr.impact import digest
from backend.app.services.hr.impact_cohorts import Cohort, Window
from backend.services.accounting.invoice_balance import PAID_IDR_SQL

LIMIT = 5000
TIMEOUT = 1.5


@dataclass
class Sample:
    facts: dict[str, int] = field(default_factory=dict)
    latest: datetime | None = None
    counted: int = 0
    expected: int = 0
    baseline_count: int = 0
    fingerprint: str = ""
    benefits: list[str] = field(default_factory=list)
    issue: str = ""
    through: datetime | None = None
    unresolved: dict[str, datetime] = field(default_factory=dict)


# Equal calendar duration, fixed pre-intervention comparison, current period to date.
# $4 is an exclusive upper bound. No future events enter the result.
_WINDOWS = """
WITH win(is_new,lo,hi) AS (VALUES
    (false,$1::timestamptz,$2::timestamptz), (true,$3::timestamptz,$4::timestamptz)
), sample AS (
"""
# An observation is one eligible unit. Duplicate IDs cannot raise the denominator.
_ROLLUP = """
), units AS (
    SELECT is_new,unit,min(value) AS value, max(seen) AS seen,
           count(value)=count(*) AND min(value)=max(value) {condition} AS consistent
      FROM sample GROUP BY is_new,unit
      LIMIT 10001
)
SELECT is_new, count(*) AS total, count(*) FILTER (WHERE consistent) AS valid,
       max(seen) AS latest,
       {aggregate} AS observed,
       encode(sha256(convert_to(string_agg(unit||':'||coalesce(value::text,'?')||':'||
             extract(epoch FROM seen)::text,',' ORDER BY unit),'UTF8')),'hex') AS fingerprint
  FROM units GROUP BY is_new
"""
_RATES = _ROLLUP.format(condition="", aggregate="sum(value)")


# Server-side generation time. Compare the same engine, workflow and step count.
_SPEED = (
    _WINDOWS
    + """
 SELECT is_new,workflow_id::text AS unit, a.timestamp AS seen,
        CASE WHEN execution_time_ms > 0 AND nullif(trim(workflow_id::text),'') IS NOT NULL
             THEN execution_time_ms END AS value
 FROM win JOIN workflow_analytics a ON a.timestamp>=lo AND a.timestamp<hi
 WHERE workflow_type=$5 AND source=$6 AND steps_count=$7
"""
    + _ROLLUP.format(
        condition="AND min(seen)=max(seen) AND count(*) OVER (PARTITION BY unit)=1",
        aggregate="percentile_disc(0.75) WITHIN GROUP (ORDER BY value)",
    )
)

# A useful portal action here is a real, retained client upload to a new visible case.
_USAGE = (
    _WINDOWS
    + """
 SELECT is_new,p.client_id::text AS unit,
        greatest(max(p.created_at),max(d.created_at)) AS seen,
        (count(d.id)>0)::int AS value
 FROM win JOIN practices p ON p.created_at>=lo AND p.created_at<hi
 JOIN practice_types t ON t.id=p.practice_type_id AND t.code=$5
 JOIN clients c ON c.id=p.client_id AND c.deleted_at IS NULL
 LEFT JOIN documents d ON d.practice_id=p.id AND d.client_id=p.client_id
   AND d.created_at>=p.created_at AND d.created_at<hi AND d.uploaded_source='client'
   AND d.deleted_at IS NULL AND NOT coalesce(d.is_archived,false) AND d.client_visible
   AND d.file_id IS NOT NULL AND d.file_size_kb>0 AND d.status NOT IN ('rejected','deleted')
 WHERE p.client_visible AND p.status NOT IN ('cancelled','canceled')
 GROUP BY is_new,p.client_id
"""
    + _RATES
)

# Portal registration is completed only when the server consumes the invitation.
# Resends to one person are a single start. Historical invitations do not restart a cohort.
_COMPLETION = (
    _WINDOWS
    + """
 SELECT is_new,i.client_id::text AS unit,
        greatest(max(i.created_at),max(i.used_at) FILTER (WHERE i.used_at<hi)) AS seen,
        (count(*) FILTER (WHERE i.used_at>=i.created_at AND i.used_at<hi
                            AND i.used_at<=i.expires_at)>0)::int AS value
 FROM win JOIN client_invitations i ON i.created_at>=lo AND i.created_at<hi
 JOIN clients c ON c.id=i.client_id AND c.deleted_at IS NULL
 WHERE NOT EXISTS (SELECT 1 FROM client_invitations old
                   WHERE old.client_id=i.client_id AND old.created_at<lo)
   AND EXISTS (SELECT 1 FROM practices p JOIN practice_types t ON p.practice_type_id=t.id
               WHERE p.client_id=i.client_id AND p.created_at<=i.created_at AND p.client_visible
                 AND t.code=$5 AND p.status NOT IN ('cancelled','canceled'))
 GROUP BY is_new,i.client_id
"""
    + _RATES
)


async def compare(conn: asyncpg.Connection, key: str, c: Cohort, w: Window) -> Sample:
    sql = {"speed": _SPEED, "usage": _USAGE, "completion": _COMPLETION}[key]
    args = (c.workflow, c.engine, c.steps) if key == "speed" else (c.service,)
    rows = await conn.fetch(sql, w.baseline, w.before_end, w.start, w.until, *args, timeout=TIMEOUT)
    data = {row["is_new"]: row for row in rows}
    s = Sample()
    s.fingerprint = digest([data[k]["fingerprint"] for k in sorted(data)])
    for new, n, field_name in ((True, "n", "after"), (False, "base_n", "before")):
        row = data.get(new)
        if row is None:
            s.issue = s.issue or ("empty" if new else "baseline")
            continue
        if new:
            s.latest = row["latest"]
        s.counted += row["valid"]
        s.expected += row["total"]
        s.facts[n] = row["total"]
        if row["observed"] is not None:
            s.facts[field_name] = row["observed"]
        if row["total"] > LIMIT or row["valid"] != row["total"]:
            s.issue = "incomplete"
    return s


# A new settlement must be standing. A transfer linked after a case was already paid
# is not a second payment. A reversal invalidates the original even after month end.
ORIGINAL = """
 r.status_after='paid' AND r.status_before IS DISTINCT FROM 'paid'
 AND r.amount_applied_idr>0 AND r.reversal_of_id IS NULL
"""
UNDO = "EXISTS (SELECT FROM reconciliation_log undo WHERE undo.reversal_of_id=r.id)"
INVOICE_LINK = " AND r.invoice_ids @> jsonb_build_array(i.id)"
SETTLEMENT = ORIGINAL + " AND NOT " + UNDO
STANDING = SETTLEMENT + INVOICE_LINK
REVERSED = ORIGINAL + " AND " + UNDO + INVOICE_LINK
FULL = f"""
 p.payment_status='paid' AND i.amount_idr>0 AND i.paid_date IS NOT NULL
 AND i.amount_idr>coalesce(i.pph_expected_idr,0)
 AND {PAID_IDR_SQL} >= i.amount_idr-coalesce(i.pph_expected_idr,0)
"""
DAY_ONLY = "i.paid_date AT TIME ZONE 'UTC' = date_trunc('day', i.paid_date AT TIME ZONE 'UTC')"
PAID_AT = f"""(CASE WHEN {DAY_ONLY}
            THEN (i.paid_date AT TIME ZONE 'UTC') AT TIME ZONE 'Asia/Makassar'
            ELSE i.paid_date END)"""
# Bank dates are persisted at UTC midnight. Use the *earliest* possible Bali time
# for a success, and the latest possible time for maturity. Never assume that the
# reconciliation time was the payment time. Late/unknown cases need a cause check.
# Check for orphaned receipts and unlinked paid invoices before reducing to one
# active settlement per practice. A linked reversal is a known exclusion.
_STALLS = f"""
WITH cases AS (
 SELECT p.id, p.client_id, i.id AS invoice,
        {PAID_AT} AS paid, {DAY_ONLY} AS day_only,
        (SELECT min(r.confirmed_at) FROM reconciliation_log r
         WHERE r.practice_id=p.id AND {STANDING}) AS confirmed,
        EXISTS(SELECT FROM reconciliation_log r
               WHERE r.practice_id=p.id AND {REVERSED}) AS reversed
 FROM invoices i JOIN practices p ON p.id=i.practice_id AND p.client_id=i.client_id
 JOIN practice_types t ON t.id=p.practice_type_id AND t.code=$4
 JOIN clients c ON c.id=p.client_id AND c.deleted_at IS NULL
 WHERE {FULL} AND i.paid_date >= $1::timestamptz AND i.paid_date<$2::timestamptz + interval '1 day'
   AND NOT EXISTS (
       SELECT FROM invoices i JOIN reconciliation_log r ON r.practice_id=i.practice_id
        WHERE i.practice_id=p.id AND i.client_id=p.client_id AND i.paid_date<$1
          AND r.confirmed_at<=$3 AND {FULL} AND {STANDING})
), in_period AS (
 SELECT * FROM cases WHERE paid >= $1 AND paid<$2
), first_payment AS (
 SELECT DISTINCT ON (id) id,paid,confirmed,day_only
   FROM in_period WHERE confirmed IS NOT NULL
   ORDER BY id,paid,confirmed,invoice
   LIMIT 5001
), eligible AS (
 SELECT *,CASE WHEN day_only THEN least(confirmed,paid + interval '1 day') ELSE paid END AS latest_paid,
        (SELECT min(changed_at) FROM practice_status_log h
         WHERE h.practice_id=first_payment.id AND new_status='on_process'
           AND h.changed_at>=paid AND h.changed_at<=$3) AS started
 FROM first_payment
)
SELECT encode(sha256(convert_to('case:'||id::text,'UTF8')),'hex') AS ref,
       paid, latest_paid, started, confirmed
 FROM eligible
UNION ALL
SELECT NULL, NULL, NULL, NULL, NULL WHERE EXISTS (
 SELECT FROM in_period WHERE (confirmed IS NULL AND NOT reversed)
     OR confirmed<paid OR confirmed>$3
) OR EXISTS (
 SELECT FROM reconciliation_log r JOIN practices p ON p.id=r.practice_id
 JOIN practice_types t ON t.id=p.practice_type_id AND t.code=$4
 WHERE r.confirmed_at >= $1 AND r.confirmed_at < $2 AND {SETTLEMENT}
   AND (coalesce(jsonb_array_length(r.invoice_ids),0)=0 OR EXISTS (
       SELECT FROM jsonb_array_elements(r.invoice_ids) AS link(value)
        WHERE NOT EXISTS (
            SELECT FROM invoices i
             WHERE i.practice_id=p.id AND i.client_id=p.client_id
               AND to_jsonb(i.id)=link.value AND {FULL} AND {PAID_AT}<=r.confirmed_at)))
)
ORDER BY ref
"""


async def stalls(conn: asyncpg.Connection, c: Cohort, w: Window) -> Sample:
    rows = await conn.fetch(_STALLS, w.start, w.until, w.now, c.service, timeout=TIMEOUT)
    s = Sample(expected=len(rows), issue="empty" if not rows else "")
    s.fingerprint = digest([[str(v) for v in row.values()] for row in rows])
    if any(r["ref"] is None for r in rows):
        return Sample(issue="incomplete", expected=len(rows))
    if len(rows) > LIMIT or len({r["ref"] for r in rows}) != len(rows):
        return Sample(issue="incomplete")
    for r in rows:
        paid, end, started, confirmed = r["paid"], r["latest_paid"], r["started"], r["confirmed"]
        if not confirmed or confirmed < paid or confirmed > w.now:
            s.issue = "incomplete"
            continue
        s.latest = max(s.latest or paid, confirmed, started or paid)
        if (w.now - end).total_seconds() < 86400:
            s.issue = s.issue or "maturing"
        elif started is None or started < end or (started - paid).total_seconds() > 86400:
            s.issue = s.issue or "cause"
            s.unresolved[r["ref"]] = max(confirmed, end + timedelta(days=1), started or paid)
        else:
            s.counted += 1
            s.benefits.append(r["ref"])
    if s.counted:
        s.facts = {"n": s.counted, "late": 0}
    return s


async def coverage(
    conn: asyncpg.Connection, key: str, c: Cohort, w: Window, sample: Sample
) -> None:
    """A complete register read covers a closed period even when the last days were quiet."""
    if sample.issue or sample.through or not sample.latest or w.now < w.end:
        return
    if key == "speed" and w.end - sample.latest > timedelta(hours=c.max_age_hours):
        # Unlike operational registers, a timing producer can have stopped reporting.
        if not await conn.fetchval(
            "SELECT EXISTS (SELECT FROM workflow_analytics WHERE source=$1 "
            "AND timestamp>=$2 AND timestamp<=$3 AND execution_time_ms>0)",
            c.engine,
            w.end,
            w.now,
            timeout=TIMEOUT,
        ):
            return
    sample.through = w.end

"""Check the first processing start after full payment and verify unresolved causes."""

from __future__ import annotations

from datetime import datetime, timedelta

import asyncpg

from backend.app.services.hr import impact_observations
from backend.app.services.hr.impact import Viewer, digest
from backend.app.services.hr.impact_cohorts import Cohort, Window
from backend.app.services.hr.impact_native import LIMIT, TIMEOUT, Sample
from backend.app.services.hr.impact_receipts import AT, RECEIPTS
from backend.services.accounting.reconcile_service import STANDING_CONFIRMATION_SQL

# Service obligations survive cancellation and changes to account activity.
# Exclude only explicit non-customer markers. A possible alias or an
# unidentified client must never improve coverage by dropping a case.
_SERVICE_CLIENT = """
 CASE
   WHEN EXISTS (SELECT FROM unnest(array_append(c.tags::text[],c.status::text)) flag
      WHERE lower(btrim(flag)) IN ('test','sandbox','internal','spam','duplicate')) THEN false
   WHEN EXISTS (SELECT FROM unnest(array_append(c.tags::text[],c.status::text)) flag
      WHERE lower(flag) ~ '(test|sandbox|internal|spam|duplicate)') THEN NULL
   WHEN c.deleted_at IS NOT NULL OR nullif(btrim(c.status),'') IS NOT NULL THEN true
 END
"""

# Include delayed confirmations and cases whose payment cannot be placed.
# The before-update trigger touches practices.updated_at on every edit. An
# older unchanged paid case can predate this window. Never time a payment
# or award a timely start from the creation or modification timestamp.
_STALLS = f"""
WITH bounds AS (
 SELECT $1::timestamptz AS lo,$2::timestamptz AS hi,$3::timestamptz AS as_of
), touched AS MATERIALIZED (
 SELECT i.practice_id FROM invoices i CROSS JOIN bounds b
 WHERE i.paid_date>=b.lo AND i.paid_date<b.hi+interval '1 day'
   AND {AT}>=b.lo AND {AT}<b.hi
 UNION
 SELECT r.practice_id FROM reconciliation_log r JOIN practices p ON p.id=r.practice_id CROSS JOIN bounds b
 WHERE r.status_after='paid' AND r.status_before IS DISTINCT FROM 'paid'
   AND r.amount_applied_idr>0 AND r.reversal_of_id IS NULL
   AND (r.confirmed_at>=b.lo OR r.confirmed_at IS NULL)
   AND (r.confirmed_at<b.hi OR ((p.created_at IS NULL OR p.created_at<b.hi)
       AND NOT EXISTS (SELECT FROM invoices i WHERE i.practice_id=p.id AND i.paid_date IS NOT NULL)))
 UNION
 SELECT p.id FROM practices p CROSS JOIN bounds b
 WHERE p.payment_status='paid' AND (p.created_at IS NULL OR p.created_at<b.hi)
   AND (p.created_at IS NULL OR p.updated_at IS NULL OR p.updated_at<p.created_at OR p.updated_at>=b.lo)
   AND NOT EXISTS (SELECT FROM invoices i WHERE i.practice_id=p.id AND i.paid_date IS NOT NULL)
   AND NOT EXISTS (SELECT FROM reconciliation_log r WHERE r.practice_id=p.id
                   AND r.status_after='paid' AND r.status_before IS DISTINCT FROM 'paid'
                   AND r.confirmed_at<b.lo AND r.amount_applied_idr>0 AND ({STANDING_CONFIRMATION_SQL}))
), candidates AS (
 SELECT p.id,c.id AS client_id,p.paid_amount,p.payment_status,p.created_at,
        t.code,p.status,({_SERVICE_CLIENT}) AS eligible
 FROM touched v JOIN practices p ON p.id=v.practice_id
 LEFT JOIN practice_types t ON p.practice_type_id=t.id
 LEFT JOIN clients c ON p.client_id=c.id
), scope AS (
 -- Exclude only known other services or ineligible clients. Keep unknown
 -- cases in the audit but withhold the client match required for credit.
 SELECT id,CASE WHEN code=$4 AND eligible THEN client_id END AS client_id,
        paid_amount,payment_status,created_at,status
 FROM candidates WHERE (code=$4 OR code IS NULL) AND eligible IS NOT FALSE
)
{RECEIPTS}
SELECT encode(sha256(convert_to('case:'||s.practice::text,'UTF8')),'hex') AS ref,
       s.paid, s.upper_at AS latest_paid,s.checked AS confirmed,s.stamp,
       history.started,history.last_start,history.trail,delivery.delivered_at,
       CASE WHEN delivery.delivered_at<=history.closed_at
                  AND (history.conflict IS NULL OR history.conflict<history.closed_at)
            THEN history.closed_at END AS completed
  FROM settled s CROSS JOIN bounds b
  JOIN scope p ON p.id=s.practice
  LEFT JOIN practice_delivery_completions delivery
    ON p.status='completed' AND delivery.practice_id=p.id AND delivery.service_code=$4
   AND delivery.delivered_at BETWEEN s.checked AND b.as_of
 CROSS JOIN LATERAL (
   -- Confirm and link can start a waiting invoice themselves. Only independent
   -- origins qualify. Preserve every transition for the next review.
   SELECT min(changed_at) FILTER (WHERE new_status='on_process'
                                AND old_status IN ('inquiry','waiting_documents')) AS started,
          max(changed_at) FILTER (WHERE new_status='on_process') AS last_start,
          max(changed_at) FILTER (WHERE old_status='on_process' AND new_status='completed') AS closed_at,
          max(changed_at) FILTER (WHERE new_status IS DISTINCT FROM 'completed'
                                 OR old_status IS DISTINCT FROM 'on_process') AS conflict,
          encode(sha256(convert_to(string_agg(jsonb_build_array(
             extract(epoch FROM changed_at),old_status,new_status)::text,','
             ORDER BY changed_at,old_status,new_status),'UTF8')),'hex') AS trail
   FROM practice_status_log h
   WHERE h.practice_id=s.practice AND h.changed_at>=s.paid AND h.changed_at<=b.as_of
 ) history
 WHERE s.paid>=b.lo AND s.paid<b.hi AND NOT EXISTS (SELECT FROM gaps g WHERE g.practice=s.practice)
UNION ALL
SELECT NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL FROM (SELECT DISTINCT practice FROM gaps) invalid
ORDER BY ref LIMIT 5002
"""


async def stalls(conn: asyncpg.Connection, who: Viewer, month: str, c: Cohort, w: Window) -> Sample:
    rows = await conn.fetch(_STALLS, w.start, w.until, w.now, c.service, timeout=TIMEOUT)
    s = Sample(expected=len(rows), issue="empty" if not rows else "")
    s.fingerprint = digest([[str(v) for v in row.values()] for row in rows])
    if any(r["ref"] is None for r in rows):
        s.issue = "incomplete"
        s.counted = sum(r["ref"] is not None for r in rows)
        return s
    if len(rows) > LIMIT or len({r["ref"] for r in rows}) != len(rows):
        return Sample(issue="incomplete")
    unresolved: dict[str, datetime] = {}
    for r in rows:
        paid, end, started, confirmed = r["paid"], r["latest_paid"], r["started"], r["confirmed"]
        if not confirmed or confirmed < paid or confirmed > w.now:
            s.issue = "incomplete"
            continue
        # The first independent start decides timeliness. A separate delivery
        # and closure can also prove the case was already done by the deadline.
        completed = r["completed"]
        deadline = paid + timedelta(days=1)
        timely = (started is not None and end <= started <= deadline) or (
            completed is not None and end <= completed <= deadline
        )
        last = max(r["last_start"] or paid, completed or paid)
        s.latest = max(s.latest or paid, confirmed, last)
        if (w.now - end).total_seconds() < 86400:
            if s.issue != "incomplete":
                s.issue = "maturing"
        elif not timely:
            s.issue = s.issue or "cause"
            unresolved[r["ref"]] = max(confirmed, end + timedelta(days=1), last)
        else:
            s.counted += 1
            s.benefits.append(r["ref"])
    if s.counted:
        s.facts = {"n": s.counted, "late": 0}
    # A newly paid case can postpone the estimate without releasing valid
    # findings on other, already mature cases for use in another period.
    if not unresolved or s.issue not in {"cause", "maturing"}:
        return s
    source, events = await impact_observations.observation_window(conn, who, month, "stalls", w)
    if source.issue:
        return s
    by_case = {e["data"]["case"]: e["data"]["system"] for e in events}
    if len(by_case) != len(events) or by_case.keys() != unresolved.keys():
        return s
    if any(datetime.fromisoformat(e["at"]) < unresolved[e["data"]["case"]] for e in events):
        return s
    # A finding answers one question. The operating register, checked above,
    # determines completeness through close, even after a quiet last week.
    if source.latest and s.latest:
        s.latest = max(s.latest, source.latest)
    s.fingerprint = digest([s.fingerprint, source.fingerprint])
    s.benefits.extend(unresolved)
    s.benefits.extend(e["ref"] for e in events)
    s.counted += len(events)
    s.facts = {"n": s.counted, "late": sum(by_case.values())}
    if s.issue != "maturing":
        s.issue = "" if s.counted == s.expected else "incomplete"
    return s

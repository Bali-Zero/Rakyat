"""Read first purchases from the single-invoice practice register. No financial writes."""

from __future__ import annotations

from datetime import date, datetime, time

import asyncpg

from backend.app.services.hr.impact import BALI, digest
from backend.app.services.hr.impact_attribution import MATCHED_HANDOFFS
from backend.app.services.hr.impact_cohorts import Cohort, Window
from backend.app.services.hr.impact_native import LIMIT, TIMEOUT, Sample
from backend.services.accounting.invoice_balance import PAID_IDR_SQL
from backend.services.accounting.reconcile_service import STANDING_CONFIRMATION_SQL

# Bank transfers store a date at midnight UTC, not the instant of payment.
_DAY = "(i.paid_date AT TIME ZONE 'UTC')"
_BANK = f"{_DAY}=date_trunc('day',{_DAY})"
AT = f"(CASE WHEN {_BANK} THEN {_DAY} AT TIME ZONE 'Asia/Makassar' ELSE i.paid_date END)"

# Migration 125 enforces one invoice per practice. Verify that shape before
# using the shared legacy balance, even on a restore without the constraint.
# A paid state, standing full confirmation and covered bill must agree.
# Materialize invoice evidence once. Repeating the full audit inside each link
# can consume the entire read budget on a dense cohort.
RECEIPTS = f"""
, bills AS (
 SELECT p.id AS practice,i.id AS invoice,i.created_at AS issued,{AT} AS paid,{_BANK} AS day_only,
        p.payment_status='paid' AS marked,
        jsonb_build_array(p.id,p.client_id,i.amount_idr,i.pph_expected_idr,
                          i.paid_amount_idr,p.paid_amount) AS basis,
        {PAID_IDR_SQL}>=i.amount_idr-coalesce(i.pph_expected_idr,0) AS covered,
        count(i.id) OVER (PARTITION BY p.id)=1 AND p.client_id=i.client_id
        AND p.created_at<=i.created_at AND i.amount_idr>coalesce(i.pph_expected_idr,0)
        AND coalesce(i.pph_expected_idr,0)>=0 AS supported,
        p.created_at AS opened
 FROM scope p LEFT JOIN invoices i ON i.practice_id=p.id
), changes AS (
 SELECT r.id,r.practice_id AS practice,r.invoice_ids,r.confirmed_at AS checked,
        r.status_after='partial' AS deposit,r.amount_applied_idr AS applied,
        r.status_before IS NOT DISTINCT FROM 'partial' AS needs_deposit,
        r.status_after='paid' AND r.status_before IS DISTINCT FROM 'paid' AS closes,
        ({STANDING_CONFIRMATION_SQL}) AS standing,
        EXISTS (SELECT FROM reconciliation_log u WHERE u.reversal_of_id=r.id) AS reversed
 FROM scope p JOIN reconciliation_log r ON r.practice_id=p.id
 WHERE r.status_after IN ('partial','paid') AND r.reversal_of_id IS NULL
   AND r.amount_applied_idr>0
), closing AS (
 SELECT DISTINCT ON (practice) * FROM changes WHERE closes AND NOT reversed
 ORDER BY practice,checked,id
), evidence AS MATERIALIZED (
 SELECT c.practice,i.invoice,c.checked,c.id,
        bool_and(coalesce(r.standing AND r.checked BETWEEN i.issued AND b.as_of
              AND jsonb_typeof(r.invoice_ids)='array'
              AND r.invoice_ids @> jsonb_build_array(i.invoice)
              AND r.invoice_ids <@ jsonb_build_array(i.invoice)
              AND (r.deposit=((r.checked,r.id)<(c.checked,c.id))),false))
        AND (NOT c.needs_deposit OR bool_or(r.deposit)) AS linked,
        string_agg(concat_ws(':',r.id,r.applied,r.deposit,r.closes,extract(epoch FROM r.checked)),',' ORDER BY r.id) AS postings
 FROM closing c JOIN changes r ON r.practice=c.practice AND NOT r.reversed
 JOIN bills i ON i.practice=c.practice CROSS JOIN bounds b
 GROUP BY c.practice,i.invoice,c.checked,c.id,c.needs_deposit
), audit AS (
 SELECT i.practice,i.issued,i.paid,e.id,e.checked,
        CASE WHEN i.day_only THEN least(e.checked,i.paid+interval '1 day') ELSE i.paid END AS upper_at,
        encode(sha256(convert_to(concat_ws(':',i.invoice,i.basis,e.postings,
             extract(epoch FROM i.issued),extract(epoch FROM i.paid)),'UTF8')),'hex') AS stamp,
        coalesce(i.marked AND i.supported AND i.covered AND e.linked AND i.paid<=e.checked
          AND NOT EXISTS (
            SELECT FROM changes old JOIN reconciliation_log u ON u.reversal_of_id=old.id
            WHERE old.practice=i.practice AND (old.checked,old.id)<(e.checked,e.id)
              AND (u.confirmed_at,u.id)>(e.checked,e.id)
          ),false) AS complete
 FROM bills i LEFT JOIN evidence e ON e.practice=i.practice AND e.invoice IS NOT DISTINCT FROM i.invoice
 CROSS JOIN bounds b
 WHERE (i.marked OR e.id IS NOT NULL OR (i.paid IS NOT NULL AND i.covered))
   AND (i.paid<b.hi OR e.checked<b.hi OR
        (i.paid IS NULL AND (i.opened IS NULL OR i.opened<b.hi)))
), gaps AS (
 SELECT DISTINCT practice FROM audit WHERE NOT complete
), settled AS (
 SELECT a.* FROM audit a CROSS JOIN bounds b WHERE a.complete AND a.paid<b.hi
)
"""

# All services can establish an earlier customer relationship. Only a
# qualifying first purchase after the matched handoff can earn credit.
_PAID = (
    MATCHED_HANDOFFS
    + f"""
   AND EXISTS (
     SELECT FROM practices p JOIN practice_types t ON t.id=p.practice_type_id
     WHERE p.client_id=c.id AND t.code=$3 AND p.status NOT IN ('cancelled','canceled')
       AND ((p.created_at>=l.created_at AND (p.created_at<$4 OR EXISTS (
               SELECT FROM invoices i WHERE i.practice_id=p.id AND {AT}<$4)))
            OR (p.created_at IS NULL AND p.payment_status='paid'))
   )
)
, bounds AS (
 SELECT $6::timestamptz AS lo,$4::timestamptz AS hi,$7::timestamptz AS as_of
), scope AS (
 SELECT p.id,p.client_id,p.paid_amount,p.payment_status,p.created_at,p.status,t.code
 FROM practices p LEFT JOIN practice_types t ON p.practice_type_id=t.id
 WHERE p.client_id IN (SELECT person FROM links)
)
{RECEIPTS}
, purchases AS (
 SELECT l.person,s.*,
        coalesce(s.issued>=greatest(l.matched,l.converted) AND p.created_at>=l.touched
          AND p.code=$3 AND p.status NOT IN ('cancelled','canceled')
          AND s.paid>=greatest(l.matched,l.converted),false) AS attributable,
        p.code=$3 AND p.status NOT IN ('cancelled','canceled') AND p.created_at>=l.touched
          AND s.issued>=greatest(l.matched,l.converted)
          AND s.paid<greatest(l.matched,l.converted)
          AND s.upper_at>=greatest(l.matched,l.converted)
          AND (s.paid AT TIME ZONE 'Asia/Makassar')::date =
              (greatest(l.matched,l.converted) AT TIME ZONE 'Asia/Makassar')::date AS uncertain
 FROM settled s JOIN scope p ON p.id=s.practice JOIN links l ON l.person=p.client_id
), first_purchase AS (
 SELECT DISTINCT ON (person) * FROM purchases ORDER BY person,paid,upper_at,checked,id
), undone AS MATERIALIZED (
 SELECT p.client_id,r.checked,u.confirmed_at
 FROM changes r JOIN reconciliation_log u ON u.reversal_of_id=r.id
 JOIN scope p ON p.id=r.practice CROSS JOIN bounds b
 WHERE r.reversed AND r.closes AND p.code=$3
   AND u.confirmed_at>=greatest(r.checked,b.lo) AND u.confirmed_at<b.hi
), missing_clients AS MATERIALIZED (
 SELECT p.client_id FROM gaps g JOIN scope p ON p.id=g.practice
), opportunities AS (
 SELECT l.person,l.link,l.matched,l.converted,l.confirmed,f.stamp,f.paid,
    (SELECT max(u.confirmed_at) FROM undone u
      WHERE u.client_id=l.person AND u.checked>=l.matched) AS reversed_at,
    CASE WHEN l.eligible AND l.confirmed AND f.attributable THEN f.checked END AS settled,
    l.eligible IS NULL OR EXISTS (SELECT FROM missing_clients m WHERE m.client_id=l.person)
    OR EXISTS (SELECT FROM purchases x WHERE x.person=l.person
                AND x.paid<=f.upper_at
                AND (x.paid AT TIME ZONE 'Asia/Makassar')::date=(f.paid AT TIME ZONE 'Asia/Makassar')::date
                AND (x.uncertain OR x.attributable<>f.attributable)) AS ambiguous
 FROM links l CROSS JOIN bounds b LEFT JOIN first_purchase f ON f.person=l.person
 WHERE f.paid IS NULL OR f.paid>=b.lo
 LIMIT 5001
)
SELECT count(*) AS total,count(settled) AS paid,greatest(max(matched),max(settled),max(reversed_at)) AS latest,
       count(*) FILTER (WHERE ambiguous) AS missing,
       count(*) FILTER (WHERE NOT confirmed) AS unproven,
       array_agg(encode(sha256(convert_to('first:'||person::text,'UTF8')),'hex')
                 ORDER BY person) FILTER (WHERE settled IS NOT NULL) AS refs,
       encode(sha256(convert_to(string_agg(concat_ws(':',link,stamp,ambiguous,extract(epoch FROM matched),
               extract(epoch FROM converted),extract(epoch FROM paid),extract(epoch FROM settled),extract(epoch FROM reversed_at)),',' ORDER BY link),'UTF8')),'hex') AS stamp
 FROM opportunities
"""
)


async def payments(conn: asyncpg.Connection, c: Cohort, w: Window, launch: date) -> Sample:
    assert w.baseline and w.before_end
    result = Sample()
    stamps = []
    for base, lo, hi in ((False, w.start, w.until), (True, w.baseline, w.before_end)):
        # Give the comparison the same pre-window time to accumulate open opportunities.
        first = lo - (w.start - datetime.combine(launch, time.min, tzinfo=BALI))
        row = await conn.fetchrow(
            _PAID, c.article, c.journey, c.service, hi, first, lo, w.now, timeout=TIMEOUT
        )
        n = row["total"]
        if not n:
            result.issue = result.issue or ("baseline" if base else "empty")
        if n > LIMIT:
            return Sample(issue="incomplete")
        if row["unproven"]:
            return Sample(issue="handoff")
        stamps.append(row["stamp"])
        result.expected += n
        result.counted += n - row["missing"]
        if row["missing"]:
            result.issue = "incomplete"
        if base:
            result.facts.update(base_n=n, before=row["paid"])
        else:
            result.facts.update(n=n, after=row["paid"], attributed=row["paid"])
            result.latest = row["latest"]
            result.benefits = row["refs"] or []
    result.fingerprint = digest(stamps)
    return result

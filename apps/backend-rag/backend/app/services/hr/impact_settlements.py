"""Measure only complete, standing receipts. This module never changes a financial record."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import asyncpg

from backend.app.services.hr import impact_observations
from backend.app.services.hr.impact import BALI, Viewer, digest
from backend.app.services.hr.impact_attribution import MATCHED_HANDOFFS
from backend.app.services.hr.impact_cohorts import Cohort, Window
from backend.app.services.hr.impact_native import ELIGIBLE_CLIENT, LIMIT, TIMEOUT, Sample
from backend.services.accounting.invoice_balance import PAID_IDR_SQL
from backend.services.accounting.reconcile_service import STANDING_CONFIRMATION_SQL

# Reconciliation saves a statement *date* at UTC midnight. For these entries we
# know the Bali day, with confirmation providing a tighter upper bound.
_DAY = "(i.paid_date AT TIME ZONE 'UTC')"
_BANK = f"{_DAY}=date_trunc('day',{_DAY})"
_AT = f"(CASE WHEN {_BANK} THEN {_DAY} AT TIME ZONE 'Asia/Makassar' ELSE i.paid_date END)"

# Both callers provide bounds and a scope of practices. Keep every distinct
# invoice link until the whole receipt is validated, including late postings.
# Attach standing partial postings to the closing confirmation. An add-on
# must be backed but cannot start the clock again. A zero-amount link alone
# cannot date a settlement, especially if it rewrote the invoice date.
_RECEIPTS = f"""
, bills AS (
 SELECT p.id AS practice,i.id,i.created_at,{_AT} AS at,{_BANK} AS day_only,
        i.paid_date IS NULL AND coalesce(i.paid_amount_idr,0)=0 AS cleared,
        p.payment_status='paid' AND p.client_id=i.client_id AND p.created_at IS NOT NULL
        AND p.created_at<=i.created_at
        AND i.amount_idr>coalesce(i.pph_expected_idr,0) AND coalesce(i.pph_expected_idr,0)>=0
        AND CASE WHEN count(*) OVER(PARTITION BY p.id)=1 THEN {PAID_IDR_SQL}
                 ELSE coalesce(i.paid_amount_idr,0) END
            >=i.amount_idr-coalesce(i.pph_expected_idr,0) AS covered
 FROM scope p JOIN invoices i ON i.practice_id=p.id
), changes AS (
 SELECT r.id,r.practice_id AS practice,r.invoice_ids,r.confirmed_at AS checked,
        r.status_after='partial' AS deposit,
        r.status_before IS NOT DISTINCT FROM 'partial' AS needs_deposit,
        r.status_after='paid' AND r.status_before IS DISTINCT FROM 'paid' AS closes,
        ({STANDING_CONFIRMATION_SQL}) AS standing,
        EXISTS (SELECT FROM reconciliation_log undo WHERE undo.reversal_of_id=r.id) AS reversed
 FROM scope p JOIN reconciliation_log r ON r.practice_id=p.id CROSS JOIN bounds b
 WHERE r.status_after IN ('partial','paid') AND r.reversal_of_id IS NULL
   AND r.amount_applied_idr>0 AND (r.confirmed_at IS NULL OR r.confirmed_at<=b.as_of)
), bill_links AS (
 SELECT r.*,link.value AS invoice
 FROM changes r LEFT JOIN LATERAL (
    SELECT DISTINCT value FROM jsonb_array_elements(
       CASE WHEN jsonb_typeof(r.invoice_ids)='array' THEN r.invoice_ids ELSE '[]'::jsonb END)
 ) link ON true
 WHERE NOT r.reversed
), support AS (
 SELECT r.id,r.practice,r.checked,r.closes,r.needs_deposit,a.invoice AS link,
        min(a.checked) AS first_check,max(a.checked) AS last_check,bool_or(a.deposit) AS deposit,
        bool_and(coalesce(a.standing AND a.checked IS NOT NULL AND
            (a.id=r.id OR (a.checked,a.id)<(r.checked,r.id)),false)) AS valid,
        string_agg(concat_ws(':',a.id,extract(epoch FROM a.checked)),',' ORDER BY a.id) AS postings
 FROM changes r JOIN bill_links a ON a.practice=r.practice AND
      (a.id=r.id OR (r.closes AND a.deposit))
 WHERE NOT r.deposit AND NOT r.reversed
 GROUP BY r.id,r.practice,r.checked,r.closes,r.needs_deposit,a.invoice
), parts AS (
 SELECT a.id,a.practice,a.checked,a.closes,a.needs_deposit,a.deposit,a.postings,
        i.id AS invoice,i.created_at,i.at,
        CASE WHEN i.day_only THEN least(a.last_check,i.at+interval '1 day') ELSE i.at END AS latest,
        coalesce(a.valid AND i.covered AND i.at<=a.last_check
            AND i.created_at<=a.first_check,false) AS valid
 FROM support a LEFT JOIN bills i ON i.practice=a.practice AND to_jsonb(i.id)=a.link
), receipts AS (
 SELECT id,practice,checked,closes,
        bool_and(valid) AND (NOT needs_deposit OR bool_or(deposit)) AS complete,
        min(created_at) AS issued,min(at) AS earliest,max(at) AS paid,max(latest) AS upper_at,
        encode(sha256(convert_to(string_agg(concat_ws(':',postings,invoice,extract(epoch FROM created_at),
                  extract(epoch FROM at),extract(epoch FROM latest)),',' ORDER BY invoice),'UTF8')),'hex') AS stamp
 FROM parts GROUP BY id,practice,checked,closes,needs_deposit
), gaps AS (
 SELECT r.practice FROM receipts r JOIN scope p ON p.id=r.practice CROSS JOIN bounds b
 WHERE NOT r.complete AND (r.checked IS NULL OR r.checked<b.hi OR r.earliest<b.hi
     OR (r.earliest IS NULL AND (p.created_at IS NULL OR p.created_at<b.hi)))
 UNION ALL
 SELECT p.id FROM scope p CROSS JOIN bounds b
 WHERE p.payment_status='paid' AND (p.created_at IS NULL OR p.created_at<b.hi)
   AND NOT EXISTS (SELECT FROM receipts r WHERE r.practice=p.id AND r.closes)
 UNION ALL
 SELECT i.practice FROM bills i JOIN scope p ON p.id=i.practice CROSS JOIN bounds b
 WHERE p.payment_status='paid' AND i.at<b.hi
   AND NOT EXISTS (SELECT FROM parts a WHERE a.practice=i.practice AND a.invoice=i.id)
 UNION ALL
 -- Every bill already issued by the closing must be in its evidence, even if
 -- an undo has cleared its date. Only a fully undone earlier cycle is exempt.
 SELECT r.practice FROM receipts r JOIN bills i ON i.practice=r.practice CROSS JOIN bounds b
 WHERE r.closes AND (r.checked<b.hi OR r.earliest<b.hi)
   AND (i.created_at IS NULL OR i.created_at<=r.checked)
   AND NOT EXISTS (SELECT FROM parts a WHERE a.id=r.id AND a.invoice=i.id)
   AND NOT (i.cleared AND coalesce((
       SELECT v.closes AND EXISTS (SELECT FROM reconciliation_log u WHERE u.reversal_of_id=v.id
                       AND (u.confirmed_at,u.id)>(v.checked,v.id)
                       AND (u.confirmed_at,u.id)<(r.checked,r.id))
       FROM changes v WHERE v.practice=r.practice AND v.invoice_ids @> jsonb_build_array(i.id)
         AND (v.checked,v.id)<(r.checked,r.id)
       ORDER BY v.checked DESC,v.id DESC LIMIT 1
   ),false))
), settled AS (
 SELECT DISTINCT ON (practice) * FROM receipts r CROSS JOIN bounds b
 WHERE r.closes AND r.complete AND r.paid<b.hi
 ORDER BY practice,paid,upper_at,checked,id
)
"""

# Include a case touched during the period even if its receipt was confirmed
# later. Inspect its older receipts too, so an add-on cannot restart the clock.
_STALLS = f"""
WITH bounds AS (
 SELECT $1::timestamptz AS lo,$2::timestamptz AS hi,$3::timestamptz AS as_of
), touched AS MATERIALIZED (
 SELECT i.practice_id FROM invoices i CROSS JOIN bounds b
 WHERE i.paid_date>=b.lo AND i.paid_date<b.hi+interval '1 day'
   AND {_AT}>=b.lo AND {_AT}<b.hi
 UNION
 SELECT r.practice_id FROM reconciliation_log r CROSS JOIN bounds b
 WHERE r.confirmed_at>=b.lo AND r.confirmed_at<b.hi
   AND r.status_after='paid' AND r.status_before IS DISTINCT FROM 'paid'
   AND r.amount_applied_idr>0 AND r.reversal_of_id IS NULL
 UNION
 SELECT p.id FROM practices p CROSS JOIN bounds b
 WHERE p.payment_status='paid' AND ((p.created_at>=b.lo AND p.created_at<b.hi)
     OR (p.created_at IS NULL
        AND NOT EXISTS (SELECT FROM invoices i WHERE i.practice_id=p.id AND i.paid_date IS NOT NULL)
        AND NOT EXISTS (SELECT FROM reconciliation_log r WHERE r.practice_id=p.id
            AND r.status_after='paid' AND r.status_before IS DISTINCT FROM 'paid'
            AND r.confirmed_at IS NOT NULL AND r.amount_applied_idr>0 AND ({STANDING_CONFIRMATION_SQL}))))
), scope AS (
 SELECT p.id,p.client_id,p.paid_amount,p.payment_status,p.created_at
 FROM touched v JOIN practices p ON p.id=v.practice_id
 JOIN practice_types t ON p.practice_type_id=t.id
 JOIN clients c ON p.client_id=c.id
 WHERE {ELIGIBLE_CLIENT} AND t.code=$4
)
{_RECEIPTS}
SELECT encode(sha256(convert_to('case:'||s.practice::text,'UTF8')),'hex') AS ref,
       s.paid, s.upper_at AS latest_paid,s.checked AS confirmed,s.stamp,
       (SELECT min(h.changed_at) FROM practice_status_log h
         WHERE h.practice_id=s.practice AND h.new_status='on_process'
           AND h.changed_at>=s.paid AND h.changed_at<=s.as_of) AS started
  FROM settled s WHERE s.paid>=s.lo AND NOT EXISTS (SELECT FROM gaps g WHERE g.practice=s.practice)
UNION ALL
SELECT NULL, NULL, NULL, NULL, NULL, NULL FROM (SELECT DISTINCT practice FROM gaps) invalid
ORDER BY ref LIMIT 5002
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
               SELECT FROM invoices i WHERE i.practice_id=p.id AND {_AT}<$4)))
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
{_RECEIPTS}
, purchases AS (
 SELECT l.person,s.*,
        coalesce(s.issued>=greatest(l.matched,l.converted) AND p.created_at>=l.touched
          AND p.code=$3 AND p.status NOT IN ('cancelled','canceled')
          AND s.paid>=greatest(l.matched,l.converted),false) AS attributable,
        p.code=$3 AND p.status NOT IN ('cancelled','canceled') AND p.created_at>=l.touched
          AND s.paid<greatest(l.matched,l.converted)
          AND s.upper_at>=greatest(l.matched,l.converted)
          AND (s.paid AT TIME ZONE 'Asia/Makassar')::date =
              (greatest(l.matched,l.converted) AT TIME ZONE 'Asia/Makassar')::date AS uncertain
 FROM settled s JOIN scope p ON p.id=s.practice JOIN links l ON l.person=p.client_id
), first_purchase AS (
 SELECT DISTINCT ON (person) * FROM purchases ORDER BY person,paid,upper_at,checked,id
), opportunities AS (
 SELECT l.person,l.link,l.matched,l.converted,f.stamp,f.paid,
    (SELECT max(u.confirmed_at) FROM changes r
      JOIN scope p ON p.id=r.practice
      JOIN reconciliation_log u ON u.reversal_of_id=r.id
      WHERE p.client_id=l.person AND p.code=$3 AND r.closes AND r.checked>=l.matched
        AND u.confirmed_at>=greatest(r.checked,b.lo) AND u.confirmed_at<b.hi) AS reversed_at,
    CASE WHEN f.attributable THEN f.checked END AS settled,
    EXISTS (SELECT FROM gaps g JOIN scope p ON p.id=g.practice WHERE p.client_id=l.person)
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
       array_agg(encode(sha256(convert_to('first:'||person::text,'UTF8')),'hex')
                 ORDER BY person) FILTER (WHERE settled IS NOT NULL) AS refs,
       encode(sha256(convert_to(string_agg(concat_ws(':',link,stamp,ambiguous,extract(epoch FROM matched),
               extract(epoch FROM converted),extract(epoch FROM paid),extract(epoch FROM settled),extract(epoch FROM reversed_at)),',' ORDER BY link),'UTF8')),'hex') AS stamp
 FROM opportunities
"""
)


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
        s.latest = max(s.latest or paid, confirmed, started or paid)
        if (w.now - end).total_seconds() < 86400:
            if s.issue != "incomplete":
                s.issue = "maturing"
        elif started is None or started < end or (started - paid).total_seconds() > 86400:
            s.issue = s.issue or "cause"
            unresolved[r["ref"]] = max(confirmed, end + timedelta(days=1), started or paid)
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

"""Require a matched handoff, authenticated conversion and linked service. Never score traffic."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import asyncpg

from backend.app.services.hr.impact import BALI, digest
from backend.app.services.hr.impact_cohorts import Cohort, Window
from backend.app.services.hr.impact_native import (
    DAY_ONLY,
    FULL,
    LIMIT,
    PAID_AT,
    STANDING,
    TIMEOUT,
    Sample,
)

# A user-supplied slug alone is not an attribution. The handoff join is stamped by the
# server. Only a CRM match to the same authenticated client and a real service qualify.
# Currency, phone, session, invoice and client values never leave this query.
_LINKS = """
WITH links AS (
 SELECT DISTINCT l.id,l.created_at AS touched,l.matched_at AS matched,c.id AS person,
        encode(sha256(convert_to('visit:'||l.id,'UTF8')),'hex') AS link
 FROM lead_intents l
 JOIN clients c ON c.id::text=l.matched_client_id
 JOIN funnel_attributions a ON a.client_id=c.uuid
     AND encode(sha256(convert_to(a.session_id,'UTF8')),'hex')=l.context->>'funnel_session_sha256'
 JOIN funnel_sessions s ON s.session_id=a.session_id AND s.converted_to_client_id=c.uuid
 WHERE l.source='article' AND l.context->>'slug'=$1
   AND a.first_funnel::text=$2 AND a.first_touch_at<=l.created_at
   AND a.converted_at>=l.created_at AND a.converted_at<$4
   AND l.matched_at>=l.created_at AND l.matched_at<l.expires_at AND l.matched_at<$4
   AND l.created_at>=$5 AND l.whatsapp_url<>''
   AND c.created_at BETWEEN l.created_at AND l.matched_at
   AND (c.first_contact_date IS NULL OR c.first_contact_date>=l.created_at)
   AND c.deleted_at IS NULL AND c.status IN ('active','lead','prospect','client')
   AND c.phone_normalized IS NOT NULL AND c.phone_normalized<>''
   AND NOT EXISTS (SELECT 1 FROM unnest(c.tags) tag
                   WHERE lower(tag) ~ '(spam|test|duplicate|sandbox|internal)')
   AND NOT EXISTS (SELECT 1 FROM clients old WHERE old.phone_normalized=c.phone_normalized
                   AND old.id<>c.id AND old.created_at<=c.created_at)
   AND NOT EXISTS (SELECT 1 FROM lead_intents prior
                   WHERE prior.matched_client_id=l.matched_client_id
                   AND (prior.created_at,prior.id)<(l.created_at,l.id))
   AND EXISTS (SELECT 1 FROM practices p JOIN practice_types t ON t.id=p.practice_type_id
               WHERE p.client_id=c.id AND t.code=$3 AND p.created_at>=l.created_at
                 AND p.created_at<$4 AND p.status NOT IN ('cancelled','canceled'))
)
"""
# Carry new unpaid handoffs forward inside the agreed observation period. The
# denominator is the conversion opportunity set, never the number of invoices.
_PAID = (
    _LINKS
    + f"""
, opportunities AS (
 SELECT l.person,l.link,l.matched,
   (SELECT min({PAID_AT}) FROM invoices i JOIN practices p ON p.id=i.practice_id AND p.client_id=i.client_id
    JOIN reconciliation_log r ON r.practice_id=p.id
    WHERE i.client_id=l.person AND {PAID_AT}<$4 AND r.confirmed_at<=$7
      AND {FULL} AND {STANDING}) AS first_paid
 FROM links l
), receipts AS (
 SELECT o.person,o.link,o.matched,
   (SELECT min(r.confirmed_at)
    FROM invoices i JOIN practices p ON p.id=i.practice_id AND p.client_id=i.client_id
    JOIN practice_types t ON p.practice_type_id=t.id AND t.code=$3
    JOIN reconciliation_log r ON r.practice_id=p.id
    WHERE i.client_id=o.person AND {PAID_AT}=o.first_paid AND i.created_at>=o.matched
      AND p.status NOT IN ('cancelled','canceled') AND {PAID_AT}>=$6
      AND ({PAID_AT}>=o.matched OR
           ({DAY_ONLY}
            AND (i.paid_date AT TIME ZONE 'Asia/Makassar')::date =
                (o.matched AT TIME ZONE 'Asia/Makassar')::date))
      AND r.confirmed_at>=greatest(o.matched,o.first_paid,i.created_at) AND r.confirmed_at<=$7 AND {FULL} AND {STANDING}
   ) AS settled
 FROM opportunities o WHERE o.first_paid IS NULL OR o.first_paid>=$6
 LIMIT 5001
)
SELECT count(*) AS total,count(settled) AS paid, greatest(max(matched),max(settled)) AS latest,
       array_agg(encode(sha256(convert_to('first:'||person::text,'UTF8')),'hex')
                 ORDER BY person) FILTER (WHERE settled IS NOT NULL) AS refs,
       encode(sha256(convert_to(string_agg(link||':'||
              coalesce(extract(epoch FROM settled)::text,'-'),',' ORDER BY link),'UTF8')),'hex') AS stamp
 FROM receipts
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
        stamps.append(row["stamp"])
        result.counted += n
        if base:
            result.facts.update(base_n=n, before=row["paid"])
        else:
            result.facts.update(n=n, after=row["paid"], attributed=row["paid"])
            result.latest = row["latest"]
            result.benefits = row["refs"] or []
    result.expected = result.counted
    result.fingerprint = digest(stamps)
    return result


async def qualified(
    conn: asyncpg.Connection, c: Cohort, w: Window, through: datetime
) -> dict[str, datetime]:
    assert w.baseline and w.before_end
    matched = {}
    # A new handoff between publications belongs to the next census.
    stop = min(w.until, through + timedelta(microseconds=1))
    for lo, hi in ((w.baseline, w.before_end), (w.start, stop)):
        rows = await conn.fetch(
            _LINKS + "SELECT link,touched FROM links LIMIT 5001",
            c.article,
            c.journey,
            c.service,
            hi,
            lo,
            timeout=TIMEOUT,
        )
        if len(rows) > LIMIT:
            raise ValueError
        matched.update({row["link"]: row["touched"] for row in rows})
    return matched

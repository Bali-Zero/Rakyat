"""Require a matched handoff, authenticated conversion and linked service. Never score traffic."""

from __future__ import annotations

from datetime import datetime, timedelta

import asyncpg

from backend.app.services.hr.impact_cohorts import Cohort, Window
from backend.app.services.hr.impact_native import ACTIVE_CLIENT, CLIENT_MARKERS, LIMIT, TIMEOUT

# A user-supplied slug alone is not an attribution. The handoff join is stamped by the
# server. Only a CRM match to the same authenticated client and a real service qualify.
# Preserve unproven opportunities in both windows. Silently dropping them could
# improve a comparison. The generated link only shows intent. The matching CRM
# receipt records that the inbound message carried this exact code.
# A visit expires after 90 days and its row may be gone, while a comparison may look back
# 366: the link with the client stays and is enough. A visit still there must name the same client.
# Currency, phone, session, invoice and client values never leave this query.
MATCHED_HANDOFFS = f"""
WITH links AS (
 SELECT DISTINCT l.id,l.created_at AS touched,l.matched_at AS matched,c.id AS person,
        marker.eligible, min(a.converted_at) OVER (PARTITION BY l.id) AS converted,
        coalesce(
          c.lead_metadata->>'match_method'='lead_id'
          AND c.lead_metadata->>'lead_intent_id'=l.id
          AND c.lead_metadata->>'source_app'=l.source
          AND c.lead_metadata->'context'=l.context
          AND substring(l.whatsapp_url FROM
            '^https://wa[.]me/[0-9]+[?]text=[^&#[:space:]]+%0ALead%20ID%3A%20(li_[a-z0-9]{{6,20}})$')=l.id,
          false) AS confirmed,
        encode(sha256(convert_to('visit:'||l.id,'UTF8')),'hex') AS link
 FROM lead_intents l
 JOIN clients c ON c.id::text=l.matched_client_id
 {CLIENT_MARKERS}
 JOIN funnel_attributions a ON a.client_id=c.uuid
     AND encode(sha256(convert_to(a.session_id,'UTF8')),'hex')=l.context->>'funnel_session_sha256'
 WHERE l.source='article' AND l.context->>'slug'=$1
   AND a.first_funnel::text=$2 AND a.first_touch_at<=l.created_at
   AND a.converted_at>=l.created_at AND a.converted_at<$4
   AND l.matched_at>=l.created_at AND l.matched_at<l.expires_at AND l.matched_at<$4
   AND l.created_at>=$5
   AND NOT EXISTS (SELECT 1 FROM funnel_sessions s WHERE s.session_id=a.session_id
                   AND s.converted_to_client_id IS DISTINCT FROM c.uuid)
   AND c.created_at BETWEEN l.created_at AND l.matched_at
   AND (c.first_contact_date IS NULL OR c.first_contact_date>=l.created_at)
   AND {ACTIVE_CLIENT} AND marker.eligible IS NOT FALSE
   AND c.phone_normalized IS NOT NULL AND c.phone_normalized<>''
   AND NOT EXISTS (SELECT 1 FROM clients old WHERE old.phone_normalized=c.phone_normalized
                   AND old.id<>c.id AND old.created_at<=c.created_at)
   AND NOT EXISTS (SELECT 1 FROM lead_intents prior
                   WHERE prior.matched_client_id=l.matched_client_id
                   AND (prior.created_at,prior.id)<(l.created_at,l.id))
"""
QUALIFIED_LINKS = (
    MATCHED_HANDOFFS
    + """
   AND EXISTS (SELECT 1 FROM practices p JOIN practice_types t ON t.id=p.practice_type_id
               WHERE p.client_id=c.id AND t.code=$3 AND p.created_at>=l.created_at
                 AND p.created_at<$4 AND p.status NOT IN ('cancelled','canceled'))
)
"""
)


async def qualified(
    conn: asyncpg.Connection, c: Cohort, w: Window, through: datetime
) -> tuple[dict[str, datetime], str]:
    assert w.baseline and w.before_end
    matched = {}
    # A new handoff between publications belongs to the next census.
    stop = min(w.until, through + timedelta(microseconds=1))
    for lo, hi in ((w.baseline, w.before_end), (w.start, stop)):
        rows = await conn.fetch(
            QUALIFIED_LINKS + "SELECT link,touched,confirmed,eligible FROM links LIMIT 5001",
            c.article,
            c.journey,
            c.service,
            hi,
            lo,
            timeout=TIMEOUT,
        )
        if len(rows) > LIMIT:
            return {}, "incomplete"
        if any(not row["confirmed"] for row in rows):
            return {}, "handoff"
        if any(not row["eligible"] for row in rows):
            return {}, "incomplete"
        matched.update({row["link"]: row["touched"] for row in rows})
    return matched, ""

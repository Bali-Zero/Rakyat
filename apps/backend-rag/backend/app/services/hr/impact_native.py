"""Read-only, cohort-specific queries. Return aggregates and opaque digests, never identities."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

import asyncpg

from backend.app.services.hr.impact import digest
from backend.app.services.hr.impact_cohorts import Cohort, Window
from backend.services.portal._document_visibility import document_visibility_clause
from backend.services.portal.portal_profile_service import PLACEHOLDER_PIN_HASH

ACTIVE_CLIENT = "c.deleted_at IS NULL AND c.status IN ('active','lead','prospect','client')"

# One row per client, even without tags. Explicit exclusions take precedence.
# A possible marker is neither a reason to shrink the sample nor proof that
# a client qualifies. Words like "latest" contain no separate marker.
_MARKER = "(spam|test|duplicate|sandbox|internal)"
# Variants are reasons to check, never sufficient to exclude a customer.
# Bound both sides of each whole compound, including unseparated account labels.
_ACCOUNT = "(accounts?|users?|clients?|customers?|profiles?|teams?|candidates?|leads?)"
_POSSIBLE_MARKER = (
    f"(({_MARKER}|qa{_MARKER}|qa|synthetic){_ACCOUNT}?|tests|testing|testers?"
    "|duplicates|duplicated|spammers?|sandboxed|portal[^[:alpha:]]*pilots?)"
)
CLIENT_MARKERS = f"""
 CROSS JOIN LATERAL (
   SELECT CASE
     WHEN bool_or(lower(flag) ~ '^[[:space:]]*{_MARKER}[[:space:]]*$') THEN false
     WHEN bool_or(lower(flag) ~ '(^|[^[:alpha:]]){_POSSIBLE_MARKER}([^[:alpha:]]|$)') THEN NULL
     ELSE true
   END AS eligible
   FROM unnest(array_append(c.tags::text[],c.status::text)) AS flags(flag)
 ) AS marker
"""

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
    unsent: int | None = None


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
      ORDER BY is_new,unit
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


# Decide origin across both periods before excluding known test IDs. A mixed
# ID keeps its invalid row, so neither a collision nor a replay can earn credit.
_SPEED = (
    _WINDOWS
    + """
 SELECT is_new,unit,seen,value FROM (
     SELECT is_new,workflow_id::text AS unit, a.timestamp AS seen,
            CASE WHEN served_in_production AND execution_time_ms > 0
                      AND nullif(trim(workflow_id::text),'') IS NOT NULL
                 THEN execution_time_ms END AS value,
            bool_or(served_in_production IS NOT FALSE) OVER (PARTITION BY workflow_id) AS keep
     FROM win JOIN workflow_analytics a ON a.timestamp>=lo AND a.timestamp<hi
     WHERE workflow_type=$5 AND source=$6 AND steps_count=$7
 ) matches WHERE keep
"""
    + _ROLLUP.format(
        condition="AND min(seen)=max(seen) AND count(*) OVER (PARTITION BY unit)=1",
        aggregate="percentile_disc(0.75) WITHIN GROUP (ORDER BY value)",
    )
)

# A useful portal action here is a real, retained client upload to a new visible case.
_UPLOAD_SAMPLE = (
    _WINDOWS
    + f"""
 SELECT is_new,p.client_id::text AS unit,
        greatest(max(p.created_at),max(d.created_at)) AS seen,
        CASE WHEN marker.eligible THEN (count(d.id)>0)::int END AS value
 FROM win JOIN practices p ON p.created_at>=lo AND p.created_at<hi
 JOIN practice_types t ON t.id=p.practice_type_id AND t.code=$5
 JOIN clients c ON c.id=p.client_id AND {ACTIVE_CLIENT}
 {CLIENT_MARKERS}
 LEFT JOIN documents d ON d.practice_id=p.id AND d.client_id=p.client_id
   AND d.created_at>=p.created_at AND d.created_at<hi AND d.uploaded_source='client'
   AND {document_visibility_clause("d")} AND d.status <> 'rejected'
   AND (nullif(d.file_id,'') IS NOT NULL OR nullif(d.file_url,'') IS NOT NULL)
   AND d.file_size_kb>=0
 WHERE p.client_visible IS NOT FALSE AND p.status NOT IN ('cancelled','canceled')
   AND marker.eligible IS NOT FALSE
 GROUP BY is_new,p.client_id,marker.eligible
"""
)
_USAGE = _UPLOAD_SAMPLE + _RATES
_ENABLED = (
    _UPLOAD_SAMPLE
    + """
)
SELECT count(*) FILTER (WHERE EXISTS (
    SELECT FROM team_members t WHERE t.linked_client_id=s.unit::bigint
    AND t.role='client' AND t.active AND t.portal_access
))
FROM sample s WHERE s.is_new
HAVING count(*)=$6 AND count(value)=count(*)
"""
)


async def enabled_accounts(
    conn: asyncpg.Connection, study: Cohort, start: date, end: date, now: datetime, total: int
) -> int | None:
    """Current reach for the owner's review. Keep it outside the signed source snapshot."""
    w = Window.of(start, end, now, study)
    try:
        async with conn.transaction():
            return await conn.fetchval(
                _ENABLED,
                w.baseline,
                w.before_end,
                w.start,
                w.until,
                study.service,
                total,
                timeout=TIMEOUT,
            )
    except (asyncpg.PostgresError, TimeoutError):
        return None


async def usage_preview(
    conn: asyncpg.Connection, pilot: str, start: date, end: date, now: datetime
) -> dict[str, object] | None:
    """Read aggregate context before an assignment. Never construct a cohort or a score."""
    spec = os.getenv("KITA_IMPACT_USAGE_PREVIEW", "").split(",")
    if len(spec) != 4 or spec[:2] != [pilot, start.strftime("%Y-%m")]:
        return None
    earlier, service = spec[2:]
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,71}", service):
        return None
    try:
        first = date.fromisoformat(earlier)
        stop = first + (end - start)
        if first.isoformat() != earlier or stop > start or first < start - timedelta(days=366):
            return None
        # Use the scoring query and its exclusions in the same read-only snapshot.
        bounds = [datetime.combine(d, time.min, now.tzinfo) for d in (first, stop, start)]
        async with conn.transaction():
            rows = await conn.fetch(
                _USAGE, *bounds, now + timedelta(microseconds=1), service, timeout=0.7
            )
    except (ValueError, OverflowError, asyncpg.PostgresError, TimeoutError):
        return None
    samples = {
        r["is_new"]: [r["observed"], r["total"]]
        for r in rows
        if r["observed"] is not None and 0 <= r["observed"] <= r["valid"] == r["total"] <= LIMIT
    }
    if len(samples) != 2:
        return None
    return {
        "service": service,
        "baseline": [earlier, (stop - timedelta(days=1)).isoformat()],
        "before": samples[False],
        "current": samples[True],
    }


# Portal registration is completed only when the server consumes the invitation.
# Resends to one person are a single start. Historical invitations do not restart a cohort.
_USED = "i.used_at>=i.created_at AND i.used_at<hi AND i.used_at<=i.expires_at"
# The case filter belongs to a service-scoped cohort only. Sign-ups for every service need none.
_CASE = """
   AND EXISTS (SELECT 1 FROM practices p JOIN practice_types t ON p.practice_type_id=t.id
               WHERE p.client_id=i.client_id AND p.created_at<=i.created_at AND p.client_visible IS NOT FALSE
                 AND t.code=$5 AND p.status NOT IN ('cancelled','canceled'))"""
_COMPLETION_BODY = (
    _WINDOWS
    + f"""
 SELECT is_new,i.client_id::text AS unit,
        greatest(max(i.created_at),max(i.used_at) FILTER (WHERE {_USED})) AS seen,
        CASE WHEN marker.eligible THEN (count(*) FILTER (WHERE {_USED})>0)::int END AS value
 FROM win JOIN client_invitations i ON i.created_at>=lo AND i.created_at<hi
 JOIN clients c ON c.id=i.client_id AND {ACTIVE_CLIENT}
 {CLIENT_MARKERS}
 WHERE NOT EXISTS (SELECT 1 FROM client_invitations old
                   WHERE old.client_id=i.client_id AND old.created_at<lo)
{{case}}
   AND marker.eligible IS NOT FALSE
 GROUP BY is_new,i.client_id,marker.eligible
"""
    + _RATES
)
_COMPLETION = _COMPLETION_BODY.replace("{case}", _CASE)
_COMPLETION_ALL = _COMPLETION_BODY.replace("{case}", "")


# A client whose first new case of the period opened with no portal account, and whether an
# invitation was created from that case until the period ends AND its email was sent. A client
# team member row is not an account: creating a client with an email provisions one with a
# placeholder PIN no one can use ($5). A registration updates that row in place and marks the
# invitation used, so the account at the time of the case is an ACTIVE real row, older than the case or
# with an invitation used by then, and with no invitation used after the case (registering again on
# a deactivated account must not erase the success it earned). A deactivated real account
# does not work, so that client still needs an invitation and a later registration is a true success.
# Known limit: a row deactivated after the case reads as no account only from then on, and nothing
# records when it was deactivated. A client invited before the case still counts when
# invited again after it. The sent email is an email_send_log row of the same client, status sent,
# created from a minute before to a day after the invitation: type portal_invitation, or welcome
# for an invitation older than the deploy that gave invitations their own type ($6).
# team_members.created_at is a UTC timestamp without a zone: it is read as UTC, never in the session zone.
INVITATION_TYPED_FROM = datetime(2026, 12, 16, 8, 53, 51, tzinfo=UTC)
_SENT = """EXISTS (SELECT 1 FROM email_send_log m WHERE m.client_id=i.client_id AND m.status='sent'
       AND m.created_at>=i.created_at-interval '1 minute'
       AND m.created_at<=i.created_at+interval '1 day'
       AND (m.email_type='portal_invitation'
            OR (m.email_type='welcome' AND i.created_at<$6::timestamptz)))"""
_INVITATIONS = (
    _WINDOWS
    + f"""
 SELECT is_new,c.id::text AS unit,
        greatest(f.first_case,max(i.created_at)) AS seen,
        CASE WHEN marker.eligible THEN (count(i.id)>0)::int END AS value
 FROM win
 CROSS JOIN LATERAL (
   SELECT p.client_id,min(p.created_at) AS first_case FROM practices p
    WHERE p.created_at>=lo AND p.created_at<hi AND p.client_visible IS NOT FALSE
      AND p.status NOT IN ('cancelled','canceled') GROUP BY p.client_id) f
 JOIN clients c ON c.id=f.client_id AND {ACTIVE_CLIENT}
 {CLIENT_MARKERS}
 LEFT JOIN client_invitations i ON i.client_id=c.id AND i.created_at>=f.first_case
   AND i.created_at<hi AND {_SENT}
 WHERE marker.eligible IS NOT FALSE
   AND NOT EXISTS (
     SELECT 1 FROM team_members t
      WHERE t.linked_client_id=c.id AND t.role='client' AND t.active
        AND t.pin_hash IS DISTINCT FROM $5::text
        AND NOT EXISTS (SELECT 1 FROM client_invitations u
                        WHERE u.client_id=c.id AND u.used_at>f.first_case)
        AND (EXISTS (SELECT 1 FROM client_invitations u
                     WHERE u.client_id=c.id AND u.used_at IS NOT NULL AND u.used_at<=f.first_case)
             OR t.created_at AT TIME ZONE 'UTC'<=f.first_case))
 GROUP BY is_new,c.id,f.first_case,marker.eligible
"""
    + _RATES
)
# Invitations of the period with no sent email: reported next to the measure, never counted.
_UNSENT = f"""
SELECT count(*) FROM client_invitations i WHERE i.created_at>=$1 AND i.created_at<$2
   AND NOT {_SENT.replace("$6", "$3")}
"""


# A passport is one CLIENT with at least one passport document that entered the reading queue,
# uploaded in the window; the client counts once however many documents they sent, deleted and archived
# ones included. It succeeds when ANY of those documents was read completely before the window ended
# (a repair made later changes neither window) and the number, the name (as a set of words), the birth
# date and the expiry of the extraction equal the client card: a blurred photo replaced by a clear one is
# a success, a blurred one deleted stays a miss. Anything else waits while the period is open ($5
# false) and counts as not read once it has closed. A reading without dates cannot be checked and never
# succeeds. A document with no queue row (team intake), a family document, an inactive client and a
# document removed for good are not seen.
_TOKENS = """(SELECT array_agg(DISTINCT t ORDER BY t) FROM regexp_split_to_table(
        lower(normalize({text}, NFKC)), '[^[:alnum:]]+') AS t WHERE t <> '')"""
_NUMBER = "upper(regexp_replace(coalesce({text},''), '[^A-Za-z0-9]', '', 'g'))"
# Dates are compared as text, never cast: a reading that is not a calendar date simply never equals.
_DAY = "to_char({date}, 'YYYY-MM-DD')"
_READ = "d.ocr_extracted_data->>'{field}'"
_CORRECT = f"""j.updated_at<hi AND j.status='completed' AND d.ocr_status='completed'
   AND jsonb_typeof(d.ocr_extracted_data)='object'
   AND {_NUMBER.format(text=_READ.format(field="passport_number"))} <> ''
   AND {_NUMBER.format(text=_READ.format(field="passport_number"))} = {_NUMBER.format(text="c.passport_number")}
   AND {_TOKENS.format(text=_READ.format(field="full_name"))} = {_TOKENS.format(text="c.full_name")}
   AND {_READ.format(field="date_of_birth")}
       = {_DAY.format(date="coalesce(c.date_of_birth, c.birth_date)")}
   AND {_READ.format(field="expiry_date")} = {_DAY.format(date="c.passport_expiry")}"""
_PASSPORTS = (
    _WINDOWS
    + f"""
 SELECT is_new,c.id::text AS unit,p.seen,
        CASE WHEN marker.eligible THEN
          CASE WHEN p.good THEN 1 WHEN is_new AND NOT $5::boolean THEN NULL ELSE 0 END
        END AS value
 FROM win
 CROSS JOIN LATERAL (
   SELECT d.client_id,
          bool_or({_CORRECT}) AS good,
          max(greatest(d.created_at,CASE WHEN j.updated_at<hi THEN j.updated_at ELSE d.created_at END)) AS seen
     FROM documents d
     JOIN crm_passport_ocr_jobs j ON j.document_id=d.id
     JOIN clients c ON c.id=d.client_id
    WHERE d.created_at>=lo AND d.created_at<hi
      AND crm_passport_ocr_is_passport(d.document_type) AND d.family_member_id IS NULL
    GROUP BY d.client_id) p
 JOIN clients c ON c.id=p.client_id AND c.deleted_at IS NULL AND c.status='active'
 {CLIENT_MARKERS}
 WHERE marker.eligible IS NOT FALSE
"""
    + _RATES
)


async def compare(conn: asyncpg.Connection, key: str, c: Cohort, w: Window) -> Sample:
    sql = {
        "speed": _SPEED,
        "usage": _USAGE,
        "completion": _COMPLETION,
        "invitations": _INVITATIONS,
        "passports": _PASSPORTS,
    }[key]
    args: tuple[object, ...] = (c.service,)
    if key == "speed":
        args = (c.workflow, c.engine, c.steps)
    elif key == "invitations":
        args = (PLACEHOLDER_PIN_HASH, INVITATION_TYPED_FROM)
    elif key == "passports":
        args = (w.now >= w.end,)
    elif key == "completion" and c.service is None:
        sql, args = _COMPLETION_ALL, ()
    rows = await conn.fetch(sql, w.baseline, w.before_end, w.start, w.until, *args, timeout=TIMEOUT)
    data = {row["is_new"]: row for row in rows}
    s = Sample()
    if key == "invitations":
        s.unsent = await conn.fetchval(
            _UNSENT, w.start, w.until, INVITATION_TYPED_FROM, timeout=TIMEOUT
        )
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


async def coverage(
    conn: asyncpg.Connection, key: str, c: Cohort, w: Window, sample: Sample
) -> None:
    """A complete register read covers a closed period even when the last days were quiet."""
    if sample.issue or sample.through or not sample.latest or w.now < w.end:
        return
    if key == "speed" and w.end - sample.latest > timedelta(hours=c.max_age_hours):
        # Unlike operational registers, a timing producer can have stopped reporting.
        if not await conn.fetchval(
            """
            SELECT EXISTS (
                SELECT FROM workflow_analytics
                WHERE source=$1 AND workflow_type=$2 AND steps_count=$3
                  AND ((timestamp >= $4 AND timestamp < $5) OR (timestamp >= $6 AND timestamp <= $8))
                  AND nullif(trim(workflow_id::text),'') IS NOT NULL
                GROUP BY workflow_id
                HAVING min(timestamp) >= $7 AND min(timestamp) = max(timestamp)
                   AND bool_and(served_in_production IS TRUE AND coalesce(execution_time_ms > 0, false))
                   AND min(execution_time_ms) = max(execution_time_ms)
            )
            """,
            c.engine,
            c.workflow,
            c.steps,
            w.baseline,
            w.before_end,
            w.start,
            w.end,
            w.now,
            timeout=TIMEOUT,
        ):
            return
    sample.through = w.end

"""Whose turn a practice is, computed once from its status and its document slots.

``turn_of`` is a pure function. ``practice_summary`` reads at most two statements, both read-only
and both filtered on the practice id only, and never selects ``practice_status_log.changed_by``
(it holds addresses). The answer carries no person's name, address, note, amount or document
label; the turn may name the service a slot waits for (D4d).
``facts`` is the verified law card of the visa the practice type is linked to, and nothing else
of that card (``visa_facts``), plus the house's English reading of what its holder may and may not
do, when the text stored on the visa row is bound to the card that row holds. The first statement
reads that text through the row as JSON, never by naming the column, so it also runs on a database
where the column is not there yet.

A slot that a paper already verified in the practice's case could fill (D4a's proposals) is ours to
check, not the client's to send. The caller reads those proposals with
``reuse_proposals_for_practice`` in its own scope and passes their slot ids: the summary stays two
statements filtered on the practice id, and the proposals need the caller's assignees (a source the
caller may not see is not a source).

A slot that waits for another practice of its case (D4d) is neither the client's to send nor ours to
prepare. The caller reads the waits with ``waits_for_practice`` in its own scope and passes them;
only then does the counts statement change, and the turn says what the slots wait for.

A filing with no answer (V4, ``practice_filings``) puts the practice at the authority: the turn is
ours, says so, and gives the day an answer is expected when there is one. The first statement reads
the filing, so the summary stays two statements.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

STAGE_KEYS = {
    "inquiry": "inquiry",
    "waiting_documents": "documents",
    "sending_invoice": "invoice",
    "on_process": "processing",
    "completed": "done",
    "cancelled": "cancelled",
}
ANSWER_COUNTS = ("total", "ready", "to_check", "to_send", "to_prepare")
_OPEN = ("inquiry", "waiting_documents", "on_process")

PRACTICE_SQL = """
    SELECT p.id, p.status, s.since,
           CASE WHEN s.since IS NULL THEN NULL
                ELSE GREATEST(0, FLOOR(EXTRACT(EPOCH FROM (now() - s.since)) / 86400))::int
           END AS days,
           sc.active AS card_active, sc.stage AS card_stage,
           vt.code AS vt_code, vt.verification_status AS vt_status,
           vt.superseded_by AS vt_superseded_by,
           vt.valid_until < CURRENT_DATE AS vt_ended,
           vt.valid_from > CURRENT_DATE AS vt_not_yet,
           vt.initial_stay_days AS vt_initial_days, vt.extendable AS vt_extendable,
           vt.max_total_days AS vt_max_days, vt.max_total_months AS vt_max_months,
           vt.stay_options AS vt_stay_options, vt.entry_type AS vt_entry,
           vt.sponsor AS vt_sponsor, vt.processing_time_normal AS vt_usual_time,
           to_jsonb(vt) -> 'house_activities' AS vt_house_activities,
           ((to_jsonb(vt) -> 'house_activities') ->> 'card_sha256' = vt.card_sha256)
               IS TRUE AS vt_house_current,
           filing.filed_on AS filing_filed_on, filing.expected_by AS filing_expected_by
    FROM practices p
    LEFT JOIN LATERAL (
        SELECT MAX(l.changed_at) AS since
        FROM practice_status_log l
        WHERE l.practice_id = $1 AND l.new_status = p.status
    ) s ON TRUE
    LEFT JOIN service_cards sc ON sc.practice_type_id = p.practice_type_id
    LEFT JOIN visa_types vt ON vt.code = sc.visa_type_code
    LEFT JOIN practice_filings filing ON filing.practice_id = p.id AND filing.answer IS NULL
    WHERE p.id = $1
"""

_COUNTS_TEMPLATE = """
    SELECT
        COUNT(*) FILTER (WHERE is_req) AS total,
        COUNT(*) FILTER (WHERE is_req AND status IN ('uploaded', 'verified')) AS ready,
        COUNT(*) FILTER (WHERE status = 'uploaded' OR proposed) AS to_check,
        COUNT(*) FILTER (WHERE is_req AND is_open AND client_own AND NOT proposed{not_waiting}) AS to_send,
        COUNT(*) FILTER (
            WHERE is_req AND is_open AND client_own AND NOT proposed{not_waiting} AND (asked OR status = 'rejected')
        ) AS to_send_live,
        COUNT(*) FILTER (
            WHERE is_req AND is_open AND NOT proposed{not_waiting} AND NOT asked AND provider IN ('us', 'sponsor')
        ) AS to_prepare{waiting_ids}
    FROM (
        SELECT prd.status,{waiting}
               {proposed} AS proposed,
               COALESCE(prd.is_required, FALSE) AS is_req,
               COALESCE(prd.status IN ('pending', 'rejected'), FALSE) AS is_open,
               scd.provider,
               EXISTS (
                   SELECT 1 FROM practice_document_requests r
                   WHERE r.required_document_id = prd.id AND r.practice_id = $1
               ) AS asked,
               (
                   EXISTS (
                       SELECT 1 FROM practice_document_requests r
                       WHERE r.required_document_id = prd.id AND r.practice_id = $1
                   )
                   OR scd.provider IS NULL OR scd.provider = 'client'
               ) AS client_own
        FROM practice_required_documents prd
        JOIN practices p ON p.id = prd.practice_id
        LEFT JOIN service_card_documents scd
               ON scd.practice_type_id = p.practice_type_id
              AND scd.document_type = prd.document_type
        WHERE prd.practice_id = $1
    ) slots
"""


_NO_WAIT = {"not_waiting": "", "waiting_ids": "", "waiting": ""}
COUNTS_SQL = _COUNTS_TEMPLATE.format(proposed="FALSE", **_NO_WAIT)
COUNTS_WITH_PROPOSALS_SQL = _COUNTS_TEMPLATE.format(proposed="prd.id = ANY($2::int[])", **_NO_WAIT)


def _counts_with_waits_sql(proposed: bool) -> str:
    """The counts when some slots wait for another practice of the case (D4d): a waiting slot is
    neither the client's to send nor ours to prepare, and the ids of the required, open, waiting and
    not proposed slots come back as ``waiting_ids``. The waiting ids are the last parameter."""
    waiting_param = 3 if proposed else 2
    return _COUNTS_TEMPLATE.format(
        proposed="prd.id = ANY($2::int[])" if proposed else "FALSE",
        not_waiting=" AND NOT waiting",
        waiting_ids=(
            ",\n        ARRAY_AGG(slot_id ORDER BY slot_id)"
            " FILTER (WHERE is_req AND is_open AND waiting AND NOT proposed) AS waiting_ids"
        ),
        waiting=(
            f"\n               prd.id AS slot_id,"
            f"\n               prd.id = ANY(${waiting_param}::int[]) AS waiting,"
        ),
    )


_UNITS = {"DAY": "day", "MONTH": "month", "YEAR": "year"}
_ENTRY = {"SINGLE": "single", "MULTIPLE": "multiple"}
_SPONSOR = {"REQUIRED": "required", "NOT_REQUIRED": "not_required", "CONDITIONAL": "conditional"}


def _stay_options(raw: Any) -> list[dict[str, Any]]:
    """The stay options as a list: the pool hands jsonb over decoded, a bare connection as text."""
    if isinstance(raw, (str, bytes)):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        unit = _UNITS.get(item.get("unit")) if isinstance(item.get("unit"), str) else None
        value = item.get("value")
        if unit is None or isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        out.append({"unit": unit, "value": int(value)})
    return out


def _enum(raw: Any, table: dict[str, str]) -> str | None:
    return table.get(raw) if isinstance(raw, str) else None


def _house_object(raw: Any) -> dict[str, Any] | None:
    """The stored object: the pool hands jsonb over decoded, a bare connection as text."""
    if isinstance(raw, (str, bytes)):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    return raw if isinstance(raw, dict) else None


def _house_cell(stored: dict[str, Any] | None, key: str) -> dict[str, Any] | None:
    cell = stored.get(key) if stored is not None else None
    if not isinstance(cell, dict):
        return None
    main = cell.get("main")
    main = main.strip() if isinstance(main, str) else ""
    if not main:
        return None
    detail = cell.get("detail")
    detail = detail.strip() if isinstance(detail, str) else ""
    return {"main": main, "detail": detail or None}


def visa_facts(row: Any) -> dict[str, Any] | None:
    """The facts of the visa a practice type is linked to, or None. Pure: no clock, no I/O.

    ``vt_ended`` and ``vt_not_yet`` are computed by the statement; NULL (no date) counts as in force.
    """
    if row["card_active"] is not True or row["vt_code"] is None:
        return None
    if row["vt_status"] != "VERIFIED":
        return None
    if row["vt_superseded_by"] is not None or row["vt_ended"] is True or row["vt_not_yet"] is True:
        return None
    usual = row["vt_usual_time"]
    usual = usual.strip() if isinstance(usual, str) else None
    # Absent counts as NULL; a text that is not bound to the row's card is never shown.
    current = row.get("vt_house_current") is True
    stored = _house_object(row.get("vt_house_activities")) if current else None
    return {
        "code": row["vt_code"],
        "stage": row["card_stage"],
        "stay": {
            "initial_days": row["vt_initial_days"],
            "options": _stay_options(row["vt_stay_options"]),
            "extendable": row["vt_extendable"],
            "max_total_days": row["vt_max_days"],
            "max_total_months": row["vt_max_months"],
        },
        "entry": _enum(row["vt_entry"], _ENTRY),
        "sponsor": _enum(row["vt_sponsor"], _SPONSOR),
        "usual_time": usual or None,
        "allowed": _house_cell(stored, "allowed"),
        "not_allowed": _house_cell(stored, "not_allowed"),
    }


def _documents(n: int) -> str:
    return f"{n} document" if n == 1 else f"{n} documents"


def _practices(n: int) -> str:
    return f"{n} practice" if n == 1 else f"{n} practices"


def _day(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


def turn_of(
    status: str | None,
    counts: dict[str, int],
    view: str,
    waiting_for: Sequence[tuple[int, str | None]] = (),
    filing: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """First match of the table wins; a status outside the six has no turn.

    ``waiting_for`` holds ``(practice id, service name)`` for each required open slot that waits for
    another practice of the case and is not proposed (D4d): after everything we can act on, the turn
    is ours and says what it waits for. ``filing`` is the filing with no answer (V4), with its
    ``expected_by`` day or None: right after a closed practice, a status of the table is our turn at
    the authority."""
    if view not in ("staff", "client"):
        raise ValueError(f"unknown view {view!r}")
    staff = view == "staff"
    if status == "completed":
        return {"who": "done", "label": "Done", "detail": None}
    if status == "cancelled":
        return {"who": "done", "label": "Cancelled", "detail": None}
    if filing is not None and status in STAGE_KEYS:
        expected = filing.get("expected_by")
        detail = "Filed with the authority"
        if expected is not None:
            detail += f" · expected by {_day(expected)}"
        return {"who": "ours", "label": "Our turn", "detail": detail}
    if status == "sending_invoice":
        who, label = ("accounting", "Accounting's turn") if staff else ("ours", "Our turn")
        return {"who": who, "label": label, "detail": None}
    live = None
    if status == "waiting_documents" and counts["to_send"] > 0:
        live = counts["to_send"]
    elif status == "on_process" and counts["to_send_live"] > 0:
        live = counts["to_send_live"]
    if live is not None:
        if staff:
            return {
                "who": "client",
                "label": "Client's turn",
                "detail": f"{_documents(live)} missing",
            }
        return {"who": "client", "label": "Your turn", "detail": f"{_documents(live)} to send"}
    if status not in _OPEN:
        return None
    if counts["to_check"] > 0:
        n = _documents(counts["to_check"])
        detail = f"{n} to check" if staff else f"We are checking {n}"
        return {"who": "ours", "label": "Our turn", "detail": detail}
    if staff and counts["to_prepare"] > 0:
        return {
            "who": "ours",
            "label": "Our turn",
            "detail": f"{_documents(counts['to_prepare'])} to prepare",
        }
    if waiting_for:
        services = {service for _, service in waiting_for}
        only = next(iter(services)) if len(services) == 1 else None
        detail = (
            f"Waiting for {only}"
            if only
            else f"Waiting for {_practices(len({practice for practice, _ in waiting_for}))}"
        )
        return {"who": "ours", "label": "Our turn", "detail": detail}
    return {"who": "ours", "label": "Our turn", "detail": None}


async def practice_summary(
    conn: Any,
    practice_id: int,
    view: str,
    *,
    proposed_slot_ids: Sequence[int] = (),
    waiting: Mapping[int, tuple[int, str | None]] | None = None,
) -> dict[str, Any] | None:
    """The summary of one practice, or None when the practice row is not there.

    ``waiting`` maps a slot id to ``(practice id, service name)`` of the practice of the case it
    waits for (``waits_for_practice``); with none, the statements are those of before D4d."""
    row = await conn.fetchrow(PRACTICE_SQL, practice_id)
    if row is None:
        return None
    status = row["status"]
    waiting_for: list[tuple[int, str | None]] = []
    if waiting:
        params: list[Any] = [practice_id]
        if proposed_slot_ids:
            params.append(list(proposed_slot_ids))
        params.append(sorted(waiting))
        agg = await conn.fetchrow(_counts_with_waits_sql(bool(proposed_slot_ids)), *params)
        waiting_for = [waiting[slot_id] for slot_id in agg["waiting_ids"] or []]
    elif proposed_slot_ids:
        agg = await conn.fetchrow(COUNTS_WITH_PROPOSALS_SQL, practice_id, list(proposed_slot_ids))
    else:
        agg = await conn.fetchrow(COUNTS_SQL, practice_id)
    counts = {k: int(agg[k] or 0) for k in (*ANSWER_COUNTS, "to_send_live")}
    filed_on = row.get("filing_filed_on")
    filing = (
        None
        if filed_on is None
        else {"filed_on": filed_on, "expected_by": row.get("filing_expected_by")}
    )
    key = STAGE_KEYS.get(status) if isinstance(status, str) else None
    since = row["since"] if key is not None else None
    return {
        "practice_id": row["id"],
        "status": status,
        "stage": {
            "key": key,
            "since": since.isoformat() if since is not None else None,
            "days": row["days"] if since is not None else None,
        },
        "turn": turn_of(status, counts, view, waiting_for, filing),
        "counts": {k: counts[k] for k in ANSWER_COUNTS},
        "facts": visa_facts(row),
        "filing": None
        if filing is None
        else {
            "filed_on": filing["filed_on"].isoformat(),
            "expected_by": filing["expected_by"].isoformat() if filing["expected_by"] else None,
        },
    }

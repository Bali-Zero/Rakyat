"""What a practice leads to (D5a): the links from the practice's service to other services.

A link joins two groups of practice types (a service is sold as several types), may carry
conditions (a closed question of ``situation_questions`` and the answers under which it applies,
all of them have to hold) and is read here against the practice's own answers. Only a CONFIRMED
answer decides: a link is ``yes`` when every condition has a confirmed answer among its answers,
``no`` as soon as one confirmed answer is outside them, else ``unknown``. The read writes nothing
and is the same for a closed practice. A link is listed only when it is active, has no condition on
a switched-off question and its target group holds an active type. ``asked_by_links`` tells the
situation write that a LISTED link asks a question about this type (the same selection), so the
question may be answered where the card has no row for it.

A person may also decide about a listed link on one practice ("later" or "not needed", D5b-A):
a note for people, stored in ``practice_link_decisions``, that changes nothing else. The read
shows it; ``decide_link`` and ``clear_decision`` write it, the first only on a link the read lists.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from typing import Any

import asyncpg

from backend.app.deps.process_access import assignment_clause
from backend.services.crm.duty_reads import today_wita
from backend.services.crm.period_links import covered_for_rows, periods_for_links
from backend.services.crm.practice_cases import Viewer
from backend.services.crm.service_link_openings import opened_by_link


def _is_cancelled(status: str | None) -> bool:
    return (status or "").strip().lower() in {"cancelled", "canceled"}


# The two conditions that hide an active link, written once for the read and for the write: a
# condition on a switched-off question, and a target group with no active practice type.
_NO_SWITCHED_OFF_QUESTION = """NOT EXISTS (
    SELECT 1 FROM service_link_conditions hc
    JOIN situation_questions hq ON hq.key = hc.key
    WHERE hc.link_id = l.id AND NOT hq.active
)"""
_TARGET_HAS_ACTIVE_TYPE = """EXISTS (
    SELECT 1 FROM service_group_members tm
    JOIN practice_types tp ON tp.id = tm.practice_type_id
    WHERE tm.group_key = l.to_group AND tp.is_active
)"""

_LINKS_SQL = f"""
SELECT l.id, l.from_group, l.to_group, g.label AS to_label, l.one_per, l.period, l.earliest,
       l.needs_document_type, l.reason, l.source
FROM service_links l
JOIN service_group_members m ON m.group_key = l.from_group AND m.practice_type_id = $1
JOIN service_groups g ON g.key = l.to_group
WHERE l.active AND {_NO_SWITCHED_OFF_QUESTION} AND {_TARGET_HAS_ACTIVE_TYPE}
ORDER BY l.sort_order, l.id
"""

_CLIENT_PRACTICES_SQL = """
SELECT p.id, p.practice_type_id, p.status, p.created_at, pt.code, pt.name
FROM practices p
LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
WHERE p.client_id = $1
"""
_CLIENT_CANDIDATES_SQL = """
SELECT DISTINCT m.practice_type_id FROM service_group_members m
JOIN service_links l ON l.from_group = m.group_key AND l.active
WHERE m.practice_type_id = ANY($1::int[])
"""
_CLIENT_SUBJECTS_SQL = """
SELECT s.practice_id, c.id AS company_id, c.company_name
FROM practice_subject_company s JOIN companies c ON c.id = s.company_id
WHERE s.practice_id = ANY($1::int[])
"""
_CLIENT_MEMBERS_SQL = """
SELECT group_key, practice_type_id FROM service_group_members
WHERE group_key = ANY($1::text[])
"""

_CONDITIONS_SQL = """
SELECT c.link_id, c.key, c.answers
FROM service_link_conditions c
JOIN situation_questions q ON q.key = c.key
WHERE c.link_id = ANY($1::bigint[])
ORDER BY q.sort_order, c.key
"""

_TYPES_SQL = """
SELECT m.group_key, pt.id, pt.code, pt.name
FROM service_group_members m
JOIN practice_types pt ON pt.id = m.practice_type_id
WHERE m.group_key = ANY($1::text[]) AND pt.is_active
ORDER BY pt.name, pt.id
"""

_QUESTIONS_SQL = """
SELECT key, question, fact_of, answers
FROM situation_questions
WHERE active AND key = ANY($1::text[])
ORDER BY sort_order
"""

_ANSWERS_SQL = "SELECT key, value, source FROM practice_situation WHERE practice_id = $1"

_DECISIONS_SQL = """
SELECT link_id, state, reason, decided_by, decided_at
FROM practice_link_decisions
WHERE practice_id = $1
"""

# "The read lists this link for this type": the same selection as _LINKS_SQL, by its own fragments.
_LISTED_SQL = f"""
SELECT EXISTS (
    SELECT 1
    FROM service_links l
    JOIN service_group_members m ON m.group_key = l.from_group AND m.practice_type_id = $1
    WHERE l.id = $2 AND l.active AND {_NO_SWITCHED_OFF_QUESTION} AND {_TARGET_HAS_ACTIVE_TYPE}
)
"""

_UPSERT_DECISION_SQL = """
INSERT INTO practice_link_decisions (practice_id, link_id, state, reason, decided_by)
VALUES ($1, $2, $3, $4, $5)
ON CONFLICT (practice_id, link_id) DO UPDATE
SET state = EXCLUDED.state, reason = EXCLUDED.reason,
    decided_by = EXCLUDED.decided_by, decided_at = now()
"""

_DELETE_DECISION_SQL = "DELETE FROM practice_link_decisions WHERE practice_id = $1 AND link_id = $2"

DECISION_STATES = ("later", "not_needed")


class LinkRefused(Exception):
    """A decision the service will not take: ``code`` for the route, ``message`` for the person."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


_ASKED_SQL = f"""
SELECT EXISTS (
    SELECT 1
    FROM service_links l
    JOIN service_group_members m ON m.group_key = l.from_group AND m.practice_type_id = $1
    JOIN service_link_conditions c ON c.link_id = l.id
    WHERE l.active AND {_NO_SWITCHED_OFF_QUESTION} AND {_TARGET_HAS_ACTIVE_TYPE} AND c.key = $2
)
"""


def _answers_of(raw: Any) -> list[dict]:
    return json.loads(raw) if isinstance(raw, str) else list(raw)


async def asked_by_links(conn: asyncpg.Connection, practice_type_id: int | None, key: str) -> bool:
    """True when a link the read would list for this type has a condition on this key: active, from
    a group holding the type, with no condition on a switched-off question and with at least one
    active type in its target group (the same two filters as ``leads_to_for_practice``)."""
    if practice_type_id is None:
        return False
    return bool(await conn.fetchval(_ASKED_SQL, practice_type_id, key))


async def leads_to_for_practice(
    conn: asyncpg.Connection,
    practice_id: int,
    *,
    can_act: Callable[[str | None, str | None], bool] | None = None,
    viewer: Viewer | None = None,
    today: date | None = None,
    with_periods: bool = True,
) -> dict | None:
    """The links of the practice's service and what is still unknown about them; None when no
    such practice.

    ``closed`` is true for a cancelled practice; a completed practice still leads. ``can_act``
    says whether the caller may decide on this practice: the caller passes the very function its
    write routes use for access, called here with the creator and the assignee of the row this
    read has (False when none is given). A decision is shown on its link, ``null`` when there is
    none. ``opened`` lists what was opened from the link (D5b-B) as the ``viewer`` may see it: none
    when no viewer is given. A link that is one per period also gets ``periods`` (B3-5), offered as of
    ``today`` (the WITA day by default), unless ``with_periods`` is false.
    """
    practice = await conn.fetchrow(
        "SELECT practice_type_id, status, created_by, assigned_to FROM practices WHERE id = $1",
        practice_id,
    )
    if practice is None:
        return None
    type_id = practice["practice_type_id"]
    top = {
        "closed": _is_cancelled(practice["status"]),
        "can_act": bool(can_act and can_act(practice["created_by"], practice["assigned_to"])),
    }
    empty: dict[str, Any] = {"questions": [], "links": [], **top}
    if type_id is None:
        return empty

    link_rows = await conn.fetch(_LINKS_SQL, type_id)
    if not link_rows:
        return empty

    conditions: dict[int, list[asyncpg.Record]] = {}
    for line in await conn.fetch(_CONDITIONS_SQL, [row["id"] for row in link_rows]):
        conditions.setdefault(line["link_id"], []).append(line)

    types: dict[str, list[dict]] = {}
    for line in await conn.fetch(_TYPES_SQL, sorted({row["to_group"] for row in link_rows})):
        types.setdefault(line["group_key"], []).append(
            {"id": line["id"], "code": line["code"], "name": line["name"]}
        )

    decisions = {r["link_id"]: r for r in await conn.fetch(_DECISIONS_SQL, practice_id)}
    given = {r["key"]: r for r in await conn.fetch(_ANSWERS_SQL, practice_id)}
    confirmed = {key: r["value"] for key, r in given.items() if r["source"] == "confirmed"}

    links = []
    for row in link_rows:
        its_conditions = conditions.get(row["id"], [])
        outside = any(
            c["key"] in confirmed and confirmed[c["key"]] not in c["answers"]
            for c in its_conditions
        )
        waits_for = [c["key"] for c in its_conditions if c["key"] not in confirmed]
        applies = "no" if outside else ("unknown" if waits_for else "yes")
        decided = decisions.get(row["id"])
        links.append(
            {
                "id": row["id"],
                "from_group": row["from_group"],
                "to": {
                    "key": row["to_group"],
                    "label": row["to_label"],
                    "types": types[row["to_group"]],
                },
                "one_per": row["one_per"],
                "period": row["period"],
                "earliest": row["earliest"],
                "needs_document_type": row["needs_document_type"],
                "reason": row["reason"],
                "source": row["source"],
                "applies": applies,
                "waits_for": waits_for,
                "conditions": [
                    {"key": c["key"], "answers": list(c["answers"])} for c in its_conditions
                ],
                "decision": None
                if decided is None
                else {
                    "state": decided["state"],
                    "reason": decided["reason"],
                    "decided_by": decided["decided_by"],
                    "decided_at": decided["decided_at"].isoformat(),
                },
                "_keys": [c["key"] for c in its_conditions],
            }
        )

    keys = sorted({key for link in links for key in link["_keys"]})
    questions = []
    if keys:
        for question in await conn.fetch(_QUESTIONS_SQL, keys):
            own = given.get(question["key"])
            questions.append(
                {
                    "key": question["key"],
                    "question": question["question"],
                    "fact_of": question["fact_of"],
                    "answers": _answers_of(question["answers"]),
                    "value": own["value"] if own else None,
                    "source": own["source"] if own else None,
                }
            )
    opened = await opened_by_link(conn, practice_id, links, viewer)
    for link in links:
        del link["_keys"]
        link["opened"] = opened.get(link["id"], [])
    if with_periods:
        periods = await periods_for_links(conn, practice_id, links, viewer, today or today_wita())
        for link in links:
            if link["one_per"] == "period":
                link["periods"] = periods.get(link["id"])
    return {"questions": questions, "links": links, **top}


def _suggested(link: dict[str, Any]) -> bool:
    return (
        link["applies"] == "yes"
        and link["decision"] is None
        and not (link["one_per"] == "case" and link["opened"])
    )


def _completed(status: str | None) -> bool:
    return (status or "").strip().lower() == "completed"


def _client_row_state(row: dict[str, Any]) -> str:
    if row["one_per"] == "period":
        return "periodic"
    if not row["has"]:
        return "missing"
    company_id = row["company"]["id"] if row["company"] else None
    if row["one_per"] == "case" and any(h["company_id"] == company_id for h in row["has"]):
        return "covered"
    return "unclear"


async def leads_to_for_client(
    conn: asyncpg.Connection,
    client_id: int,
    *,
    can_act: Callable[[str | None, str | None], bool] | None = None,
    viewer: Viewer,
) -> dict[str, Any]:
    """Collect visible suggestions using each practice's own read.

    Suggest links that apply, have no decision, and have no case opening for case links.
    Coverage includes visible non-cancelled target group members other than the row's sources.
    A period is always periodic and lists its company's ``covered_periods``, a person with coverage is unclear, and a case is covered
    only by a practice with the same subject company (including no company).
    """
    params: list[Any] = [client_id]
    clause = assignment_clause(viewer.owners, params, "p.assigned_to")
    practices = [
        p
        for p in await conn.fetch(_CLIENT_PRACTICES_SQL + clause + " ORDER BY p.id", *params)
        if not _is_cancelled(p["status"])
    ]
    if not practices:
        return {"practices": [], "rows": []}
    type_ids = list({p["practice_type_id"] for p in practices if p["practice_type_id"] is not None})
    if not type_ids:
        return {"practices": [], "rows": []}
    candidates = {r["practice_type_id"] for r in await conn.fetch(_CLIENT_CANDIDATES_SQL, type_ids)}
    if not candidates:
        return {"practices": [], "rows": []}
    subjects = {
        r["practice_id"]: {"id": r["company_id"], "name": r["company_name"]}
        for r in await conn.fetch(_CLIENT_SUBJECTS_SQL, [p["id"] for p in practices])
    }
    sources: list[dict[str, Any]] = []
    merged: dict[tuple[int | None, str], dict[str, Any]] = {}
    for p in practices:
        if p["practice_type_id"] not in candidates:
            continue
        read = await leads_to_for_practice(
            conn, p["id"], can_act=can_act, viewer=viewer, with_periods=False
        )
        if not read or not read["links"]:
            continue
        company = subjects.get(p["id"])
        suggestions = [link for link in read["links"] if _suggested(link)]
        sources.append(
            {
                "id": p["id"],
                "type": {"code": p["code"], "name": p["name"]},
                "completed": _completed(p["status"]),
                "company": company,
                "unanswered": sum(q["source"] != "confirmed" for q in read["questions"]),
                "suggested": len(suggestions),
            }
        )
        for link in read["links"]:
            if not _suggested(link):
                continue
            key = (company["id"] if company else None, link["to"]["key"])
            if key not in merged:
                merged[key] = {
                    "company": company,
                    "to": {k: link["to"][k] for k in ("key", "label")},
                    **{k: link[k] for k in ("reason", "earliest", "one_per", "period")},
                    "from": [],
                    "has": [],
                }
            merged[key]["from"].append(
                {
                    "practice_id": p["id"],
                    "type_name": p["name"],
                    "link_id": link["id"],
                }
            )
    if not merged:
        return {"practices": sources, "rows": []}
    members: dict[str, set[int]] = {}
    for member in await conn.fetch(_CLIENT_MEMBERS_SQL, list({k[1] for k in merged})):
        members.setdefault(member["group_key"], set()).add(member["practice_type_id"])
    for row in merged.values():
        excluded = {source["practice_id"] for source in row["from"]}
        matches = [
            p
            for p in practices
            if p["practice_type_id"] in members.get(row["to"]["key"], set())
            and p["id"] not in excluded
        ]
        matches.sort(key=lambda p: (p["created_at"], p["id"]), reverse=True)
        row["has"] = [
            {
                "practice_id": p["id"],
                "type_name": p["name"],
                "completed": _completed(p["status"]),
                "company_id": subjects[p["id"]]["id"] if p["id"] in subjects else None,
                "created_at": p["created_at"].isoformat(),
            }
            for p in matches
        ]
        row["state"] = _client_row_state(row)
    await covered_for_rows(conn, [r for r in merged.values() if r["one_per"] == "period"], viewer)
    rank = {state: i for i, state in enumerate(("missing", "unclear", "periodic", "covered"))}
    # Stable sorting preserves the source and link order already in the merged dict.
    rows = sorted(
        merged.values(),
        key=lambda r: (
            rank[r["state"]],
            r["company"] is None,
            r["company"]["name"].lower() if r["company"] else "",
            r["company"]["id"] if r["company"] else 0,
        ),
    )
    return {"practices": sources, "rows": rows}


async def decide_link(
    conn: asyncpg.Connection,
    practice_id: int,
    link_id: int,
    state: str,
    reason: str | None,
    decided_by: str,
) -> None:
    """Write the decision of one practice on one link, exactly as given (an upsert).

    Refusals, in this order: ``practice_not_found``, ``practice_closed`` (a cancelled practice),
    ``link_not_available`` (the read does not list this link for this practice),
    ``reason_required`` (``not_needed`` without a reason). The reason is trimmed; blank means none.
    The caller holds the practice lock.
    """
    practice = await conn.fetchrow(
        "SELECT practice_type_id, status FROM practices WHERE id = $1", practice_id
    )
    if practice is None:
        raise LinkRefused("practice_not_found", "Practice not found")
    if _is_cancelled(practice["status"]):
        raise LinkRefused(
            "practice_closed", "This practice is closed: no decision can be recorded."
        )
    type_id = practice["practice_type_id"]
    if type_id is None or not await conn.fetchval(_LISTED_SQL, type_id, link_id):
        raise LinkRefused("link_not_available", "This service is not offered for this practice.")
    cleaned = (reason or "").strip() or None
    if state == "not_needed" and cleaned is None:
        raise LinkRefused("reason_required", "Say why this is not needed.")
    await conn.execute(_UPSERT_DECISION_SQL, practice_id, link_id, state, cleaned, decided_by)


async def clear_decision(conn: asyncpg.Connection, practice_id: int, link_id: int) -> None:
    """Take a decision back. A missing decision, a link that is no longer listed, an unknown link
    and a closed practice are all fine: a decision can always be taken back."""
    await conn.execute(_DELETE_DECISION_SQL, practice_id, link_id)

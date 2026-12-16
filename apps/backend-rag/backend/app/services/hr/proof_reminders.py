"""Proof reminders (owner rule 2026-11-29): the proof of month M may be uploaded until the 5th of M+1.

Two emails per person per month (`first` from day min(30, last day) 09:00 WITA, `last` on the 4th of M+1 from
09:00) and one alert API listing the same practices. All instants are Bali time. Never logs an address or a
client name.
"""

import asyncio
import html
import os
import random
import uuid
from datetime import date, datetime, timedelta

import asyncpg
from fastapi import HTTPException

from backend.app.services.hr.delivery_bonus import WITA, employee_lateral_sql
from backend.app.services.hr.hr_service import BONUS_RUN_FIRST_MONTH, _next_month, _prev
from backend.app.utils.logging_utils import get_logger
from backend.services.notifications.email_branding import team_email_html

logger = get_logger(__name__)

_LOCK_KEY = 7_203_011_029
MAX_ATTEMPTS = 3
# Namespace of the provider idempotency keys (the notifications endpoint accepts only a UUID).
_KEY_NAMESPACE = uuid.UUID("6b1f0c52-3e0a-4c1e-9a57-2f7d9a4b8c11")
_MONTHS_ID = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]  # fmt: skip


def now_wita() -> datetime:
    return datetime.now(WITA)


def _at(month: date, day: int, hour: int = 0) -> datetime:
    return datetime(month.year, month.month, day, hour, tzinfo=WITA)


def _start_day(month: date) -> int:
    return min(30, (_next_month(month) - timedelta(days=1)).day)


def window_month(now: datetime) -> date | None:
    """The bonus month whose alert window holds `now`: [day min(30,last) 00:00, 5th of M+1 23:59:59]."""
    now = now.astimezone(WITA)
    for month in (_prev(now.date().replace(day=1)), now.date().replace(day=1)):
        if month >= BONUS_RUN_FIRST_MONTH and _at(month, _start_day(month)) <= now < _at(
            _next_month(month), 6
        ):
            return month
    return None


def due_reminder(now: datetime) -> tuple[date, str] | None:
    """(bonus month, kind) of the email due at `now`, or None. first: start day 09:00 until the 3rd of M+1
    (catch-up); last: the 4th of M+1 from 09:00 until the 5th."""
    now = now.astimezone(WITA)
    month = window_month(now)
    if month is None:
        return None
    nxt = _next_month(month)
    if _at(month, _start_day(month), 9) <= now < _at(nxt, 4):
        return month, "first"
    if _at(nxt, 4, 9) <= now:
        return month, "last"
    return None


def proofs_until(month: date) -> date:
    return _next_month(month).replace(day=5)


def _fmt(d: date) -> str:
    return f"{d.day} {_MONTHS_ID[d.month - 1]} {d.year}"


async def reminder_practices(
    conn: asyncpg.Connection, month: date, on_date: date, employee_id: int | None = None
) -> list[asyncpg.Record]:
    """R6 (r2): practices that can still earn by a proof upload. SQL narrows (state, month, no receipt or
    ledger row, not settled by a manual bonus (460), bonus rate > 0 and not forfeit-bound, assignee); the
    delivery helpers decide the rest (the upload gate or the legacy cohort, no proof held). employee_id NULL in a
    row = unresolved, skipped."""
    from backend.services.crm.delivery_proof_sweep import _OPEN_STATES, _has_proof
    from backend.services.crm.practice_delivery import legacy_cohort
    from backend.services.crm.practice_state_machine import normalize_state

    rows = await conn.fetch(
        f"""
        SELECT p.id, p.status, p.payment_status, employee.id AS employee_id, tm.email,
               COALESCE(NULLIF(trim(c.full_name), ''), 'Client #' || p.id) AS client, pt.name AS service
        FROM practices p
        JOIN practice_types pt ON pt.id = p.practice_type_id
        LEFT JOIN clients c ON c.id = p.client_id
        {employee_lateral_sql("p.assigned_to")}
        LEFT JOIN hr_employees emp ON emp.id = employee.id
        LEFT JOIN team_members tm ON tm.id = emp.team_member_id
        WHERE p.status = ANY($4::text[]) AND p.created_at < $1
          AND NOT EXISTS (SELECT 1 FROM hr_delivery_bonus_events ev WHERE ev.practice_id = p.id)
          AND NOT EXISTS (SELECT 1 FROM hr_bonus_ledger l WHERE l.practice_id = p.id)
          AND NOT EXISTS (SELECT 1 FROM hr_practice_bonus_settlements s WHERE s.practice_id = p.id)
          AND EXISTS (SELECT 1 FROM hr_bonus_rates r WHERE r.practice_type_code = pt.code AND r.is_active
                      AND r.amount_idr > 0 AND r.effective_from <= $2
                      AND (r.effective_to IS NULL OR r.effective_to >= $2)
                      AND (r.forfeit_below_idr IS NULL
                           OR hr_practice_paid_below(p.id, r.forfeit_below_idr) IS NOT TRUE))
          AND ($3::int IS NULL OR employee.id = $3)
        ORDER BY p.id
        """,
        _at(_next_month(month), 1),
        on_date,
        employee_id,
        [*_OPEN_STATES, "completed"],
    )
    kept = []
    for row in rows:
        open_gate = normalize_state(row["status"] or "") == "on_process" and row["payment_status"] == "paid"
        if not open_gate and not (row["status"] == "completed" and await legacy_cohort(conn, row["id"])):
            continue
        try:
            if await _has_proof(conn, row["id"]):  # the sweep completes those
                continue
        except HTTPException:  # no delivery requirements for the service: no upload can earn it
            continue
        kept.append(row)
    return kept


def compose(month: date, kind: str, practices: list[dict]) -> tuple[str, str]:
    """R9: (subject, html) in Bahasa Indonesia."""
    deadline = _fmt(proofs_until(month))
    lead = "Pengingat bonus" if kind == "first" else "Pengingat terakhir"
    subject = f"{lead}: unggah bukti sebelum {deadline}"
    first_of_next = _next_month(month)
    rule = (
        f"Proses yang dibuka sebelum 1 {_MONTHS_ID[first_of_next.month - 1]} dan buktinya diunggah paling "
        f"lambat {deadline} pukul 23:59 WITA masuk bonus {_MONTHS_ID[month.month - 1]} {month.year}."
    )
    items = "".join(
        f"<li>{html.escape(p['client'])} — {html.escape(p['service'])}: "
        f"<a href=\"https://kita.balizero.com/process/{p['id']}\">"
        f"https://kita.balizero.com/process/{p['id']}</a></li>"
        for p in practices
    )
    body = team_email_html(
        title=lead, intro=rule, body_html=f"<ul>{items}</ul>", signature="Zantara"
    )
    return subject, body


_NEW = """
INSERT INTO hr_proof_reminders (bonus_month, employee_id, kind, practice_ids)
VALUES ($1, $2, $3, $4) ON CONFLICT (bonus_month, employee_id, kind) DO NOTHING
RETURNING id, attempts
"""
_RETRY = """
UPDATE hr_proof_reminders SET attempts = attempts + 1, claimed_at = now(), status = 'claimed',
       practice_ids = $4
 WHERE bonus_month = $1 AND employee_id = $2 AND kind = $3 AND attempts < $5 AND status = 'rejected'
RETURNING id, attempts
"""
# Brevo remembers an idempotency key for 30 minutes only. So the runner re-sends ONLY a 'rejected' row (the
# provider definitively refused: nothing was delivered). An 'uncertain' row, or a claim older than this, may
# have been delivered: never re-sent automatically, an error names the row for explicit recovery.
_STALE_CLAIM = """
UPDATE hr_proof_reminders SET status = 'uncertain'
 WHERE status = 'claimed' AND claimed_at < now() - interval '30 minutes' RETURNING id
"""


def reminder_identity(month: date, employee_id: int, kind: str) -> str:
    """The logical identity of one reminder email."""
    return f"proof-reminder:{month:%Y-%m}:{employee_id}:{kind}"


def idempotency_key(month: date, employee_id: int, kind: str) -> str:
    """The provider key: a UUID derived from the identity, the same on every attempt of the row."""
    return str(uuid.uuid5(_KEY_NAMESPACE, reminder_identity(month, employee_id, kind)))


async def _skip_empty(pool: asyncpg.Pool, month: date, kind: str, keep: set[int]) -> None:
    """A rejected row whose practices are gone (proof uploaded meanwhile) sends nothing."""
    await pool.execute(
        """UPDATE hr_proof_reminders SET status = 'skipped_empty'
            WHERE bonus_month = $1 AND kind = $2 AND employee_id <> ALL($3::int[])
              AND attempts < $4 AND status = 'rejected'""",
        month, kind, list(keep), MAX_ATTEMPTS,
    )  # fmt: skip


async def send_due_reminders(pool: asyncpg.Pool, now: datetime | None = None) -> dict:
    """One tick. A transaction-scoped advisory lock keeps one machine in; the claim row keeps a person to
    one claim per (month, kind) even without it, and the provider key makes every attempt of a row one mail."""
    from backend.app.services.internal_email import EmailProviderRejected, send_internal_email

    now = (now or now_wita()).astimezone(WITA)
    result = {"sent": 0, "failed": 0, "skipped": 0}
    # Every tick, in or out of a send window: a claim left by a process that died mid-send is reported even
    # after the 5th (its window is over, but someone must verify whether it was delivered).
    for stale in await pool.fetch(_STALE_CLAIM):
        logger.error("proof reminder %s: claim older than 30 min, marked uncertain; verify delivery", stale["id"])
    due = due_reminder(now)
    if due is None:
        return result
    month, kind = due
    async with pool.acquire() as lock_conn, lock_conn.transaction():
        if not await lock_conn.fetchval("SELECT pg_try_advisory_xact_lock($1)", _LOCK_KEY):
            return result
        rows = await reminder_practices(lock_conn, month, now.date())
        by_person: dict[int, list[asyncpg.Record]] = {}
        for row in rows:
            if row["employee_id"] is None or not row["email"]:
                result["skipped"] += 1
                continue
            by_person.setdefault(row["employee_id"], []).append(row)
        await _skip_empty(pool, month, kind, set(by_person))
        for employee_id, practices in by_person.items():
            ids = [p["id"] for p in practices]
            claim = await pool.fetchrow(_NEW, month, employee_id, kind, ids) or await pool.fetchrow(
                _RETRY, month, employee_id, kind, ids, MAX_ATTEMPTS
            )
            if claim is None:
                continue
            subject, body = compose(month, kind, [dict(p) for p in practices])
            try:
                await send_internal_email(
                    to=practices[0]["email"], subject=subject, body=body, raise_on_failure=True,
                    email_type="proof_reminder", pool=pool, log_context=f"proof_reminder {claim['id']}",
                    idempotency_key=idempotency_key(month, employee_id, kind),
                )  # fmt: skip
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Certain only when the provider said no; anything else may have been delivered.
                if not isinstance(exc, EmailProviderRejected):
                    state = "uncertain"
                    logger.error("proof reminder %s: delivery uncertain; verify, never re-sent", claim["id"])
                elif claim["attempts"] >= MAX_ATTEMPTS:
                    state = "gave_up"
                    logger.error("proof reminder %s gave up after %s attempts", claim["id"], MAX_ATTEMPTS)
                else:
                    state = "rejected"
                result["failed"] += 1
                await pool.execute("UPDATE hr_proof_reminders SET status=$2 WHERE id=$1", claim["id"], state)
                logger.warning("proof reminder %s send failed (%s)", claim["id"], type(exc).__name__)
                continue
            result["sent"] += 1
            await pool.execute(
                "UPDATE hr_proof_reminders SET status='sent', sent_at=now() WHERE id=$1", claim["id"]
            )
    logger.info("proof_reminders month=%s kind=%s %s", month, kind, result)
    return result


def proof_reminders_enabled() -> bool:
    """Kill switch `PROOF_REMINDERS_ENABLED`: default on, "false"/"0" off."""
    return os.getenv("PROOF_REMINDERS_ENABLED", "true").strip().lower() not in {"false", "0"}


async def run_proof_reminders_scheduler(pool: asyncpg.Pool) -> None:
    """First tick 30-90 s after boot, then every 15 min +- 60 s; never raises."""
    await asyncio.sleep(random.uniform(30, 90))
    while True:
        try:
            await send_due_reminders(pool)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("proof reminders tick failed: %s", type(exc).__name__)
        await asyncio.sleep(900 + random.uniform(-60, 60))


async def proof_reminder_alert(conn: asyncpg.Connection, employee_id: int) -> dict:
    """R10: the signed-in person's alert payload."""
    now = now_wita()
    month = window_month(now)
    if month is None:
        return {"bonus_month": None, "proofs_until": None, "practices": []}
    rows = await reminder_practices(conn, month, now.date(), employee_id)
    return {
        "bonus_month": month.isoformat(),
        "proofs_until": proofs_until(month).isoformat(),
        "practices": [{"id": r["id"], "client": r["client"], "service": r["service"]} for r in rows],
    }

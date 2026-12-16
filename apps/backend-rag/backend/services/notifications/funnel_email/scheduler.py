"""Scheduling helpers + due-row runner for funnel drip emails.

Two pieces:
    subscribe_*       called from routers when a user opts in.
    fire_due          sends the due rows. It is called by the internal route
                      POST /api/funnel_email/fire-due; no scheduled job calls that
                      route today, so a reminder goes out only when someone runs it.
"""

from __future__ import annotations

import logging
import os
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from backend.app.services.internal_email import send_internal_email
from backend.services.notifications.funnel_email.confirmation import (
    CONFIRM_TOKEN_TTL,
    confirmation_url,
    issue_confirmation_token,
)
from backend.services.notifications.funnel_email.repository import (
    PENDING_KEY,
    EmailSubscription,
    EmailSubscriptionRepository,
)
from backend.services.notifications.funnel_email.templates import (
    render_clock,
    render_clock_confirmation,
    render_match_prearrival,
)

logger = logging.getLogger(__name__)

_PUBLIC_HOST = os.getenv("PUBLIC_HOST", "https://balizero.com").rstrip("/")

# A reminder is mailed only while its text is still true: every reminder is due at
# 01:00 UTC = 09:00 WITA of one day, so the window runs from 09:00 WITA to the end
# of that WITA day (15 hours), after which "expires tomorrow" is no longer right.
MAX_LATE = timedelta(hours=15)

# The notifications endpoint accepts only a UUID as idempotency key.
_KEY_NAMESPACE = uuid.UUID("0d4e7a52-8b1c-4f6a-9e3d-5c2a1b7f9e40")
# Own type, so the copies are exactly those of a keyed mail without a type
# ("portal_message"): the endpoint's cc rule has no case for either.
EMAIL_TYPE = "funnel_reminder"


# ----------------------------------------------------------------------
# Subscription helpers — call from routers on opt-in
# ----------------------------------------------------------------------


CONFIRMATION_SENT = "confirmation_sent"
CONFIRMATION_ALREADY_SENT = "confirmation_already_sent"
NOTHING_TO_CONFIRM = "nothing_to_confirm"


class ClockSubscribed(list):  # type: ignore[type-arg]
    """The subscriptions of one subscribe, plus what happened to the confirmation e-mail.

    ``confirmation`` is CONFIRMATION_SENT, CONFIRMATION_ALREADY_SENT (one went to
    this address in the last 7 days and its link also confirms this request), or
    NOTHING_TO_CONFIRM when no held future row was stored (already confirmed,
    opted out, or every date past) - one value, so no case is revealed.
    """

    confirmation: str = NOTHING_TO_CONFIRM
    # Reminder rows held by this request (awaiting the click). Rows a dedup returned
    # already released, and rows not stored (opted out, past), do not count.
    held_count: int = 0


async def subscribe_visa_clock(
    *,
    email: str,
    visa_type: str,
    entry_date: date,
    expiry_date: date,
    result_hash: str,
    whatsapp_url: str,
    pool: Any,
) -> ClockSubscribed:
    """Hold all 5 Clock reminders (D-60/30/14/7/1) until the address confirms.

    Reminders land at 09:00 WITA (UTC+8 = 01:00 UTC) on the day-of, but only
    after the owner of the address uses the signed link in the single
    confirmation e-mail sent here (double opt-in). Ones already in the past
    are skipped, and an opted-out email+app yields no subscriptions. A repeat
    subscribe sends no second confirmation within the token lifetime.
    """
    repo = EmailSubscriptionRepository(pool)
    now = datetime.now(timezone.utc)
    offsets = {
        "visa_clock_d60": 60,
        "visa_clock_d30": 30,
        "visa_clock_d14": 14,
        "visa_clock_d7": 7,
        "visa_clock_d1": 1,
    }
    payload_common: dict[str, Any] = {
        "visa_type": visa_type,
        "entry_date": entry_date.isoformat(),
        "expiry_date": expiry_date.isoformat(),
        "result_hash": result_hash,
        "whatsapp_url": whatsapp_url,
    }

    out: list[EmailSubscription] = []
    for trigger, days_before in offsets.items():
        fire_at = datetime.combine(
            expiry_date - timedelta(days=days_before),
            time(hour=1, minute=0),  # 01:00 UTC == 09:00 WITA
            tzinfo=timezone.utc,
        )
        if fire_at <= now:
            continue  # skip past checkpoints
        sub = await repo.upsert(
            email=email,
            app="visa_clock",
            trigger_type=trigger,
            payload=payload_common,
            next_fire_at=None,
            pending_fire_at=fire_at,
        )
        if not sub.unsubscribed:
            out.append(sub)

    result = ClockSubscribed(out)
    result.held_count = sum(1 for s in out if PENDING_KEY in (s.payload or {}))
    anchor = next((s for s in out if PENDING_KEY in (s.payload or {})), None)
    if anchor is not None:
        result.confirmation = await _send_confirmation_once(repo, anchor, now=now)
    return result


class ConfirmationNotSent(RuntimeError):
    """The confirmation e-mail could not be delivered; the claim was given back."""


async def _send_confirmation_once(
    repo: EmailSubscriptionRepository, anchor: EmailSubscription, *, now: datetime
) -> str:
    if not await repo.claim_confirmation(anchor.id, now=now, not_before=now - CONFIRM_TOKEN_TTL):
        return CONFIRMATION_ALREADY_SENT  # its link (7 days) also confirms this request
    rendered = render_clock_confirmation(
        confirm_url=confirmation_url(issue_confirmation_token(anchor)),
    )
    sent = await send_internal_email(
        to=anchor.email,
        subject=rendered.subject,
        body=rendered.html,
        log_context=f"funnel=visa_clock trigger=confirmation sub_id={anchor.id}",
    )
    if not sent:
        await repo.release_confirmation(anchor.id, stamp=now)
        raise ConfirmationNotSent
    return CONFIRMATION_SENT


async def subscribe_visa_match_prearrival(
    *,
    email: str,
    recommended_visa: str,
    arrival_date: date,
    pre_arrival_steps: list[str],
    result_hash: str,
    whatsapp_url: str,
    pool: Any,
) -> EmailSubscription | None:
    """Schedule one pre-arrival nudge 7 days before arrival_date.

    Returns None if the D-7 window has already passed — the caller
    can show a "you're landing in less than a week — WhatsApp us" UI
    state instead.
    """
    fire_at = datetime.combine(
        arrival_date - timedelta(days=7),
        time(hour=1, minute=0),  # 01:00 UTC
        tzinfo=timezone.utc,
    )
    if fire_at <= datetime.now(timezone.utc):
        return None

    repo = EmailSubscriptionRepository(pool)
    sub = await repo.upsert(
        email=email,
        app="visa_match",
        trigger_type="visa_match_prearrival_d7",
        payload={
            "recommended_visa": recommended_visa,
            "arrival_date": arrival_date.isoformat(),
            "pre_arrival_steps": pre_arrival_steps,
            "result_hash": result_hash,
            "whatsapp_url": whatsapp_url,
        },
        next_fire_at=fire_at,
    )
    if sub.unsubscribed:
        return None  # opted out: no nudge will be sent
    return sub


# ----------------------------------------------------------------------
# Cron runner
# ----------------------------------------------------------------------


def idempotency_key(sub: EmailSubscription) -> str:
    """Same row and same time give the same key; another row, trigger or time, another."""
    assert sub.next_fire_at is not None
    fire = sub.next_fire_at.astimezone(timezone.utc).isoformat()
    return str(uuid.uuid5(_KEY_NAMESPACE, f"{sub.id}:{sub.trigger_type}:{fire}"))


async def fire_due(*, pool: Any, limit: int = 100) -> dict[str, int]:
    """Send the rows that are due and not too late, returning counts.

    First every row more than MAX_LATE past its time is retired (``missed``: it
    is never mailed, its text would be false). Then the due ones are read; each
    is rendered, claimed and sent. The claim marks the row fired before the send
    (at most once): a row that another run has claimed, or whose owner opted out
    since the read, is not sent, and a send that fails is counted in ``failed``
    and not retried. If a template fails to render, we log and skip that row, no
    DB write happens, so a run on the same day picks it up again; after that day
    it is missed.
    """
    repo = EmailSubscriptionRepository(pool)
    missed = await repo.expire_late(max_late=MAX_LATE)
    due = await repo.fetch_due(limit=limit, max_late=MAX_LATE)

    sent = 0
    failed = 0
    skipped_render = 0
    for sub in due:
        try:
            rendered = _render(sub)
        except Exception:
            logger.exception(
                "funnel_email: render failed sub_id=%s trigger=%s",
                sub.id,
                sub.trigger_type,
            )
            skipped_render += 1
            continue

        if not await repo.claim_fire(sub.id, expected_next_fire_at=sub.next_fire_at):
            continue  # another run took it, or the owner opted out since the read

        delivered = await send_internal_email(
            to=sub.email,
            subject=rendered.subject,
            body=rendered.html,
            log_context=f"funnel={sub.app} trigger={sub.trigger_type} sub_id={sub.id}",
            email_type=EMAIL_TYPE,
            idempotency_key=idempotency_key(sub),
        )
        if delivered:
            sent += 1
        else:
            failed += 1
            logger.warning(
                "funnel_email: send failed sub_id=%s trigger=%s", sub.id, sub.trigger_type
            )

    return {
        "due": len(due),
        "sent": sent,
        "skipped_render": skipped_render,
        "failed": failed,
        "missed": missed,
    }


def _render(sub: EmailSubscription) -> Any:
    """Dispatch to template by trigger_type."""
    p = sub.payload or {}
    unsub_url = f"{_PUBLIC_HOST}/api/funnel_email/unsubscribe/{sub.unsubscribe_token}"

    if sub.trigger_type.startswith("visa_clock_"):
        return render_clock(
            trigger_type=sub.trigger_type,
            visa_type=p.get("visa_type", ""),
            expiry_date=_fmt_date(p.get("expiry_date")),
            whatsapp_url=p.get("whatsapp_url", ""),
            unsubscribe_url=unsub_url,
        )

    if sub.trigger_type == "visa_match_prearrival_d7":
        return render_match_prearrival(
            recommended_visa=p.get("recommended_visa", ""),
            arrival_date=_fmt_date(p.get("arrival_date")),
            whatsapp_url=p.get("whatsapp_url", ""),
            pre_arrival_steps=list(p.get("pre_arrival_steps", [])),
            unsubscribe_url=unsub_url,
        )

    raise ValueError(f"no renderer for trigger_type={sub.trigger_type}")


def _fmt_date(raw: str | None) -> str:
    if not raw:
        return ""
    try:
        d = date.fromisoformat(raw)
    except ValueError:
        return str(raw)
    return d.strftime("%-d %b %Y")

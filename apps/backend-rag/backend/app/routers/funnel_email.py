"""Funnel email router — one-click unsubscribe + internal cron trigger.

Endpoints:
    GET /api/funnel_email/unsubscribe/{token}   public, no auth
    GET /api/funnel_email/confirm/{token}       public, shows a button, changes nothing
    POST /api/funnel_email/confirm/{token}      public, releases the held reminders
    POST /api/funnel_email/fire-due              internal, requires API key
"""

from __future__ import annotations

import asyncpg
from fastapi import APIRouter, Depends, Header, HTTPException, Path
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from backend.app.dependencies import get_database_pool
from backend.app.utils.logging_utils import get_logger
from backend.services.notifications.funnel_email.confirmation import confirm_reminders
from backend.services.notifications.funnel_email.liveness import record_run, reminders_active
from backend.services.notifications.funnel_email.repository import (
    EmailSubscriptionRepository,
)
from backend.services.notifications.funnel_email.scheduler import fire_due

logger = get_logger(__name__)

router = APIRouter(prefix="/api/funnel_email", tags=["funnel-email"])


_UNSUB_HTML = """<!doctype html>
<html><head><meta charset=utf-8><title>Unsubscribed</title>
<style>body{font-family:-apple-system,sans-serif;padding:48px;max-width:520px;margin:0 auto;text-align:center}</style>
</head>
<body>
<h1>Unsubscribed</h1>
<p>We won't send you more Bali Zero reminders. If you change your mind, message us on WhatsApp any time.</p>
<p><a href="https://balizero.com">← Back to balizero.com</a></p>
</body></html>
"""


@router.get("/unsubscribe/{token}", response_class=HTMLResponse)
async def unsubscribe(
    token: str = Path(..., min_length=16, max_length=64),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> HTMLResponse:
    """One-click unsubscribe. Always returns 200 HTML so the email link
    works even if the token is bogus (avoid leaking which tokens exist)."""
    repo = EmailSubscriptionRepository(db_pool)
    try:
        count = await repo.unsubscribe_by_token(token)
    except (asyncpg.PostgresError, asyncpg.InterfaceError):
        logger.exception("funnel_email.unsub: DB error")  # no token: it is a capability
        count = 0
    del count  # one identical page whether or not the token matched
    return HTMLResponse(_UNSUB_HTML)


def _page(title: str, text: str) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html><head><meta charset=utf-8><title>"
        f"{title}</title><style>body{{font-family:-apple-system,sans-serif;padding:48px;"
        "max-width:520px;margin:0 auto;text-align:center}</style></head><body>"
        f"<h1>{title}</h1><p>{text}</p></body></html>"
    )


@router.get("/confirm/{token}", response_class=HTMLResponse)
async def confirm_page(
    token: str = Path(..., min_length=16, max_length=1024),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> HTMLResponse:
    """The e-mail link lands here. It only shows a button: a mail scanner that
    opens the link must not confirm on the owner's behalf, so the same page
    answers every token and the state change is the POST below. The sentence
    above the button promises reminders only while the job that sends them
    runs; ``reminders_active`` answers False when the read fails, so the page
    still opens with the honest text and the button."""
    del token
    if await reminders_active(db_pool):
        sentence = "Press the button to start your Visa Clock reminder e-mails."
    else:
        sentence = (
            "Press the button to confirm your e-mail address. "
            "Email reminders are not active at the moment."
        )
    return HTMLResponse(
        "<!doctype html><html><head><meta charset=utf-8><title>Confirm reminders</title>"
        "<style>body{font-family:-apple-system,sans-serif;padding:48px;max-width:520px;"
        "margin:0 auto;text-align:center}</style></head><body><h1>Confirm reminders</h1>"
        f"<p>{sentence}</p>"
        '<form method="post"><button type="submit">Confirm reminders</button></form>'
        "</body></html>"
    )


@router.post("/confirm/{token}", response_class=HTMLResponse)
async def confirm_submit(
    token: str = Path(..., min_length=16, max_length=1024),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> HTMLResponse:
    """Release the held reminders. A tampered, expired or foreign token gets
    one generic page and changes nothing."""
    try:
        released = await confirm_reminders(pool=db_pool, token=token)
    except (asyncpg.PostgresError, asyncpg.InterfaceError):
        logger.exception("funnel_email.confirm: DB error")  # no token: it is a capability
        released = None
    if released == 0:
        return _page(
            "No reminders left",
            "There is nothing left to send for this result: the reminder dates have "
            "passed or the reminders were already confirmed.",
        )
    if released:
        if await reminders_active(db_pool):
            return _page("Reminders confirmed", "You will now receive your Visa Clock reminders.")
        return _page(
            "Reminders confirmed",
            "Your confirmation is saved, but email reminders are not active at the moment. "
            "Please note your dates yourself.",
        )
    return _page("Link not valid", "This link is invalid or has expired. Please subscribe again.")


class FireDueResponse(BaseModel):
    due: int
    sent: int
    skipped_render: int
    failed: int
    missed: int


@router.post("/fire-due", response_model=FireDueResponse)
async def cron_fire_due(
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    x_internal_key: str | None = Header(default=None),
) -> FireDueResponse:
    """Internal cron endpoint. Runs the due-row sender.

    Auth: X-Internal-Key header must match INTERNAL_CRON_KEY env var.
    No scheduled job calls this route today: reminders go out only when it is run.
    A reminder more than 15 hours past its time is not mailed (counted in ``missed``).
    Each run leaves its time: the site offers the reminders only while runs are recent.
    """
    import os

    expected = os.getenv("INTERNAL_CRON_KEY", "")
    if not expected or x_internal_key != expected:
        raise HTTPException(status_code=403, detail="Forbidden")

    stats = await fire_due(pool=db_pool)
    await record_run(db_pool, stats)
    return FireDueResponse(**stats)

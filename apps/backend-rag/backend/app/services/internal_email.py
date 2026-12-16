"""Shared client for the internal Brevo email adapter.

The Nuzantara backend exposes a notifications endpoint at
``/api/notifications/send-email`` (Pydantic model ``SendEmailRequest`` in
``backend/app/modules/notifications/router.py``) which routes outbound mail
through Brevo. Multiple modules need to send emails through this adapter
(HR notifications, CRM notifiers, attendance ultimatums, bonus alerts);
this module centralizes the wire format so the schema contract — in
particular ``cc`` as a comma-joined string, NOT a list — cannot drift.

History:
- Same scar fixed twice already: commits 08c4df17c (attendance_monitor.py)
  and 3dffb6e6e (hr_leave_notifier.py). Both regressed because the receiving
  Pydantic model declares ``cc: str | None`` and rejects list payloads with
  422. Centralizing here removes the duplication that enabled the recurrence.
- 2026-04-21: added ``email_type`` / ``pool`` kwargs for ``email_send_log``
  audit trail (migration 126). Critical email types (see
  ``email_audit.CRITICAL_EMAIL_TYPES``) additionally page the owner via
  Telegram on failure. Audit is opt-in per call — omitting ``pool`` keeps
  the legacy fire-and-forget behavior bit-for-bit identical.

Semantics:
- Fire-and-forget: ``send_internal_email`` catches every exception and logs a
  warning. It NEVER raises unless ``raise_on_failure=True``. When ``pool``
  and ``email_type`` are provided, failures are also persisted so the retry
  worker can re-attempt delivery.
- Returns ``True`` only when the send actually succeeded — HTTP 2xx AND the
  response body's ``success`` field is ``True``. The endpoint's own provider
  chain (Zoho/Brevo/Resend) can exhaust every leg and still answer HTTP 200
  with ``{"success": false, ...}`` (`SendEmailResponse` in
  ``notifications/router.py``); a bare ``raise_for_status()`` would call that
  a delivery. ``False`` on any swallowed failure — network error, non-2xx,
  OR a 200 that fails this check (including an unparseable/non-dict body,
  treated as not-delivered rather than guessed at). A caller that has been
  ignoring the return value (every caller as of 2026-09-25) sees no change —
  ``await send_internal_email(...)`` still fires and forgets identically.
  This exists so a caller that DOES need to know delivery, not just intent,
  has a truthful signal instead of having to infer it from logs.
- Schedule via FastAPI ``BackgroundTasks`` if invoked from a request handler,
  so the client does not pay the network latency.

Configuration:
- ``INTERNAL_EMAIL_API_URL`` env var (default points at the Fly production app)
- ``NUZANTARA_API_KEY`` env var for the ``X-API-Key`` header
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.notifications.email_audit import (
    format_send_error,
    is_critical,
    log_email_attempt,
    notify_email_failure_critical,
    record_email_result,
)
from backend.services.notifications.email_http import get_email_client

if TYPE_CHECKING:
    import asyncpg


class EmailProviderRejected(RuntimeError):
    """The provider explicitly rejected a keyed notification."""


class EmailDeliveryUncertain(RuntimeError):
    """Acceptance could not be established for a keyed notification."""


logger = logging.getLogger(__name__)


class InternalEmailNotDeliveredError(RuntimeError):
    """The endpoint answered HTTP 200 but its own provider chain never sent
    the mail (``success`` missing/false, or an unparseable body).

    A ``RuntimeError`` subclass, not a bare one — so a caller with its own
    fallback transport (``services/crm/notifiers.py::send_birthday_email``,
    the only one today) can catch THIS specifically, distinct from a network
    error (``httpx.HTTPError``/``OSError``), instead of a bare
    ``except Exception`` swallowing it into a generic failure log that
    carries whatever PII the caller's own except-block was not written to
    redact.
    """


_EMAIL_API_URL = os.getenv(
    "INTERNAL_EMAIL_API_URL",
    "https://nuzantara-rag.fly.dev/api/notifications/send-email",
)
_EMAIL_API_KEY = os.getenv("NUZANTARA_API_KEY", "")


#: Types whose ``email_type`` the route must see even though the caller passes no idempotency
#: key (a key would pin one provider and lose the fallback). A fixed set decided here, never
#: "every type": the route derives the copy list from the type, so forwarding another type
#: would change who is copied on that caller's mail.
FORWARDED_EMAIL_TYPES = frozenset(
    {
        "visa_clock_confirmation",
        "portal_login_link",
        "portal_invitation",
        "newsletter_confirmation",
    }
)


async def send_internal_email(
    *,
    to: str,
    subject: str,
    body: str,
    cc: list[str] | None = None,
    log_context: str | None = None,
    raise_on_failure: bool = False,
    email_type: str | None = None,
    pool: asyncpg.Pool | None = None,
    practice_id: int | None = None,
    client_id: int | None = None,
    idempotency_key: str | None = None,
) -> bool:
    """Send an email through the internal Brevo adapter.

    Fire-and-forget by default: catches every exception, logs a warning,
    never raises. Pass ``raise_on_failure=True`` to propagate exceptions
    instead — useful when the caller has its own fallback transport
    (e.g. Zoho) and needs to detect Brevo failures.

    Returns:
        ``True`` only when the send actually delivered: HTTP 2xx AND the
        response body's ``success`` field is ``True``. ``False`` on any
        swallowed failure — network error, non-2xx, or a 200 whose body
        reports ``success=false`` (the endpoint's own provider chain
        exhausted every leg) or has no usable ``success`` field at all.
        When ``raise_on_failure`` is True and any of those happen, this
        raises instead of returning ``False``.

    Args:
        to: primary recipient address
        subject: email subject (already prepared by the caller, no further
            escaping is performed)
        body: HTML body (already escaped by the caller)
        cc: list of CC addresses; joined with ", " before sending and omitted
            from the payload entirely when empty/None. The receiving
            ``SendEmailRequest`` Pydantic model declares ``cc: str | None``
            and would reject a list payload with 422.
        log_context: optional short string included in success/failure log
            lines so the caller can correlate the email with its source (e.g.
            ``"hr_leave req=42"`` or ``"crm bonus practice=99"``).
        raise_on_failure: when True, re-raise after logging instead of
            swallowing. Default False (fire-and-forget).
        email_type: audit classification (e.g. ``"hr_bonus"``,
            ``"cron_visa"``). Required if ``pool`` is provided. If present in
            :data:`CRITICAL_EMAIL_TYPES`, failures also page via Telegram.
        pool: if provided alongside ``email_type``, writes pre/post audit
            rows to ``email_send_log`` so the retry worker can recover.
        practice_id / client_id: correlation keys for audit & dashboard.
    """
    audit_enabled = pool is not None and email_type is not None
    row_id: int | None = None

    if audit_enabled:
        row_id = await log_email_attempt(
            pool,  # type: ignore[arg-type]
            email_type=email_type,  # type: ignore[arg-type]
            to_email=to,
            subject=subject,
            practice_id=practice_id,
            client_id=client_id,
        )

    try:
        payload: dict[str, str] = {
            "to": to,
            "subject": subject,
            "body": body,
        }
        if idempotency_key:
            payload["idempotency_key"] = idempotency_key
            payload["email_type"] = email_type or "portal_message"
        elif email_type in FORWARDED_EMAIL_TYPES:
            payload["email_type"] = email_type
        if cc:
            payload["cc"] = ", ".join(cc)

        client = await get_email_client()
        response = await client.post(
            _EMAIL_API_URL,
            headers={"X-API-Key": _EMAIL_API_KEY},
            json=payload,
        )
        response.raise_for_status()
        if idempotency_key and response.json().get("success") is not True:
            if response.json().get("delivery_uncertain"):
                raise EmailDeliveryUncertain("email_delivery_uncertain")
            raise EmailProviderRejected("email_provider_rejected")

        # The endpoint answers HTTP 200 even when its own provider chain
        # (Zoho -> Brevo, or Brevo -> Resend -> Zoho) exhausted every leg —
        # `SendEmailResponse(success=False, message="All providers
        # failed: ...")` in notifications/router.py ~:537. raise_for_status()
        # cannot see that: a 200 never raises. A missing or unparseable body
        # counts as NOT delivered, same as an explicit success=false — this
        # is the one place that decides "delivered" and it must not guess.
        try:
            response_data = response.json()
        except ValueError:
            response_data = None
        if not isinstance(response_data, dict) or response_data.get("success") is not True:
            # Constant text, never the body's `message`: that string relays
            # provider errors, which can name the rejected recipient, and the
            # `except` below logs this exception's text.
            raise InternalEmailNotDeliveredError("email API returned 200 without success=true")

        logger.info(
            "Internal email sent: to=%s cc_count=%d context=%s",
            redact_identifier_for_log(to),
            len(cc or []),
            log_context or "",
        )
        if audit_enabled:
            await record_email_result(
                pool,  # type: ignore[arg-type]
                row_id,
                status="sent",
                provider="brevo",
            )
        return True
    except Exception as e:
        err_msg = format_send_error(e)
        # Type only in the log line, never `err_msg`: it relays the
        # provider's own text (see the `raise` above and
        # `format_send_error`'s HTTPStatusError branch), which can name the
        # rejected recipient. `err_msg` still feeds the audit row (visible in
        # /api/admin/email-health) and the critical-failure notifier below (a no-op
        # since the Telegram retirement of 2026-11-07: nobody is paged) — both are
        # diagnostic surfaces that need the detail this log line does not.
        logger.warning(
            "Internal email failed (context=%s): %s",
            log_context or "",
            type(e).__name__,
        )
        if audit_enabled:
            await record_email_result(
                pool,  # type: ignore[arg-type]
                row_id,
                status="failed",
                provider="brevo",
                error_message=err_msg,
            )
            if is_critical(email_type):  # type: ignore[arg-type]
                notify_email_failure_critical(
                    email_type=email_type,  # type: ignore[arg-type]
                    to_email=to,
                    subject=subject,
                    practice_id=practice_id,
                    error=err_msg,
                )
        if raise_on_failure:
            raise
        return False

"""Email audit trail + critical-failure Telegram alerts.

Every email the backend sends (Brevo direct, Brevo via internal_email, Zoho
fallback) writes a row to ``email_send_log`` (migration 126) before the
network call and updates it after. When a CRITICAL email type fails and
cannot be retried locally, the caller may call
:func:`notify_email_failure_critical` to page the owner via Telegram.

The single-writer principle — only this module touches ``email_send_log`` —
means the retry worker in ``email_health_monitor.py`` can reason about
state transitions deterministically.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from backend.app.utils.log_safety import describe_error
from backend.core.secret_log_redaction import install_telegram_token_redaction
from backend.core.telegram_retirement import telegram_is_retired
from backend.security.pii_log_identifier import redact_identifier_for_log

install_telegram_token_redaction()

if TYPE_CHECKING:
    import asyncpg

logger = logging.getLogger(__name__)


# Shared here to avoid a cycle through practice_status_listener.
class EmailNotDelivered(RuntimeError):
    """The internal send endpoint answered 200 but reported ``success=false``."""

    def __init__(self, message: str, *, delivery_uncertain: bool = False) -> None:
        super().__init__(message)
        self.delivery_uncertain = delivery_uncertain


def raise_if_not_delivered(response: Any) -> None:
    """Raise :class:`EmailNotDelivered` when the send endpoint's 200 says ``success=false``.

    The endpoint answers 200 when every provider failed and when a keyed send is uncertain.
    A body that cannot be read as a JSON object says nothing either way and is left alone.
    """
    try:
        answer = response.json()
    except Exception:
        return
    if not isinstance(answer, dict) or answer.get("success") is not False:
        return
    message = str(answer.get("message") or "send endpoint reported failure")[:200]
    raise EmailNotDelivered(
        message,
        delivery_uncertain=answer.get("delivery_uncertain") is True,
    )


# Owner chat_id comes from TELEGRAM_OWNER_CHAT_ID (no fallback: unset = no alert).
# We prefer the env var so tests can override with a stub chat_id.
_OWNER_CHAT_ID: str = os.getenv("TELEGRAM_OWNER_CHAT_ID", "").strip()

# Email types treated as operationally critical. Failure on these triggers a
# Telegram alert immediately (bypassing the retry queue's 3-attempt wait).
CRITICAL_EMAIL_TYPES: frozenset[str] = frozenset(
    {
        "waiting_docs_client",
        "waiting_docs_team",
        "completion_client",
        "completion_team",
        "hr_bonus",
        "invoice_client",
        "welcome",
        "portal_invitation",
        "process_start_client",
        "payment_client",
        "payment_team",
        "status_submitted_client",
        "status_approved_client",
    }
)

# Email types whose body cannot be reconstructed at retry time
# (personalized HTML, document URLs, brochure attachments). The retry
# worker would produce a "[RETRY] original subject was X" stub — a
# confusing meta-email from the client's point of view. For these types,
# a first failure is escalated directly to the owner via Telegram and
# the row is marked `retry_after=NULL` so `check_and_retry_failed_emails`
# never touches it. `escalate_unrecoverable` picks it up on the next
# monitor pass. Team-facing and stateless notifications (hr_bonus,
# waiting_docs_team, completion_team, invoice_client, cron_*) are
# acceptable to retry because a resent plain notification still conveys
# the actionable content.
NON_RESURRECTABLE_EMAIL_TYPES: frozenset[str] = frozenset(
    {
        "waiting_docs_client",
        "completion_client",
        "welcome",
        "portal_invitation",
        "process_start_client",
        "payment_client",
        "status_submitted_client",
        "status_approved_client",
        # The team copy of a milestone the client is not told about (hidden practice): a late
        # "[RETRY]" stub of it would mislead.
        "milestone_hidden_team",
        # The daily notifier run is its own retry (the invoices stay due until
        # the digest is delivered); a "[RETRY]" stub on top would be a duplicate.
        "unpaid_invoice_digest",
        # The proof reminder owns its retries (hr_proof_reminders, one provider key per row); a generic
        # "[RETRY]" copy would be a second mail the claim ledger knows nothing about.
        "proof_reminder",
    }
)

# Retry schedule: 1h after first failure, 4h after second, escalate after third.
_RETRY_BACKOFF = (
    timedelta(hours=1),
    timedelta(hours=4),
)


async def log_email_attempt(
    pool: asyncpg.Pool,
    *,
    email_type: str,
    to_email: str,
    subject: str | None = None,
    practice_id: int | None = None,
    client_id: int | None = None,
    attempt_number: int = 1,
    payload_cache: dict[str, Any] | None = None,
) -> int | None:
    """Insert a 'sending' row immediately before the network call.

    Returns the row id; caller passes it back to :func:`record_email_result`.
    If DB insert fails, returns None and the caller proceeds without audit —
    the email attempt itself is not gated on audit success.
    """
    try:
        async with pool.acquire() as conn:
            row_id = await conn.fetchval(
                """
                INSERT INTO email_send_log
                    (email_type, practice_id, client_id, to_email,
                     subject, status, attempt_number, payload_cache)
                VALUES ($1, $2, $3, $4, $5, 'sending', $6, $7::jsonb)
                RETURNING id
                """,
                email_type,
                practice_id,
                client_id,
                to_email,
                (subject or "")[:500],
                attempt_number,
                json.dumps(payload_cache) if payload_cache is not None else None,
            )
            return int(row_id) if row_id is not None else None
    except Exception as exc:
        # C4 (PR #7385 gate follow-up): a DB exception's text is not
        # controlled input — a unique-constraint violation on `to_email`,
        # for instance, echoes the value straight back. Scrub before it
        # reaches the log: describe_error returns a fixed family label, and the logger
        # logs that; this exception is a database error, so no HTTP status is
        # appended, and the exception's own text never reaches the log.
        logger.warning("email_audit: log_email_attempt failed: %s", describe_error(exc))
        return None


async def claim_email_once(
    pool: asyncpg.Pool,
    *,
    email_type: str,
    to_email: str,
    subject: str,
    practice_id: int,
    client_id: int | None,
    since: float | None,
) -> int | None:
    """Insert the 'sending' row of an email unless the practice already has one of that type.

    ``since`` (epoch seconds) looks only at the rows written after it; None looks at all of them,
    whatever their status: an email whose fate is unknown counts as sent. The lock makes two
    machines that handle the same change take turns, so the second one finds the first one's row.
    Returns the row id, or None when there is a row already. A failure raises.
    """
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtext($1), $2)", email_type, practice_id
        )
        return await conn.fetchval(
            """
            INSERT INTO email_send_log
                (email_type, practice_id, client_id, to_email, subject, status)
            SELECT $1::varchar, $2::int, $3::int, $4, $5, 'sending'
            WHERE NOT EXISTS (
                SELECT 1 FROM email_send_log
                WHERE email_type = $1 AND practice_id = $2
                  AND ($6::float8 IS NULL OR created_at > to_timestamp($6::float8))
            )
            RETURNING id
            """,
            email_type,
            practice_id,
            client_id,
            to_email,
            subject[:500],
            since,
        )


async def record_email_result(
    pool: asyncpg.Pool,
    row_id: int | None,
    *,
    status: str,
    provider: str | None = None,
    error_message: str | None = None,
) -> None:
    """Update the 'sending' row with terminal status, in one acquisition and one UPDATE.

    status ∈ {'sent','failed','escalated','skipped_idempotent'}. On 'failed' the UPDATE itself
    sets ``retry_after`` from the row's own ``attempt_number`` and ``email_type`` (database
    clock, :data:`_RETRY_BACKOFF`, never for :data:`NON_RESURRECTABLE_EMAIL_TYPES`), so there is no
    separate lookup whose failure could leave a retry-safe type with a NULL ``retry_after``.
    A lost wait for the only write leaves the row 'sending' for every type, as a lost wait on a
    'sent' result always did, and the stale monitor takes it. If ``row_id`` is None (audit insert
    failed earlier), this is a no-op.
    """
    if row_id is None:
        return
    if status not in {"sent", "failed", "escalated", "skipped_idempotent"}:
        logger.warning("email_audit: invalid status %r, coercing to failed", status)
        status = "failed"

    # `status` travels twice, as $2 and $5. One shared parameter used to
    # feed both the `status` assignment (character varying) and the
    # `CASE WHEN ... = 'sent'` comparison (text): Postgres refuses to
    # PREPARE a parameter whose uses deduce two types ("inconsistent types
    # deduced for parameter $2 -- text versus character varying"), so this
    # UPDATE never ran and the except below swallowed it. Every audited
    # email therefore stayed 'sending' although it had been delivered;
    # check_stale_sendings then flipped it to failed, and the retry worker
    # mailed the recipient a "[RETRY] <subject>" notice for every
    # retry-safe type — measured on production 2026-09-21, over 30 days:
    # 91 hr_bonus, 97 invoice_client and 182 waiting_docs_team rows at
    # attempt 2, one per attempt-1 row, while every client-facing type
    # was escalated to the owner as undeliverable. Same defect, same cure
    # as `notifications/service.py` (notification_alerts, 2026-09-01).
    # $5 only appears in text comparisons; the non-resurrectable set ($6, text[]) and the
    # backoff ($7, interval[]) come from the module constants, the one source.
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE email_send_log
                   SET status = $2,
                       provider = COALESCE($3, provider),
                       error_message = $4,
                       sent_at = CASE WHEN $5 = 'sent' THEN NOW() ELSE sent_at END,
                       retry_after = CASE
                           WHEN $5 = 'failed'
                            AND NOT (email_type = ANY($6::text[]))
                            AND attempt_number BETWEEN 1 AND cardinality($7::interval[])
                           THEN NOW() + ($7::interval[])[attempt_number]
                           ELSE NULL
                       END
                 WHERE id = $1
                """,
                row_id,
                status,
                provider,
                (error_message or "")[:4000] if error_message else None,
                status,
                sorted(NON_RESURRECTABLE_EMAIL_TYPES),
                list(_RETRY_BACKOFF),
            )
    except Exception as exc:
        logger.warning(
            "email_audit: record_email_result failed for %d: %s",
            row_id,
            describe_error(exc),
        )


# `error`/`subject` are caller-supplied free text and can themselves carry
# the recipient's address (e.g. a provider bounce message quoting it back).
# Redacting only `to_email` below is not enough for this Telegram alert —
# it is an OUTPUT, not storage.
#
# Markdown delimiters are part of the TOKEN SHAPE again (C1, PR #7385 gate
# follow-up — restores the round-1 shape): excluding them entirely (M5,
# round 2) fixed the `*Delivery to a@b*` case but broke any address that
# itself CONTAINS a delimiter — `first_last@x` matched only `last@x` (the
# `_` split the local part in two, and the stray `first_` before it never
# matched anything, so it survived unredacted); `x@sub_domain` matched
# only `x@sub` for the same reason on the domain side. Excluding
# `@`/whitespace/quotes/backtick/angle-brackets is enough to keep one
# match from spanning two addresses or leaking past a sentence boundary;
# `*_[]()` inside a token are the address's own characters until proven
# otherwise. What M5 actually needed is peeling, not exclusion — see
# `_redact_token` below: a LEADING/TRAILING run of delimiter chars right
# at the very edge of a token (never in the interior) still belongs to
# the surrounding Markdown, not the address, and goes back into the
# output unredacted, keeping `*Delivery to a@b*`'s closing `*` (and
# Telegram's parse_mode="Markdown" balance) intact.
#
# K1 (PR #7417 gate follow-up, CodeQL alert 9200, `py/polynomial-redos`):
# this used to be three `re` patterns — `_EMAIL_TOKEN_RE.sub(...)` plus two
# peel regexes. Two of the three have the same shape CodeQL flagged on C6's
# `_TRAILING_PARTIAL_TOKEN_RE`: an unanchored (or `.search`-driven) scan
# whose failure mode backtracks per START POSITION, so a non-matching run
# costs O(length²) rather than O(length) — measured 1.05-1.64s at 20k
# chars for the token regex and the trailing peel (N2, PR #7426 gate: the
# leading peel was `^[…]+` via `.match`, which is anchored and was already
# linear — only the other two were ever quadratic). `_bounded_scrub` bounds
# every caller to 120/400 chars (a few ms even at that cost), so this was
# never a live DoS, but the fix is the same one C6 already established:
# replace with a construct that cannot backtrack. Below, `_scrub_word` is a
# single forward pass (each character visited a bounded number of times,
# never re-scanned from an earlier position — the same "two-pointer" shape
# as `_strip_trailing_partial_token`), and `_redact_token`'s peel uses
# `str.lstrip`/`str.rstrip` over explicit character sets — a builtin, not
# a regex, so there is no pattern for CodeQL (or an adversarial input) to
# find a blowup in.
#
# K3 (PR #7417 gate follow-up, folded into the #7385 C4 PR): `'`/`` ` ``
# are valid RFC 5322 `atext` (same class as `_`/`*` above) and were wrongly
# excluded as hard boundaries — `qzvkwy'x@y.com` used to split into two
# "words" at the apostrophe, so the fragment before it (`qzvkwy`) had no
# `@` of its own and survived unredacted. They are content now, consumed
# into the digest like any other local-part character. `"` stays out of
# `_HARD_BOUNDARY_CHARS` too (RFC 5322 quoted-string local parts,
# `"qzvk wjyg"@example.com`, can contain a space that must NOT split the
# token in two), but a bare `"` is not itself address content, so
# `_scrub_email_tokens` treats it specially: only a `"..."` span
# IMMEDIATELY followed by `@` (checked with one `str.find` per quote, see
# below) is pulled into the current word across whitespace; every other
# quote — unpaired, or paired but not adjacent to `@` (plain prose like
# `"call me @home"`) — is ordinary content and whitespace inside it still
# splits words normally. `_redact_token` peels a matched `"..."` pair that
# wraps the WHOLE token (`"someone@example.com"` → `"id:…"`, symmetric,
# nothing left unbalanced); a quote that is not at both edges — the
# quoted-local case, where the closing `"` sits mid-token right before
# `@` — is left as content and digested with the rest, deliberately: an
# edge-only peel there would leave an orphan opening quote with nothing to
# pair it, trading one cosmetic residual for another. Either way no
# fragment of the local part survives.
#
# Linear-time argument for the added `str.find('"', j + 1)` lookahead: it
# runs once per `"` encountered, searching only as far as the NEXT `"` (or
# EOF). Those searched ranges are the gaps BETWEEN consecutive quotes,
# which partition the string — they never overlap, so their total length
# is bounded by the length of the text itself, however many quotes it has.
# A pairing that is found but rejected (no `@` right after) does not skip
# ahead; the scan falls back to advancing one character at a time, so nothing
# is double-counted. Total added work is O(n); see
# `test_scrub_email_tokens_handles_many_lone_quotes_without_hanging` for a
# measured run.
_MD_DELIMS = "*_[]()"
_TRAILING_PUNCT_CHARS = _MD_DELIMS + ".,;:!?"
#: A token never spans one of these, beyond whitespace — matches the `<>`
#: chars the old `_EMAIL_TOKEN_RE`'s two character classes excluded (`@` is
#: handled separately below: it is *within* a token, as the local/domain
#: separator, never a boundary). `"'`` ` are deliberately NOT here — see the
#: K3 comment above.
_HARD_BOUNDARY_CHARS = "<>"


def _redact_token(token: str) -> str:
    """Peel edge Markdown/punctuation (and a matched quote pair) off
    ``token``, digest the core.

    A leading run of `*_[]()` and a trailing run of that same set plus
    sentence punctuation (`.,;:!?`) are peeled off and reattached to the
    output verbatim — they belong to the surrounding text, not the
    address (e.g. `(a@b).` keeps its parenthesis and period). Anything
    INSIDE the token (e.g. `first_last@x`'s `_`, or `o'brien@x`'s `'`) is
    part of the address as far as this function is concerned and is
    consumed into the digest like any other character, so no fragment of
    it survives. `@` is never in either strip set, so a token can never be
    peeled down past its own `@` — there is always something left to digest.

    K3: a `"`-wrapped token (`"someone@example.com"`, both edges) peels the
    same way — `"id:…"`, quotes preserved, nothing unbalanced. A quote pair
    that does NOT wrap the whole token — the quoted-local shape,
    `"qzvk wjyg"@x`, whose closing `"` sits mid-token right before `@` — is
    deliberately left alone here and digested as ordinary content: peeling
    only the leading quote there would leave an orphan with no matching
    close, trading one cosmetic residual for another. Either way, no PII
    fragment survives.
    """
    quoted = len(token) > 1 and token[0] == '"' and token[-1] == '"'
    inner = token[1:-1] if quoted else token
    core = inner.lstrip(_MD_DELIMS)
    prefix = inner[: len(inner) - len(core)]
    stripped_core = core.rstrip(_TRAILING_PUNCT_CHARS)
    suffix = core[len(stripped_core) :]
    digested = prefix + redact_identifier_for_log(stripped_core) + suffix
    return f'"{digested}"' if quoted else digested


def _scrub_word(word: str) -> str:
    """Redact every `local@domain`-shaped span in ``word`` (no boundary
    chars in it — see `_scrub_email_tokens`), left to right, non-overlapping.

    Single forward pass: ``i`` only ever advances, and every `str.find`
    call starts where the last one left off, so each character of
    ``word`` is examined a bounded number of times across the whole call
    — linear, matching the local/domain classes' own exclusion of `@`
    from each other (a local or domain part can never itself contain a
    second `@`, so the first `@` found always demarcates local from
    domain, and the next `@` after it — if any — ends the domain and
    starts the next candidate token).
    """
    out: list[str] = []
    i = 0
    n = len(word)
    while i < n:
        at = word.find("@", i)
        if at == -1:
            out.append(word[i:])
            break
        if at == i:
            # Empty local part right here — this `@` can't start a match.
            # Emit it literally, retry from the next character (mirrors
            # the old regex failing to match at this position and the
            # scanner advancing by one).
            out.append(word[i])
            i += 1
            continue
        second_at = word.find("@", at + 1)
        domain_end = second_at if second_at != -1 else n
        if domain_end == at + 1:
            # Empty domain (e.g. "a@@b") — this `@` can't complete a
            # match either. Emit local text + this `@` literally, retry
            # right after it.
            out.append(word[i : at + 1])
            i = at + 1
            continue
        out.append(_redact_token(word[i:domain_end]))
        i = domain_end
    return "".join(out)


def _scrub_email_tokens(text: str) -> str:
    """Replace every email-shaped token in ``text`` with its log-safe digest.

    Splits ``text`` into boundary-free "words" (whitespace and
    `_HARD_BOUNDARY_CHARS` never belong to a token, so they pass through
    untouched) and hands each word to `_scrub_word`. Both passes are
    single forward scans — see the K1 comment above the module-level
    constants for why that matters.

    K3: a word's end normally stops at the first whitespace/hard-boundary
    character, but a `"..."` span immediately followed by `@` — a quoted
    local part, `"qzvk wjyg"@example.com` — is pulled in whole, embedded
    whitespace and all, because splitting on that inner space would strand
    `"qzvk` with no `@` of its own to redact it. Every other quote (no
    pairing `"` at all, or one that is not immediately followed by `@` —
    ordinary prose like `"call me @home"`) is left as ordinary content and
    does not suppress whitespace-splitting; see the K3 comment above the
    module-level constants for the linear-time argument.
    """
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace() or ch in _HARD_BOUNDARY_CHARS:
            out.append(ch)
            i += 1
            continue
        j = i
        while j < n:
            c = text[j]
            if c == '"':
                close = text.find('"', j + 1)
                if close != -1 and close + 1 < n and text[close + 1] == "@":
                    j = close + 1
                    continue
                j += 1
                continue
            if c.isspace() or c in _HARD_BOUNDARY_CHARS:
                break
            j += 1
        out.append(_scrub_word(text[i:j]))
        i = j
    return "".join(out)


#: A truncation cut can land mid-token (e.g. right after `@`, or inside a
#: domain) and leave a fragment `_scrub_email_tokens` cannot match — its
#: regex needs at least one character on BOTH sides of `@`. `leak.probe@`
#: with nothing after `@` never matches, so it would survive truncation
#: unredacted. This strips a trailing PARTIAL token — the same case is
#: reachable whether or not `@` is actually present in it.
def _strip_trailing_partial_token(text: str) -> str:
    """Drop the trailing run of non-whitespace chars — same result as
    ``re.sub(r"\\S+$", "", text)``, replaced (C6, CodeQL alert 9192,
    ``py/polynomial-redos``) because that pattern is genuinely polynomial:
    fed 20k chars directly it measured ~2.0s, even though its only caller
    (`_bounded_scrub`) already bounds every call to its own 120/400-char
    ``limit`` (~1.4ms there) and the shape is unreachable at the size that
    made it slow. A right-to-left linear scan for the last whitespace
    character has the same worst case on any input size — it walks the
    string once, never backtracks.
    """
    i = len(text)
    while i > 0 and not text[i - 1].isspace():
        i -= 1
    return text[:i]


def _bounded_scrub(text: str, limit: int) -> str:
    """Truncate to ``limit`` chars, drop a trailing partial token, then scrub.

    Order matters (M4, PR #7385 round 2). Scrubbing BEFORE truncating would
    run the regex over unbounded caller-supplied text — measured quadratic
    on a long non-matching run (20k chars ~= 1.05s) — so truncation happens
    first, bounding every call to this function's own ``limit``. But
    truncating first can cut an address mid-token; if the cut did not land
    on a whitespace boundary, the trailing partial token is dropped entirely
    before scrubbing runs, rather than left for the regex to (fail to) catch.

    Only applied when the cut is actually mid-token: both `text[limit - 1]`
    (the last kept char) AND `text[limit]` (the first dropped char) must be
    non-whitespace (C3, PR #7385 gate follow-up). Checking only the first
    of those — the pre-fix shape — could not tell "cut mid-token" apart
    from "cut landed exactly on a token boundary", and dropped a COMPLETE
    last token whenever the very next original character happened to be
    whitespace (e.g. `limit=3` on `"abc def"`: `text[3]` is a space, `"abc"`
    is whole, but the old check saw `"abc"[-1]` was not whitespace and
    stripped it to `""` anyway). A single token longer than `limit` with no
    whitespace at all in it — the shape this function exists to bound —
    still collapses to an empty field either way: there is no boundary to
    keep any of it on.
    """
    was_truncated = len(text) > limit
    truncated = text[:limit]
    if was_truncated and truncated and not truncated[-1].isspace() and not text[limit].isspace():
        truncated = _strip_trailing_partial_token(truncated).rstrip()
    return _scrub_email_tokens(truncated)


def notify_email_failure_critical(
    *,
    email_type: str,
    to_email: str,
    subject: str | None,
    practice_id: int | None,
    error: str,
) -> None:
    """Nobody is paged: Telegram was retired on 2026-11-07, so this returns at once.

    The failure shows in the caller's own log line in the rag log and, for an audited
    send, in the failed or escalated rows of /api/admin/email-health, not as a page. The body
    below is the retired Telegram path, kept dormant behind telegram_is_retired():
    it uses urllib (not httpx) because callers are already deep in the send path,
    and swallows its errors so a failed ping could not cascade into a retry.
    """
    if telegram_is_retired():
        return
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if bot_token and not _OWNER_CHAT_ID:
        logger.warning(
            "email_audit: TELEGRAM_OWNER_CHAT_ID not set; skipping alert for %s → %s",
            email_type,
            redact_identifier_for_log(to_email),
        )
        return
    if not bot_token:
        logger.warning(
            "email_audit: TELEGRAM_BOT_TOKEN not set; skipping alert for %s → %s",
            email_type,
            redact_identifier_for_log(to_email),
        )
        return

    practice_fragment = f" (practice #{practice_id})" if practice_id else ""
    short_subj = _bounded_scrub((subject or "").strip(), 120)
    short_err = _bounded_scrub(error.strip().replace("\n", " "), 400)

    # Tell the operator whether to wait for retry or act immediately.
    # Non-resurrectable types (personalized HTML / attachments) bypass the
    # retry queue — a stub "[RETRY] original subject was X" email would
    # confuse the client, so record_email_result leaves retry_after=None
    # and escalate_unrecoverable pages again on the next monitor pass.
    if email_type in NON_RESURRECTABLE_EMAIL_TYPES:
        footer = "Not queued for retry (personalized body) — manual recovery required."
    else:
        footer = "Queued for retry. Check `email_send_log` if it escalates."

    # K4 (PR #7417 gate follow-up): a Markdown delimiter glued directly to
    # an address with no whitespace between them — `*Delivery*addr` — comes
    # out unbalanced once the address is redacted (`*id:…`), because the
    # peel in `_redact_token` only strips a delimiter that sits at the
    # token's own edge, and a glued `*` is outside the token entirely. No
    # current caller produces that shape in `subject` (real callers pass a
    # plain string like `Invoice {invoice_number}`), so this was a
    # theoretical residual, not a live leak — but a code span sidesteps it
    # structurally rather than relying on that staying true: Telegram does
    # not interpret `*_[]` for formatting inside a `` ` `` span, so any
    # stray delimiter next to a redacted digest renders literally instead
    # of toggling bold/italic. `short_err` already had this; `short_subj`
    # gets it here too.
    text = (
        "🚨 *Email delivery failure* — critical path\n\n"
        f"*Type:* `{email_type}`{practice_fragment}\n"
        f"*To:* `{redact_identifier_for_log(to_email)}`\n"
        f"*Subject:* `{short_subj}`\n"
        f"*Error:* `{short_err}`\n\n"
        f"{footer}"
    )

    try:
        data = urllib.parse.urlencode(
            {"chat_id": _OWNER_CHAT_ID, "text": text, "parse_mode": "Markdown"},
        ).encode()
        urllib.request.urlopen(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            data,
            timeout=10,
        )
    except (urllib.error.URLError, OSError, ValueError) as exc:
        logger.warning("email_audit: Telegram alert failed: %s", exc)


def is_critical(email_type: str) -> bool:
    """Return True iff a failure of ``email_type`` is critical.

    Since the Telegram retirement of 2026-11-07 nobody is paged: a critical failure is logged
    and, for an audited send, visible in /api/admin/email-health.
    """
    return email_type in CRITICAL_EMAIL_TYPES


def format_send_error(exc: BaseException) -> str:
    """Return a non-empty diagnostic string for ``exc``.

    Some httpx low-level exceptions (``RemoteProtocolError``,
    ``ConnectError`` with no message, transient SSL drops) carry
    ``str(exc) == ''``. Persisting an empty ``error_message`` in
    ``email_send_log`` makes the failure undiagnosable from the
    dashboard. This helper falls back through ``str`` →
    HTTPStatusError-aware status+text → ``repr`` → class name so
    the field always holds at least the exception type.
    """
    msg = str(exc).strip()
    try:
        import httpx  # local import — keep email_audit dep-light

        if isinstance(exc, httpx.HTTPStatusError):
            resp = exc.response
            body = (resp.text or "").strip()[:500]
            status_line = f"HTTP {resp.status_code} from {resp.request.url}"
            return f"{status_line}: {body}" if body else status_line
    except Exception:
        # diagnostic helper must never raise
        pass
    if msg:
        return msg
    r = repr(exc).strip()
    if r and r != "Exception()":
        return r
    return type(exc).__name__ or "UnknownError"

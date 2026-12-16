"""
Sentry Configuration Module

Handles Sentry initialization for error monitoring.
Avoids initializing during tests unless explicitly desired.

PII policy (UU PDP compliance):
    Nuzantara handles NPWP, NIB, passport numbers, client emails/phones,
    names and client identifiers. NONE of those may reach Sentry cloud.
    The `_before_send` hook below runs on every event and:
      - redacts known PII keys (case-insensitive) anywhere in the payload,
      - masks email-shaped strings and Bali Zero client_id patterns
        (`CL-\\d{3,}`) in free text,
      - is wrapped in try/except so a bug in the scrubber can't silently
        drop events; the fallback preserves `level`/`exception` so the
        diagnosis signal survives.

    NOT in scope for this file: cron/deploy alert deduplication. Those
    pipelines already page Telegram, but no code currently tags events
    with `source=cron|deploy`, so filtering here would be a no-op.
    Follow-up issue will add the tagging at cron entrypoints before we
    re-introduce the filter.

Quota policy (Sentry free tier = 5k events/month shared error+transaction):
    `traces_sample_rate` defaults to **0.0** in production — APM is opt-in
    via an explicit `SENTRY_TRACES_SAMPLE_RATE` env var. Any value > 0.02
    in production will be flagged by `scripts/sentry-quota-check.sh`.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from typing import Any
from urllib.parse import unquote, unquote_plus, urlsplit, urlunsplit

from backend.app.utils.logging_utils import sanitize_log_path
from backend.core.secret_log_redaction import redact_url_secrets

PII_REDACTION_PLACEHOLDER = "[REDACTED]"
logger = logging.getLogger("zantara.backend")
_SENTRY_INIT_LOCK = threading.Lock()
_SENTRY_INIT_STARTED = False

# Keys whose *value* must always be redacted, regardless of nesting depth.
# Match is case-insensitive and also catches common suffixed variants (e.g.
# `client_email`, `user_phone`, `primary_surname`).
#
# IMPORTANT: bare "name" is NOT in this list. Substring-matching "name" would
# also redact legitimate debug fields like `filename`, `function_name`,
# `module_name`, `transaction_name`, `hostname` — making the stacktrace
# unreadable and Sentry less useful than no Sentry at all. PII name fields
# are matched via `_PII_EXACT_KEYS` below plus the explicit `*_name` suffixes
# enumerated here.
_PII_KEY_SUBSTRINGS: tuple[str, ...] = (
    "npwp",
    "nib",
    "document_number",
    "tax_id",
    "passport",
    "email",
    "phone",
    "client_id",
    "surname",
    "client_name",
    "first_name",
    "last_name",
    "full_name",
    "contact_name",
    # Seq-28 Step B: the E33G interview now sends this SENSITIVE financial
    # fact. Match the exact semantic token rather than broad "income" or
    # "usd" substrings, which would erase legitimate diagnostic counters.
    "annual_foreign_income_usd",
    # E28A Step A: the applicant's own shareholding value is a SENSITIVE
    # financial fact (`investment.own_shareholding_idr` in the facts body).
    "own_shareholding",
    # Added 2026-08-25 (GARUDA VOA L4 magic-link auth, CodeQL
    # py/clear-text-storage-sensitive-data #8755 review): covers
    # `account_session_secret` / `result_session_secret` / any future
    # `*_secret` field. Substring is safe here — unlike "token" below, no
    # legitimate non-PII field in this codebase's debug/breadcrumb data is
    # named with a "secret" substring; every hit IS a credential.
    "secret",
)

# Keys redacted on exact match only (case-insensitive). These are bare
# identity fields whose literal name is PII but whose substring appears in
# innocuous debug keys (e.g. "name" in "filename", "username" would match
# "name" as a substring).
#
# "token" added 2026-08-25 (same review as "secret" above) for the magic-link
# bearer (`MagicLinkExchange.token`). It is EXACT-match, deliberately not a
# substring: this codebase logs `max_tokens`, `token_count`, `tokenizer`,
# `input_tokens`/`output_tokens` constantly for LLM call debugging (see
# `backend/llm/genai_client.py`, `generate_structured` callers) — substring
# `"token"` would redact every one of those and make Sentry useless for LLM
# diagnosis. "token" alone does NOT cover a key named `access_token` or
# `refresh_token` (both are exact-match "token" != exact-match "access_token").
#
# L1405/L1437 (2026-09-24): enumerated explicitly below, exact-match for the
# same reason as bare "token" — `access_token`/`refresh_token` are Drive OAuth
# (`google_drive_service.py`, `admin_drive_auth.py`, `admin_zoho_auth.py`
# response/row dict keys) and `csrf_token`/`nz_access_token`/`nz_csrf_token`
# are the auth-cookie bearer and its cookie-jar names (`cookie_auth.py`).
_PII_EXACT_KEYS: frozenset[str] = frozenset(
    {
        "name",
        "username",
        "token",
        "access_token",
        "refresh_token",
        "csrf_token",
        "nz_access_token",
        "nz_csrf_token",
        "evidence_ref",
        # HR staff card (STAFF_CARD.md C11). Exact keys, never substrings: "address" or
        # "gender" as a substring would eat unrelated debug keys (scar #3). The route rule
        # below (`/api/hr/`) is the structural cover; these are defence in depth for the same
        # fields reaching an event through a log record, a breadcrumb or `extra`.
        "legal_name",
        "nik",
        "birth_place",
        "birth_date",
        "address",
        "religion",
        "marital_status",
        "gender",
        "bank_account",
        "bank_account_holder",
        "bpjs_kesehatan_number",
        "bpjs_ketenagakerjaan_number",
        "base_salary_idr",
    }
)

# HR request bodies are personal by nature, whatever their keys: the FastAPI integration
# attaches the request JSON to the event (`request.data`), and a key-based scrub only knows
# the keys it was told. Every event of an `/api/hr/` request therefore loses its body and its
# query string, wholesale. Decided by the route, not by the content.
_HR_ROUTE_PREFIX = "/api/hr/"

# Keys to treat as "query-string-ish" — the value is a URL-encoded param
# blob that we redact by key rather than parsing.
_QUERY_KEYS: tuple[str, ...] = ("query_string", "query", "QUERY_STRING")

# Email shape — mirrors the brief: a run of `[\w.+-]` (the local part), `@`, then a run of `[\w.-]`
# that holds a `.` with a character on each side (the domain). Used both to mask stray emails in
# strings and to scrub the URL path itself. It is found by `_redact_addresses`, one forward pass,
# not by a regular expression: `[\w.+-]+@` tried at every start of a long run with no `@` read
# the rest of the run each time, so the time grew with the square of the run (a minified blob or
# a long dotted name in an exception text held the hook for seconds).
_ADDRESS_LOCAL_RUN_RE = re.compile(r"[\w.+-]+")
_ADDRESS_DOMAIN_RUN_RE = re.compile(r"[\w.-]*")


def _redact_addresses(s: str) -> str:
    """Replace each address with the placeholder: the text `[\\w.+-]+@[\\w.-]+\\.[\\w.-]+` would give.

    A search that starts inside a run of local-part characters reads to the end of that run, so
    every start in the run reaches the same `@` (or the same absence of one) and the same domain:
    the run is judged once and the search moves past it. A match ends at the end of its domain run,
    and the next search starts there, as a substitution would.
    """
    if "@" not in s:
        return s
    pieces: list[str] = []
    done = pos = 0
    while (local := _ADDRESS_LOCAL_RUN_RE.search(s, pos)) is not None:
        at = local.end()
        if s[at : at + 1] != "@":
            pos = at
            continue
        end = _ADDRESS_DOMAIN_RUN_RE.match(s, at + 1).end()  # type: ignore[union-attr]
        if s.rfind(".", at + 2, end - 1) == -1:
            pos = at + 1
            continue
        pieces.append(s[done : local.start()])
        pieces.append(PII_REDACTION_PLACEHOLDER)
        done = pos = end
    if not pieces:
        return s
    pieces.append(s[done:])
    return "".join(pieces)


# Bali Zero client_id pattern (e.g. "CL-000142"). These IDs are used as keys
# into CRM/Drive so they're treated as identity PII even when the field name
# upstream is a generic `id`.
_CLIENT_ID_RE = re.compile(r"\bCL-\d{3,}\b")

# --------------------------------------------------------------------------- #
# Free-text identifiers.
#
# Everything above this line redacts by KEY, which is exact when the payload is
# structured — and blind when it is a sentence. A formatted log message has no
# keys: `logger.info(f"OCR done: {passport}")` reaches Sentry as one string, and
# the LoggingIntegration is a DEFAULT integration (level=INFO -> breadcrumb,
# event_level=ERROR -> event), so every log line in the process is a candidate.
# Until 2026-08-02 free text was covered by email + `CL-\d{3,}` ONLY, which is
# why this module's own docstring — promising that NPWP, NIB, passport and phone
# never reach Sentry — was true of dicts and false of sentences.
#
# Two tiers, deliberately:
#   SHAPE-anchored — the format is distinctive enough to stand alone.
#   LABEL-anchored — bare digits are NOT distinctive (a 13-digit NIB is
#     indistinguishable from an epoch-ms timestamp, which logs are full of), so
#     these redact only when the field names itself nearby. Matching them
#     unconditionally would eat every timestamp in every breadcrumb: an
#     over-match here does not just add noise, it destroys the diagnostic value
#     the event exists for.
#
# WHAT THIS STILL CANNOT DO — do not read the list above as full cover:
#   * a personal NAME in free text ("Created client 7: Jane Doe") is not a
#     regex-recognisable shape at all; it needs NER and is out of scope for a
#     hook that must stay fast and dependency-free on the error path;
#   * an UNLABELLED passport (`"...: X1234567"`) has no anchor to catch.
# Both are pinned as known-gap tests. The only real fix for them is not logging
# the value — this hook is defence in depth, never a licence to log PII.
# --------------------------------------------------------------------------- #

# SHAPE-anchored: formatted Indonesian NPWP, e.g. "01.234.567.8-901.000".
_NPWP_RE = re.compile(r"\b\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3}\b")

# SHAPE-anchored: international phone, e.g. "+62 812 3456 7890", "+6281234567890",
# "+62 (812) 3456-7890". Two forms, deliberately separate:
#   FMT — a country code followed by a SEPARATOR. A signed integer is never
#         written "+62 (812)", so the separator is the discriminator.
#   RUN — a contiguous run of 11+ digits after the "+". Shorter contiguous runs
#         are left alone: "+12345678" is equally a rupiah delta and
#         "+1234567890" a byte offset, and in a repo whose logs carry revenue
#         and byte counts that is the likelier reading. 11 is not a threshold
#         tuned to the fixtures: an E.164 number CARRYING its country code is
#         11-15 digits (+1 and ten national digits, +62 and nine to eleven), so
#         it sits where real phone numbers begin and leaves the 10-digit band
#         below it to the counters.
# `.` is deliberately NOT a separator: with it, a signed float in a metrics line
# (`latency +12.345678901`) matches and gets redacted. Dot-separated phone numbers
# are the rarer shape and WhatsApp never emits them.
# Both are bounded repetitions of a single class — no nested quantifier, hence no
# catastrophic backtracking (the ReDoS shape cured in core/legal/constants.py).
_PHONE_INTL_FMT_RE = re.compile(r"\+\d{1,3}[\s()-]{1,3}\d[\d\s()-]{5,16}\d")
_PHONE_INTL_RUN_RE = re.compile(r"\+\d{11,15}\b")

# A North American national number needs punctuation here so a bare counter survives.
_PHONE_NANP_RE = re.compile(
    r"(?<![\w-])(?:\([2-9]\d{2}\)[ \t]?|[2-9]\d{2}-)[2-9]\d{2}-\d{4}(?![\w-])"
)

# SHAPE-anchored: Indonesian mobile in local (`08…`) form, with or without the
# separators people actually type ("0812 3456 7890", "0812-3456-7890"). The
# LEADING ZERO is the discriminator: a count is never written 0812…
# The first draft matched contiguous digits only, so the separated forms — how a
# human types the number into the CRM field these messages quote — walked through.
_PHONE_LOCAL_RE = re.compile(r"\b08\d{1,2}[\s.-]?\d{3,4}[\s.-]?\d{3,5}\b")

# SHAPE-anchored: WhatsApp-JID form (`62…`). Kept DELIBERATELY WIDE, and its
# collateral accepted on evidence rather than preference: the dominant real shape
# in this codebase is `logger.info("... %s", phone)` — measured across
# backend/app/routers/whatsapp_chat.py — which renders the number BARE, with no
# adjacent label and no @s.whatsapp.net suffix. Label-anchoring it would miss the
# leak that actually happens.
# ACCEPTED COLLATERAL, stated because it is real: an 11-14 digit integer starting
# with 62 — a token count, a byte total — reads [REDACTED]. Under UU PDP the safe
# direction is to over-redact, and no shape separates the two.
# (An earlier comment here defended this pattern against EPOCHS, which start with
# 1 and never collide. That was the wrong adversary: the collision is with COUNTS,
# and two reviewers from different model families found it independently.)
_PHONE_ID_RE = re.compile(r"\b62\d{9,12}\b")

# LABEL-anchored: the value carries no distinctive shape, so the field must name
# itself. Covers NIB/NIK/KTP/NPWP-16-digit and passport/paspor numbers.
_LABELLED_ID_RE = re.compile(
    r"(?i)\b(nib|nik|ktp|npwp|no[_\s.]?ktp|passport(?:[_\s.]?(?:number|no))?|paspor)"
    r"\b[\s:=#]*([A-Z]{0,2}[\d][\d.\s-]{4,18}\d)"
)


# Typed search text (client, practice and company search bars): names, e-mails, phones and tax ids
# are typed into `?search=` / `?q=`. The key says nothing about the content, so these two query
# keys lose their VALUE wherever a query string or a URL appears (the ASGI integration attaches
# `request.query_string`, HTTP breadcrumbs carry the full URL). Same two keys as the access-log
# filter in `core/secret_log_redaction.py`.
_SEARCH_PARAM_KEYS = frozenset({"search", "q"})
# STRUCTURED FIELDS ONLY (no regex over free text: text is not reliably URL-shaped, and a cutter
# corrupts "Foo#bar", "Ready? retry" and SQL "#>>"). Typed search text travels in the query string
# of a URL, so the event is cleaned by FIELD: query-string fields are replaced, URL-valued fields
# keep their path only, and the request headers that carry a URL as an opaque string (Referer,
# Link, Location) are dropped. Exception messages, log messages and every other free text are left
# to the existing PII patterns.
_QUERY_FIELD_KEYS = frozenset(
    {"query_string", "QUERY_STRING", "http.query", "http.fragment", "url.query", "url.fragment"}
)
_URL_FIELD_KEYS = frozenset({"url", "http.url", "url.full"})
_URL_HEADER_NAMES = frozenset({"referer", "referrer", "link", "location"})
# A request header whose NAME marks its value as a credential keeps its name and loses its value.
# The SDK filters a fixed handful of names (and only while `send_default_pii` is off); this
# backend reads many more, one per integration. The rule reads the WORDS of the name, split on
# "-" and "_": a word that is one of `_CREDENTIAL_HEADER_WORDS`, or that ENDS with one of
# `_CREDENTIAL_HEADER_SUFFIXES`. The ending covers the compact spellings ("xapikey",
# "csrftoken", "x-authtoken"); a word that only holds one inside ("keyboard", "tokenizer",
# "authorship", "authenticate") is not matched.
_CREDENTIAL_HEADER_WORDS = frozenset(
    {
        "authorization",
        "bearer",
        "cookie",
        "session",
        "sessionid",
        "credential",
        "credentials",
        "passwd",
        "pwd",
        "csrf",
        "xsrf",
    }
)
_CREDENTIAL_HEADER_SUFFIXES = ("key", "token", "secret", "auth", "password", "signature")
# Named in full: the WebSocket handshake header, which carries a bearer as a subprotocol.
_CREDENTIAL_HEADER_NAMES = frozenset({"sec-websocket-protocol"})
# Named exceptions: a header that matches the rule above and carries no credential.
_PLAIN_HEADER_NAMES = frozenset({"idempotency-key", "x-idempotency-key", "sec-websocket-key"})
# Outside a `headers` field a key is read as a header only when it is spelled like one: an
# "x-" name that matches the rule above, one of the standard names, or one of the compact
# spellings. Plain keys such as `token_count` and `max_tokens` are debug data, not headers,
# and are left to the key rules further up.
_STANDARD_CREDENTIAL_HEADER_NAMES = frozenset(
    {"authorization", "proxy-authorization", "cookie", "set-cookie", "sec-websocket-protocol"}
)
_COMPACT_CREDENTIAL_KEYS = frozenset(
    {
        "apikey",
        "xapikey",
        "csrftoken",
        "xcsrftoken",
        "sessionid",
        "authtoken",
        "xauthtoken",
        "bearer",
    }
)


def _path_only_url(value: str) -> str:
    # The path goes through `sanitize_log_path` too: a capability in the path (the magic link,
    # the unsubscribe token) must not reach Sentry through `request.url` or a breadcrumb URL.
    if value.startswith("/"):
        # A relative path, read as such: "//api/..." is a path here, not a host.
        path_only = re.split(r"[?#]", value, maxsplit=1)[0]
        relative = sanitize_log_path(path_only)
        if relative != path_only or not value.startswith("//"):
            return relative
        # "//host/api/...": the relative reading changed nothing, so read it as a
        # network-path reference (host + path).
    try:
        parts = urlsplit(value)
    except ValueError:
        return PII_REDACTION_PLACEHOLDER
    path = sanitize_log_path(parts.path)
    if not parts.query and not parts.fragment and path == parts.path:
        return value
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _header_name(name: Any) -> str | None:
    """A name as every rule here reads it: stripped, lower case, "_" read as "-"."""
    if not isinstance(name, str):
        return None
    return name.strip().lower().replace("_", "-")


def _is_credential_header(name: Any) -> bool:
    normalised = _header_name(name)
    if normalised is None or normalised in _PLAIN_HEADER_NAMES:
        return False
    if normalised in _CREDENTIAL_HEADER_NAMES:
        return True
    return any(
        word in _CREDENTIAL_HEADER_WORDS or word.endswith(_CREDENTIAL_HEADER_SUFFIXES)
        for word in normalised.split("-")
        if word
    )


def _is_credential_header_key(key: Any) -> bool:
    """A key, anywhere in an event, that is spelled as a credential-carrying request header."""
    normalised = _header_name(key)
    if normalised is None:
        return False
    if normalised in _STANDARD_CREDENTIAL_HEADER_NAMES or normalised in _COMPACT_CREDENTIAL_KEYS:
        return True
    return normalised.startswith("x-") and _is_credential_header(key)


def _scrub_cookies(cookies: Any) -> Any:
    """Every cookie keeps its name and loses its value, whatever the SDK was told to send.

    A cookie is client state, and the ones this backend sets are sessions and CSRF bearers.
    """
    if isinstance(cookies, dict):
        return dict.fromkeys(cookies, PII_REDACTION_PLACEHOLDER)
    if isinstance(cookies, (list, tuple)):
        return [
            type(pair)([pair[0], PII_REDACTION_PLACEHOLDER])
            if isinstance(pair, (list, tuple)) and pair
            else PII_REDACTION_PLACEHOLDER
            for pair in cookies
        ]
    if cookies is None or cookies == "":
        return cookies
    return PII_REDACTION_PLACEHOLDER


def _scrub_headers(headers: Any) -> Any:
    if isinstance(headers, dict):
        return {
            k: PII_REDACTION_PLACEHOLDER if _is_credential_header(k) else v
            for k, v in headers.items()
            if not (isinstance(k, str) and k.lower() in _URL_HEADER_NAMES)
        }
    if isinstance(headers, (list, tuple)):
        kept: list[Any] = []
        for pair in headers:
            if not (isinstance(pair, (list, tuple)) and pair and isinstance(pair[0], str)):
                kept.append(pair)
            elif pair[0].lower() in _URL_HEADER_NAMES:
                continue
            elif _is_credential_header(pair[0]) and len(pair) > 1:
                kept.append(type(pair)([pair[0], PII_REDACTION_PLACEHOLDER, *pair[2:]]))
            else:
                kept.append(pair)
        return tuple(kept) if isinstance(headers, tuple) else kept
    return headers


def _scrub_url_fields(obj: Any) -> Any:
    """Clean query strings and URLs by field name, anywhere in the event (request, breadcrumbs,
    spans, contexts). Never raises on odd shapes: unknown values pass through unchanged."""
    if isinstance(obj, dict):
        out: dict[Any, Any] = {}
        for k, v in obj.items():
            if isinstance(k, str) and k in _QUERY_FIELD_KEYS and isinstance(v, str):
                out[k] = PII_REDACTION_PLACEHOLDER
            elif isinstance(k, str) and k.lower() == "headers":
                out[k] = _scrub_headers(v)
            elif isinstance(k, str) and k.lower() == "cookies":
                out[k] = _scrub_cookies(v)
            elif isinstance(k, str) and k in _URL_FIELD_KEYS and isinstance(v, str):
                out[k] = _path_only_url(v)
            elif (
                k == "description"
                and isinstance(v, str)
                and isinstance(obj.get("op"), str)
                and obj["op"].startswith("http")
            ):
                method, sep, target = v.partition(" ")
                out[k] = f"{method} {_path_only_url(target)}" if sep else _path_only_url(v)
            else:
                out[k] = _scrub_url_fields(v)
        return out
    if isinstance(obj, list):
        return [_scrub_url_fields(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(_scrub_url_fields(v) for v in obj)
    return obj


def _is_search_param(key: Any) -> bool:
    return isinstance(key, str) and unquote_plus(key).strip().lower() in _SEARCH_PARAM_KEYS


def _is_pii_key(key: Any) -> bool:
    if not isinstance(key, str):
        return False
    k = key.lower()
    if k in _PII_EXACT_KEYS:
        return True
    return any(s in k for s in _PII_KEY_SUBSTRINGS)


def _redact_plain_text(s: str) -> str:
    """Mask identifiers in free text: emails, client_id, phones, NPWP, labelled IDs.

    See the free-text block above for the two tiers and for what this still
    cannot reach (bare personal names, unlabelled passport numbers).
    """
    s = _redact_addresses(redact_url_secrets(s))
    s = _CLIENT_ID_RE.sub(PII_REDACTION_PLACEHOLDER, s)
    s = _NPWP_RE.sub(PII_REDACTION_PLACEHOLDER, s)
    s = _PHONE_INTL_FMT_RE.sub(PII_REDACTION_PLACEHOLDER, s)
    s = _PHONE_INTL_RUN_RE.sub(PII_REDACTION_PLACEHOLDER, s)
    s = _PHONE_NANP_RE.sub(PII_REDACTION_PLACEHOLDER, s)
    s = _PHONE_LOCAL_RE.sub(PII_REDACTION_PLACEHOLDER, s)
    s = _PHONE_ID_RE.sub(PII_REDACTION_PLACEHOLDER, s)
    # Keep the label, drop the value: "NIB 1234567890123" -> "NIB [REDACTED]".
    # The label is what makes the breadcrumb still worth reading.
    s = _LABELLED_ID_RE.sub(lambda m: f"{m.group(1)} {PII_REDACTION_PLACEHOLDER}", s)
    return s


# Match request paths both alone (Uvicorn) and embedded in an absolute URL or message.
_URL_PATH = re.compile(r"""/[^\s"'<>]*""")
_URL_DELIMITERS = re.compile(r"([/?&#])")


def _redact_url_path(match: re.Match[str]) -> str:
    target = match.group()
    if "%" not in target and "+" not in target:
        return target
    parts = _URL_DELIMITERS.split(target)
    query = False
    for i, part in enumerate(parts):
        if part == "?":
            query = True
        elif part == "#":
            query = False
        elif "%" in part or (query and "+" in part):
            key, eq, value = part.partition("=") if query and "=" in part else ("", "", part)
            decode = unquote_plus if query else unquote
            label = decode(key)
            if eq and _redact_plain_text(label) != label:
                key = label = PII_REDACTION_PLACEHOLDER
            # Include the label for identifiers recognized only in context, e.g. passport.
            view = label + eq + decode(value)
            if _redact_plain_text(view) != view:
                value = PII_REDACTION_PLACEHOLDER
            parts[i] = key + eq + value
    return "".join(parts)


def _redact_string(text: str) -> str:
    # Decode only for inspection. Retain the original spelling of unrelated URL fields.
    if "/" in text and ("%" in text or "+" in text):
        text = _URL_PATH.sub(_redact_url_path, text)
    return _redact_plain_text(text)


def _redact_query_string(s: str) -> str:
    """Rewrite `a=1&email=x&nib=y` with PII values masked."""
    if "=" not in s:
        return _redact_string(s)
    pairs = s.split("&")
    out: list[str] = []
    for pair in pairs:
        if "=" in pair:
            k, _, _v = pair.partition("=")
            if _is_pii_key(k) or _is_search_param(k):
                out.append(f"{k}={PII_REDACTION_PLACEHOLDER}")
            else:
                out.append(pair)
        else:
            out.append(pair)
    return _redact_string("&".join(out))


def _scrub(obj: Any, parent_key: str | None = None) -> Any:
    """Recursively redact PII values and email substrings in any JSON-like blob."""
    if isinstance(obj, dict):
        scrubbed: dict[Any, Any] = {}
        for k, v in obj.items():
            if (
                _is_pii_key(k)
                or _is_credential_header_key(k)
                or (_is_search_param(k) and isinstance(v, str))
            ):
                scrubbed[k] = PII_REDACTION_PLACEHOLDER
            elif isinstance(k, str) and k in _QUERY_KEYS and isinstance(v, str):
                scrubbed[k] = _redact_query_string(v)
            else:
                scrubbed[k] = _scrub(v, parent_key=k if isinstance(k, str) else None)
        return scrubbed
    if isinstance(obj, list):
        return [_scrub(v, parent_key=parent_key) for v in obj]
    if isinstance(obj, tuple):
        return tuple(_scrub(v, parent_key=parent_key) for v in obj)
    if isinstance(obj, str):
        if parent_key and parent_key in _QUERY_KEYS:
            return _redact_query_string(obj)
        return _redact_string(obj)
    return obj


# Transactions Sentry should not be paying for. Measured on `bali-zero-7p` over
# 7 days (2026-08-28): 1,952 errors accepted against 753 rate_limited — 28% of
# production errors dropped for quota, chosen by arrival order rather than by
# importance. A dropped event is indistinguishable from one that never happened.
#
# ONLY TRANSACTIONS, and that distinction is the whole safety of this filter. A
# health check that 200s every 15 seconds is a metronome; a health check that
# 500s is one of the most important errors this system can produce (the
# 2026-04-29 outage was exactly that, and /health answering 200 while the worker
# was dead is its own scar). Dropping by URL would delete the second along with
# the first. `event.get("type") == "transaction"` is what separates them.
_HEALTH_TRANSACTIONS = (
    "/health",
    "/healthz",
    "/readyz",
    "/livez",
    "/api/health",
)


def _is_health_transaction(event: dict[str, Any]) -> bool:
    """True only for a TRANSACTION on a health path. Never for an error.

    Never raises: this runs inside `before_send`, and Sentry drops an event
    silently when that hook throws — a bug here would delete real errors rather
    than metronome ticks.
    """
    try:
        if event.get("type") != "transaction":
            return False
        name = event.get("transaction")
        if not isinstance(name, str):
            return False
        # Exact match or a path segment, never a substring: `/healthcheck-audit`
        # and `/api/health-report` are real endpoints, not metronomes.
        for path in _HEALTH_TRANSACTIONS:
            if name == path or name.startswith(path + "/") or name.endswith(" " + path):
                return True
        return False
    except Exception:
        return False


def _is_hr_route_event(event: dict[str, Any]) -> bool:
    """True when the event belongs to an `/api/hr/` request (by URL path or route name)."""
    from urllib.parse import urlparse

    request = event.get("request")
    url = request.get("url") if isinstance(request, dict) else None
    if isinstance(url, str) and (urlparse(url).path + "/").startswith(_HR_ROUTE_PREFIX):
        return True
    name = event.get("transaction")
    return isinstance(name, str) and (name + "/").startswith(_HR_ROUTE_PREFIX)


def _drop_hr_request_payload(event: dict[str, Any]) -> dict[str, Any]:
    """Replace what the SDK copied from an HR request (body, query string, form data)."""
    request = event.get("request")
    if not isinstance(request, dict):
        return event
    cleaned = dict(request)
    for key in ("data", "query_string", "cookies"):
        if key in cleaned:
            cleaned[key] = PII_REDACTION_PLACEHOLDER
    return {**event, "request": cleaned}


def _before_send_impl(event: dict[str, Any], hint: dict[str, Any]) -> dict[str, Any] | None:
    """Inner implementation. Drops health-check transactions, scrubs PII.

    NOTE: cron/deploy alert deduplication was removed from this PR's scope
    (review #168/B2). No code in the repo currently tags events with
    `source=cron|deploy`, so a dedup filter here was a no-op. Tagging needs
    to be added at cron entrypoints (`cron-wrapper.sh`, `auto_sentinel.sh`,
    `cron_notifiers.py`) in a follow-up before a dedup filter can land here.
    """
    event = _scrub_url_fields(event)
    # Before routing the ASGI integration names the transaction with the raw absolute URL, and
    # it stays so when a middleware errors before a route matches. A route template ("/x/{id}")
    # or a non-URL name (a task name) passes through unchanged.
    transaction = event.get("transaction")
    if isinstance(transaction, str) and ("/" in transaction[:1] or "://" in transaction):
        event = {**event, "transaction": _path_only_url(transaction)}
    if _is_hr_route_event(event):
        event = _drop_hr_request_payload(event)
    return _scrub(event)


def _before_send_transaction(event: dict[str, Any], hint: dict[str, Any]) -> dict[str, Any] | None:
    """Transaction hook. Drops health-check metronomes, scrubs the rest.

    A SEPARATE HOOK, and that is not a style choice. The SDK guards
    `before_send` with `event.get("type") != "transaction"` and routes
    transactions to `before_send_transaction` (sentry_sdk/client.py, verbatim in
    the installed 3.x). The first version of this filter lived in
    `before_send`, so it was DEAD CODE in production — while its tests stayed
    green, because they called the inner function directly instead of going
    through the integration. W116, shipped inside the very wave whose subject is
    that class; found by a cross-family reviewer reading the SDK rather than
    the diff.

    Scrubbing still applies to what survives: a transaction name can carry a
    path parameter, and a path parameter can be PII.
    """
    try:
        if _is_health_transaction(event):
            return None
    except Exception:
        pass  # fail OPEN: a bug here must not delete a transaction silently
    return _before_send(event, hint)


def _before_send(event: dict[str, Any], hint: dict[str, Any]) -> dict[str, Any] | None:
    """Sentry `before_send` hook with exception-safe wrapper.

    Sentry drops events silently if `before_send` raises. `_scrub` walks
    arbitrary event payloads (frame locals, breadcrumb data, contexts),
    which can contain non-UTF-8 bytes, numpy arrays, or circular refs that
    break naive recursion. When that happens we return a minimal event so
    the diagnosis signal survives even if the scrubber failed — but we
    strip everything else (incl. potentially-unscrubbed data) defensively.
    """
    try:
        return _before_send_impl(event, hint)
    except Exception as exc:
        # Use stderr (→ fly logs) rather than `logger`: if the hook is
        # being triggered by a logging-related exception, `logger` itself
        # may be the thing that's broken. This is the documented escape
        # hatch for Golden Rule #8 — noqa prevents the compliance test
        # from flagging it.
        import sys

        print(  # noqa: T201 — see comment above; logger is unsafe here
            f"[sentry_config] _before_send raised {type(exc).__name__}",
            file=sys.stderr,
        )
        # `exception` is the one field this fallback keeps, and it is exactly
        # where a formatted message with PII lives (`exception.values[].value`,
        # frame vars). Returning it raw made the docstring above — "we strip
        # everything else (incl. potentially-unscrubbed data)" — false for the
        # only field it does not strip. Two independent reviewers, different
        # model families, found this path on the same diff. So scrub it on its
        # own: whatever broke the full walk is usually in `extra`/locals.
        try:
            # The two passes of the normal path, in its order: the field pass (headers,
            # cookies, URLs), then the key and text pass.
            safe_exception = _scrub(_scrub_url_fields(event.get("exception")))
        except Exception:
            # Second failure: drop the exception entirely. Losing the stack is a
            # diagnosis cost; shipping unredacted PII is a UU PDP breach, and the
            # tag below still tells the reader an event was suppressed here.
            safe_exception = None
        return {
            "level": event.get("level"),
            "exception": safe_exception,
            "tags": {
                "sentry_hook_error": "true",
                "sentry_exception_dropped": "true" if safe_exception is None else "false",
            },
        }


def _before_breadcrumb(crumb: dict[str, Any], hint: dict[str, Any]) -> dict[str, Any] | None:
    # Drop a malformed breadcrumb before the SDK can retain it for a later event.
    from datetime import datetime

    try:
        from backend.app.setup.log_redaction import scrub_log_value

        cleaned = scrub_log_value(crumb)
        if isinstance(crumb.get("timestamp"), datetime):
            cleaned["timestamp"] = crumb["timestamp"]
        return _scrub(_scrub_url_fields(cleaned))
    except Exception:
        return None


def _init_sentry_blocking(dsn: str) -> None:
    """Run the actual SDK import/init outside the API startup critical path."""
    import sentry_sdk

    send_pii = os.getenv("SENTRY_SEND_DEFAULT_PII", "").strip().lower() in {"1", "true", "yes"}
    env = os.getenv("ENVIRONMENT", "development")
    # Quota safety: production defaults to 0.0 (error-only). Any APM usage
    # requires an explicit SENTRY_TRACES_SAMPLE_RATE env var.
    default_traces = "0.0" if env == "production" else "1.0"
    traces_sample_rate = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", default_traces))
    profiles_sample_rate = float(os.getenv("SENTRY_PROFILES_SAMPLE_RATE", "0.0"))

    sentry_sdk.init(
        dsn=dsn,
        traces_sample_rate=traces_sample_rate,
        profiles_sample_rate=profiles_sample_rate,
        send_default_pii=send_pii,
        environment=env,
        release=os.getenv("SENTRY_RELEASE", "nuzantara-backend@1.0.0"),
        before_send=_before_send,
        before_breadcrumb=_before_breadcrumb,
        # The SDK will NOT call `before_send` for transactions — it guards that
        # hook with `type != "transaction"` and dispatches transactions here
        # instead. Registering only the first is how a transaction filter ends
        # up never running while its unit tests pass.
        before_send_transaction=_before_send_transaction,
        # `_before_send`/`_scrub` above only ever see the JSON-shaped event
        # payload. The SDK's logging integration attaches raw frame-LOCAL
        # values to `stacktrace.frames[].vars` at capture time, before
        # `before_send` runs, whenever this is left at its default (`True`,
        # historically named `with_locals`). A value that exists only as a
        # bare local (e.g. `garuda_result_session` / `result_session_secret`
        # in garuda_portal_auth.py) would leak regardless of how complete
        # `_PII_KEY_SUBSTRINGS` is — key-based redaction cannot reach it.
        include_local_variables=False,
        # The Starlette/FastAPI integrations read the request body to attach it to an event, and
        # do it BEFORE the route's dependencies run: an upload by a caller who is then refused
        # (403) would already have been buffered. "never" keeps the body out of every event (the
        # PII boundary wants that anyway) and stops the read.
        max_request_body_size="never",
    )


def init_sentry() -> None:
    """
    Initialize Sentry only when configured.

    Notes:
    - Avoids initializing during tests unless explicitly desired.
    - Default behavior is opt-in via SENTRY_DSN.
    - `traces_sample_rate` defaults to 0.0 in production (APM is opt-in).
    - `before_send` strips PII before anything leaves the process.
    - SDK import/init runs in a daemon thread by default so Sentry cannot
      block Fly.io health checks before the HTTP socket is bound.
    """
    if os.getenv("SKIP_SENTRY_INIT"):
        return

    dsn = os.getenv("SENTRY_DSN", "")
    if not dsn:
        return

    if os.getenv("SENTRY_INIT_SYNC", "").strip().lower() in {"1", "true", "yes"}:
        _init_sentry_blocking(dsn)
        return

    def _background_init() -> None:
        try:
            _init_sentry_blocking(dsn)
        except Exception as exc:
            logger.warning("Sentry init skipped after startup: %s", exc)

    global _SENTRY_INIT_STARTED
    with _SENTRY_INIT_LOCK:
        if _SENTRY_INIT_STARTED:
            return
        _SENTRY_INIT_STARTED = True
        thread = threading.Thread(
            target=_background_init,
            name="sentry-init",
            daemon=True,
        )
        thread.start()

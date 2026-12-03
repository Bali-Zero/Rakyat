"""Editorial recap: published pieces claimed by contributors, reviewed into the bonus ledger.

Every method returns plain dicts with native types (date, datetime, UUID); the router
serialises them. RBAC (own entries only, HR admin, HR writer) belongs to the router;
the service enforces ownership on PUT/DELETE, contributor enablement on create, and
the money rules.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, date, datetime, time
from typing import Any, TypeVar
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID
from zoneinfo import ZoneInfo

import asyncpg

from backend.app.services.hr.hr_people_service import VISIBLE_PERSON_PREDICATE
from backend.app.services.hr.hr_service import (
    BONUS_RUN_FIRST_MONTH,
    BUSINESS_TZ,
    OffPayrollError,
    SelfApprovalError,
    _lock_bonus_allocations,
    _lock_bonus_month,
    _next_month,
    _refuse_if_bonus_month_closed,
    bonus_run_opens_on,
    business_today,
    payroll_set_sql,
)
from backend.core.cache import invalidate_cache
from backend.services.article_routes import served_category

logger = logging.getLogger(__name__)

KINDS = ("article", "carousel")
ORIGINS = ("manual", "excel_bulk", "news_room", "wr2")
POSITIVE_DECISIONS = {"article": ("approved",), "carousel": ("good", "excellent")}
RATE_KEYS = {
    "article_approved": ("article", "approved"),
    "carousel_good": ("carousel", "good"),
    "carousel_excellent": ("carousel", "excellent"),
}
MAX_AMOUNT_IDR = 100_000_000
MAX_URL_CHARS = 8192
#: A btree entry holds about 2700 bytes: a longer canonical URL cannot enter the unique index.
MAX_CANONICAL_BYTES = 2048
MAX_BULK_ROWS = 200
T = TypeVar("T")
DEADLOCK_ATTEMPTS = 3
CANONICAL_INDEX = "uq_hr_editorial_entries_canonical_url"
#: A carousel draft without a topic still lists, under a title the form can show and store.
CAROUSEL_TITLE_FALLBACK = "Instagram carousel"
CANDIDATE_SINCE_SQL = "GREATEST(NOW() - INTERVAL '45 days', TIMESTAMPTZ '2026-11-01 00:00:00+08')"


class EditorialValidationError(ValueError):
    """The request is invalid (422). `rows`: batch indexes at fault, when known."""

    def __init__(self, msg: str, rows: list[int] | None = None) -> None:
        super().__init__(msg)
        self.rows = rows


class EditorialNotFoundError(LookupError):
    """No such entry for this caller (404)."""


class EditorialConflictError(Exception):
    """409. `code`: duplicate_url|batch_duplicate_url|version_conflict|already_reviewed|
    id_conflict|not_contributor|not_reviewed|not_reopenable. `rows`: batch indexes at fault, when known."""

    def __init__(self, code: str, msg: str, rows: list[int] | None = None) -> None:
        super().__init__(msg)
        self.code = code
        self.rows = rows


# ─── CANONICAL PROOF URL ─────────────────────────────────────────

_INSTAGRAM_HOSTS = ("instagram.com", "instagr.am")
_INSTAGRAM_PATH = re.compile(r"^/(?:[^/]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)(?:/|$)")
_TRACKING_KEYS = frozenset({"igsh", "igshid", "fbclid", "gclid", "si"})


def _bare_host(host: str) -> str:
    host = host.removesuffix(".")
    pending = ["www.", "m."]
    stripped = True
    while stripped:
        stripped = False
        for prefix in pending:
            rest = host.removeprefix(prefix)
            # `m.me` is a domain of its own: a prefix goes only when a dotted name remains.
            if rest != host and "." in rest:
                host, stripped = rest, True
                pending.remove(prefix)
                break
    return host


def canonicalize_proof_url(url: str) -> str:
    """The one spelling of a published piece: the key that stops it being paid twice."""
    if not isinstance(url, str) or not url or len(url) > MAX_URL_CHARS:
        msg = "Proof URL must be 1 to 8192 characters"
        raise EditorialValidationError(msg)
    if any(c == "\\" or c.isspace() or not c.isprintable() for c in url):
        msg = "Proof URL must not contain spaces, control characters or backslashes"
        raise EditorialValidationError(msg)
    try:
        parts = urlsplit(url)
        port = parts.port
        host = parts.hostname or ""
    except ValueError:
        msg = "Proof URL is not a valid web address"
        raise EditorialValidationError(msg) from None
    if parts.scheme not in ("http", "https"):
        msg = "Proof URL must start with http:// or https://"
        raise EditorialValidationError(msg)
    if "@" in parts.netloc:
        msg = "Proof URL must not carry a user name or password"
        raise EditorialValidationError(msg)
    host = _bare_host(host)
    if not host:
        msg = "Proof URL has no host name"
        raise EditorialValidationError(msg)
    path = re.sub(r"/{2,}", "/", parts.path)
    path = path.rstrip("/") or "/"

    canonical = None
    if host in _INSTAGRAM_HOSTS:
        post = _INSTAGRAM_PATH.match(path)
        if post:
            canonical = f"https://instagram.com/p/{post.group(1)}"
    elif host == "balizero.com":
        segments = path.split("/")[1:]
        if len(segments) == 3 and len(segments[0]) == 2 and segments[0].isalpha():
            segments = segments[1:]
        if len(segments) == 2 and all(segments):
            canonical = f"https://balizero.com/{served_category(segments[0])}/{segments[1]}"
    if canonical is None:
        netloc = f"[{host}]" if ":" in host else host
        if port not in (None, 80, 443):
            netloc = f"{netloc}:{port}"
        pairs = parse_qsl(parts.query, keep_blank_values=True, errors="surrogateescape")
        kept = sorted(
            (k, v)
            for k, v in pairs
            if not (k.lower().startswith("utm_") or k.lower() in _TRACKING_KEYS)
        )
        query = urlencode(kept, errors="surrogateescape")
        canonical = urlunsplit(("https", netloc, path, query, ""))
    if len(canonical.encode("utf-8", "surrogateescape")) > MAX_CANONICAL_BYTES:
        msg = "Proof URL is too long: remove the extra parameters"
        raise EditorialValidationError(msg)
    return canonical


# ─── PURE HELPERS ────────────────────────────────────────────────


def derive_status(decision: str | None, ledger_status: str | None) -> str:
    """What the entry is now: the ledger row decides once money was booked (it can be reversed)."""
    if decision is None:
        return "pending"
    if decision == "rejected":
        return "rejected"
    return str(ledger_status)


def _storable(text: str) -> bool:
    """Postgres takes it: valid UTF-8 (no lone surrogate) and no NUL."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\x00" not in text


def _clean_entry(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Validate one submitted entry and attach its canonical URL."""
    try:
        entry_id = raw["id"] if isinstance(raw["id"], UUID) else UUID(str(raw["id"]))
    except (KeyError, ValueError):
        msg = "Entry id must be a UUID"
        raise EditorialValidationError(msg) from None
    fields = _clean_fields(
        raw.get("published_on"), raw.get("kind"), raw.get("title"), raw.get("proof_url")
    )
    origin = raw.get("origin") or "manual"
    if origin not in ORIGINS:
        msg = "Unknown origin"
        raise EditorialValidationError(msg)
    return {"id": entry_id, "origin": origin, **fields}


def _clean_fields(published_on: Any, kind: Any, title: Any, proof_url: Any) -> dict[str, Any]:
    if not isinstance(published_on, date) or isinstance(published_on, datetime):
        msg = "published_on must be a date"
        raise EditorialValidationError(msg)
    today = business_today()
    if not BONUS_RUN_FIRST_MONTH <= published_on <= today:
        msg = f"published_on must be between {BONUS_RUN_FIRST_MONTH} and {today}"
        raise EditorialValidationError(msg)
    if kind not in KINDS:
        msg = "kind must be article or carousel"
        raise EditorialValidationError(msg)
    title = title.strip() if isinstance(title, str) else ""
    if not 1 <= len(title) <= 2000 or not _storable(title):
        msg = "Title must be 1 to 2000 characters of valid text"
        raise EditorialValidationError(msg)
    return {
        "published_on": published_on,
        "kind": kind,
        "title": title,
        "proof_url": proof_url,
        "canonical_proof_url": canonicalize_proof_url(proof_url),
    }


def _check_amount(amount: Any) -> int:
    if not isinstance(amount, int) or isinstance(amount, bool) or not 1 <= amount <= MAX_AMOUNT_IDR:
        msg = f"Amount must be a whole number of IDR from 1 to {MAX_AMOUNT_IDR}"
        raise EditorialValidationError(msg)
    return amount


def _same_payload(row: Mapping[str, Any], team_member_id: str, entry: Mapping[str, Any]) -> bool:
    return str(row["team_member_id"]) == str(team_member_id) and all(
        row[k] == entry[k] for k in ("published_on", "kind", "title", "canonical_proof_url")
    )


class _Rerun(Exception):
    """Internal: a race after the snapshot.

    `cause`: "id" (primary key), "url" (live claim), "gone" (a replay row deleted since) or
    "deadlock" (40P01). `rows`: the request indexes the failed attempt was working on.
    """

    def __init__(self, cause: str, rows: list[int] | None = None) -> None:
        super().__init__(cause)
        self.cause = cause
        self.rows = rows


def _duplicate(rows: list[int] | None = None) -> EditorialConflictError:
    msg = "This published piece is already claimed by another entry"
    return EditorialConflictError("duplicate_url", msg, rows)


async def _retry_deadlock(write: Callable[[], Awaitable[T]]) -> T:
    """Run a claiming transaction again when Postgres picks it as a deadlock victim (40P01).

    Two writers can wait on each other's unique-index claim. The next attempt sees the rival's
    outcome: it succeeds or ends as the ordinary duplicate_url conflict.
    """
    for attempt in range(1, DEADLOCK_ATTEMPTS + 1):
        try:
            return await write()
        except asyncpg.DeadlockDetectedError:
            logger.warning("Editorial write deadlocked, attempt %s", attempt)
    msg = "Another submission is claiming the same published piece: try again"
    raise EditorialConflictError("duplicate_url", msg)


def _month_run_range(month: date) -> tuple[date, date]:
    first = month.replace(day=1)
    return first, _next_month(first)


_ENTRY_SELECT = """
    SELECT e.id, e.team_member_id, tm.full_name AS member_name, e.published_on, e.kind, e.origin,
           e.title, e.proof_url, e.canonical_proof_url, e.decision, e.approved_idr, e.decision_note,
           e.decided_by, e.decided_at, e.ledger_id, l.status::text AS ledger_status, e.version,
           e.created_at, e.updated_at
    FROM hr_editorial_entries e
    JOIN team_members tm ON tm.id = e.team_member_id
    LEFT JOIN hr_bonus_ledger l ON l.id = e.ledger_id
"""


def _entry(row: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out["status"] = derive_status(out["decision"], out["ledger_status"])
    return out


async def _find_entry(conn: Any, entry_id: UUID) -> dict[str, Any] | None:
    row = await conn.fetchrow(f"{_ENTRY_SELECT} WHERE e.id = $1", entry_id)
    return None if row is None else _entry(row)


async def _fetch_entry(conn: Any, entry_id: UUID) -> dict[str, Any]:
    found = await _find_entry(conn, entry_id)
    if found is None:
        msg = "Editorial entry not found"
        raise EditorialNotFoundError(msg)
    return found


async def _run_info(conn: Any, month: date) -> dict[str, Any]:
    return {
        "bonus_month": month,
        "closed": await conn.fetchval("SELECT hr_bonus_month_closed($1::date)", month),
        "approval_opens_on": bonus_run_opens_on(month),
    }


async def _read_rates(conn: Any) -> dict[str, int]:
    rows = await conn.fetch("SELECT kind, decision, amount_idr FROM hr_editorial_rates")
    stored = {(r["kind"], r["decision"]): r["amount_idr"] for r in rows}
    return {key: stored[pair] for key, pair in RATE_KEYS.items()}


async def _require_contributor(conn: Any, team_member_id: str) -> None:
    enabled = await conn.fetchval(
        "SELECT enabled FROM hr_editorial_contributors WHERE team_member_id = $1 FOR SHARE",
        team_member_id,
    )
    if enabled is not True:
        msg = "You are not enabled as an editorial contributor"
        raise EditorialConflictError("not_contributor", msg)


async def _lock_months(conn: Any, days: Sequence[date]) -> None:
    """Shared month locks, in ascending order."""
    for year, month in sorted({(d.year, d.month) for d in days}):
        await _lock_bonus_month(conn, month, year, exclusive=False)


async def _refuse_closed_months(conn: Any, days: Sequence[date]) -> None:
    for year, month in sorted({(d.year, d.month) for d in days}):
        await _refuse_if_bonus_month_closed(conn, month, year)


async def _lock_open_months(conn: Any, days: Sequence[date]) -> None:
    """Shared month locks in ascending order, then refuse if any of the months is closed."""
    await _lock_months(conn, days)
    await _refuse_closed_months(conn, days)


async def _lock_pending_entry(conn: Any, entry_id: UUID) -> Mapping[str, Any]:
    row = await conn.fetchrow(
        "SELECT * FROM hr_editorial_entries WHERE id = $1 FOR UPDATE", entry_id
    )
    if row is None:
        msg = "Editorial entry not found"
        raise EditorialNotFoundError(msg)
    return row


def _require_pending(row: Mapping[str, Any]) -> None:
    if row["decision"] is not None:
        msg = "This entry was already reviewed"
        raise EditorialConflictError("already_reviewed", msg)


def _require_version(row: Mapping[str, Any], version: int) -> None:
    if row["version"] != version:
        msg = "This entry changed since it was loaded: reload it"
        raise EditorialConflictError("version_conflict", msg)


async def _lock_owned_entry(conn: Any, entry_id: UUID, team_member_id: str) -> Mapping[str, Any]:
    row = await _lock_pending_entry(conn, entry_id)
    if str(row["team_member_id"]) != str(team_member_id):
        msg = "Editorial entry not found"
        raise EditorialNotFoundError(msg)
    _require_pending(row)
    return row


_CLAIM_SNAPSHOT = """
    SELECT 'id' AS src, e.* FROM hr_editorial_entries e WHERE e.id = ANY($1::uuid[])
    UNION ALL
    SELECT 'url' AS src, e.* FROM hr_editorial_entries e
    WHERE e.canonical_proof_url = ANY($2::text[]) AND e.decision IS DISTINCT FROM 'rejected'
"""

_INSERT_ENTRY = """
    INSERT INTO hr_editorial_entries
        (id, team_member_id, published_on, kind, origin, title, proof_url, canonical_proof_url)
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
    ON CONFLICT (id) DO NOTHING
    RETURNING id
"""


class HREditorialService:
    """Public methods (one per endpoint of the editorial API). Months are the 1st-of-month `date`
    (any day is accepted and truncated).

    | endpoint | method signature |
    |---|---|
    | GET /access | `is_enabled_contributor(team_member_id: str) -> bool` |
    | GET /entries | `list_entries(*, month: date, team_member_id: str \\| None = None, status: str \\| None = None) -> {month, run, items, totals}` |
    | POST /entries | `create_entry(*, team_member_id: str, entry: Mapping) -> (Entry, created: bool)` |
    | POST /entries/bulk | `create_entries_bulk(*, team_member_id: str, entries: Sequence[Mapping]) -> list[Entry]` |
    | PUT /entries/{id} | `update_entry(*, entry_id: UUID, team_member_id: str, published_on: date, kind: str, title: str, proof_url: str, version: int) -> Entry` |
    | DELETE /entries/{id} | `delete_entry(*, entry_id: UUID, team_member_id: str) -> None` |
    | GET /candidates | `list_candidates() -> list[Candidate]` |
    | GET /queue | `review_queue(*, month: date \\| None = None) -> {items, booked, rates, run}` |
    | POST /entries/{id}/review | `review_entry(*, entry_id: UUID, reviewer_id: str, reviewer_email: str, decision: str, version: int, amount_idr: int \\| None = None, note: str \\| None = None) -> Entry` |
    | POST /entries/{id}/reopen | `reopen_entry(*, entry_id: UUID, reviewer_id: str, reviewer_email: str, version: int) -> Entry` |
    | GET /historical | `list_historical(*, month: date \\| None = None, team_member_id: str \\| None = None, q: str \\| None = None, limit: int = 50, offset: int = 0) -> {items, total, months}` |
    | GET /config | `get_config() -> {contributors, rates}` |
    | PUT /config/contributors/{id} | `set_contributor(*, team_member_id: str, enabled: bool, updated_by: str) -> {team_member_id, enabled}` |
    | PUT /config/rates | `set_rates(*, article_approved: int, carousel_good: int, carousel_excellent: int, updated_by: str) -> Rates` |

    `entry` mappings hold id, published_on (date), kind, title, proof_url and optionally origin.
    `can_review` / `can_configure` of /access and /config come from the router's hr_utils checks.
    Raises EditorialValidationError, EditorialNotFoundError, EditorialConflictError, and
    BonusPeriodLockedError / OffPayrollError / SelfApprovalError from hr_service.
    """

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        self.db_pool = db_pool

    # ─── CONTRIBUTOR ─────────────────────────────────────────────

    async def is_enabled_contributor(self, team_member_id: str) -> bool:
        async with self.db_pool.acquire() as conn:
            return bool(
                await conn.fetchval(
                    "SELECT enabled FROM hr_editorial_contributors WHERE team_member_id = $1",
                    team_member_id,
                )
            )

    async def list_entries(
        self, *, month: date, team_member_id: str | None = None, status: str | None = None
    ) -> dict[str, Any]:
        """`totals` cover the whole month and member scope; `status` only filters `items`."""
        first, after = _month_run_range(month)
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch(
                f"""{_ENTRY_SELECT}
                    WHERE e.published_on >= $1 AND e.published_on < $2
                      AND ($3::text IS NULL OR e.team_member_id = $3)
                    ORDER BY e.published_on DESC, e.created_at DESC, e.id""",
                first,
                after,
                team_member_id,
            )
            run = await _run_info(conn, first)
        entries = [_entry(r) for r in rows]
        booked = [e for e in entries if e["status"] in ("approved", "paid")]
        published = [e for e in entries if e["decision"] != "rejected"]
        totals = {
            "approved_idr": sum(e["approved_idr"] for e in booked),
            "approved_count": len(booked),
            "pending_count": sum(e["status"] == "pending" for e in entries),
            "rejected_count": sum(e["status"] == "rejected" for e in entries),
            "articles": sum(e["kind"] == "article" for e in published),
            "carousels": sum(e["kind"] == "carousel" for e in published),
        }
        items = [e for e in entries if status is None or e["status"] == status]
        return {"month": f"{first:%Y-%m}", "run": run, "items": items, "totals": totals}

    async def create_entry(
        self, *, team_member_id: str, entry: Mapping[str, Any]
    ) -> tuple[dict[str, Any], bool]:
        """(entry, True) when inserted, (entry, False) on an identical replay of the same id."""
        items, created = await self._create(team_member_id, [_clean_entry(entry)])
        return items[0], bool(created)

    async def create_entries_bulk(
        self, *, team_member_id: str, entries: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        """All rows or none, in one transaction. Items come back in the order sent."""
        if not 1 <= len(entries) <= MAX_BULK_ROWS:
            msg = f"Send 1 to {MAX_BULK_ROWS} entries"
            raise EditorialValidationError(msg)
        cleaned = []
        for index, raw in enumerate(entries):
            try:
                cleaned.append(_clean_entry(raw))
            except EditorialValidationError as e:
                msg = f"Row {index + 1}: {e}"
                raise EditorialValidationError(msg, [index]) from None
        for field, code, what in (
            ("canonical_proof_url", "batch_duplicate_url", "the same published piece"),
            ("id", "id_conflict", "the same id"),
        ):
            seen: dict[Any, int] = {}
            for index, item in enumerate(cleaned):
                first = seen.setdefault(item[field], index)
                if first != index:
                    msg = f"Rows {first + 1} and {index + 1} carry {what}"
                    raise EditorialConflictError(code, msg, [first, index])
        items, _ = await self._create(team_member_id, cleaned)
        return items

    async def _create(
        self, team_member_id: str, cleaned: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], int]:
        """Run the submission again from its month locks when it lost a race after its snapshot.

        ONE budget: at most DEADLOCK_ATTEMPTS transaction attempts in all, whatever the causes.
        A live-URL race gets one rerun only. The terminal code follows the LAST cause: a primary-key
        race or a vanished replay row is id_conflict, a deadlock or a URL race is duplicate_url.
        """
        attempts, url_reruns = 0, 0
        while True:
            attempts += 1
            try:
                return await self._create_once(team_member_id, cleaned)
            except _Rerun as race:
                cause, rows = race.cause, race.rows
                if cause == "deadlock":
                    logger.warning("Editorial write deadlocked, attempt %s", attempts)
            if cause == "url":
                url_reruns += 1
            if attempts >= DEADLOCK_ATTEMPTS or url_reruns > 1:
                if cause in ("id", "gone"):
                    msg = "An entry with this id already exists with other data"
                    raise EditorialConflictError("id_conflict", msg, rows)
                raise _duplicate(rows)

    async def _create_once(
        self, team_member_id: str, cleaned: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], int]:
        # The request indexes the attempt is working on: all of them until a row-level step starts.
        at = list(range(len(cleaned)))
        try:
            async with self.db_pool.acquire() as conn:
                async with conn.transaction():
                    await _lock_bonus_allocations(conn, exclusive=False)
                    await _require_contributor(conn, team_member_id)
                    await _lock_months(conn, [c["published_on"] for c in cleaned])
                    # ONE statement, so one snapshot: ids first (any decision, rejected included),
                    # then the live claims on the same URLs. Nothing else decides replay or conflict.
                    snapshot = await conn.fetch(
                        _CLAIM_SNAPSHOT,
                        [c["id"] for c in cleaned],
                        [c["canonical_proof_url"] for c in cleaned],
                    )
                    stored = {r["id"]: r for r in snapshot if r["src"] == "id"}
                    clashes = [
                        i
                        for i, c in enumerate(cleaned)
                        if c["id"] in stored
                        and not _same_payload(stored[c["id"]], team_member_id, c)
                    ]
                    if clashes:
                        msg = "An entry with this id already exists with other data"
                        raise EditorialConflictError("id_conflict", msg, clashes)
                    # A replay writes nothing, so it succeeds even after its month closed.
                    new = [(i, c) for i, c in enumerate(cleaned) if c["id"] not in stored]
                    await _refuse_closed_months(conn, [c["published_on"] for _, c in new])
                    claims = [
                        (r["canonical_proof_url"], r["id"]) for r in snapshot if r["src"] == "url"
                    ]
                    duplicates = [
                        i
                        for i, c in new
                        if any(
                            u == c["canonical_proof_url"] and who != c["id"] for u, who in claims
                        )
                    ]
                    if duplicates:
                        raise _duplicate(duplicates)
                    # One global claim order, so overlapping batches queue instead of deadlocking.
                    new.sort(key=lambda pair: pair[1]["canonical_proof_url"])
                    for index, c in new:
                        at = [index]
                        inserted = await conn.fetchval(
                            _INSERT_ENTRY,
                            c["id"],
                            team_member_id,
                            c["published_on"],
                            c["kind"],
                            c["origin"],
                            c["title"],
                            c["proof_url"],
                            c["canonical_proof_url"],
                        )
                        if inserted is None:  # the same id committed after the snapshot
                            raise _Rerun("id", [index])
                    items = []
                    for index, c in enumerate(cleaned):
                        at = [index]
                        item = await _find_entry(conn, c["id"])
                        if item is None:  # a replayed row deleted since the snapshot: read again
                            raise _Rerun("gone", [index])
                        items.append(item)
        except asyncpg.DeadlockDetectedError:
            raise _Rerun("deadlock", at) from None
        except asyncpg.UniqueViolationError as e:
            if e.constraint_name != CANONICAL_INDEX:
                raise
            raise _Rerun("url", at) from None
        created = len(cleaned) - len(stored)
        logger.info("Editorial entries created: %s of %s sent", created, len(cleaned))
        return items, created

    async def update_entry(
        self,
        *,
        entry_id: UUID,
        team_member_id: str,
        published_on: date,
        kind: str,
        title: str,
        proof_url: str,
        version: int,
    ) -> dict[str, Any]:
        """Owner, pending only. Both the old and the new bonus month must be open."""
        fields = _clean_fields(published_on, kind, title, proof_url)
        return await _retry_deadlock(
            lambda: self._update_once(entry_id, team_member_id, fields, version)
        )

    async def _update_once(
        self, entry_id: UUID, team_member_id: str, fields: Mapping[str, Any], version: int
    ) -> dict[str, Any]:
        try:
            async with self.db_pool.acquire() as conn:
                async with conn.transaction():
                    await _lock_bonus_allocations(conn, exclusive=False)
                    row = await _lock_owned_entry(conn, entry_id, team_member_id)
                    _require_version(row, version)
                    await _lock_open_months(conn, [row["published_on"], fields["published_on"]])
                    await conn.execute(
                        """UPDATE hr_editorial_entries
                           SET published_on = $2, kind = $3, title = $4, proof_url = $5,
                               canonical_proof_url = $6, version = version + 1, updated_at = NOW()
                           WHERE id = $1""",
                        entry_id,
                        fields["published_on"],
                        fields["kind"],
                        fields["title"],
                        fields["proof_url"],
                        fields["canonical_proof_url"],
                    )
                    return await _fetch_entry(conn, entry_id)
        except asyncpg.UniqueViolationError as e:
            if e.constraint_name != CANONICAL_INDEX:
                raise
            raise _duplicate() from None

    async def delete_entry(self, *, entry_id: UUID, team_member_id: str) -> None:
        """Owner, pending only. It removes no money, so a closed month does not refuse it."""
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_bonus_allocations(conn, exclusive=False)
                await _lock_owned_entry(conn, entry_id, team_member_id)
                await conn.execute("DELETE FROM hr_editorial_entries WHERE id = $1", entry_id)

    # ─── CANDIDATES ──────────────────────────────────────────────

    async def list_candidates(self) -> list[dict[str, Any]]:
        """Published carousels and articles of the window that no live entry claims.

        A candidate has no author: any enabled contributor may claim it, first live claim wins.
        """
        today = business_today()
        async with self.db_pool.acquire() as conn:
            found = await self._carousel_candidates(conn) + await self._article_candidates(conn)
            by_url: dict[str, dict[str, Any]] = {}
            for item in sorted(found, key=lambda c: c["published_on"], reverse=True):
                if item["published_on"] > today:
                    continue
                try:
                    canonical = canonicalize_proof_url(item["proof_url"])
                except EditorialValidationError:
                    logger.warning(
                        "Editorial candidate skipped, unusable URL (origin %s)", item["origin"]
                    )
                    continue
                by_url.setdefault(canonical, {**item, "canonical_proof_url": canonical})
            held = await conn.fetch(
                "SELECT canonical_proof_url FROM hr_editorial_entries "
                "WHERE canonical_proof_url = ANY($1::text[]) "
                "AND decision IS DISTINCT FROM 'rejected'",
                list(by_url),
            )
        for row in held:
            by_url.pop(row["canonical_proof_url"], None)
        return list(by_url.values())

    async def _carousel_candidates(self, conn: Any) -> list[dict[str, Any]]:
        try:
            rows = await conn.fetch(
                f"""SELECT left(COALESCE(NULLIF(btrim(d.topic), ''), '{CAROUSEL_TITLE_FALLBACK}'), 2000)
                               AS title, p.post_url AS proof_url,
                           (p.published_at AT TIME ZONE 'Asia/Makassar')::date AS published_on
                    FROM war_room_posts p JOIN war_room_drafts d ON d.id = p.draft_id
                    WHERE p.platform = 'instagram' AND p.post_url IS NOT NULL
                      AND p.published_at >= {CANDIDATE_SINCE_SQL}"""
            )
        except asyncpg.UndefinedTableError:
            logger.warning(
                "Editorial carousel candidates unavailable: table war_room_posts or "
                "war_room_drafts is missing"
            )
            return []
        return [{"kind": "carousel", "origin": "wr2", **dict(r)} for r in rows]

    async def _article_candidates(self, conn: Any) -> list[dict[str, Any]]:
        try:
            rows = await conn.fetch(
                f"""SELECT left(COALESCE(NULLIF(btrim(title), ''), slug), 2000) AS title,
                           category, slug,
                           (COALESCE(completed_at, created_at) AT TIME ZONE 'Asia/Makassar')::date
                               AS published_on
                    FROM post_publish_queue
                    WHERE status = 'done' AND NULLIF(btrim(slug), '') IS NOT NULL
                      AND COALESCE(completed_at, created_at) >= {CANDIDATE_SINCE_SQL}"""
            )
        except asyncpg.UndefinedTableError:
            logger.warning(
                "Editorial article candidates unavailable: table post_publish_queue is missing"
            )
            return []
        return [
            {
                "kind": "article",
                "origin": "news_room",
                "published_on": r["published_on"],
                "title": r["title"],
                "proof_url": f"https://balizero.com/{served_category(r['category'])}/{r['slug']}",
            }
            for r in rows
        ]

    # ─── REVIEW ──────────────────────────────────────────────────

    async def review_queue(self, *, month: date | None = None) -> dict[str, Any]:
        """Pending entries first, oldest first. Without `month` everything is listed and
        `run` describes the current business month.

        `has_visa_hold` is advisory: a hold is fixed only when the run closes.
        """
        first, after = _month_run_range(month) if month else (None, None)
        today = business_today()
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch(
                f"""SELECT q.*, EXISTS (
                        SELECT 1 FROM hr_bonus_run_holds(
                                   date_trunc('month', q.published_on)::date, $3::date) h
                        JOIN hr_employees he ON he.id = h.employee_id
                        WHERE he.team_member_id = q.team_member_id) AS has_visa_hold
                    FROM ({_ENTRY_SELECT}
                          WHERE $1::date IS NULL
                             OR (e.published_on >= $1 AND e.published_on < $2)) q
                    ORDER BY (q.decision IS NOT NULL), q.published_on, q.created_at, q.id""",
                first,
                after,
                today,
            )
            booked = await conn.fetch(
                """SELECT l.id AS ledger_id, e.id AS entry_id, tm.full_name AS member_name,
                          e.kind, e.decision, l.amount_idr, l.status::text AS ledger_status,
                          date_trunc('month', l.awarded_at AT TIME ZONE 'Asia/Makassar')::date
                              AS bonus_month
                   FROM hr_editorial_entries e
                   JOIN hr_bonus_ledger l ON l.id = e.ledger_id
                   JOIN team_members tm ON tm.id = e.team_member_id
                   WHERE $1::date IS NULL OR (e.published_on >= $1 AND e.published_on < $2)
                   ORDER BY e.decided_at DESC, l.id DESC""",
                first,
                after,
            )
            rates = await _read_rates(conn)
            run = await _run_info(conn, first or today.replace(day=1))
        return {
            "items": [_entry(r) for r in rows],
            "booked": [dict(r) for r in booked],
            "rates": rates,
            "run": run,
        }

    async def review_entry(
        self,
        *,
        entry_id: UUID,
        reviewer_id: str,
        reviewer_email: str,
        decision: str,
        version: int,
        amount_idr: int | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Decide a pending entry. A positive decision books one approved ledger row.

        Lock order as in approve_bonus: allocation, entry row, bonus month, payroll set.
        A rejection books nothing, so it stays possible after the month closed.
        """
        if decision not in ("approved", "good", "excellent", "rejected"):
            msg = "Unknown decision"
            raise EditorialValidationError(msg)
        note = (note or "").strip() or None
        if note is not None and (len(note) > 300 or not _storable(note)):
            msg = "The note must be at most 300 characters of valid text"
            raise EditorialValidationError(msg)
        if amount_idr is not None:
            _check_amount(amount_idr)
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_bonus_allocations(conn, exclusive=False)
                cur = await _lock_pending_entry(conn, entry_id)
                _require_pending(cur)
                _require_version(cur, version)
                if str(cur["team_member_id"]) == str(reviewer_id):
                    msg = "A bonus needs an approver other than the person it is for"
                    raise SelfApprovalError(msg)
                amount, ledger_id = None, None
                if decision != "rejected":
                    amount, ledger_id = await self._book(
                        conn, cur, decision, amount_idr, note, reviewer_id, reviewer_email
                    )
                await conn.execute(
                    """UPDATE hr_editorial_entries
                       SET decision = $2, approved_idr = $3, decision_note = $4, decided_by = $5,
                           decided_at = NOW(), ledger_id = $6, version = version + 1,
                           updated_at = NOW()
                       WHERE id = $1""",
                    entry_id,
                    decision,
                    amount,
                    note,
                    str(reviewer_id),
                    ledger_id,
                )
                result = await _fetch_entry(conn, entry_id)
        await invalidate_cache("zantara:hr_bonuses:*")
        logger.info("Editorial entry %s reviewed: %s", entry_id, decision)
        return result

    async def reopen_entry(
        self, *, entry_id: UUID, reviewer_id: str, reviewer_email: str, version: int
    ) -> dict[str, Any]:
        """Put a decided entry back to pending so it can be decided again.

        A positive decision first withdraws its booked bonus: the approved ledger row becomes
        'rejected' (a status the ledger already has and the payouts already skip), in an open
        month only. Lock order as review_entry: allocation, entry row, bonus month, ledger row.
        """
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_bonus_allocations(conn, exclusive=False)
                cur = await _lock_pending_entry(conn, entry_id)
                if cur["decision"] is None:
                    msg = "This entry has not been reviewed yet"
                    raise EditorialConflictError("not_reviewed", msg)
                _require_version(cur, version)
                if str(cur["team_member_id"]) == str(reviewer_id):
                    msg = "A bonus needs an approver other than the person it is for"
                    raise SelfApprovalError(msg)
                if cur["decision"] != "rejected":
                    await self._withdraw_booking(conn, cur, reviewer_email)
                try:
                    await conn.execute(
                        """UPDATE hr_editorial_entries
                           SET decision = NULL, approved_idr = NULL, decision_note = NULL,
                               decided_by = NULL, decided_at = NULL, ledger_id = NULL,
                               version = version + 1, updated_at = NOW()
                           WHERE id = $1""",
                        entry_id,
                    )
                except asyncpg.UniqueViolationError as e:
                    if e.constraint_name != CANONICAL_INDEX:
                        raise
                    raise _duplicate() from None
                result = await _fetch_entry(conn, entry_id)
        await invalidate_cache("zantara:hr_bonuses:*")
        logger.info("Editorial entry %s reopened", entry_id)
        return result

    async def _withdraw_booking(
        self, conn: Any, cur: Mapping[str, Any], reviewer_email: str
    ) -> None:
        """Approved -> rejected on the entry's ledger row, in an open month. Inside reopen_entry."""
        published_on = cur["published_on"]
        await _lock_bonus_month(conn, published_on.month, published_on.year, exclusive=False)
        await _refuse_if_bonus_month_closed(conn, published_on.month, published_on.year)
        stamp = datetime.now(UTC).isoformat(timespec="seconds")
        line = f"[editorial reopened by {reviewer_email} at {stamp}]"
        updated = None
        if cur["ledger_id"] is not None:
            updated = await conn.fetchval(
                """UPDATE hr_bonus_ledger
                   SET status = 'rejected', updated_at = NOW(),
                       notes = CASE WHEN notes IS NULL OR notes = '' THEN $2
                                    ELSE notes || chr(10) || $2 END
                   WHERE id = $1 AND status = 'approved'
                   RETURNING id""",
                cur["ledger_id"],
                line,
            )
        if updated is None:
            msg = "The bonus of this entry is no longer approved (paid, reversed or withdrawn)"
            raise EditorialConflictError("not_reopenable", msg)

    async def _book(
        self,
        conn: Any,
        cur: Mapping[str, Any],
        decision: str,
        amount_idr: int | None,
        note: str | None,
        reviewer_id: str,
        reviewer_email: str,
    ) -> tuple[int, int]:
        """(amount, ledger id) of the approved ledger row. Inside review_entry's transaction."""
        kind, published_on = cur["kind"], cur["published_on"]
        if decision not in POSITIVE_DECISIONS[kind]:
            msg = f"'{decision}' is not a decision for this kind of entry: {kind}"
            raise EditorialValidationError(msg)
        amount = amount_idr
        if amount is None:
            amount = await conn.fetchval(
                "SELECT amount_idr FROM hr_editorial_rates WHERE kind = $1 AND decision = $2",
                kind,
                decision,
            )
        await _lock_bonus_month(conn, published_on.month, published_on.year, exclusive=False)
        await _refuse_if_bonus_month_closed(conn, published_on.month, published_on.year)
        emp = await conn.fetchrow(
            f"SELECT e.id, {payroll_set_sql()} AS in_set FROM hr_employees e "
            "JOIN team_members tm ON tm.id = e.team_member_id "
            "WHERE e.team_member_id = $1 FOR SHARE OF e, tm",
            cur["team_member_id"],
        )
        if emp is None or emp["in_set"] is not True:
            msg = "This person is not on payroll"
            raise OffPayrollError(msg)
        ledger_id = await conn.fetchval(
            """INSERT INTO hr_bonus_ledger (
                   employee_id, practice_id, practice_type_code, amount_idr, status, awarded_at,
                   awarded_by, approved_by, approved_at, source, reason, created_by, notes
               ) VALUES ($1, NULL, $2, $3, 'approved', $4, $5, $5, NOW(), 'editorial', $6, $7, $8)
               RETURNING id""",
            emp["id"],
            f"editorial_{kind}",
            amount,
            datetime.combine(published_on, time(12, 0), tzinfo=ZoneInfo(BUSINESS_TZ)),
            str(reviewer_id),
            f"[Editorial {kind.title()} · {decision.title()}] {cur['title'][:220]}",
            reviewer_email,
            note,
        )
        return amount, ledger_id

    # ─── HISTORICAL ARCHIVE (read-only) ──────────────────────────

    async def list_historical(
        self,
        *,
        month: date | None = None,
        team_member_id: str | None = None,
        q: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """`months` lists every month of the member scope, whatever `month` and `q` say."""
        if not 1 <= limit <= 200 or offset < 0:
            msg = "limit must be 1 to 200 and offset 0 or more"
            raise EditorialValidationError(msg)
        first, after = _month_run_range(month) if month else (None, None)
        needle = (q or "").strip()
        if not _storable(needle):
            msg = "The search text is not valid text"
            raise EditorialValidationError(msg)
        pattern = None
        if needle:
            escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
        where = """
            WHERE ($1::text IS NULL OR h.team_member_id = $1)
              AND ($2::date IS NULL OR (h.published_on >= $2 AND h.published_on < $3))
              AND ($4::text IS NULL OR h.title ILIKE $4 OR h.proof_url ILIKE $4)
        """
        args = (team_member_id, first, after, pattern)
        async with self.db_pool.acquire() as conn:
            total = await conn.fetchval(
                f"SELECT count(*) FROM hr_editorial_historical h {where}", *args
            )
            rows = await conn.fetch(
                f"""SELECT h.id, h.team_member_id, tm.full_name AS member_name, h.source_sheet,
                           h.source_row, h.published_on, h.kind, h.title, h.proof_url, h.decision,
                           h.source_idr, h.needs_reconciliation
                    FROM hr_editorial_historical h
                    JOIN team_members tm ON tm.id = h.team_member_id
                    {where}
                    ORDER BY h.published_on DESC NULLS LAST, h.id DESC
                    LIMIT $5 OFFSET $6""",
                *args,
                limit,
                offset,
            )
            months = await conn.fetch(
                """SELECT DISTINCT to_char(published_on, 'YYYY-MM') AS m
                   FROM hr_editorial_historical
                   WHERE published_on IS NOT NULL AND ($1::text IS NULL OR team_member_id = $1)
                   ORDER BY m DESC""",
                team_member_id,
            )
        return {
            "items": [dict(r) for r in rows],
            "total": total,
            "months": [r["m"] for r in months],
        }

    # ─── CONFIG ──────────────────────────────────────────────────

    async def get_config(self) -> dict[str, Any]:
        """Active staff with an HR card, each with the contributor switch, and the rates."""
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch(
                f"""SELECT tm.id AS team_member_id, tm.full_name AS member_name,
                           tm.role AS role_label, COALESCE(c.enabled, FALSE) AS enabled
                    FROM hr_employees e
                    JOIN team_members tm ON tm.id = e.team_member_id
                    LEFT JOIN hr_editorial_contributors c ON c.team_member_id = tm.id
                    WHERE e.is_active = TRUE AND {VISIBLE_PERSON_PREDICATE}
                    ORDER BY tm.full_name, tm.id"""
            )
            rates = await _read_rates(conn)
        return {"contributors": [dict(r) for r in rows], "rates": rates}

    async def set_contributor(
        self, *, team_member_id: str, enabled: bool, updated_by: str
    ) -> dict[str, Any]:
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                has_card = await conn.fetchval(
                    "SELECT 1 FROM hr_employees WHERE team_member_id = $1", team_member_id
                )
                if not has_card:
                    msg = "This person has no HR card"
                    raise EditorialValidationError(msg)
                await conn.execute(
                    """INSERT INTO hr_editorial_contributors (team_member_id, enabled, updated_by)
                       VALUES ($1, $2, $3)
                       ON CONFLICT (team_member_id) DO UPDATE
                       SET enabled = EXCLUDED.enabled, updated_by = EXCLUDED.updated_by,
                           updated_at = NOW()""",
                    team_member_id,
                    enabled,
                    updated_by,
                )
        logger.info("Editorial contributor switch set to %s", enabled)
        return {"team_member_id": team_member_id, "enabled": enabled}

    async def set_rates(
        self,
        *,
        article_approved: int,
        carousel_good: int,
        carousel_excellent: int,
        updated_by: str,
    ) -> dict[str, int]:
        """Default amounts for later reviews; booked ledger rows keep what they were booked at."""
        amounts = {
            "article_approved": _check_amount(article_approved),
            "carousel_good": _check_amount(carousel_good),
            "carousel_excellent": _check_amount(carousel_excellent),
        }
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                for key, (kind, decision) in RATE_KEYS.items():
                    await conn.execute(
                        """INSERT INTO hr_editorial_rates (kind, decision, amount_idr, updated_by)
                           VALUES ($1, $2, $3, $4)
                           ON CONFLICT (kind, decision) DO UPDATE
                           SET amount_idr = EXCLUDED.amount_idr,
                               updated_by = EXCLUDED.updated_by, updated_at = NOW()""",
                        kind,
                        decision,
                        amounts[key],
                        updated_by,
                    )
                rates = await _read_rates(conn)
        logger.info("Editorial default rates updated")
        return rates

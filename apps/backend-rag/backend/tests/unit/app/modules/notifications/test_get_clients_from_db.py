"""Regression tests for ``get_clients_from_db``.

``get_clients_from_db`` delegates stay-date resolution to ``fetch_stay_dates``
and open-case suppression to ``fetch_open_cases`` (never reading ``documents``
directly or ``client_documents``), while filtering on the real ``clients``
columns ``status = 'active'`` and ``deleted_at IS NULL``.
"""

from __future__ import annotations

import ast
import inspect
import re
from datetime import date, datetime
from unittest.mock import AsyncMock, patch

import pytest

from backend.app.modules.notifications.router import get_clients_from_db
from backend.services.crm.stay_dates import StayDate


def _source_without_docstring(func) -> str:
    """``inspect.getsource`` includes the function's own docstring — and this
    function's docstring, by design, MENTIONS the old bad column references
    (``c.preferred_language``) as changelog prose explaining what was fixed.
    A guard that scans raw source text would over-match on that prose and
    "find" the bug in the very comment documenting its absence (cicatrix
    superscar family #3, guard-over-match: match the entity, never the
    text). Strip the docstring statement via AST before scanning so the
    guards below see only the live SQL body."""
    source = inspect.getsource(func)
    tree = ast.parse(source)
    func_node = tree.body[0]
    body = getattr(func_node, "body", [])
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        lines = source.splitlines(keepends=True)
        start, end = body[0].lineno - 1, body[0].end_lineno
        source = "".join(lines[:start] + lines[end:])
    return source

# Whitelist of `clients` columns this query is allowed to reference, derived
# from the live schema (information_schema.columns, ground 2026-08-08).
# `preferred_language` and `is_active` are deliberately ABSENT — they do not
# exist on the live table and must never reappear in this query.
_LIVE_CLIENTS_COLUMNS = {
    "id",
    "uuid",
    "full_name",
    "email",
    "phone",
    "whatsapp",
    "nationality",
    "passport_number",
    "assigned_to",
    "status",
    "tags",
    "metadata",
    "created_at",
    "created_by",
    "updated_at",
    "updated_by",
    "deleted_at",
    "deleted_by",
    "client_type",
    "first_contact_date",
    "last_interaction_date",
    "address",
    "notes",
    "custom_fields",
    "avatar_url",
    "google_drive_folder_id",
    "date_of_birth",
    "passport_expiry",
    "company_name",
    "lead_source",
    "service_interest",
    "gender",
    "birthplace",
    "passport_ocr_data",
    "birthplace_enrichment_date",
    "phone_normalized",
    "tax_id",
    "npwp",
    "nib",
    "current_visa_type",
    "current_visa_sponsor",
    "visa_expiry_date",
    "kitas_expiry_date",
    "geo_point",
    "rdtr_zone_code",
    "geocoded_at",
    "tax_consultant",
    "referrer_url",
    "landing_page",
    "first_touch_at",
    "ai_summary",
    "ai_summary_generated_at",
    "ai_summary_file_hash",
    "ai_summary_schema_version",
    "drive_folder_id",
    "drive_folder_url",
    "strategic_recap",
    "strategic_recap_updated_at",
    "strategic_recap_source",
    "birth_date",
    "kitas_number",
    "lead_metadata",
    "origin",
}


class _PoolCtx:
    def __init__(self, conn):
        self._conn = conn

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *_a):
        return False


class _Pool:
    """Minimal asyncpg.Pool stand-in — no live DB, no network."""

    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return _PoolCtx(self._conn)


def test_query_delegates_to_stay_dates_instead_of_documents_subquery() -> None:
    """GUILT: ``get_clients_from_db`` must never query ``client_documents`` or
    pick the farthest immigration row from ``documents`` directly; it delegates
    to ``fetch_stay_dates`` and ``fetch_open_cases``."""
    source = _source_without_docstring(get_clients_from_db)
    assert "client_documents" not in source
    assert "FROM documents" not in source
    assert "fetch_stay_dates(" in source
    assert "fetch_open_cases(" in source


def test_query_only_references_columns_that_exist_on_live_clients() -> None:
    """GUILT: every `c.<column>` token in the query source must be a column
    that actually exists on the live `clients` table (whitelist derived from
    information_schema.columns, ground 2026-08-08). This is the general form
    of the ``is_active``/``preferred_language`` bug — it fails on ANY future
    reference to a `clients` column that isn't real, not just those two."""
    source = _source_without_docstring(get_clients_from_db)
    referenced = set(re.findall(r"\bc\.([a-z_]+)\b", source))
    unknown = referenced - _LIVE_CLIENTS_COLUMNS
    assert not unknown, (
        f"get_clients_from_db references clients columns that do not exist "
        f"on the live table: {sorted(unknown)} — every such reference raises "
        f"asyncpg.UndefinedColumnError at query time"
    )


def test_query_does_not_reference_removed_columns() -> None:
    """GUILT (explicit): the two columns that caused the 2026-08-08 500 —
    ``c.preferred_language`` (column absent entirely) and ``c.is_active``
    (renamed/replaced by ``status``) — must never reappear in the SQL text,
    and the active-client filter must use the real ``status`` column."""
    source = _source_without_docstring(get_clients_from_db)
    assert "c.preferred_language" not in source, (
        "clients has no preferred_language column — this raises "
        "asyncpg.UndefinedColumnError on every call"
    )
    assert "c.is_active" not in source, (
        "clients has no is_active column — the live column is `status` "
        "(character varying: lead/active/prospect/inactive)"
    )
    assert "c.status = 'active'" in source, (
        "get_clients_from_db must filter on the real `status` column"
    )


@pytest.mark.asyncio
async def test_single_client_query_returns_expected_shape() -> None:
    """GUILT (behavioral): for a single client_id, the query filters on real
    ``clients`` columns and populates visa expiry from ``fetch_stay_dates``."""
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "id": 42,
            "email": "client@example.com",
            "full_name": "Test Client",
            "preferred_language": "en",
            "team_leader_email": "ari@balizero.com",
            "date_of_birth": None,
            "passport_expiry": None,
            "passport_number": "X9900001",
        }
    ]
    today = date(2027, 1, 2)
    stays = {42: StayDate("known", date(2027, 2, 15), "KITAS", 900)}

    with (
        patch(
            "backend.app.modules.notifications.router.fetch_stay_dates",
            new=AsyncMock(return_value=stays),
        ) as mock_stays,
        patch(
            "backend.app.modules.notifications.router.fetch_open_cases",
            new=AsyncMock(return_value={}),
        ) as mock_cases,
    ):
        clients = await get_clients_from_db(_Pool(mock_conn), client_id=42, today=today)

    assert len(clients) == 1
    assert clients[0].id == 42
    assert clients[0].visa_expiry == datetime(2027, 2, 15)
    assert clients[0].visa_type == "KITAS"
    mock_stays.assert_awaited_once_with(mock_conn, [42], today=today)
    mock_cases.assert_awaited_once_with(mock_conn, [42])

    sql_sent = mock_conn.fetch.call_args[0][0]
    assert "client_documents" not in sql_sent
    assert "FROM documents" not in sql_sent
    assert "c.is_active" not in sql_sent
    assert "c.status = 'active'" in sql_sent
    mock_conn.fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_all_clients_query_returns_empty_without_stay_queries() -> None:
    """GUILT (behavioral): empty client set returns [] without querying stays or cases."""
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = []

    with (
        patch(
            "backend.app.modules.notifications.router.fetch_stay_dates",
            new=AsyncMock(),
        ) as mock_stays,
        patch(
            "backend.app.modules.notifications.router.fetch_open_cases",
            new=AsyncMock(),
        ) as mock_cases,
    ):
        clients = await get_clients_from_db(_Pool(mock_conn), client_id=None)

    assert clients == []
    mock_stays.assert_not_awaited()
    mock_cases.assert_not_awaited()
    sql_sent = mock_conn.fetch.call_args[0][0]
    assert "client_documents" not in sql_sent
    assert "FROM documents" not in sql_sent
    assert "c.is_active" not in sql_sent
    assert "c.status = 'active'" in sql_sent


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stay",
    [
        StayDate("entry", None, "Visit visa", 11, date(2027, 1, 20)),
        StayDate("closed", None, None, 12),
        StayDate("misfiled", None, "Visit visa", 13, date(2027, 1, 20)),
        StayDate("unknown"),
    ],
)
async def test_non_known_stay_gives_no_visa_expiry(stay: StayDate) -> None:
    """Entry-only (no arrival stamp), closed, misfiled and unknown stays yield None."""
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "id": 7,
            "email": "no-stay@example.com",
            "full_name": "No Stay Client",
            "preferred_language": "en",
            "team_leader_email": None,
            "date_of_birth": None,
            "passport_expiry": None,
            "passport_number": None,
        }
    ]

    with (
        patch(
            "backend.app.modules.notifications.router.fetch_stay_dates",
            new=AsyncMock(return_value={7: stay}),
        ),
        patch(
            "backend.app.modules.notifications.router.fetch_open_cases",
            new=AsyncMock(return_value={}),
        ),
    ):
        clients = await get_clients_from_db(_Pool(mock_conn), client_id=7)

    assert len(clients) == 1
    assert clients[0].visa_expiry is None
    assert clients[0].visa_type is None


@pytest.mark.asyncio
async def test_open_renewal_case_silences_visa_expiry() -> None:
    """A client with a renewal or exit practice under way gets no visa_expiry."""
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "id": 15,
            "email": "renewing@example.com",
            "full_name": "Renewing Client",
            "preferred_language": "en",
            "team_leader_email": None,
            "date_of_birth": None,
            "passport_expiry": None,
            "passport_number": None,
        }
    ]

    with (
        patch(
            "backend.app.modules.notifications.router.fetch_stay_dates",
            new=AsyncMock(return_value={15: StayDate("known", date(2027, 2, 1), "KITAS", 77)}),
        ),
        patch(
            "backend.app.modules.notifications.router.fetch_open_cases",
            new=AsyncMock(return_value={15: {"id": 500, "status": "on_process"}}),
        ),
    ):
        clients = await get_clients_from_db(_Pool(mock_conn), client_id=15)

    assert len(clients) == 1
    assert clients[0].visa_expiry is None
    assert clients[0].visa_type is None


@pytest.mark.asyncio
async def test_active_status_client_maps_cleanly_with_honest_default_language() -> None:
    """INNOCENCE: an 'active'-status client maps cleanly with default language 'en'."""
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "id": 99,
            "email": "active-client@example.com",
            "full_name": "Active Client",
            "preferred_language": "en",
            "team_leader_email": "ari@balizero.com",
            "date_of_birth": None,
            "passport_expiry": None,
            "passport_number": "Y7654321",
        }
    ]

    with (
        patch(
            "backend.app.modules.notifications.router.fetch_stay_dates",
            new=AsyncMock(return_value={}),
        ),
        patch(
            "backend.app.modules.notifications.router.fetch_open_cases",
            new=AsyncMock(return_value={}),
        ),
    ):
        clients = await get_clients_from_db(_Pool(mock_conn), client_id=None)

    assert len(clients) == 1
    assert clients[0].id == 99
    assert clients[0].preferred_language == "en"


@pytest.mark.asyncio
async def test_active_client_with_null_email_does_not_crash() -> None:
    """Active client with email IS NULL maps cleanly onto ClientInfo."""
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "id": 123,
            "email": None,
            "full_name": "No Email Client",
            "preferred_language": "en",
            "team_leader_email": "ari@balizero.com",
            "date_of_birth": None,
            "passport_expiry": None,
            "passport_number": None,
        }
    ]

    with (
        patch(
            "backend.app.modules.notifications.router.fetch_stay_dates",
            new=AsyncMock(return_value={}),
        ),
        patch(
            "backend.app.modules.notifications.router.fetch_open_cases",
            new=AsyncMock(return_value={}),
        ),
    ):
        clients = await get_clients_from_db(_Pool(mock_conn), client_id=123)

    assert len(clients) == 1
    assert clients[0].id == 123
    assert clients[0].email is None


def test_query_excludes_soft_deleted_clients() -> None:
    """GUILT (fix-4 of the notifications lane, found by the prove-live pass
    after the sweep started running clean post-#3822/#3827): a `status =
    'active'` scan alone returned 1238 rows against 741 actually-active
    (non-deleted) clients, measured live 2026-08-08. The 497-row gap is
    soft-deleted clients whose `status` was never flipped off 'active' —
    `deleted_at IS NOT NULL` for all of them. Sending a birthday/passport/
    visa-expiry alert to an ex-client is noise for the team at best, and an
    unwanted contact with a former client at worst.

    The query text must filter on `c.deleted_at IS NULL` in BOTH branches
    (single-client and all-active-clients), not just one — a partial fix
    would still amputate the wrong half of the book depending on call site.
    """
    source = _source_without_docstring(get_clients_from_db)
    assert source.count("c.deleted_at IS NULL") == 2, (
        "get_clients_from_db must exclude soft-deleted clients "
        "(c.deleted_at IS NULL) in BOTH the single-client and "
        "all-active-clients query branches — found "
        f"{source.count('c.deleted_at IS NULL')} occurrence(s)"
    )


@pytest.mark.asyncio
async def test_single_client_sql_excludes_soft_deleted() -> None:
    """GUILT (behavioral, single-client branch): the actual SQL text sent to
    the connection for a specific client_id must carry the soft-delete
    filter alongside the existing status filter."""
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = []

    await get_clients_from_db(_Pool(mock_conn), client_id=42)

    sql_sent = mock_conn.fetch.call_args[0][0]
    assert "c.deleted_at IS NULL" in sql_sent
    assert "c.status = 'active'" in sql_sent


@pytest.mark.asyncio
async def test_all_clients_sql_excludes_soft_deleted() -> None:
    """GUILT (behavioral, all-active-clients branch): same filter must be
    present in the no-client_id branch's SQL text."""
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = []

    await get_clients_from_db(_Pool(mock_conn), client_id=None)

    sql_sent = mock_conn.fetch.call_args[0][0]
    assert "c.deleted_at IS NULL" in sql_sent
    assert "c.status = 'active'" in sql_sent

"""Editorial recap, pure rules: the canonical proof URL, status derivation, input bounds."""

from __future__ import annotations

from datetime import date, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import asyncpg
import pytest

from backend.app.services.hr import hr_editorial_service as ed
from backend.app.services.hr.hr_editorial_service import (
    EditorialValidationError,
    canonicalize_proof_url,
    derive_status,
)

BASE = "https://example.com/a/b"


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/a/b",
        "http://example.com/a/b",
        "HTTPS://Example.COM/a/b",
        "https://www.example.com/a/b",
        "https://m.example.com/a/b",
        "https://www.m.example.com/a/b",
        "https://m.www.example.com/a/b",
        "https://example.com:443/a/b",
        "http://example.com:80/a/b",
        "https://example.com:80/a/b",
        "https://example.com./a/b",
        "https://example.com/a/b/",
        "https://example.com//a///b",
        "https://example.com/a/b#section",
        "https://example.com/a/b?utm_source=x&utm_medium=y&utm_campaign=z",
        "https://example.com/a/b?igsh=1&igshid=2&fbclid=3&gclid=4&si=5",
    ],
)
def test_general_aliases_share_one_canonical_url(url: str) -> None:
    assert canonicalize_proof_url(url) == BASE


def test_a_non_default_port_is_kept() -> None:
    assert canonicalize_proof_url("http://example.com:8080/a") == "https://example.com:8080/a"


def test_the_path_is_never_lowercased() -> None:
    assert canonicalize_proof_url("https://example.com/A/b") == "https://example.com/A/b"


def test_query_order_is_irrelevant_and_real_parameters_survive() -> None:
    first = canonicalize_proof_url("https://example.com/a?b=2&a=1&a=0&utm_x=1&e=")
    second = canonicalize_proof_url("https://example.com/a?e=&a=0&b=2&a=1")
    assert first == second == "https://example.com/a?a=0&a=1&b=2&e="


def test_different_non_utf8_query_bytes_stay_different() -> None:
    assert canonicalize_proof_url("https://example.com/a?x=%ff") != canonicalize_proof_url(
        "https://example.com/a?x=%fe"
    )


def test_a_prefix_that_is_the_whole_domain_stays() -> None:
    assert canonicalize_proof_url("https://m.me/page") == "https://m.me/page"


def test_the_root_path_has_one_spelling() -> None:
    assert canonicalize_proof_url("https://example.com") == canonicalize_proof_url(
        "https://example.com/"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://instagram.com/p/AbC_-9/",
        "http://www.instagram.com/p/AbC_-9",
        "https://m.instagram.com/p/AbC_-9?igsh=zzz&img_index=2#x",
        "https://www.instagram.com/reel/AbC_-9/",
        "https://www.instagram.com/reels/AbC_-9/",
        "https://www.instagram.com/tv/AbC_-9/",
        "https://www.instagram.com/some.account/p/AbC_-9/",
        "https://www.instagram.com/some.account/reel/AbC_-9/",
        "https://instagr.am/p/AbC_-9",
        "https://instagram.com:443/p/AbC_-9",
        "https://instagram.com./p/AbC_-9",
    ],
)
def test_instagram_aliases_reduce_to_the_shortcode(url: str) -> None:
    assert canonicalize_proof_url(url) == "https://instagram.com/p/AbC_-9"


def test_instagram_shortcodes_are_case_sensitive() -> None:
    assert canonicalize_proof_url("https://instagram.com/p/abc") != canonicalize_proof_url(
        "https://instagram.com/p/ABC"
    )


def test_other_instagram_paths_follow_the_general_rule() -> None:
    assert (
        canonicalize_proof_url("https://www.instagram.com/some.account/")
        == "https://instagram.com/some.account"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://balizero.com/business/some-slug",
        "http://www.balizero.com/business_regulations/some-slug/",
        "https://balizero.com/news/some-slug?ref=abc#top",
        "https://balizero.com/id/business/some-slug",
        "https://balizero.com/it/business_regulations/some-slug",
    ],
)
def test_article_aliases_use_the_served_category(url: str) -> None:
    assert canonicalize_proof_url(url) == "https://balizero.com/business/some-slug"


def test_a_two_segment_path_is_never_read_as_a_locale() -> None:
    assert canonicalize_proof_url("https://balizero.com/id/page") == "https://balizero.com/id/page"


def test_other_balizero_paths_follow_the_general_rule() -> None:
    assert (
        canonicalize_proof_url("https://balizero.com/a/b/c/d?z=1")
        == "https://balizero.com/a/b/c/d?z=1"
    )


@pytest.mark.parametrize(
    "url",
    [
        "",
        "example.com/a",
        "ftp://example.com/a",
        "javascript:alert(1)",
        "https:///a",
        "https://./a",
        "https://user@example.com/a",
        "https://user:pw@example.com/a",  # pragma: allowlist secret - synthetic userinfo
        "https://@example.com/a",
        "https://example.com/a b",
        " https://example.com/a",
        "https://example.com/a\n",
        "https://example.com/a\tb",
        "https://example.com/a\x00",
        "https://example.com/a\x7f",
        "https://example.com\\a",
        "https://example.com/\ud800",
        "https://example.com/a?q=\udfff",
        "https://\ud800.example.com/a",
        "https://example.com:port/a",
        "https://example.com:99999/a",
        "https://[bad/a",
        "https://example.com/" + "a" * 8192,
        "https://example.com/" + "a" * 3000,
        None,
    ],
)
def test_invalid_inputs_raise(url) -> None:
    with pytest.raises(EditorialValidationError):
        canonicalize_proof_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://www.m.Example.com.:80//A//?b=%20+x&a=1#f",
        "https://www.instagram.com/u/reel/AbC/?igsh=1",
        "https://balizero.com/en/business_regulations/slug",
        "http://[2001:db8::1]:8443/a/",
    ],
)
def test_canonicalization_is_idempotent(url: str) -> None:
    once = canonicalize_proof_url(url)
    assert canonicalize_proof_url(once) == once


def test_validation_error_is_a_value_error() -> None:
    assert issubclass(EditorialValidationError, ValueError)


@pytest.mark.parametrize(
    ("decision", "ledger", "expected"),
    [
        (None, None, "pending"),
        ("rejected", None, "rejected"),
        ("approved", "approved", "approved"),
        ("good", "paid", "paid"),
        ("excellent", "reversed", "reversed"),
        ("good", "cancelled", "cancelled"),
        ("approved", "rejected", "rejected"),
    ],
)
def test_status_follows_the_ledger_once_money_was_booked(decision, ledger, expected) -> None:
    assert derive_status(decision, ledger) == expected


def _raw(**over):
    return {
        "id": str(uuid4()),
        "published_on": date(2026, 11, 20),
        "kind": "article",
        "title": "  A title ",
        "proof_url": "https://example.com/a",
        **over,
    }


@pytest.fixture
def today(monkeypatch) -> date:
    monkeypatch.setattr(ed, "business_today", lambda: date(2026, 11, 30))
    return date(2026, 11, 30)


def test_a_clean_entry_is_trimmed_and_defaults_to_manual(today) -> None:
    out = ed._clean_entry(_raw())
    assert (out["title"], out["origin"]) == ("A title", "manual")
    assert out["canonical_proof_url"] == "https://example.com/a"


@pytest.mark.parametrize("day", [date(2026, 11, 1), date(2026, 11, 30)])
def test_the_date_bounds_are_inclusive(today, day) -> None:
    assert ed._clean_entry(_raw(published_on=day))["published_on"] == day


@pytest.mark.parametrize(
    "over",
    [
        {"published_on": date(2026, 10, 31)},
        {"published_on": date(2026, 12, 1)},
        {"published_on": datetime(2026, 11, 20, 1, 0)},
        {"published_on": "2026-11-20"},
        {"kind": "video"},
        {"origin": "scraper"},
        {"title": "   "},
        {"title": "x" * 2001},
        {"title": "a\x00b"},
        {"title": "a\ud800b"},
        {"title": "\udfff"},
        {"proof_url": "https://example.com/\ud800"},
        {"id": "not-a-uuid"},
        {"proof_url": "not a url"},
    ],
)
def test_out_of_bounds_input_is_refused(today, over) -> None:
    with pytest.raises(EditorialValidationError):
        ed._clean_entry(_raw(**over))


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("plain", True),
        ("é 🌴", True),
        ("", True),
        ("\ud800", False),
        ("a\udcffb", False),
        ("\x00", False),
    ],
)
def test_only_text_postgres_takes_is_storable(text, ok) -> None:
    assert ed._storable(text) is ok


@pytest.mark.asyncio
@pytest.mark.parametrize("note", ["a\ud800b", "a\x00b"])
async def test_an_unstorable_note_is_refused_before_the_database(note) -> None:
    with pytest.raises(EditorialValidationError):
        await ed.HREditorialService(None).review_entry(
            entry_id=uuid4(),
            reviewer_id="tm-admin",
            reviewer_email="fake.admin@example.com",
            decision="approved",
            version=1,
            note=note,
        )


@pytest.mark.parametrize("amount", [0, -1, 100_000_001, 1.5, True, None])
def test_amounts_outside_the_range_are_refused(amount) -> None:
    with pytest.raises(EditorialValidationError):
        ed._check_amount(amount)


@pytest.mark.asyncio
@pytest.mark.parametrize("failures", [0, 1, ed.DEADLOCK_ATTEMPTS - 1])
async def test_an_update_deadlock_victim_runs_again(failures) -> None:
    calls = []

    async def write() -> str:
        calls.append(1)
        if len(calls) <= failures:
            raise asyncpg.DeadlockDetectedError("deadlock detected")
        return "ok"

    assert await ed._retry_deadlock(write) == "ok"
    assert len(calls) == failures + 1


@pytest.mark.asyncio
async def test_endless_update_deadlocks_end_as_a_conflict_not_a_driver_error() -> None:
    calls = []

    async def write() -> None:
        calls.append(1)
        raise asyncpg.DeadlockDetectedError("deadlock detected")

    with pytest.raises(ed.EditorialConflictError) as caught:
        await ed._retry_deadlock(write)
    assert (caught.value.code, len(calls)) == ("duplicate_url", ed.DEADLOCK_ATTEMPTS)


def _service_scripted(monkeypatch, script):
    """The submission coordinator over scripted attempts: each entry is raised, or "ok" returned."""
    service = ed.HREditorialService(MagicMock())
    calls = []

    async def once(*_args):
        step = script[len(calls)]
        calls.append(step)
        if step == "ok":
            return [], 0
        raise step

    monkeypatch.setattr(service, "_create_once", once)
    return service, calls


def _deadlock(rows=None):
    return _race("deadlock", [0, 1] if rows is None else rows)


def _race(cause, rows=None):
    return ed._Rerun(cause, rows)


SCRIPTS = [
    # (script, attempts made, outcome: None = success, else (code, rows))
    (["ok"], 1, None),
    ([_deadlock(), "ok"], 2, None),
    ([_race("id", [0]), _race("gone", [1]), "ok"], 3, None),
    ([_race("url", [0]), "ok"], 2, None),
    ([_race("url", [0]), _race("url", [0])], 2, ("duplicate_url", [0])),
    ([_deadlock([1]), _deadlock([1]), _race("url", [2])], 3, ("duplicate_url", [2])),
    ([_race("url", [0]), _race("id", [1]), _race("id", [1])], 3, ("id_conflict", [1])),
    ([_deadlock(), _race("id", [0]), _race("gone", [3])], 3, ("id_conflict", [3])),
    ([_race("id", [0]), _race("id", [0]), _deadlock([1])], 3, ("duplicate_url", [1])),
    ([_deadlock(), _deadlock(), _deadlock()], 3, ("duplicate_url", [0, 1])),
    ([_race("gone", [0]), _race("gone", [0]), _race("gone", [0])], 3, ("id_conflict", [0])),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("script", "attempts", "outcome"), SCRIPTS)
async def test_the_submission_coordinator_has_one_budget_of_three_attempts(
    monkeypatch, script, attempts, outcome
) -> None:
    service, calls = _service_scripted(monkeypatch, script)
    if outcome is None:
        assert await service._create("tm", []) == ([], 0)
    else:
        with pytest.raises(ed.EditorialConflictError) as caught:
            await service._create("tm", [])
        assert (caught.value.code, caught.value.rows) == outcome
    assert len(calls) == attempts


def _deadlocking_pool(*, at_insert: bool):
    """Postgres aborts every attempt with 40P01: at the n-th INSERT, or at the first month lock."""
    conn = MagicMock()

    class Tx:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *exc):
            return False

    async def execute(sql, *args):
        if not at_insert and "advisory_xact_lock_shared" in sql and args and "-" in str(args[0]):
            raise asyncpg.DeadlockDetectedError("deadlock detected")

    async def fetchval(sql, *args):
        if "INSERT INTO hr_editorial_entries" in sql:
            raise asyncpg.DeadlockDetectedError("deadlock detected")
        return "hr_editorial_contributors" in sql or False

    async def fetch(sql, *args):
        return []

    conn.transaction = lambda: Tx()
    conn.execute, conn.fetchval, conn.fetch = execute, fetchval, fetch
    holder = MagicMock()
    holder.__aenter__ = AsyncMock(return_value=conn)
    holder.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire.return_value = holder
    return pool


def _bulk_rows():
    """Request order [piece-2, piece-1]: the claim order puts index 1 first, index 0 second."""
    return [
        {
            "id": uuid4(),
            "published_on": date(2026, 11, 20),
            "kind": "article",
            "title": f"Piece {n}",
            "proof_url": f"https://example.com/piece-{n}",
        }
        for n in (2, 1)
    ]


@pytest.mark.asyncio
async def test_a_terminal_bulk_deadlock_at_an_insert_names_the_row_it_was_inserting() -> None:
    service = ed.HREditorialService(_deadlocking_pool(at_insert=True))
    with pytest.raises(ed.EditorialConflictError) as caught:
        await service.create_entries_bulk(team_member_id="tm", entries=_bulk_rows())
    # the first INSERT of every attempt is the row with the smallest URL: request index 1
    assert (caught.value.code, caught.value.rows) == ("duplicate_url", [1])


@pytest.mark.asyncio
async def test_a_terminal_single_deadlock_names_row_zero() -> None:
    service = ed.HREditorialService(_deadlocking_pool(at_insert=True))
    with pytest.raises(ed.EditorialConflictError) as caught:
        await service.create_entry(team_member_id="tm", entry=_bulk_rows()[0])
    assert (caught.value.code, caught.value.rows) == ("duplicate_url", [0])


@pytest.mark.asyncio
async def test_a_terminal_bulk_deadlock_before_any_row_names_every_row() -> None:
    service = ed.HREditorialService(_deadlocking_pool(at_insert=False))
    with pytest.raises(ed.EditorialConflictError) as caught:
        await service.create_entries_bulk(team_member_id="tm", entries=_bulk_rows())
    assert (caught.value.code, caught.value.rows) == ("duplicate_url", [0, 1])


def test_the_docstring_table_names_every_public_method() -> None:
    public = [n for n in vars(ed.HREditorialService) if not n.startswith("_")]
    assert public and all(f"`{name}(" in ed.HREditorialService.__doc__ for name in public)

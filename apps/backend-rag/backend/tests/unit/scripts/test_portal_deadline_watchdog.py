"""Tests for the portal_deadline_watchdog cron script."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from scripts.portal_deadline_watchdog import _format_message, _iter_due, _log_sent, run


class _RecordingConnection:
    """Captures every SQL string the watchdog sends, without hitting a real DB."""

    def __init__(self) -> None:
        self.statements: list[str] = []

    async def fetch(self, sql, *args):
        self.statements.append(sql)
        return []


class TestDueQueryTargetsARealTable:
    """Pins the sibling defect to PR #5202's ``NotificationService`` fix.

    That PR cured ``_get_team_leader_email``, which queried ``users`` — a
    relation that does not exist in this database — and left a note that
    this file carries three more identical ``JOIN users u`` occurrences.
    Portal-login accounts are rows in ``team_members`` with
    ``role='client'`` (``migration_031_client_portal.py`` extends
    ``team_members`` with ``linked_client_id``/``portal_access`` for exactly
    this purpose), never a separate ``users`` table.
    """

    @pytest.mark.asyncio
    async def test_queries_team_members_and_never_the_absent_users_table(self) -> None:
        conn = _RecordingConnection()

        await _iter_due(conn)

        assert len(conn.statements) == 1
        sql = conn.statements[0].lower()
        assert "team_members" in sql, "client portal accounts live in team_members"
        assert "from users" not in sql, (
            'relation "users" does not exist in this database — the sibling query in '
            "notifications/service.py raised UndefinedTableError 362 times in 14 days "
            "before PR #5202"
        )
        assert "join users" not in sql, (
            "this file carried three JOIN users occurrences against the same "
            "non-existent relation, called out by PR #5202 as unfixed"
        )


@pytest.mark.asyncio
async def test_never_reads_the_date_of_a_matter() -> None:
    conn = _RecordingConnection()

    await _iter_due(conn)

    sql = conn.statements[0].lower()
    assert "practices" not in sql
    assert "p.expiry_date" not in sql
    assert "client-visa:" in sql
    assert "client-passport:" in sql


def test_format_message_mentions_label_and_date() -> None:
    due = date(2026, 6, 15)
    msg = _format_message("Visa expiry", due)
    assert "Visa expiry" in msg
    assert "2026-06-15" in msg


@pytest.mark.asyncio
async def test_iter_due_returns_empty_when_query_fails() -> None:
    conn = AsyncMock()
    conn.fetch.side_effect = Exception("relation 'notification_prefs' does not exist")
    assert await _iter_due(conn) == []


@pytest.mark.asyncio
async def test_log_sent_tolerates_insert_failure() -> None:
    conn = AsyncMock()
    conn.execute.side_effect = Exception("notification_log missing")

    # "should not raise" was the whole test, and a test whose only assertion is
    # its own survival cannot tell "swallowed the error" from "never ran": delete
    # the INSERT entirely and it stays green. Flagged RH005 by the anti-reward-
    # hacking linter while this file was open for the sys.modules fix — the same
    # class of defect being cured elsewhere in this branch, so it gets its
    # assertion rather than a suppression.
    await _log_sent(conn, "uuid", "client-passport:1")

    assert conn.execute.await_count == 1, "the insert must have been attempted"


@pytest.mark.asyncio
async def test_run_dry_run_does_not_send(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://dummy")

    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "user_id": "uuid-a",
            "wa_phone": "628400022000",
            "ref": "client-passport:1",
            "label": "Passport expiry",
            "due_date": datetime.now(timezone.utc) + timedelta(days=5),
        },
    ]
    with patch(
        "scripts.portal_deadline_watchdog.asyncpg.connect", new=AsyncMock(return_value=mock_conn)
    ):
        code = await run(dry_run=True)
    assert code == 0
    # No send path should have been taken in dry-run, so execute is only for log?
    # Actually in dry-run we don't log either — the logger.info suffices.
    mock_conn.execute.assert_not_called()


@pytest.mark.asyncio
async def test_run_sends_and_logs(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://dummy")
    monkeypatch.setenv("CLIENT_DEADLINE_WHATSAPP_ENABLED", "true")

    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [
        {
            "user_id": "uuid-a",
            "wa_phone": "628400022000",
            "ref": "client-passport:1",
            "label": "Passport expiry",
            "due_date": datetime.now(timezone.utc) + timedelta(days=5),
        },
        {
            "user_id": "uuid-b",
            "wa_phone": "628400046000",
            "ref": "client-visa:10",
            "label": "Visa expiry",
            "due_date": datetime.now(timezone.utc) + timedelta(days=2),
        },
    ]
    fake_wa = AsyncMock()
    fake_wa.send_message = AsyncMock(return_value={"id": "sent"})

    import sys
    import types

    import scripts.portal_deadline_watchdog as mod

    fake_module = types.ModuleType("backend.services.integrations.whatsapp_service")
    fake_module.whatsapp_service = fake_wa  # type: ignore[attr-defined]

    # Preload the import so `from backend.services.integrations.whatsapp_service import whatsapp_service`
    # inside run() picks our stub.
    #
    # `monkeypatch.setitem`, NOT a bare assignment. A bare assignment leaves this
    # bare ModuleType — which carries ONLY `whatsapp_service` — installed in
    # sys.modules for the REST OF THE SESSION, so any later test that patches a
    # different attribute of the real module dies with "does not have the
    # attribute". Caught 2026-08-11 on the pre-push suite: it took out
    # test_whatsapp_send_fits_limit's `patch(f"{SVC}.get_localized_stub")`, which
    # passes on its own and passes under full COLLECTION — only a full RUN, where
    # this test actually executes first, reproduces it.
    monkeypatch.setitem(
        sys.modules, "backend.services.integrations.whatsapp_service", fake_module
    )

    with patch.object(mod.asyncpg, "connect", new=AsyncMock(return_value=mock_conn)):
        code = await run(dry_run=False)
    assert code == 0
    assert fake_wa.send_message.await_count == 2
    # Two notification_log INSERTs expected
    assert mock_conn.execute.await_count == 2


_ROW = {
    "user_id": "uuid-a",
    "wa_phone": "628400022000",
    "ref": "client-passport:1",
    "label": "Passport expiry",
    "due_date": datetime.now(timezone.utc) + timedelta(days=5),
}


def _install_fake_wa(monkeypatch):
    import sys
    import types

    fake_wa = AsyncMock()
    fake_wa.send_message = AsyncMock(return_value={"id": "sent"})
    fake_module = types.ModuleType("backend.services.integrations.whatsapp_service")
    fake_module.whatsapp_service = fake_wa  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "backend.services.integrations.whatsapp_service", fake_module)
    return fake_wa


async def _run_with_rows(monkeypatch, dry_run: bool):
    import scripts.portal_deadline_watchdog as mod

    monkeypatch.setenv("DATABASE_URL", "postgresql://dummy")
    mock_conn = AsyncMock()
    mock_conn.fetch.return_value = [dict(_ROW), dict(_ROW, user_id="uuid-b", ref="client-visa:10")]
    with patch.object(mod.asyncpg, "connect", new=AsyncMock(return_value=mock_conn)):
        code = await run(dry_run=dry_run)
    return code, mock_conn


class TestDeadlineWhatsappSwitch:
    @pytest.mark.asyncio
    async def test_off_by_default_sends_nothing_and_logs_nothing_sent(self, monkeypatch) -> None:
        monkeypatch.delenv("CLIENT_DEADLINE_WHATSAPP_ENABLED", raising=False)
        fake_wa = _install_fake_wa(monkeypatch)

        code, conn = await _run_with_rows(monkeypatch, dry_run=False)

        assert code == 0
        assert fake_wa.send_message.await_count == 0
        conn.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_off_does_not_even_import_the_whatsapp_service(self, monkeypatch) -> None:
        import builtins

        monkeypatch.delenv("CLIENT_DEADLINE_WHATSAPP_ENABLED", raising=False)
        real_import = builtins.__import__
        seen: list[str] = []

        def spy(name, *args, **kwargs):
            seen.append(name)
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", spy)
        code, _ = await _run_with_rows(monkeypatch, dry_run=False)

        assert code == 0
        assert not any("whatsapp_service" in n for n in seen)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("value", ["", "1", "yes", "on", "enabled", "truee", "false", " "])
    async def test_values_that_are_not_true_stay_off(self, monkeypatch, value) -> None:
        monkeypatch.setenv("CLIENT_DEADLINE_WHATSAPP_ENABLED", value)
        fake_wa = _install_fake_wa(monkeypatch)

        code, conn = await _run_with_rows(monkeypatch, dry_run=False)

        assert code == 0
        assert fake_wa.send_message.await_count == 0
        conn.execute.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("value", ["true", "TRUE", " True "])
    async def test_on_sends_and_logs_as_before(self, monkeypatch, value) -> None:
        monkeypatch.setenv("CLIENT_DEADLINE_WHATSAPP_ENABLED", value)
        fake_wa = _install_fake_wa(monkeypatch)

        code, conn = await _run_with_rows(monkeypatch, dry_run=False)

        assert code == 0
        assert fake_wa.send_message.await_count == 2
        assert conn.execute.await_count == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize("value", [None, "true"])
    async def test_dry_run_is_the_same_with_the_switch_on_or_off(self, monkeypatch, value) -> None:
        if value is None:
            monkeypatch.delenv("CLIENT_DEADLINE_WHATSAPP_ENABLED", raising=False)
        else:
            monkeypatch.setenv("CLIENT_DEADLINE_WHATSAPP_ENABLED", value)
        fake_wa = _install_fake_wa(monkeypatch)

        code, conn = await _run_with_rows(monkeypatch, dry_run=True)

        assert code == 0
        assert fake_wa.send_message.await_count == 0
        conn.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_held_line_carries_the_count_and_no_personal_data(
        self, monkeypatch, caplog
    ) -> None:
        import logging

        monkeypatch.delenv("CLIENT_DEADLINE_WHATSAPP_ENABLED", raising=False)
        _install_fake_wa(monkeypatch)

        with caplog.at_level(logging.INFO, logger="portal_deadline_watchdog"):
            await _run_with_rows(monkeypatch, dry_run=False)

        held = [r.getMessage() for r in caplog.records if "held back" in r.getMessage()]
        assert len(held) == 1
        assert "2" in held[0], "the line carries the number of candidates"
        for private in ("uuid-a", "uuid-b", "628400022000", "client-passport:1", "client-visa:10", "Passport"):
            assert private not in held[0]

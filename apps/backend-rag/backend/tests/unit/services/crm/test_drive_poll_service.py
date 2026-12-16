"""Tests for Drive Changes Polling Service."""

import importlib
import time
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.crm.drive_poll_service import (
    DriveCircuitBreaker,
    _infer_document_type,
    _send_telegram_alert,
    poll_drive_changes,
)


@pytest.fixture(autouse=True)
def _configured_root_parents(monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "gdrive_individuals_folder_id", "individuals")
    monkeypatch.setattr(settings, "gdrive_companies_folder_id", "companies")


class _Tx:
    async def __aenter__(self) -> "_Tx":
        return self

    async def __aexit__(self, *_args: Any) -> bool:
        return False


def _configure_current_ownership(conn, drive):
    """Supply current DB owners and physical metadata for existing poll flow tests."""
    subfolders, clients, companies = list(conn.fetch.side_effect)
    if subfolders and not clients:
        clients = [{"id": 42, "google_drive_folder_id": "client-root-folder"}]
    clients = [{"deleted_at": None, "client_type": "individual", **c} for c in clients]

    async def fetch(sql, *_args):
        if "FROM client_drive_subfolders" in sql:
            return subfolders
        if "FROM clients" in sql:
            return clients
        if "FROM companies" in sql:
            return companies
        raise AssertionError(sql)

    original_values = iter(conn.fetchval.side_effect or [])

    async def fetchval(sql, *_args):
        if "EXISTS" in sql:
            return False
        if "FROM system_settings" in sql:
            return None
        return next(original_values)

    conn.fetch.side_effect = fetch
    conn.fetchval.side_effect = fetchval
    metadata = {"drive-file-1": {"size": "0"}}
    for c in clients:
        metadata[c["google_drive_folder_id"]] = {
            "id": c["google_drive_folder_id"],
            "mimeType": "application/vnd.google-apps.folder",
            "trashed": False,
            "parents": ["individuals"],
        }
    for sf in subfolders:
        metadata[sf["subfolder_id"]] = {
            "id": sf["subfolder_id"],
            "name": sf["subfolder_name"],
            "mimeType": "application/vnd.google-apps.folder",
            "trashed": False,
            "parents": ["client-root-folder"],
        }
    drive._parent_folder_for_client_type = MagicMock(return_value="individuals")
    drive.get_file_metadata = AsyncMock(side_effect=lambda fid: metadata[fid])


# ── DriveCircuitBreaker tests ────────────────────────────────────


class TestDriveCircuitBreaker:
    """Tests for DriveCircuitBreaker dataclass."""

    def test_initial_state_is_closed(self) -> None:
        cb = DriveCircuitBreaker()
        assert cb.state == "closed"
        assert cb._failures == 0

    def test_record_success_resets(self) -> None:
        cb = DriveCircuitBreaker()
        cb._failures = 2
        cb._state = "half-open"
        cb.record_success()
        assert cb._failures == 0
        assert cb._state == "closed"

    def test_record_failure_increments(self) -> None:
        cb = DriveCircuitBreaker()
        cb.record_failure()
        assert cb._failures == 1
        assert cb._state == "closed"

    def test_opens_after_threshold(self) -> None:
        cb = DriveCircuitBreaker(failure_threshold=3)
        cb.record_failure()
        cb.record_failure()
        assert cb._state == "closed"
        cb.record_failure()
        assert cb._state == "open"

    def test_state_transitions_to_half_open(self) -> None:
        cb = DriveCircuitBreaker(failure_threshold=2, recovery_timeout=0)
        cb.record_failure()
        cb.record_failure()
        assert cb._state == "open"
        # Recovery timeout is 0, so it should transition
        time.sleep(0.01)
        assert cb.state == "half-open"

    def test_state_remains_open_before_timeout(self) -> None:
        cb = DriveCircuitBreaker(failure_threshold=2, recovery_timeout=9999)
        cb.record_failure()
        cb.record_failure()
        assert cb.state == "open"

    @pytest.mark.asyncio
    async def test_call_closed_success(self) -> None:
        cb = DriveCircuitBreaker()
        result_value: dict[str, Any] = {"status": "ok", "processed": 5}
        fn = AsyncMock(return_value=result_value)
        result = await cb.call(fn)
        assert result == result_value
        fn.assert_called_once()

    @pytest.mark.asyncio
    async def test_call_open_returns_none(self) -> None:
        cb = DriveCircuitBreaker(failure_threshold=1)
        cb.record_failure()  # Opens the circuit
        fn = AsyncMock()
        result = await cb.call(fn)
        assert result is None
        fn.assert_not_called()

    @pytest.mark.asyncio
    async def test_call_failure_opens_circuit(self) -> None:
        cb = DriveCircuitBreaker(failure_threshold=1)
        fn = AsyncMock(side_effect=RuntimeError("fail"))
        on_open = MagicMock()

        with pytest.raises(RuntimeError, match="fail"):
            await cb.call(fn, on_open=on_open)

        assert cb._state == "open"
        on_open.assert_called_once()

    @pytest.mark.asyncio
    async def test_call_half_open_success_closes(self) -> None:
        cb = DriveCircuitBreaker(failure_threshold=1, recovery_timeout=0)
        cb.record_failure()
        assert cb._state == "open"
        time.sleep(0.01)
        # Now half-open
        fn = AsyncMock(return_value={"ok": True})
        result = await cb.call(fn)
        assert result == {"ok": True}
        assert cb._state == "closed"

    @pytest.mark.asyncio
    async def test_call_failure_without_on_open(self) -> None:
        cb = DriveCircuitBreaker(failure_threshold=1)
        fn = AsyncMock(side_effect=RuntimeError("fail"))

        with pytest.raises(RuntimeError):
            await cb.call(fn, on_open=None)


# ── _send_telegram_alert tests ───────────────────────────────────


class TestSendTelegramAlert:
    """Tests for _send_telegram_alert function."""

    def test_no_bot_token(self) -> None:
        with patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": ""}, clear=False):
            with patch(
                "backend.services.crm.drive_poll_service.urllib.request.urlopen"
            ) as mock_urlopen:
                with patch("backend.services.crm.drive_poll_service.logger") as mock_logger:
                    _send_telegram_alert("test alert")

        mock_urlopen.assert_not_called()
        mock_logger.warning.assert_called_once_with(
            "TELEGRAM_BOT_TOKEN non trovato — skip alert circuit breaker"
        )

    def test_successful_send(self) -> None:
        with patch.dict(
            "os.environ",
            {"TELEGRAM_BOT_TOKEN": "test-token", "TELEGRAM_OWNER_CHAT_ID": "123"},
            clear=False,
        ):
            with patch(
                "backend.services.crm.drive_poll_service.urllib.request.urlopen"
            ) as mock_urlopen:
                mock_urlopen.return_value = MagicMock()
                _send_telegram_alert("Circuit breaker open!")
                mock_urlopen.assert_called_once()

    def test_send_failure_caught(self) -> None:
        env = {"TELEGRAM_BOT_TOKEN": "test-token", "TELEGRAM_OWNER_CHAT_ID": "990000001"}
        with patch.dict("os.environ", env, clear=False):
            with patch(
                "backend.services.crm.drive_poll_service.urllib.request.urlopen",
                side_effect=Exception("network error"),
            ):
                with patch("backend.services.crm.drive_poll_service.logger") as mock_logger:
                    _send_telegram_alert("test")

        mock_logger.exception.assert_called_once_with("Telegram alert fallito con errore inatteso")


# ── _infer_document_type tests ───────────────────────────────────


class TestInferDocumentType:
    """Tests for _infer_document_type function."""

    def test_passport(self) -> None:
        assert _infer_document_type("John_Passport.pdf", "00_Profile") == "passport"

    def test_paspor(self) -> None:
        assert _infer_document_type("paspor_scan.jpg", "00_Profile") == "passport"

    def test_kitas(self) -> None:
        assert _infer_document_type("KITAS_2026.pdf", "01_Immigration") == "kitas"

    def test_kitap(self) -> None:
        assert _infer_document_type("KITAP_permanent.pdf", "01_Immigration") == "kitap"
        assert _infer_document_type("ITAP_renewed.pdf", "01_Immigration") == "kitap"

    def test_visa(self) -> None:
        assert _infer_document_type("visa_approval.pdf", "01_Immigration") == "visa"

    def test_evisa(self) -> None:
        assert _infer_document_type("e-visa_confirmation.pdf", "01_Immigration") == "visa"

    def test_voa(self) -> None:
        assert _infer_document_type("VOA_entry.pdf", "01_Immigration") == "visa"
        assert _infer_document_type("VOA_receipt.pdf", "01_Immigration") == "other"

    def test_imk(self) -> None:
        assert _infer_document_type("IMK_notification.pdf", "01_Immigration") == "imk"

    def test_reentry(self) -> None:
        assert _infer_document_type("reentry_permit.pdf", "01_Immigration") == "imk"

    def test_itk(self) -> None:
        assert _infer_document_type("ITK_work_permit.pdf", "01_Immigration") == "itk"

    def test_akta(self) -> None:
        assert _infer_document_type("AKTA_pendirian.pdf", "02_Company") == "akta"

    def test_nib(self) -> None:
        assert _infer_document_type("NIB_certificate.pdf", "02_Company") == "nib"

    def test_oss(self) -> None:
        assert _infer_document_type("OSS_license.pdf", "02_Company") == "nib"

    def test_npwp(self) -> None:
        assert _infer_document_type("NPWP_company.pdf", "02_Company") == "npwp"

    def test_spt(self) -> None:
        assert _infer_document_type("SPT_tahunan.pdf", "03_Tax") == "spt"

    def test_lkpm(self) -> None:
        assert _infer_document_type("LKPM_report.pdf", "03_Tax") == "lkpm"

    def test_profile_perseroan(self) -> None:
        assert (
            _infer_document_type("Profile Perseroan PT ABC.pdf", "02_Company")
            == "profile_perseroan"
        )

    def test_company_profile(self) -> None:
        assert _infer_document_type("Company Profile.pdf", "02_Company") == "profile_perseroan"

    def test_fallback_by_folder_profile(self) -> None:
        assert _infer_document_type("random_file.pdf", "00_Profile") == "profile_document"

    def test_fallback_by_folder_immigration(self) -> None:
        assert _infer_document_type("random.pdf", "01_Immigration") == "immigration_document"

    def test_fallback_by_folder_company(self) -> None:
        assert _infer_document_type("random.pdf", "02_Company") == "company_document"

    def test_fallback_by_folder_tax(self) -> None:
        assert _infer_document_type("random.pdf", "03_Tax") == "tax_document"

    def test_fallback_by_folder_family(self) -> None:
        assert _infer_document_type("random.pdf", "04_Family") == "family_document"

    def test_fallback_by_folder_misc(self) -> None:
        assert _infer_document_type("random.pdf", "99_Misc") == "misc_document"

    def test_fallback_nested_akta(self) -> None:
        assert _infer_document_type("random.pdf", "AKTA") == "akta"

    def test_fallback_nested_nib(self) -> None:
        assert _infer_document_type("random.pdf", "NIB") == "nib"

    def test_fallback_unknown(self) -> None:
        assert _infer_document_type("random.pdf", "unknown_folder") == "other"

    def test_b211_visa(self) -> None:
        assert _infer_document_type("b211_approval.pdf", "01_Immigration") == "visa"

    def test_berusaha(self) -> None:
        assert _infer_document_type("izin_berusaha.pdf", "02_Company") == "nib"

    def test_itas(self) -> None:
        assert _infer_document_type("ITAS_permit.pdf", "01_Immigration") == "kitas"


# ── poll_drive_changes tests ─────────────────────────────────────


class TestPollDriveChanges:
    """Tests for poll_drive_changes function."""

    @pytest.mark.asyncio
    async def test_circuit_open_returns_status(self) -> None:
        with patch("backend.services.crm.drive_poll_service._drive_circuit_breaker") as mock_cb:
            mock_cb.call = AsyncMock(return_value=None)
            result = await poll_drive_changes()
            assert result["status"] == "circuit_open"
            assert result["processed"] == 0

    @pytest.mark.asyncio
    async def test_exception_returns_error(self) -> None:
        with patch("backend.services.crm.drive_poll_service._drive_circuit_breaker") as mock_cb:
            mock_cb.call = AsyncMock(side_effect=RuntimeError("boom"))
            mock_cb.failure_threshold = 3
            mock_cb.recovery_timeout = 300
            result = await poll_drive_changes()
            assert result["status"] == "error"
            assert "boom" in result["error"]

    @pytest.mark.asyncio
    async def test_success_returns_result(self) -> None:
        expected: dict[str, Any] = {"status": "ok", "processed": 3, "changes": 5, "skipped": 2}
        with patch("backend.services.crm.drive_poll_service._drive_circuit_breaker") as mock_cb:
            mock_cb.call = AsyncMock(return_value=expected)
            result = await poll_drive_changes()
            assert result == expected

    @pytest.mark.asyncio
    async def test_do_poll_dispatches_ocr_with_db_pool_and_document_type(self) -> None:
        from backend.services.crm.drive_poll_service import _do_poll_drive_changes

        class FakeAcquire:
            def __init__(self, conn: Any) -> None:
                self.conn = conn

            async def __aenter__(self) -> Any:
                return self.conn

            async def __aexit__(self, *_args: Any) -> bool:
                return False

        class FakePool:
            def __init__(self, conn: Any) -> None:
                self.conn = conn

            def acquire(self) -> FakeAcquire:
                return FakeAcquire(self.conn)

            async def close(self) -> None:
                return None

        conn = AsyncMock()
        conn.transaction = MagicMock(return_value=_Tx())
        conn.fetchrow.side_effect = [
            {"value": "start-token"},
        ]
        conn.fetch.side_effect = [
            [
                {
                    "client_id": 42,
                    "subfolder_name": "01_Immigration",
                    "subfolder_id": "folder-immigration",
                }
            ],
            [],
            [],
        ]
        conn.fetchval.side_effect = [
            None,  # existing document by file_id
            None,  # in-lock recheck by file_id
            99,  # inserted documents.id
        ]

        fake_pool = FakePool(conn)

        drive_service = AsyncMock()
        drive_service.list_changes_since.return_value = {
            "changes": [
                {
                    "file": {
                        "id": "drive-file-1",
                        "name": "passport.pdf",
                        "mimeType": "application/pdf",
                        "parents": ["folder-immigration"],
                    },
                    "removed": False,
                },
            ],
            "new_page_token": "next-token",
            "more_pages": True,
            "pages_fetched": 1,
        }
        drive_service.get_file_metadata.return_value = {"size": "0"}

        ocr_dispatch = AsyncMock(return_value={"dispatched": True})
        guardian_enqueue = AsyncMock(
            return_value={
                "client_id": 42,
                "queue_id": 7001,
                "action": "inserted",
                "priority": 50,
            }
        )

        _configure_current_ownership(conn, drive_service)

        with (
            patch(
                "backend.services.crm.drive_poll_service.asyncpg.create_pool",
                new=AsyncMock(return_value=fake_pool),
            ),
            patch(
                "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
                return_value=drive_service,
            ),
            patch("backend.app.routers.crm_enhanced._dispatch_ocr_by_folder", new=ocr_dispatch),
            patch(
                "backend.services.crm.drive_poll_service.enqueue_client",
                new=guardian_enqueue,
            ),
            patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/db"}, clear=False),
        ):
            result = await _do_poll_drive_changes(acquire_advisory_lock=False)

        assert result["status"] == "partial"
        assert result["processed"] == 1
        assert result["more_pages"] is True
        assert result["pages_fetched"] == 1
        assert result["ocr_dispatched"] == 1
        assert result["guardian_queue"]["inserted"] == 1
        drive_service.list_changes_since.assert_awaited_once_with(
            "start-token",
            max_pages=1,
            page_size=10,
        )
        guardian_enqueue.assert_awaited_once()
        ocr_dispatch.assert_awaited_once_with(
            db_pool=fake_pool,
            client_id=42,
            file_id="drive-file-1",
            folder_name="01_Immigration",
            filename="passport.pdf",
            doc_id=99,
            document_type="passport",
        )

    @pytest.mark.asyncio
    async def test_do_poll_enqueues_guardian_for_client_root_file(self) -> None:
        from backend.services.crm.drive_poll_service import _do_poll_drive_changes

        class FakeAcquire:
            def __init__(self, conn: Any) -> None:
                self.conn = conn

            async def __aenter__(self) -> Any:
                return self.conn

            async def __aexit__(self, *_args: Any) -> bool:
                return False

        class FakePool:
            def __init__(self, conn: Any) -> None:
                self.conn = conn

            def acquire(self) -> FakeAcquire:
                return FakeAcquire(self.conn)

            async def close(self) -> None:
                return None

        conn = AsyncMock()
        conn.fetchrow.return_value = {"value": "start-token"}
        conn.fetch.side_effect = [
            [],
            [{"id": 42, "google_drive_folder_id": "client-root-folder"}],
            [],
        ]

        fake_pool = FakePool(conn)
        drive_service = AsyncMock()
        drive_service.list_changes_since.return_value = {
            "changes": [
                {
                    "file": {
                        "id": "drive-file-root",
                        "name": "root-file.pdf",
                        "mimeType": "application/pdf",
                        "parents": ["client-root-folder"],
                    },
                    "removed": False,
                },
            ],
            "new_page_token": "next-token",
        }
        guardian_enqueue = AsyncMock(
            return_value={
                "client_id": 42,
                "queue_id": 7002,
                "action": "inserted",
                "priority": 50,
            }
        )

        _configure_current_ownership(conn, drive_service)

        with (
            patch(
                "backend.services.crm.drive_poll_service.asyncpg.create_pool",
                new=AsyncMock(return_value=fake_pool),
            ),
            patch(
                "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
                return_value=drive_service,
            ),
            patch(
                "backend.services.crm.drive_poll_service.enqueue_client",
                new=guardian_enqueue,
            ),
            patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/db"}, clear=False),
        ):
            result = await _do_poll_drive_changes(acquire_advisory_lock=False)

        assert result["processed"] == 0
        assert result["skipped"] == 1
        assert result["guardian_queue"]["inserted"] == 1
        guardian_enqueue.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_do_poll_cascades_guardian_for_company_folder_file(self) -> None:
        from backend.services.crm.drive_poll_service import _do_poll_drive_changes

        class FakeAcquire:
            def __init__(self, conn: Any) -> None:
                self.conn = conn

            async def __aenter__(self) -> Any:
                return self.conn

            async def __aexit__(self, *_args: Any) -> bool:
                return False

        class FakePool:
            def __init__(self, conn: Any) -> None:
                self.conn = conn

            def acquire(self) -> FakeAcquire:
                return FakeAcquire(self.conn)

            async def close(self) -> None:
                return None

        conn = AsyncMock()
        conn.fetchrow.return_value = {"value": "start-token"}
        conn.fetch.side_effect = [
            [],
            [],
            [
                {
                    "id": 9,
                    "company_name": "PT Sample",
                    "google_drive_folder_id": "company-root-folder",
                    "tax_dept_folder_id": None,
                }
            ],
        ]

        fake_pool = FakePool(conn)
        drive_service = AsyncMock()
        drive_service.list_changes_since.return_value = {
            "changes": [
                {
                    "file": {
                        "id": "company-file",
                        "name": "akta.pdf",
                        "mimeType": "application/pdf",
                        "parents": ["company-root-folder"],
                    },
                    "removed": False,
                },
            ],
            "new_page_token": "next-token",
        }
        guardian_cascade = AsyncMock(
            return_value=[
                {
                    "client_id": 42,
                    "queue_id": 7003,
                    "action": "inserted",
                    "priority": 50,
                },
                {
                    "client_id": 43,
                    "queue_id": 7004,
                    "action": "already_pending",
                    "priority": 50,
                },
            ]
        )

        _configure_current_ownership(conn, drive_service)

        with (
            patch(
                "backend.services.crm.drive_poll_service.asyncpg.create_pool",
                new=AsyncMock(return_value=fake_pool),
            ),
            patch(
                "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
                return_value=drive_service,
            ),
            patch(
                "backend.services.crm.drive_poll_service.enqueue_clients_for_company_folder",
                new=guardian_cascade,
            ),
            patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/db"}, clear=False),
        ):
            result = await _do_poll_drive_changes(acquire_advisory_lock=False)

        assert result["processed"] == 0
        assert result["skipped"] == 1
        assert result["guardian_queue"]["inserted"] == 1
        assert result["guardian_queue"]["already_pending"] == 1
        guardian_cascade.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_do_poll_can_skip_inline_ocr(self) -> None:
        from backend.services.crm.drive_poll_service import _do_poll_drive_changes

        class FakeAcquire:
            def __init__(self, conn: Any) -> None:
                self.conn = conn

            async def __aenter__(self) -> Any:
                return self.conn

            async def __aexit__(self, *_args: Any) -> bool:
                return False

        class FakePool:
            def __init__(self, conn: Any) -> None:
                self.conn = conn

            def acquire(self) -> FakeAcquire:
                return FakeAcquire(self.conn)

            async def close(self) -> None:
                return None

        conn = AsyncMock()
        conn.transaction = MagicMock(return_value=_Tx())
        conn.fetchrow.return_value = {"value": "start-token"}
        conn.fetch.side_effect = [
            [
                {
                    "client_id": 42,
                    "subfolder_name": "01_Immigration",
                    "subfolder_id": "folder-immigration",
                }
            ],
            [],
            [],
        ]
        conn.fetchval.side_effect = [
            None,  # existing document by file_id
            None,  # in-lock recheck by file_id
            99,  # inserted documents.id
        ]

        fake_pool = FakePool(conn)
        drive_service = AsyncMock()
        drive_service.list_changes_since.return_value = {
            "changes": [
                {
                    "file": {
                        "id": "drive-file-1",
                        "name": "passport.pdf",
                        "mimeType": "application/pdf",
                        "parents": ["folder-immigration"],
                    },
                    "removed": False,
                },
            ],
            "new_page_token": "next-token",
        }
        drive_service.get_file_metadata.return_value = {"size": "0"}
        guardian_enqueue = AsyncMock(
            return_value={
                "client_id": 42,
                "queue_id": 7001,
                "action": "inserted",
                "priority": 50,
            }
        )

        _configure_current_ownership(conn, drive_service)

        with (
            patch(
                "backend.services.crm.drive_poll_service.asyncpg.create_pool",
                new=AsyncMock(return_value=fake_pool),
            ),
            patch(
                "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
                return_value=drive_service,
            ),
            patch("backend.app.routers.crm_enhanced._dispatch_ocr_by_folder") as ocr_dispatch,
            patch(
                "backend.services.crm.drive_poll_service.enqueue_client",
                new=guardian_enqueue,
            ),
            patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/db"}, clear=False),
        ):
            result = await _do_poll_drive_changes(
                inline_ocr=False,
                acquire_advisory_lock=False,
            )

        assert result["processed"] == 1
        assert result["inline_ocr"] is False
        assert result["ocr_dispatched"] == 0
        guardian_enqueue.assert_awaited_once()
        ocr_dispatch.assert_not_called()

    @pytest.mark.asyncio
    async def test_do_poll_returns_already_running_when_lock_is_held(self) -> None:
        from backend.services.crm.drive_poll_service import _do_poll_drive_changes

        class FakePool:
            def __init__(self, conn: Any) -> None:
                self.conn = conn
                self.released = False
                self.closed = False

            async def acquire(self) -> Any:
                return self.conn

            async def release(self, conn: Any) -> None:
                assert conn is self.conn
                self.released = True

            async def close(self) -> None:
                self.closed = True

        lock_conn = AsyncMock()
        lock_conn.fetchval.return_value = False
        fake_pool = FakePool(lock_conn)

        with (
            patch(
                "backend.services.crm.drive_poll_service.asyncpg.create_pool",
                new=AsyncMock(return_value=fake_pool),
            ),
            patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/db"}, clear=False),
        ):
            result = await _do_poll_drive_changes(inline_ocr=False)

        assert result["status"] == "already_running"
        assert result["processed"] == 0
        assert result["inline_ocr"] is False
        lock_conn.execute.assert_not_awaited()
        assert fake_pool.released is True
        assert fake_pool.closed is True


# ── Nested folder tests ──────────────────────────────────────────


class TestInferDocumentTypeFolderMap:
    """Test that folder-based fallback covers all mapped folders."""

    def test_spt_company_folder(self) -> None:
        assert _infer_document_type("file.pdf", "spt company") == "spt_company"

    def test_spt_personal_folder(self) -> None:
        assert _infer_document_type("file.pdf", "spt personal") == "spt_personal"

    def test_lkpm_reports_folder(self) -> None:
        assert _infer_document_type("file.pdf", "lkpm reports") == "lkpm"

    def test_npwp_personal_folder(self) -> None:
        assert _infer_document_type("file.pdf", "npwp personal") == "npwp_personal"

    def test_profile_perseroan_folder(self) -> None:
        assert _infer_document_type("file.pdf", "profile perseroan") == "profile_perseroan"


@pytest.fixture(autouse=True)
def historical_transport_contract_under_mocks(monkeypatch):
    """Exercise the retained legacy contract only with explicit mock policy.

    Production stays retired; default-off acceptance lives in core retirement tests.
    """
    module = importlib.import_module("backend.services.crm.drive_poll_service")
    monkeypatch.setattr(module, "telegram_is_retired", lambda: False)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario", ["missing-root", "transient-root", "legacy-conflict", "same-owner"]
)
async def test_poll_cursor_and_legacy_owner_boundaries(scenario):
    from googleapiclient.errors import HttpError
    from httplib2 import Response

    from backend.services.crm.drive_poll_service import _do_poll_drive_changes

    conn = AsyncMock()
    conn.transaction = MagicMock(return_value=_Tx())
    conn.fetchrow.return_value = {"value": "start-token"}
    clients = [{"id": 42, "google_drive_folder_id": "client-root-folder"}]
    if scenario == "legacy-conflict":
        clients.append(
            {
                "id": 43,
                "google_drive_folder_id": None,
                "drive_folder_id": "client-root-folder",
                "deleted_at": "archived",
            }
        )
    if scenario == "same-owner":
        clients[0]["drive_folder_id"] = "client-root-folder"
    conn.fetch.side_effect = [
        [{"client_id": 42, "subfolder_name": "01_Profile", "subfolder_id": "profile"}],
        clients,
        [],
    ]
    conn.fetchval.side_effect = [None, None, 99]
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    pool.close = AsyncMock()
    drive = AsyncMock()
    drive.list_changes_since.return_value = {
        "changes": [
            {
                "file": {
                    "id": "drive-file-1",
                    "name": "scan.pdf",
                    "mimeType": "application/pdf",
                    "parents": ["profile"],
                }
            }
        ],
        "new_page_token": "next-token",
    }
    _configure_current_ownership(conn, drive)
    original_metadata = drive.get_file_metadata.side_effect
    error = HttpError(
        Response({"status": "503" if scenario == "transient-root" else "404"}),
        b'{"error":{"message":"synthetic"}}',
    )

    def metadata_or_error(fid):
        if fid == "client-root-folder" and scenario in ("missing-root", "transient-root"):
            raise error
        return original_metadata(fid)

    drive.get_file_metadata.side_effect = metadata_or_error
    with (
        patch(
            "backend.services.crm.drive_poll_service.asyncpg.create_pool",
            AsyncMock(return_value=pool),
        ),
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            return_value=drive,
        ),
        patch("backend.services.crm.drive_poll_service._enqueue_guardian_client", AsyncMock()),
        patch("backend.services.crm.drive_poll_service.invalidate_crm_stats", AsyncMock()),
        patch.dict("os.environ", {"DATABASE_URL": "postgresql://test/ownership"}),
    ):
        if scenario == "transient-root":
            with pytest.raises(HttpError) as caught:
                await _do_poll_drive_changes(inline_ocr=False, acquire_advisory_lock=False)
            assert caught.value is error
        else:
            result = await _do_poll_drive_changes(inline_ocr=False, acquire_advisory_lock=False)
            assert result["processed"] == (1 if scenario == "same-owner" else 0)
    cursor_writes = [
        c for c in conn.execute.call_args_list if "UPDATE system_settings" in c.args[0]
    ]
    assert len(cursor_writes) == (0 if scenario == "transient-root" else 1)
    document_inserts = [
        c for c in conn.fetchval.call_args_list if "INSERT INTO documents" in c.args[0]
    ]
    assert len(document_inserts) == (1 if scenario == "same-owner" else 0)
    owner_reads = [c.args[0] for c in conn.fetch.call_args_list if "FROM clients" in c.args[0]]
    assert owner_reads and all(
        "google_drive_folder_id, drive_folder_id" in sql for sql in owner_reads
    )
    pool.close.assert_awaited_once()

"""
Unit tests for error_handlers
Target: >95% coverage
"""

import sys
from pathlib import Path

import asyncpg
import pytest
from fastapi import HTTPException

backend_path = Path(__file__).parent.parent.parent.parent.parent / "backend"
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

from backend.app.utils.error_handlers import handle_database_error


class TestHandleDatabaseError:
    """Tests for handle_database_error function"""

    def test_handle_unique_violation_error(self):
        """Test handling UniqueViolationError"""
        error = asyncpg.UniqueViolationError("duplicate key value")
        result = handle_database_error(error)

        assert isinstance(result, HTTPException)
        assert result.status_code == 400
        assert "already exists" in result.detail.lower()

    def test_handle_foreign_key_violation_error(self):
        """Test handling ForeignKeyViolationError"""
        error = asyncpg.ForeignKeyViolationError("foreign key violation")
        result = handle_database_error(error)

        assert isinstance(result, HTTPException)
        assert result.status_code == 400
        assert "does not exist" in result.detail.lower()

    def test_handle_check_violation_error(self):
        """Test handling CheckViolationError"""
        error = asyncpg.CheckViolationError("check constraint violation")
        result = handle_database_error(error)

        assert isinstance(result, HTTPException)
        assert result.status_code == 400
        assert "invalid data" in result.detail.lower()

    def test_handle_generic_postgres_error(self):
        """Test handling generic PostgresError"""
        error = asyncpg.PostgresError("generic database error")
        result = handle_database_error(error)

        assert isinstance(result, HTTPException)
        assert result.status_code == 503
        assert "temporarily unavailable" in result.detail.lower()

    def test_handle_other_postgres_error_types(self):
        """Test handling other PostgresError types"""

        # Test with a different PostgresError subclass
        class CustomPostgresError(asyncpg.PostgresError):
            pass

        error = CustomPostgresError("custom error")
        result = handle_database_error(error)

        assert isinstance(result, HTTPException)
        assert result.status_code == 503

    def test_handle_generic_exception(self):
        """Test handling generic Exception"""
        error = ValueError("generic error")
        result = handle_database_error(error)

        assert isinstance(result, HTTPException)
        assert result.status_code == 500
        assert "internal server error" in result.detail.lower()

    def test_handle_none_error(self):
        """Test handling None (edge case)"""
        result = handle_database_error(None)

        assert isinstance(result, HTTPException)
        assert result.status_code == 500

    def test_handle_keyboard_interrupt(self):
        """Test handling KeyboardInterrupt"""
        error = KeyboardInterrupt()
        result = handle_database_error(error)

        assert isinstance(result, HTTPException)
        assert result.status_code == 500

    def test_handle_connection_error(self):
        """Test handling connection-related PostgresError"""
        error = asyncpg.PostgresError("connection failed")
        result = handle_database_error(error)

        assert isinstance(result, HTTPException)
        assert result.status_code == 503


ROW_TEXT = "invented row text"


def raised(error: Exception) -> Exception:
    """The error as a route hands it over: raised, with its frames."""
    try:
        raise error
    except Exception as exc:
        return exc


class TestWhatTheCallerIsTold:
    """A wrong value fails again, a lost connection does not, a defect sends an alert."""

    @pytest.mark.parametrize(
        "error_type",
        [
            asyncpg.DataError,  # also what the driver raises for an argument it cannot encode
            asyncpg.NumericValueOutOfRangeError,
            asyncpg.StringDataRightTruncationError,
            asyncpg.CharacterNotInRepertoireError,
            asyncpg.NotNullViolationError,
            asyncpg.ExclusionViolationError,
        ],
    )
    def test_a_refused_value_is_400_and_never_try_again(self, error_type, caplog):
        result = handle_database_error(raised(error_type(ROW_TEXT)))

        assert (result.status_code, result.detail) == (400, "Invalid data provided")
        assert not result.headers
        assert [r.levelname for r in caplog.records] == ["WARNING"]
        assert "in raised" in caplog.text
        assert ROW_TEXT not in caplog.text

    @pytest.mark.parametrize(
        "error_type",
        [
            asyncpg.ConnectionDoesNotExistError,
            asyncpg.AdminShutdownError,
            asyncpg.CannotConnectNowError,
            asyncpg.QueryCanceledError,
            asyncpg.TooManyConnectionsError,
            asyncpg.DiskFullError,
            asyncpg.DeadlockDetectedError,
            asyncpg.SerializationError,
            asyncpg.LockNotAvailableError,
            asyncpg.ReadOnlySQLTransactionError,
            asyncpg.PostgresIOError,
        ],
    )
    def test_what_passes_by_itself_is_503(self, error_type, caplog):
        result = handle_database_error(raised(error_type(ROW_TEXT)))

        assert result.status_code == 503
        assert error_type.__name__ in caplog.text
        assert ROW_TEXT not in caplog.text

    @pytest.mark.parametrize(
        "text",
        [
            "connection is closed",
            "cannot perform operation: connection is closed",
            "cannot call Transaction.start(): the underlying connection is closed",
            "pool is closed",
            "pool is closing",
        ],
    )
    def test_a_lost_connection_is_503_with_a_wait(self, text):
        result = handle_database_error(raised(asyncpg.InterfaceError(text)))

        assert (result.status_code, result.headers) == (503, {"Retry-After": "3"})

    @pytest.mark.parametrize(
        "text",
        [
            "cannot call Connection.fetch(): connection has been released back to the pool",
            "cannot call Transaction.start(): "
            "the underlying connection has been released back to the pool",
        ],
    )
    def test_a_connection_the_pool_took_back_is_503_and_an_error_line(self, text, caplog):
        # Lost between two queries, or used after its release: the driver says the same.
        result = handle_database_error(raised(asyncpg.InterfaceError(text)))

        assert (result.status_code, result.headers) == (503, {"Retry-After": "3"})
        assert [r.levelname for r in caplog.records] == ["ERROR"]
        assert "InterfaceError" in caplog.text and "in raised" in caplog.text

    @pytest.mark.parametrize(
        "error",
        [
            asyncpg.UndefinedColumnError(ROW_TEXT),
            asyncpg.PostgresSyntaxError(ROW_TEXT),
            asyncpg.InsufficientPrivilegeError(ROW_TEXT),
            asyncpg.InFailedSQLTransactionError(ROW_TEXT),
            asyncpg.RaiseError(ROW_TEXT),
            asyncpg.InterfaceError("cannot perform operation: another operation is in progress"),
            asyncpg.InterfaceError("the server expects 1 argument for this query, 0 were passed"),
            asyncpg.InterfaceError(
                "cannot call PreparedStmt.fetch(): the prepared statement is closed"
            ),
            asyncpg.ObjectInUseError(ROW_TEXT),
            KeyError(ROW_TEXT),
        ],
    )
    def test_a_defect_is_500_and_leaves_its_place(self, error, caplog):
        result = handle_database_error(raised(error))

        assert (result.status_code, result.detail) == (500, "Internal server error")
        assert not result.headers
        assert [r.levelname for r in caplog.records] == ["ERROR"]
        assert type(error).__name__ in caplog.text
        assert "in raised" in caplog.text
        assert ROW_TEXT not in caplog.text

    def test_two_defects_stay_two_issues_in_sentry(self, caplog):
        # Sentry groups by the template of the record, not by the finished text.
        for error in (KeyError("MARK-1"), asyncpg.UndefinedColumnError("MARK-2")):
            handle_database_error(raised(error))
        handle_database_error(asyncpg.TooManyConnectionsError("MARK-3"))
        defect, column, full = (r for r in caplog.records if r.levelname == "ERROR")
        assert defect.msg.startswith("Unexpected error: builtins.KeyError\n")
        assert "UndefinedColumnError (SQLSTATE 42703)" in column.msg
        assert "TooManyConnectionsError (SQLSTATE 53300)" in full.msg
        assert "in raised" in defect.msg and "MARK-" not in caplog.text

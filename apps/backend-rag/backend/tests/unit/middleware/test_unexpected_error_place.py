"""An unexpected error leaves its class and its place in the log, never its text (be-crm-h22g)."""

import logging
from unittest.mock import AsyncMock

import asyncpg
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from backend.app.setup.log_redaction import _sanitize
from backend.app.utils.exception_place import TRACE_FRAMES, exception_place
from backend.middleware.error_monitoring import ErrorMonitoringMiddleware

ROW_TEXT = "Key (reference)=(MARK-0000) already exists."


class _Row(BaseModel):
    age: int


def _save_row():
    raise asyncpg.UniqueViolationError(ROW_TEXT)


def _app(alerts=None) -> FastAPI:
    app = FastAPI()
    app.add_middleware(ErrorMonitoringMiddleware, alert_service=alerts)

    @app.get("/plain")
    async def plain():
        _save_row()

    @app.get("/wrapped")
    async def wrapped():
        try:
            _save_row()
        except asyncpg.PostgresError as e:
            raise RuntimeError(f"could not save: {e}") from e

    @app.post("/api/visa-oracle/evaluate")
    async def evaluate():
        _save_row()

    return app


def _error_line(caplog) -> str:
    lines = [
        r for r in caplog.records if r.getMessage().startswith("Unhandled exception in request")
    ]
    assert len(lines) == 1
    # As it is written in production: after the redaction of the log.
    record = logging.makeLogRecord(vars(lines[0]))
    _sanitize(record)
    return record.getMessage()


@pytest.mark.parametrize("path", ["/plain", "/wrapped"])
def test_the_line_names_class_and_place_and_not_the_text(caplog, path):
    with caplog.at_level(logging.ERROR):
        response = TestClient(_app()).get(path)

    assert response.status_code == 500
    line = _error_line(caplog)
    assert response.json()["request_id"] in line
    assert f"GET {path}" in line
    assert "UniqueViolationError (SQLSTATE 23505)" in line
    assert "test_unexpected_error_place.py" in line
    assert "in _save_row" in line
    assert "MARK-0000" not in caplog.text


def test_a_wrapped_error_names_both(caplog):
    with caplog.at_level(logging.ERROR):
        TestClient(_app()).get("/wrapped")

    line = _error_line(caplog)
    assert line.index("builtins.RuntimeError") < line.index("caused by ")
    assert line.index("caused by ") < line.index("UniqueViolationError")
    assert "in wrapped" in line


def test_the_alert_says_the_class_and_not_the_text():
    alerts = AsyncMock()
    TestClient(_app(alerts)).get("/plain")

    detail = alerts.send_http_error_alert.await_args.kwargs["error_detail"]
    assert detail == "asyncpg.exceptions.UniqueViolationError (SQLSTATE 23505)"


def test_two_kinds_of_error_stay_two_issues_in_sentry(caplog):
    # Sentry groups by the template of the record, not by the finished text.
    with caplog.at_level(logging.ERROR):
        for path in ("/plain", "/wrapped"):
            TestClient(_app()).get(path)

    plain, wrapped = (r for r in caplog.records if "Unhandled exception" in r.getMessage())
    assert "(GET /plain): asyncpg.exceptions.UniqueViolationError" in plain.msg
    assert "(GET /wrapped): builtins.RuntimeError" in wrapped.msg


def test_a_token_in_the_path_stays_out(caplog):
    app = _app()

    @app.get("/api/auth/verify-magic/{token}")
    async def verify(token: str):
        _save_row()

    with caplog.at_level(logging.ERROR):
        TestClient(app).get("/api/auth/verify-magic/MARK-1111")

    assert "[REDACTED]" in _error_line(caplog)
    assert "MARK-1111" not in caplog.text


def test_the_private_evaluation_keeps_its_fixed_words(caplog):
    with caplog.at_level(logging.ERROR):
        TestClient(_app()).post("/api/visa-oracle/evaluate")

    ours = [r.getMessage() for r in caplog.records if r.name.endswith("error_monitoring")]
    assert ours[0] == "Visa Oracle evaluation raised an unhandled exception"
    assert "Unhandled exception in request" not in caplog.text
    assert "MARK-0000" not in caplog.text


def test_a_deep_stack_keeps_its_innermost_frames():
    # Two functions in turn: Python folds the repeated line of a single one.
    def down(n: int):
        _save_row() if n == 0 else further(n - 1)

    def further(n: int):
        down(n)

    with pytest.raises(asyncpg.UniqueViolationError) as caught:
        down(30)

    place = exception_place(caught.value)
    assert "in _save_row" in place
    assert place.count('File "') == TRACE_FRAMES


def test_a_ring_of_causes_ends():
    first, second = ValueError("a"), KeyError("b")
    first.__cause__, second.__cause__ = second, first

    assert exception_place(first).count("caused by ") == 1


def test_the_layers_of_the_server_stay_out(caplog):
    with caplog.at_level(logging.ERROR):
        TestClient(_app()).get("/plain")

    line = _error_line(caplog)
    assert "site-packages" not in line
    assert line.count('File "') <= 3


def test_a_library_that_raises_is_named():
    with pytest.raises(ValidationError) as caught:
        _Row(age="MARK-0000")
    with pytest.raises(httpx.UnsupportedProtocol) as in_library:
        httpx.get("nowhere")

    assert "test_unexpected_error_place.py" in exception_place(caught.value)
    place = exception_place(in_library.value).split("caused by ")[0]
    assert "test_unexpected_error_place.py" in place
    assert place.count("site-packages") == 1


def test_a_group_leads_to_its_first_member():
    try:
        _save_row()
    except asyncpg.PostgresError as e:
        member = e

    place = exception_place(ExceptionGroup("MARK-2222", [member]))  # noqa: F821
    assert place.index("ExceptionGroup") < place.index("UniqueViolationError")
    assert "MARK-2222" not in place
    assert "in _save_row" in place


def test_the_servers_own_group_is_passed_over():
    # What the chain of middlewares leaves: the group is the context of its own member.
    error, first = RuntimeError("late"), ValueError("early")
    group = ExceptionGroup("unhandled errors", [error])  # noqa: F821
    error.__context__, group.__context__ = group, first

    place = exception_place(error)
    assert "ExceptionGroup" not in place
    assert place.count("caused by ") == 1
    assert place.index("RuntimeError") < place.index("ValueError")


def test_from_none_hides_the_context():
    try:
        try:
            _save_row()
        except asyncpg.PostgresError:
            raise ValueError("clean") from None
    except ValueError as e:
        assert "UniqueViolationError" not in exception_place(e)


def test_a_long_chain_stops_at_three():
    chain = [RuntimeError(), KeyError(), ValueError(), TypeError(), OSError()]
    for error, cause in zip(chain, chain[1:], strict=False):
        error.__cause__ = cause

    place = exception_place(chain[0])
    assert place.count("caused by ") == 2
    assert "ValueError" in place and "TypeError" not in place

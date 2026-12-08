"""describe_error never raises and never publishes text a caller could have planted."""

from __future__ import annotations

import httpx
import pytest

from backend.app.utils.log_safety import describe_error

_NAME = "Zorblax Quenterfield"
_PASSPORT = "Q9X7741K2"
_LEAK = f"{_NAME} {_PASSPORT}"


class _LeakyInt(int):
    def __format__(self, spec):
        return _LEAK

    def __str__(self):
        return _LEAK

    def __repr__(self):
        return _LEAK


def _with_response(status):
    class _R:
        status_code = status

    exc = RuntimeError("x")
    exc.response = _R()  # type: ignore[attr-defined]
    return exc


def _clean(out: str) -> None:
    assert "Zorblax" not in out and "Quenterfield" not in out and _PASSPORT not in out


def test_a_class_name_carrying_text_is_replaced():
    exc = type(f"Err {_NAME} {_PASSPORT}", (Exception,), {})("boom")
    out = describe_error(exc)
    _clean(out)
    assert out == "OtherError"


def test_allowlisted_classes_keep_their_name_and_a_plain_status():
    assert describe_error(ValueError("t")) == "ValueError"
    assert describe_error(httpx.ConnectError("t")) == "ConnectError"
    err = httpx.HTTPStatusError(
        "t",
        request=httpx.Request("POST", "https://x.invalid/"),
        response=httpx.Response(502, text=_LEAK),
    )
    assert describe_error(err) == "HTTPStatusError status=502"


@pytest.mark.parametrize(
    "status",
    [_LeakyInt(502), True, _LEAK, 502.0, None, 99, 600, 10**12, -5],
    ids=["int-subclass", "bool", "str", "float", "none", "low", "high", "huge", "negative"],
)
def test_a_status_that_is_not_a_plain_int_in_range_is_omitted(status):
    out = describe_error(_with_response(status))
    _clean(out)
    assert "status=" not in out
    assert out == "RuntimeError"


def test_getters_that_raise_fall_back_to_the_class():
    class _BadResponse:
        @property
        def status_code(self):
            raise RuntimeError(_LEAK)

    class _BadExc(ValueError):
        @property
        def response(self):
            raise RuntimeError(_LEAK)

    exc = ValueError("x")
    exc.response = _BadResponse()  # type: ignore[attr-defined]
    assert describe_error(exc) == "ValueError"
    assert describe_error(_BadExc("x")) == "OtherError"  # defined in a test module: not allowlisted


def test_a_metaclass_that_raises_on_module_still_answers():
    class _Meta(type):
        @property
        def __module__(cls):  # type: ignore[override]
            raise RuntimeError(_LEAK)

    exc = _Meta("E", (Exception,), {})("x")
    assert describe_error(exc) == "OtherError"

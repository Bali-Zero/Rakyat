"""describe_error never raises and never publishes text a caller could have planted."""

from __future__ import annotations

import email.errors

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
    assert describe_error(httpx.ConnectError("t")) == "httpx.ConnectError"
    err = httpx.HTTPStatusError(
        "t",
        request=httpx.Request("POST", "https://x.invalid/"),
        response=httpx.Response(502, text=_LEAK),
    )
    assert describe_error(err) == "httpx.HTTPStatusError status=502"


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
    assert describe_error(_BadExc("x")) == "ValueError"  # fixed label of the known base


def test_a_metaclass_that_raises_on_module_still_answers():
    class _Meta(type):
        @property
        def __module__(cls):  # type: ignore[override]
            raise RuntimeError(_LEAK)

    exc = _Meta("E", (Exception,), {})("x")
    assert describe_error(exc) == "OtherError"

def _planted(base, **attrs):
    return type("Zorblax_Quenterfield_Q9X7741K2", (base,), attrs)


@pytest.mark.parametrize(
    "exc",
    [
        _planted(Exception, __module__="httpx")("x"),
        _planted(Exception, __module__="builtins")("x"),
        _planted(Exception, __module__="backend.app.services.internal_email")("x"),
        _planted(Exception, __qualname__=f"{_NAME} {_PASSPORT}")("x"),
        _planted(Exception, __name__=_LEAK)("x"),
        _planted(Exception, __module__=_LEAK, __qualname__=_LEAK)("x"),
        _planted(Exception, __eq__=lambda self, other: True, __hash__=lambda self: 1)("x"),
    ],
    ids=["module-httpx", "module-builtins", "module-app", "qualname", "name", "all", "eq"],
)
def test_planted_class_strings_never_reach_the_label(exc):
    out = describe_error(exc)
    _clean(out)
    assert out == "OtherError"


def test_a_subclass_of_a_known_class_gets_the_fixed_label_not_its_own_name():
    cls = type(f"{_NAME}_{_PASSPORT}", (httpx.HTTPError,), {"__module__": "httpx"})
    out = describe_error(cls("x"))
    _clean(out)
    assert out == "httpx.HTTPError"


def test_a_metaclass_that_lies_about_eq_or_mro_gets_nothing_planted():
    class _Meta(type):
        def __eq__(cls, other):
            return True

        __hash__ = type.__hash__

        @property
        def __mro__(cls):  # type: ignore[override]
            return (_LEAK,)

    out = describe_error(_Meta("E", (Exception,), {})("x"))
    _clean(out)
    assert out == "OtherError"


def test_genuine_library_classes_get_their_fixed_names():
    assert describe_error(email.errors.HeaderParseError("x")) == "email.errors.HeaderParseError"
    assert describe_error(email.errors.HeaderWriteError("x")) == "email.errors.HeaderWriteError"
    assert describe_error(httpx.ReadTimeout("x")) == "httpx.ReadTimeout"
    assert describe_error(TimeoutError("x")) == "TimeoutError"
    assert describe_error(ConnectionResetError("x")) == "ConnectionError"

def test_the_apps_own_send_path_exceptions_get_their_fixed_names():
    from backend.app.services.internal_email import EmailDeliveryUncertain
    from backend.services.notifications.email_audit import EmailNotDelivered

    assert describe_error(EmailDeliveryUncertain("x")) == "EmailDeliveryUncertain"
    assert describe_error(EmailNotDelivered("x")) == "EmailNotDelivered"

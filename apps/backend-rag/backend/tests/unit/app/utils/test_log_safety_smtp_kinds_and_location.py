"""describe_error tells the aiosmtplib failure kinds apart (by class identity, never by name), adds
the SMTP reply code only when it is a plain int, and survives a getter that raises a
BaseException; error_location names where an exception was raised and nothing else."""

from __future__ import annotations

import asyncio

import aiosmtplib
import pytest

from backend.app.utils.log_safety import (
    choice_for_log,
    describe_error,
    error_location,
    extension_for_log,
    id_for_log,
)

# A conftest elsewhere in the suite stubs this module when it is missing: these tests need the
# real classes, so a stub must fail loudly here and not make every label "OtherError".
assert isinstance(aiosmtplib.SMTPException, type), "aiosmtplib must be the real module"

_NAME = "Zorblax Quenterfield"
_PASSPORT = "Q9X7741K2"
_LEAK = f"{_NAME} {_PASSPORT}"

_KINDS = [
    (aiosmtplib.SMTPAuthenticationError(535, _LEAK), "aiosmtplib.SMTPAuthenticationError code=535"),
    (
        aiosmtplib.SMTPRecipientRefused(550, _LEAK, _LEAK),
        "aiosmtplib.SMTPRecipientRefused code=550",
    ),
    (aiosmtplib.SMTPRecipientsRefused([]), "aiosmtplib.SMTPRecipientsRefused"),
    (aiosmtplib.SMTPDataError(554, _LEAK), "aiosmtplib.SMTPDataError code=554"),
    (aiosmtplib.SMTPTimeoutError(_LEAK), "aiosmtplib.SMTPTimeoutError"),
    (aiosmtplib.SMTPConnectError(_LEAK), "aiosmtplib.SMTPConnectError"),
    (aiosmtplib.SMTPConnectTimeoutError(_LEAK), "aiosmtplib.SMTPConnectTimeoutError"),
    (aiosmtplib.SMTPServerDisconnected(_LEAK), "aiosmtplib.SMTPServerDisconnected"),
    (aiosmtplib.SMTPException(_LEAK), "aiosmtplib.SMTPException"),
]


@pytest.mark.parametrize("exc,label", _KINDS, ids=[lbl.split(" ")[0] for _, lbl in _KINDS])
def test_each_smtp_failure_kind_has_its_own_label(exc, label):
    out = describe_error(exc)
    assert out == label
    assert "Zorblax" not in out and _PASSPORT not in out


def test_the_labels_are_all_different():
    assert len({describe_error(exc).split(" ")[0] for exc, _ in _KINDS}) == len(_KINDS)


def test_an_unmapped_subclass_keeps_the_family_label():
    class _Mine(aiosmtplib.SMTPDataError):
        pass

    assert describe_error(_Mine(554, _LEAK)) == "aiosmtplib.SMTPDataError code=554"


def test_a_planted_class_name_does_not_pick_a_label():
    # Mapped by identity: a class that only CALLS itself SMTPDataError is not one.
    fake = type("SMTPDataError", (Exception,), {"__module__": "aiosmtplib.errors"})
    out = describe_error(fake(_LEAK))
    assert out == "OtherError"


class _Code(aiosmtplib.SMTPResponseException):
    pass


def _with_code(code):
    exc = _Code(550, _LEAK)
    exc.code = code
    return exc


@pytest.mark.parametrize(
    "code", [True, "550", 550.0, None, _LEAK], ids=["bool", "str", "float", "none", "leak"]
)
def test_a_code_that_is_not_a_plain_int_is_not_appended(code):
    out = describe_error(_with_code(code))
    assert out == "aiosmtplib.SMTPResponseException"
    assert "code=" not in out


def test_an_int_subclass_code_is_not_appended():
    class _LeakyInt(int):
        def __repr__(self):
            return _LEAK

    out = describe_error(_with_code(_LeakyInt(550)))
    assert "code=" not in out and "Zorblax" not in out


def test_a_plain_int_code_is_appended():
    assert describe_error(_with_code(421)) == "aiosmtplib.SMTPResponseException code=421"


class _Raises(Exception):
    def __init__(self, error):
        super().__init__("x")
        self._error = error

    @property
    def response(self):
        raise self._error

    @property
    def code(self):
        raise self._error


@pytest.mark.parametrize(
    "error", [asyncio.CancelledError(), RuntimeError(_LEAK), GeneratorExit()], ids=str
)
def test_a_getter_raising_anything_does_not_escape(error):
    assert describe_error(_Raises(error)) == "OtherError"


def test_a_getter_raising_cancelled_error_keeps_the_label_without_the_status():
    class _Smtp(aiosmtplib.SMTPDataError):
        def __init__(self):
            Exception.__init__(self, "x")

        @property
        def code(self):
            raise asyncio.CancelledError

    assert describe_error(_Smtp()) == "aiosmtplib.SMTPDataError"


def test_error_location_is_the_innermost_frame_without_message_or_locals():
    secret = _LEAK  # noqa: F841 - a local that must not appear

    def inner():
        raise ValueError(_LEAK)

    try:
        inner()
    except ValueError as exc:
        out = error_location(exc)
    assert out.endswith("/test_log_safety_smtp_kinds_and_location.py:" + out.rsplit(":", 1)[1])
    assert out.rsplit(":", 1)[1].isdigit()
    assert "Zorblax" not in out and _PASSPORT not in out


def _raised_in(filename: str) -> BaseException:
    try:
        exec(compile("raise ValueError('x')", filename, "exec"), {})
    except ValueError as exc:
        return exc
    raise AssertionError("unreachable")


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("/app/backend/services/crm/x.py", "services/crm/x.py:1"),
        ("/opt/venv/lib/python3.11/site-packages/httpx/_client.py", "httpx/_client.py:1"),
        ("/somewhere/else/y.py", "y.py:1"),
    ],
)
def test_error_location_is_relative_to_the_backend(filename, expected):
    assert error_location(_raised_in(filename)) == expected


def test_error_location_never_raises():
    class _Bad(Exception):
        @property
        def __traceback__(self):
            raise asyncio.CancelledError

    assert error_location(_Bad()) == "unknown"
    assert error_location(ValueError("no traceback")) == "unknown"


def test_error_location_refuses_an_unsafe_path():
    assert error_location(_raised_in(f"/app/backend/{_NAME}/x.py")) == "unknown"


@pytest.mark.parametrize(
    "name,expected",
    [
        ("a.PDF", ".pdf"),
        ("b.jpeg", ".jpeg"),
        ("passport Zorblax Q9X7741K2.PDF", ".pdf"),
        ("scan.Docx", ".docx"),
        ("c.TIFF", ".tiff"),
        ("scan.A1234567", "other"),  # a passport-shaped suffix is not an extension
        ("passport.Budi", "other"),  # nor is a short name
        ("x.Ab12", "other"),
        ("noextension", "other"),
        ("trap.Zorblax Q9X7741K2", "other"),
        ("x." + "a" * 20, "other"),
        (None, "other"),
        (b"a.pdf", "other"),
    ],
)
def test_the_extension_is_all_that_is_kept_of_a_file_name(name, expected):
    out = extension_for_log(name)
    assert out == expected
    assert "1234567" not in out and "budi" not in out.lower() and "ab12" not in out.lower()


@pytest.mark.parametrize(
    "value,expected",
    [
        (42, "42"),
        ("12345", "12345"),
        ("?", "?"),
        ("1234567890123", "<str>"),  # 13 digits
        (f"{_NAME}", "<str>"),
        ("12 34", "<str>"),
        (True, "<bool>"),
        ({"n": _LEAK}, "<dict>"),
        ([1], "<list>"),
        (None, "<NoneType>"),
        ("Budi", "<str>"),
        (3171234567890001, "int(len=16)"),
        (-3171234567890001, "int(len=16)"),
        (123456789012, "123456789012"),
        (1234567890123, "int(len=13)"),
        (object(), "<other>"),
    ],
)
def test_an_id_is_logged_only_when_it_is_an_int_or_a_short_digit_string(value, expected):
    assert id_for_log(value) == expected


def test_an_id_that_is_a_str_subclass_or_int_subclass_is_a_type():
    class _S(str):
        pass

    class _I(int):
        def __repr__(self):
            return _LEAK

    assert id_for_log(_S("123")) == "<other>"
    assert id_for_log(_I(5)) == "<other>"


def test_a_choice_is_logged_only_when_it_is_known():
    known = frozenset({"approved", "completed"})
    assert choice_for_log("approved", known) == "approved"
    assert choice_for_log(_LEAK, known) == "<str>"
    assert choice_for_log(None, known) == "<NoneType>"
    assert choice_for_log(["approved"], known) == "<list>"


def test_error_location_survives_a_traceback_whose_attributes_raise():
    class _Tb:
        @property
        def tb_next(self):
            raise asyncio.CancelledError

    class _Frame:
        @property
        def f_code(self):
            raise asyncio.CancelledError

    class _TbFrame:
        tb_next = None
        tb_lineno = 3
        tb_frame = _Frame()

    class _Exc(Exception):
        def __init__(self, tb):
            super().__init__("x")
            self._tb = tb

        @property
        def __traceback__(self):
            return self._tb

    assert error_location(_Exc(_Tb())) == "unknown"
    assert error_location(_Exc(_TbFrame())) == "unknown"

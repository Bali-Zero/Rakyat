"""The shared loader of the visa_oracle keys: it reads three names, shows no value, and opens no file by itself."""

from __future__ import annotations

import copy
import importlib.util
import logging
import pickle
import sys
import traceback
from pathlib import Path

import httpx
import pytest


def _repo_root() -> Path:
    p = Path(__file__).resolve()
    while p != p.parent:
        if (p / "apps").is_dir() and (p / "scripts").is_dir():
            return p
        p = p.parent
    raise AssertionError("repo root not found")


ROOT = _repo_root()
KEYS_PATH = ROOT / "scripts/visa_oracle_keys.py"


def _load(name: str = "_visa_keys_under_test"):
    spec = importlib.util.spec_from_file_location(name, KEYS_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def vk():
    return _load()


def _made_up(prefix: str) -> str:
    return f"{prefix}-made-up-{len(prefix) * 104729}"


URL, QKEY, OKEY = _made_up("https-url"), _made_up("qdrant"), _made_up("openai")
OTHER = _made_up("some-other-secret")


@pytest.fixture
def envfile(tmp_path):
    path = tmp_path / ".env"
    path.write_text(
        f"# a comment\nDATABASE_URL={OTHER}\nexport QDRANT_URL='{URL}'\nQDRANT_API_KEY=\"{QKEY}\"\n"
        f"OPENAI_API_KEY = {OKEY}\nJWT_SECRET_KEY={OTHER}\n"
    )
    return path


def test_importing_the_loader_opens_no_file(monkeypatch):
    opened = []
    real = open
    monkeypatch.setattr(
        "builtins.open", lambda f, *a, **k: (opened.append(str(f)), real(f, *a, **k))[1]
    )
    _load("_visa_keys_import_probe")
    assert opened == []


def test_a_name_that_is_not_one_of_the_three_is_refused_before_the_file_is_opened(
    vk, monkeypatch, envfile
):
    opened = []
    real = open
    monkeypatch.setattr(
        "builtins.open", lambda f, *a, **k: (opened.append(str(f)), real(f, *a, **k))[1]
    )
    with pytest.raises(vk.KeyNameRefused, match="DATABASE_URL"):
        vk.load_keys(["QDRANT_URL", "DATABASE_URL"], environ={}, env_path=envfile)
    assert opened == []
    for name in ("JWT_SECRET_KEY", "ANTHROPIC_API_KEY", "qdrant_url", ""):
        with pytest.raises(vk.KeyNameRefused):
            vk.load_keys([name], environ={}, env_path=envfile)


def test_the_environment_wins_over_the_file_and_the_file_fills_what_is_missing(vk, envfile):
    got = vk.load_keys(vk.ALLOWED_NAMES, environ={"QDRANT_API_KEY": "from-env"}, env_path=envfile)
    assert got["QDRANT_API_KEY"].reveal() == "from-env"
    assert got["QDRANT_URL"].reveal() == URL and got["OPENAI_API_KEY"].reveal() == OKEY
    assert set(got) == set(vk.ALLOWED_NAMES) and vk.missing(got) == []


def test_the_file_is_not_opened_when_the_environment_has_every_key(vk, monkeypatch, tmp_path):
    monkeypatch.setattr("builtins.open", lambda *a, **k: pytest.fail("the file was opened"))
    env = dict.fromkeys(vk.ALLOWED_NAMES, "v")
    assert vk.missing(vk.load_keys(vk.ALLOWED_NAMES, environ=env, env_path=tmp_path / ".env")) == []


def test_only_the_names_asked_for_are_taken_from_the_file(vk, envfile):
    got = vk.load_keys(["QDRANT_URL"], environ={}, env_path=envfile)
    assert list(got) == ["QDRANT_URL"]
    assert OTHER not in repr(got) and OKEY not in repr(got)


def test_a_missing_file_a_directory_and_a_binary_file_leave_the_names_missing_and_say_no_line(
    vk, tmp_path
):
    binary = tmp_path / "bin.env"
    binary.write_bytes(b"\xff\xfe\x00QDRANT_URL=\xff\n")
    for path in (tmp_path / "nope", tmp_path, binary):
        got = vk.load_keys(["QDRANT_URL", "QDRANT_API_KEY"], environ={}, env_path=path)
        assert vk.missing(got) == ["QDRANT_URL", "QDRANT_API_KEY"]
        with pytest.raises(KeyError) as exc:
            got["QDRANT_URL"].reveal()
        assert str(exc.value) == "'QDRANT_URL is missing'"


def test_the_value_is_in_no_repr_str_format_log_traceback_or_exception(vk, envfile, caplog):
    got = vk.load_keys(vk.ALLOWED_NAMES, environ={}, env_path=envfile)
    env = dict(got)
    shown = [repr(env), str(env), repr(tuple(got.values())), f"{got['QDRANT_API_KEY']}", str(got["QDRANT_URL"]),
             format(got["OPENAI_API_KEY"], ">40"), repr({"args": [got["QDRANT_API_KEY"]]})]  # fmt: skip
    with caplog.at_level(logging.DEBUG):
        logging.getLogger("t").info("keys %s %r", got["QDRANT_API_KEY"], got)
        shown.append(caplog.text)
    try:
        raise RuntimeError(f"failed with {got['QDRANT_API_KEY']!r} and {got}")
    except RuntimeError:
        shown.append(traceback.format_exc())
    for text in shown:
        assert not [v for v in (URL, QKEY, OKEY, OTHER) if v in text], text
    assert "QDRANT_API_KEY: set" in repr(got["QDRANT_API_KEY"])
    assert "missing" in repr(vk.load_keys(["QDRANT_URL"], environ={}, env_path=None)["QDRANT_URL"])


def test_a_secret_cannot_be_pickled_copied_or_inspected_for_its_value(vk, envfile):
    s = vk.load_keys(["QDRANT_API_KEY"], environ={}, env_path=envfile)["QDRANT_API_KEY"]
    for fn in (pickle.dumps, copy.copy, copy.deepcopy):
        with pytest.raises(TypeError):
            fn(s)
    with pytest.raises(TypeError):
        vars(s)
    assert s.reveal() == QKEY and bool(s) is True


def test_redact_removes_every_value_from_a_text_and_leaves_missing_ones_alone(vk, envfile):
    got = vk.load_keys(vk.ALLOWED_NAMES, environ={}, env_path=envfile)
    text = f"GET {URL}/x with {QKEY} and {OKEY}; nothing else"
    out = vk.redact(text, got.values())
    assert out == "GET <QDRANT_URL>/x with <QDRANT_API_KEY> and <OPENAI_API_KEY>; nothing else"
    gone = vk.load_keys(["QDRANT_URL"], environ={}, env_path=None)
    assert vk.redact("text", gone.values()) == "text"


# rule C: the NAME is matched first; the value of another name is never cut out, never held on its own


def test_the_value_of_a_name_that_is_not_wanted_is_never_held_in_a_variable(vk, tmp_path):
    canary = _made_up("never-cut-out")
    path = tmp_path / ".env"
    path.write_text(
        f"DATABASE_URL={canary}\nexport JWT_SECRET_KEY = '{canary}'\nQDRANT_URL_EXTRA={canary}\nQDRANT_URL=ok\n"
        f"# QDRANT_API_KEY={canary}\n{canary}\n"
    )
    seen = []

    def tracer(frame, event, arg):
        if frame.f_code.co_filename == str(KEYS_PATH):
            for name, val in frame.f_locals.items():
                if isinstance(val, str) and val.strip(" '\"") == canary:
                    seen.append(name)
        return tracer

    sys.settrace(tracer)
    try:
        got = vk.load_keys(["QDRANT_URL", "QDRANT_API_KEY"], environ={}, env_path=path)
    finally:
        sys.settrace(None)
    assert seen == [] and got["QDRANT_URL"].reveal() == "ok" and not got["QDRANT_API_KEY"].is_set()


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("QDRANT_URL=a", "a"),
        ("  export QDRANT_URL = 'a'", "a"),
        ('QDRANT_URL="a=b"', "a=b"),
        ("QDRANT_URL_OLD=a", None),
        ("QDRANT_URLS=a", None),
        ("#QDRANT_URL=a", None),
        ("XQDRANT_URL=a", None),
        ("QDRANT_URL", None),
        ("QDRANT_URL a=b", None),
    ],
)
def test_a_line_belongs_to_a_name_only_by_the_start_of_the_line(vk, tmp_path, line, expected):
    path = tmp_path / ".env"
    path.write_text(line + "\r\n")  # CRLF too
    got = vk.load_keys(["QDRANT_URL"], environ={}, env_path=path)["QDRANT_URL"]
    assert (got.reveal() if got.is_set() else None) == expected


# the meaning of python-dotenv, side by side on a table of files

DOTENV_TABLE = [
    "QDRANT_URL=a",
    "export QDRANT_URL=a",
    "export\tQDRANT_URL=a",
    "export   QDRANT_URL = a",
    "QDRANT_URL=a # comment",
    "QDRANT_URL=a#notacomment",
    'QDRANT_URL="a # kept"',
    'QDRANT_URL="a" # comment',
    "QDRANT_URL='a # kept' # comment",
    'QDRANT_URL="a\\"b"',
    "QDRANT_URL='a\\'b'",
    'QDRANT_URL="a\\nb"',
    "QDRANT_URL='a\\nb'",
    "QDRANT_URL=a\nQDRANT_URL=b",
    "QDRANT_URL=a\nQDRANT_URL=",
    "QDRANT_URL=\nQDRANT_URL=b",
    "QDRANT_URL=a\nQDRANT_URL",
    'QDRANT_URL="unterminated',
    'QDRANT_URL="a"trailing',
    "QDRANT_URL=a\r\nOTHER=b\r\n",
    "   QDRANT_URL=a",
    "QDRANT_URL =a",
    "QDRANT_URL= a",
    "QDRANT_URL_X=a",
    "QDRANT_URLS=a",
    "#QDRANT_URL=a",
    "QDRANT_URL=#a",
    "QDRANT_URL=a=b",
    "QDRANT_URL=a b  c",
    "OTHER=1\nQDRANT_URL=a\nOTHER=2",
]


@pytest.mark.parametrize(
    "content", DOTENV_TABLE, ids=[f"line{i}" for i in range(len(DOTENV_TABLE))]
)
def test_the_loader_reads_a_line_as_python_dotenv_does(vk, tmp_path, content):
    dotenv = pytest.importorskip("dotenv")
    path = tmp_path / ".env"
    path.write_bytes(content.encode())
    want = dotenv.dotenv_values(path).get("QDRANT_URL")
    assert vk._read_file(path, {"QDRANT_URL"}).get("QDRANT_URL") == want
    got = vk.load_keys(["QDRANT_URL"], environ={}, env_path=path)["QDRANT_URL"]
    usable = want if want and not set(want) & set(" \n") else None
    assert (got.reveal() if got.is_set() else None) == usable


@pytest.mark.parametrize(
    "bad", ["a b", "a\n", "\ta", "a\r", "a\x00", "a\x7f", "ключ", "a\u00a0b", "pre${OTHER}", " "]
)
def test_a_value_that_cannot_be_a_header_counts_as_missing_and_is_not_said(vk, bad):
    got = vk.load_keys(["QDRANT_API_KEY"], environ={"QDRANT_API_KEY": bad}, env_path=None)
    assert vk.missing(got) == ["QDRANT_API_KEY"] and "missing" in repr(got["QDRANT_API_KEY"])
    with pytest.raises(KeyError) as exc:
        got["QDRANT_API_KEY"].reveal()
    assert str(exc.value) == "'QDRANT_API_KEY is missing'"


def test_every_value_the_loader_gives_is_accepted_as_a_header_by_httpx(vk):
    value = "".join(chr(c) for c in range(0x21, 0x7F))
    got = vk.load_keys(["QDRANT_API_KEY"], environ={"QDRANT_API_KEY": value})["QDRANT_API_KEY"]
    sent = {}
    transport = httpx.MockTransport(lambda req: (sent.update(req.headers), httpx.Response(200))[1])
    with httpx.Client(transport=transport, headers={"api-key": got.reveal()}) as client:
        client.get("http://x")
    assert sent["api-key"] == value


def test_an_injected_environment_reads_no_file_and_the_real_one_reads_the_default(
    vk, monkeypatch, envfile
):
    monkeypatch.setattr(vk, "DEFAULT_ENV_PATH", envfile)
    assert vk.missing(vk.load_keys(["QDRANT_URL"], environ={})) == ["QDRANT_URL"]
    monkeypatch.delenv("QDRANT_URL", raising=False)
    assert vk.load_keys(["QDRANT_URL"])["QDRANT_URL"].reveal() == URL
    assert _load("_default_path_probe").DEFAULT_ENV_PATH == ROOT / "apps/backend-rag/.env"


def test_a_file_that_is_not_utf8_elsewhere_keeps_its_wanted_lines(vk, tmp_path):
    path = tmp_path / ".env"
    path.write_bytes(b"\xff\xfe broken\nOTHER=\xc3\x28\nQDRANT_URL=ok\nQDRANT_API_KEY=\xff\n")
    got = vk.load_keys(["QDRANT_URL", "QDRANT_API_KEY"], environ={}, env_path=path)
    assert got["QDRANT_URL"].reveal() == "ok" and not got["QDRANT_API_KEY"].is_set()


def test_the_last_definition_wins_also_over_an_empty_one_and_the_environment_wins_over_both(
    vk, tmp_path
):
    path = tmp_path / ".env"
    path.write_text("QDRANT_URL=\nQDRANT_URL=second\nQDRANT_URL=third\n")
    assert vk.load_keys(["QDRANT_URL"], environ={}, env_path=path)["QDRANT_URL"].reveal() == "third"
    assert (
        vk.load_keys(["QDRANT_URL"], environ={"QDRANT_URL": "env"}, env_path=path)[
            "QDRANT_URL"
        ].reveal()
        == "env"
    )

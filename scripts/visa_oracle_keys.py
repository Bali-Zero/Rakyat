"""The one loader of the three keys the visa_oracle tools use: QDRANT_URL, QDRANT_API_KEY, OPENAI_API_KEY.

What it reads: those three names and nothing else. Any other name is refused BEFORE the file is opened.
Where: the process environment first, then ``apps/backend-rag/.env``, line by line; a line that is not one of the
wanted names is dropped as soon as it is read, so no other secret is ever held in memory.
What it hands back: a ``Secret`` per name. Its repr, str and format say only the name and ``set`` or ``missing``;
the caller asks for the value with ``.reveal()``, at the one place that needs it (a header, a client). It cannot be
pickled or copied by accident. ``redact`` removes the values from a text (an error message, for instance) before it
is printed, so an error that quotes a URL or a header does not carry the value out.
An unreadable or missing file is not an error here: the names stay ``missing`` and the caller says which are
missing, never a line of the file.

Importing this module opens no file; the file is opened only by ``load_keys`` and only for a name the environment
lacks.
"""

from __future__ import annotations

import codecs
import json
import os
import re
from collections.abc import Iterable, Mapping
from pathlib import Path

ALLOWED_NAMES = ("QDRANT_URL", "QDRANT_API_KEY", "OPENAI_API_KEY")
DEFAULT_ENV_PATH = Path(__file__).resolve().parent.parent / "apps/backend-rag/.env"


class KeyNameRefused(ValueError):
    """A name that is not one of the three visa_oracle keys: nothing was read."""


class Secret:
    """A value that never shows itself: ``repr``, ``str`` and ``format`` give the name and set/missing only."""

    __slots__ = ("_name", "_value")

    def __init__(self, name: str, value: str | None) -> None:
        self._name = name
        self._value = value or None

    @property
    def name(self) -> str:
        return self._name

    def is_set(self) -> bool:
        return self._value is not None

    def reveal(self) -> str:
        """The value, asked for explicitly. Raises (naming the key, not the value) when it is missing."""
        if self._value is None:
            raise KeyError(f"{self._name} is missing")
        return self._value

    def __bool__(self) -> bool:
        return self.is_set()

    def __repr__(self) -> str:
        return f"Secret({self._name}: {'set' if self.is_set() else 'missing'})"

    def __format__(self, spec: str) -> str:
        return repr(self)

    __str__ = __repr__

    def __reduce__(self):
        raise TypeError("a Secret is not copied or pickled")


_ESCAPES = re.compile(
    r"\\[\\'\"abfnrtv]"
)  # the escapes python-dotenv decodes in a double quoted value
_SINGLE_ESCAPES = re.compile(r"\\[\\']")
_DOUBLE = re.compile(r'"((?:\\"|[^"])*)"[ \t]*(?:#.*)?$')
_SINGLE = re.compile(r"'((?:\\'|[^'])*)'[ \t]*(?:#.*)?$")
_BINDING: dict[str, re.Pattern[bytes]] = {}


def _binding(name: str) -> re.Pattern[bytes]:
    """The start of a line that defines ``name``: blanks, ``export`` + a blank, the name, blanks. Bytes: the file may
    hold lines that are not UTF-8, and only a line that starts with a wanted name is ever decoded."""
    if name not in _BINDING:
        _BINDING[name] = re.compile(
            rb"[ \t]*(?:export[ \t]+)?" + name.encode("ascii") + rb"[ \t]*(.*)", re.S
        )
    return _BINDING[name]


def _value(tail: str) -> tuple[bool, str | None]:
    """(is it a definition, its value) for what follows ``NAME`` and blanks, as python-dotenv reads it.

    ``NAME`` alone or followed by a comment defines None; ``NAME=`` a value: quoted (ends at its closing quote, a
    comment may follow), or unquoted (ends at a blank followed by ``#``). Anything else is not a definition.
    """
    tail = tail.rstrip("\r\n")
    if tail == "" or tail.startswith("#"):
        return True, None
    if not tail.startswith("="):
        return False, None
    rest = tail[1:].lstrip(" \t")
    for quote, pattern, escapes in (
        ('"', _DOUBLE, _ESCAPES),
        ("'", _SINGLE, _SINGLE_ESCAPES),
    ):
        if rest.startswith(quote):
            m = pattern.match(rest)
            if m is None:
                return False, None
            decode = (
                (lambda x: codecs.decode(x.group(0), "unicode_escape"))
                if quote == '"'
                else (lambda x: x.group(0)[1:])
            )
            return True, escapes.sub(decode, m.group(1))
    return True, re.sub(r"\s+#.*", "", rest).rstrip()


def _read_file(path: Path, wanted: set[str]) -> dict[str, str | None]:
    """The wanted names from a ``NAME=value`` file, with the meaning python-dotenv gives it: the last definition wins,
    also when an earlier one is empty.

    The file is read line by line, as bytes. A line is looked at for its start only: the wanted name is matched first,
    and only after it the rest of THAT line is decoded and parsed. The line of any other name is read and dropped: its
    value is never cut out, stored, returned or printed. A line that is not UTF-8 costs nothing but itself. A quoted
    value that runs over several lines, and a quoted name, are not read (the three keys are neither).
    """
    found: dict[str, str | None] = {}
    try:
        with open(path, "rb") as fh:
            for raw in fh:
                for name in wanted:
                    m = _binding(name).match(raw)
                    if m is None:
                        continue
                    try:
                        ok, value = _value(m.group(1).decode("utf-8"))
                    except UnicodeDecodeError:
                        break
                    if ok:
                        found[name] = value
                    break
    except OSError:
        return {}
    return found


def load_keys(
    names: Iterable[str],
    environ: Mapping[str, str] | None = None,
    env_path: Path | None = DEFAULT_ENV_PATH,
) -> dict[str, Secret]:
    """The Secrets for ``names``: the environment first, then the file for what is still missing.

    ``env_path=None`` reads no file at all (what a test that injects ``environ`` wants).
    """
    names = list(names)
    refused = [n for n in names if n not in ALLOWED_NAMES]
    if refused:  # before anything is opened
        raise KeyNameRefused(f"not a visa_oracle key, refused: {', '.join(refused)}")
    environ = os.environ if environ is None else environ
    values = {n: environ.get(n) or None for n in names}
    lacking = {n for n in names if not values[n]}
    if lacking and env_path is not None:
        values.update(_read_file(Path(env_path), lacking))
    return {n: Secret(n, values.get(n)) for n in names}


def missing(secrets: Mapping[str, Secret]) -> list[str]:
    """The names of the secrets that are not set."""
    return [n for n, s in secrets.items() if not s.is_set()]


def redact(text: str, secrets: Iterable[Secret]) -> str:
    """``text`` with every value of ``secrets`` replaced by ``<NAME>``: use it on anything about to be printed."""
    for s in secrets:
        if s.is_set():
            text = text.replace(s.reveal(), f"<{s.name}>")
    return text


def held_in(text: str, secrets: Iterable[Secret]) -> list[str]:
    """The names of the secrets whose value is in ``text``, also in its JSON-escaped forms (quotes, ``\\u`` escapes)."""
    out = []
    for s in secrets:
        if not s.is_set():
            continue
        value = s.reveal()
        forms = {
            value,
            json.dumps(value)[1:-1],
            json.dumps(value, ensure_ascii=False)[1:-1],
        }
        if any(form in text for form in forms):
            out.append(s.name)
    return out

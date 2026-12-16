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

import json
import os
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


def _wanted_name(line: str, wanted: set[str]) -> str | None:
    """The wanted name a line starts with (``NAME=`` or ``export NAME =``), else None. Only the name is looked at."""
    line = line.lstrip().removeprefix("export ").lstrip()
    for name in wanted:
        if line.startswith(name) and line[len(name) :].lstrip().startswith("="):
            return name
    return None


def _read_file(path: Path, wanted: set[str]) -> dict[str, str]:
    """The wanted names from a ``NAME=value`` file, one line at a time.

    The name is matched first, on the start of the line; the value is cut out only of a line whose name is wanted, so
    the value of any other name is never separated, never held on its own, never named by a variable.
    """
    found: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                name = _wanted_name(line, wanted - found.keys())
                if name is not None:
                    found[name] = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if len(found) == len(wanted):
                        break
    except (OSError, UnicodeDecodeError):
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

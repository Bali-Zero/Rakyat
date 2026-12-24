"""No script of apps/backend-rag carries a default value for a credential.

A default such as ``${SOME_API_KEY:-value}`` publishes the value with the repository, and the script runs with it when the
variable is missing. A script takes a credential from the environment only and stops without it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[4] / "scripts"

_NAME = r"(\w*(?:KEY|TOKEN|SECRET|PASSWORD))"
_SHELL = re.compile(rf"\$\{{{_NAME}:?[-=]([^}}\s]+)\}}")
_PYTHON = re.compile(rf"""(?:getenv|environ\.get)\(\s*["']{_NAME}["']\s*,\s*["']([^"']+)["']""")

#: made-up values for tests, exact: another value in the same place is found
MADE_UP = {
    ("GOOGLE_API_KEY", "test_google_api_key_for_testing"),
    ("OPENAI_API_KEY", "test_openai_api_key_for_testing"),
    ("ADMIN_API_KEY", "super-secret-key"),
}


def _defaults(text):
    """(variable, line) of each default credential; the value is never returned, so a red test does not print it."""
    return [
        (m.group(1), text.count("\n", 0, m.start()) + 1)
        for rx in (_SHELL, _PYTHON)
        for m in rx.finditer(text)
        if m.groups() not in MADE_UP
    ]


def test_no_script_has_a_default_credential():
    files = [p for p in SCRIPTS.rglob("*") if p.suffix in {".sh", ".py"} and p.is_file()]
    assert len(files) > 50, "the scripts folder is not where this test looks"
    found = {
        str(p.relative_to(SCRIPTS)): hits
        for p in files
        if (hits := _defaults(p.read_text(encoding="utf-8", errors="replace")))
    }
    assert found == {}


@pytest.mark.parametrize(
    "text",
    [
        'QDRANT_API_KEY="${QDRANT_API_KEY:-0123456789abcdef}"',
        "export BOT_TOKEN=${BOT_TOKEN-abc}",
        ': "${DB_PASSWORD:=hunter}"',
        'KEY = os.getenv("QDRANT_API_KEY", "0123456789abcdef")',
        "KEY = os.environ.get(\n    'CLIENT_SECRET', 'abc'\n)",
        'export GOOGLE_API_KEY="${GOOGLE_API_KEY:-another_value}"',
    ],
)
def test_a_default_credential_is_found(text):
    assert len(_defaults(text)) == 1


@pytest.mark.parametrize(
    "text",
    [
        'QDRANT_API_KEY="${QDRANT_API_KEY:?QDRANT_API_KEY is required}"',
        'KEY="${QDRANT_API_KEY:-}"',
        'echo "key: ${QDRANT_API_KEY:+SET}"',
        'KEY = os.getenv("QDRANT_API_KEY")',
        'KEY = os.getenv("QDRANT_API_KEY", "")',
        'KEY = os.environ["QDRANT_API_KEY"]',
        'URL = os.getenv("QDRANT_URL", "https://example.com")',
        'DIR="${SECRETS_DIR:-$HOME/.config}"',
        'export GOOGLE_API_KEY="${GOOGLE_API_KEY:-test_google_api_key_for_testing}"',
    ],
)
def test_a_variable_without_a_default_credential_passes(text):
    assert _defaults(text) == []

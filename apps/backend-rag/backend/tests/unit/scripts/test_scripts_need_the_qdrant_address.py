"""The scripts that write to Qdrant take its address from the environment only, and stop without it.

A fallback address outlives its server, or is production for a person who did not say where to write; and the script sends
the API key together with the request.
"""

from __future__ import annotations

import importlib.util
import os
import re
import runpy
import socket
import sys
from pathlib import Path

import pytest

BACKEND_RAG = Path(__file__).resolve().parents[4]
REPO = BACKEND_RAG.parents[1]
FAKE_URL = "https://qdrant.invalid"
WRITERS = {
    "apps/backend-rag/scripts/ingest_license_procedures.py": [],
    "apps/backend-rag/scripts/ingest_single_file.py": [__file__],  # any file that exists
    "apps/backend-rag/scripts/reingest_training_data.py": [],
    "apps/backend-rag/backend/scripts/migrate_skills_to_qdrant_cloud.py": ["--apply"],
    "scripts/enrich_visa_oracle_stay_rules.py": [],
}
#: a public address as the value to use when the variable is missing
FALLBACK = re.compile(r"""QDRANT_URL["']?\s*(?:,|:-)\s*["']?https?://(?!localhost|127\.0\.0\.1)""")


@pytest.fixture(autouse=True)
def looked_up(monkeypatch):
    """No .env file, made-up keys, no network. Returns the hosts a script tried to reach: many scripts catch the error."""
    hosts = []

    def refuse(host, *_args, **_kwargs):
        hosts.append(host)
        raise OSError("no network in this test")

    monkeypatch.setattr("dotenv.load_dotenv", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr("time.sleep", lambda _seconds: None)
    monkeypatch.setattr(sys, "path", list(sys.path))
    for name in [n for n in os.environ if n.startswith(("QDRANT_", "OPENAI_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("QDRANT_API_KEY", "made-up")
    monkeypatch.setenv("OPENAI_API_KEY", "made-up")
    return hosts


@pytest.mark.parametrize("address", [None, "", "  "])
@pytest.mark.parametrize("path", list(WRITERS))
def test_without_the_address_the_script_stops_before_any_work(
    monkeypatch, looked_up, path, address
):
    if address is not None:
        monkeypatch.setenv("QDRANT_URL", address)
    monkeypatch.setattr(sys, "argv", [path, *WRITERS[path]])
    with pytest.raises(SystemExit, match="QDRANT_URL is not set"):
        runpy.run_path(str(REPO / path), run_name="__main__")
    assert looked_up == []


@pytest.mark.parametrize("path", list(WRITERS)[:3])
def test_the_request_goes_to_the_address_of_the_environment(monkeypatch, path):
    monkeypatch.setenv("QDRANT_URL", FAKE_URL)
    spec = importlib.util.spec_from_file_location("script_under_test", REPO / path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    sent = []

    def put(url, **_kwargs):
        sent.append(url)
        return type("Answer", (), {"status_code": 200})()

    monkeypatch.setattr("requests.put", put)
    assert script.upsert_point(1, [0.0], [1], [1.0], {})
    assert sent == [f"{FAKE_URL}/collections/{script.COLLECTION_NAME}/points"]


def test_no_script_has_a_public_fallback_address():
    folders = [REPO / "scripts", BACKEND_RAG / "scripts", BACKEND_RAG / "backend" / "scripts"]
    files = [p for d in folders for p in d.rglob("*") if p.suffix in {".sh", ".py"} and p.is_file()]
    assert len(files) > 100, "the scripts folders are not where this test looks"
    texts = {
        str(p.relative_to(REPO)): p.read_text(encoding="utf-8", errors="replace") for p in files
    }
    assert [
        p for p, text in texts.items() if FALLBACK.search(text) or "nuzantara-qdrant" in text
    ] == []


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ('os.getenv("QDRANT_URL", "https://qdrant.example.com")', True),
        ('os.environ.get(\n    "QDRANT_URL",\n    "https://qdrant.example.com",\n)', True),
        ('export QDRANT_URL="${QDRANT_URL:-https://qdrant.example.com}"', True),
        ('os.getenv("QDRANT_URL", "http://localhost:6333")', False),
        ('os.getenv("QDRANT_URL", "")', False),
    ],
)
def test_what_a_fallback_address_looks_like(text, found):
    assert bool(FALLBACK.search(text)) is found

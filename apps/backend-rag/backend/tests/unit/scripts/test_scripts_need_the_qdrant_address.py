"""The ingest scripts take the address of Qdrant from the environment only, and stop without it.

A fallback address outlives its server, and the script sends the API key together with the request.
"""

from __future__ import annotations

import importlib.util
import os
import runpy
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[4] / "scripts"
FAKE_URL = "https://qdrant.invalid"
INGEST = {
    "ingest_license_procedures": [],
    "ingest_single_file": ["training-data/any.md"],
    "reingest_training_data": [],
}


@pytest.fixture(autouse=True)
def _nothing_real(monkeypatch):
    """No .env file, no key, no request: the scripts load .env on import, and a real one would start real work."""

    def refuse(*_args, **_kwargs):
        raise AssertionError("a request went out")

    monkeypatch.setattr("dotenv.load_dotenv", lambda *_args, **_kwargs: False)
    monkeypatch.setattr("requests.sessions.Session.request", refuse)
    monkeypatch.setattr(sys, "path", list(sys.path))
    for name in [n for n in os.environ if n.startswith(("QDRANT_", "OPENAI_"))]:
        monkeypatch.delenv(name)


@pytest.mark.parametrize("name", list(INGEST))
def test_without_the_address_the_script_stops_before_any_work(monkeypatch, name):
    monkeypatch.setattr(sys, "argv", [f"{name}.py", *INGEST[name]])
    with pytest.raises(SystemExit, match="QDRANT_URL is not set"):
        runpy.run_path(str(SCRIPTS / f"{name}.py"), run_name="__main__")


@pytest.mark.parametrize("name", list(INGEST))
def test_the_request_goes_to_the_address_of_the_environment(monkeypatch, name):
    monkeypatch.setenv("QDRANT_URL", FAKE_URL)
    spec = importlib.util.spec_from_file_location(f"{name}_under_test", SCRIPTS / f"{name}.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    sent = []

    def put(url, **_kwargs):
        sent.append(url)
        return type("Answer", (), {"status_code": 200})()

    monkeypatch.setattr("requests.put", put)
    assert script.upsert_point(1, [0.0], [1], [1.0], {})
    assert sent == [f"{FAKE_URL}/collections/{script.COLLECTION_NAME}/points"]


def test_no_script_names_the_retired_server():
    files = [p for p in SCRIPTS.rglob("*") if p.suffix in {".sh", ".py"} and p.is_file()]
    assert len(files) > 50, "the scripts folder is not where this test looks"
    named = [
        p.name
        for p in files
        if "nuzantara-qdrant" in p.read_text(encoding="utf-8", errors="replace")
    ]
    assert named == []

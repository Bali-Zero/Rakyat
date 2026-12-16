"""The image carries the tiktoken vocabulary the installed version asks for, where it looks for it."""

import hashlib
import logging
import re
from pathlib import Path

import pytest
import tiktoken.load
import tiktoken_ext.openai_public as openai_public

from backend.core import embeddings

DOCKERFILE = Path(__file__).resolve().parents[4] / "Dockerfile"


@pytest.fixture
def wanted(monkeypatch) -> tuple[str, str]:
    """(URL, checksum) of cl100k_base in the installed tiktoken."""
    asked = []
    monkeypatch.setattr(
        openai_public,
        "load_tiktoken_bpe",
        lambda url, expected_hash=None: asked.append((url, expected_hash)) or {},
    )
    openai_public.cl100k_base()
    return asked[0]


def test_the_runtime_stage_holds_the_file_tiktoken_will_ask_for(wanted):
    url, checksum = wanted
    runtime = re.split(r"(?m)^FROM ", DOCKERFILE.read_text())[-1].replace("\\\n", " ")
    (cache_dir,) = re.findall(r"(?m)^ENV TIKTOKEN_CACHE_DIR=(\S+)$", runtime)
    added = re.findall(r"(?m)^ADD --checksum=sha256:(\w+) +--chmod=644 +(\S+) +(\S+)$", runtime)
    assert added == [(checksum, url, f"{cache_dir}/{hashlib.sha1(url.encode()).hexdigest()}")]


def test_tiktoken_reads_a_file_of_that_name_and_never_the_network(wanted, monkeypatch, tmp_path):
    url, _ = wanted
    (tmp_path / hashlib.sha1(url.encode()).hexdigest()).write_bytes(b"vocabulary")
    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(tiktoken.load, "read_file", lambda path: pytest.fail(f"fetched {path}"))
    digest = hashlib.sha256(b"vocabulary").hexdigest()
    assert tiktoken.load.read_file_cached(url, digest) == b"vocabulary"


def test_the_first_load_logs_how_long_it_took(monkeypatch, caplog):
    monkeypatch.setattr(embeddings, "_TIKTOKEN_ENCODER", None)
    monkeypatch.setattr(embeddings, "_TIKTOKEN_ENCODER_TRIED", False)
    monkeypatch.setattr(embeddings.tiktoken, "get_encoding", lambda name: name)
    with caplog.at_level(logging.INFO, logger=embeddings.logger.name):
        assert [embeddings._get_tiktoken_encoder() for _ in range(2)] == ["cl100k_base"] * 2
    lines = [r.message for r in caplog.records if "tiktoken encoder loaded" in r.message]
    assert len(lines) == 1 and re.fullmatch(r"tiktoken encoder loaded ms=\d+", lines[0])

"""Capture the intake module's standalone stderr in a fresh, offline interpreter."""

import logging
import os
import runpy
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import pytest

EMAIL = "intake-fixture@example.invalid"
JOB = "abcdfeda-abcd-4dec-8afe-abcdefadcafe"
ROUTE = "/intake/meeting%20notes/"
TARGET = ROUTE + quote(EMAIL, safe="")
MASK = "[REDACTED]"


async def _offline_pool(*args, **kwargs):
    logging.getLogger("asyncpg.fixture").info("pool info marker")
    logging.getLogger("asyncpg.fixture").warning("pool contact %s", EMAIL)
    logging.getLogger("zantara.intake.worker").warning(
        "job %s stage=classify outcome=retry target=%s", JOB, TARGET
    )
    raise RuntimeError(f"offline pool failure contact={EMAIL} target={TARGET}")


def _probe(mode):
    if mode == "import":
        handle = logging.Handler.handle
        handlers = list(logging.getLogger().handlers)
        import backend.services.intake.worker  # noqa: F401

        assert logging.Handler.handle is handle
        assert logging.getLogger().handlers == handlers
        return

    import asyncpg

    asyncpg.create_pool = _offline_pool
    runpy.run_module("backend.services.intake.worker", run_name="__main__", alter_sys=True)


def _run(mode, level):
    return subprocess.run(
        [sys.executable, __file__, mode],
        text=True,
        capture_output=True,
        timeout=20,
        check=False,
        env={
            **os.environ,
            "PYTHONPATH": str(Path(__file__).resolve().parents[4]),
            "INTAKE_LOG_LEVEL": level,
            "INTAKE_DATABASE_URL": "postgresql://fixture@127.0.0.1:1/offline",
        },
    )


def test_import_leaves_host_logging_alone():
    result = _run("import", "INFO")
    assert result.returncode == 0, result.stderr
    assert result.stdout == result.stderr == ""


@pytest.mark.parametrize("level", ["INFO", "WARNING"])
def test_standalone_worker_stderr(level):
    result = _run("worker", level)
    assert result.returncode == 1
    assert result.stdout == ""
    output = result.stderr
    assert EMAIL not in output and quote(EMAIL, safe="") not in output
    assert ("INFO asyncpg.fixture pool info marker" in output) == (level == "INFO")
    assert output.count(f"WARNING asyncpg.fixture pool contact {MASK}") == 1
    assert output.count(f"job {JOB} stage=classify outcome=retry target={ROUTE}{MASK}") == 1
    assert output.count("CRITICAL zantara.intake.worker intake worker terminated unexpectedly") == 1
    assert output.count("Traceback (most recent call last):") == 1
    assert f"RuntimeError: offline pool failure contact={MASK} target={ROUTE}{MASK}" in output


if __name__ == "__main__":
    _probe(sys.argv[1])

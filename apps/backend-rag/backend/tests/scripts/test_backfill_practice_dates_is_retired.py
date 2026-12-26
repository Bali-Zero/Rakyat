"""The script that invented the expiry of the practices refuses to run and opens no connection."""

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "ops" / "backfill_practice_dates.py"


def test_it_refuses_and_touches_no_database():
    ran = subprocess.run(
        [sys.executable, "-I", str(SCRIPT)],
        env={"DATABASE_URL": "postgresql://nobody@127.0.0.1:1/never"},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert ran.returncode == 1
    assert "Nothing was written" in ran.stderr
    assert ran.stdout == ""
    source = SCRIPT.read_text()
    assert "asyncpg" not in source and "UPDATE" not in source

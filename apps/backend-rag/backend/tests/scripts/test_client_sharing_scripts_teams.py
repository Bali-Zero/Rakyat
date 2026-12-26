"""The two scripts that share out clients give none to a person who left (owner order 2026-12-26).

The scripts are read, not imported: they ask for a database.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"


@pytest.mark.parametrize("name", ["assign_unassigned_clients.py", "crm_b1_data_quality.py"])
def test_a_person_who_left_is_not_in_the_team_that_gets_clients(name: str) -> None:
    source = (_SCRIPTS / name).read_text(encoding="utf-8")
    team = source.split("SETUP_TEAM = [")[1].split("]")[0]
    assert "surya@balizero.com" in team
    assert "sahira@" not in team

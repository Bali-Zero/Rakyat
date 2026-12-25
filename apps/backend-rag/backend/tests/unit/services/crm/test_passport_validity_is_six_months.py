"""The passport of a KITAS applicant must be valid for at least 6 months, not 18.

Source: imigrasi.go.id, the official page of every KITAS code on the price list (E23, E28A, E30A, E30B, E31A to E31H,
E31J, E33, E33E, E33F, E33G), read on 2026-12-25: "Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan". The
pages of D1 and D12 ask the same of the travel document. Permenkumham 22/2023, amended by 11/2024, says 6 months in
articles 24, 27, 28, 30, 32 and 33.
"""

from __future__ import annotations

import ast
from pathlib import Path

from backend.services.crm.welcome.welcome_practice_service import _build_html
from backend.services.crm.welcome.welcome_templates import PRACTICE_DOCUMENT_CHECKLISTS

_SCRIPTS = Path(__file__).resolve().parents[5] / "scripts"
_SIX = "valid for at least 6 more months"


def _strings(script: str) -> list[str]:
    # read with ast: these scripts open connections or write files at import time
    tree = ast.parse((_SCRIPTS / script).read_text(encoding="utf-8"))
    return [
        n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]


def test_the_kickoff_mail_asks_a_kitas_client_for_six_months():
    html = _build_html("en", "Anna", "Our team", "info@balizero.com", 1, "KITAS", "KITAS")
    assert f"Passport (all pages, {_SIX})" in html
    assert "18 months" not in html


def test_no_document_checklist_asks_for_eighteen_months():
    # waiting_documents_service prints this same list in the document request mail
    lines = [line for items in PRACTICE_DOCUMENT_CHECKLISTS.values() for line in items]
    assert [line for line in lines if "valid" in line.lower()] == [f"Passport (all pages, {_SIX})"]


def test_the_list_of_the_team_and_the_card_script_ask_for_six_months():
    for script, count in (("crm_automation_engine.py", 2), ("generate_visa_cards.py", 7)):
        strings = _strings(script)
        assert sum(_SIX in s and s.startswith("Passport") for s in strings) == count, script
        assert not [s for s in strings if "18 months" in s], script

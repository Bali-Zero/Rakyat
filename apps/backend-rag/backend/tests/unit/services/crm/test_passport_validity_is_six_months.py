"""The passport of a KITAS applicant must be valid for at least 6 months, not 18.

Source: imigrasi.go.id, the official page of every KITAS code on the price list (E23, E28A, E30A, E30B, E31A to E31H,
E31J, E33, E33E, E33F, E33G), read on 2026-12-25: "Paspor kebangsaan yang sah dan masih berlaku paling singkat 6 bulan". The
pages of D1 and D12 ask the same; the page of D12 asks 12 months of a travel document that is not a national passport.
Permenkumham 22/2023, amended by 11/2024, says 6 months in articles 34 to 65, on the limited stay visa.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from backend.services.crm.welcome.welcome_practice_service import _build_html
from backend.services.crm.welcome.welcome_templates import PRACTICE_DOCUMENT_CHECKLISTS

_SCRIPTS = Path(__file__).resolve().parents[5] / "scripts"
_SIX = "valid for at least 6 more months"
_VALIDITY = re.compile(r"\d+ (?:more )?(?:months?|years?)")


def _passport_validities(script: str) -> list[list[str]]:
    """The figures of every line about how long a passport must be valid. Read with ast: these scripts open
    connections or write files at import time."""
    tree = ast.parse((_SCRIPTS / script).read_text(encoding="utf-8"))
    lines = [
        n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]
    return [
        _VALIDITY.findall(s)
        for s in lines
        if re.match(r"(?:National )?passport\b.*\bvalid\b", s, re.IGNORECASE)
    ]


def test_the_kickoff_mail_asks_a_kitas_client_for_six_months():
    html = _build_html("en", "Anna", "Our team", "info@balizero.com", 1, "KITAS", "KITAS")
    assert f"Passport (all pages, {_SIX})" in html
    assert "18 months" not in html


def test_no_document_checklist_asks_for_another_validity():
    # waiting_documents_service prints this same list in the document request mail
    lines = [line for items in PRACTICE_DOCUMENT_CHECKLISTS.values() for line in items]
    assert [line for line in lines if "valid" in line.lower()] == [f"Passport (all pages, {_SIX})"]


def test_the_required_documents_of_a_case_ask_for_six_months():
    # kitas, kitas_application and the visit visa, which already said 6
    assert _passport_validities("crm_automation_engine.py") == [
        ["6 more months"],
        ["6 more months"],
        ["6 months"],
    ]


def test_the_cards_drawn_by_the_script_ask_for_six_months():
    found = _passport_validities("generate_visa_cards.py")
    assert sorted(found) == [["6 more months"]] * 7 + [
        ["6 more months", "12 months"]
    ]  # the last one is D12

"""Service cards, batch 4 (migration 414, the company block): the file against its reviewed list.

Parsed, not executed: the executed form is ``tests/db/test_service_cards_batch4_pg.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
FIXTURE = FIXTURES / "company_cards_batch4.json"
EARLIER = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
    "visa_cards_batch3.json",
)
MIGRATION = (
    Path(__file__).resolve().parents[4] / "db" / "migrations_v2" / "414_service_cards_company.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this batch, not a credential.
BATCH_SHA256 = (
    "b1983c912f80fbde478cde12e0643d093097333f510dff799ea2e4662ae54190"  # pragma: allowlist secret
)
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")
CODES = [
    "company_pt_pma",
    "company_revision",
    "company_revision_akta",
    "company_dissolving",
    "company_slhs",
    "company_sls_hotel",
    "company_sls_villa",
    "company_alcohol_bc",
]
ASKED_OF_EVERY_CLIENT = [1, 0, 0, 1, 3, 6, 6, 3]
REVISIONS = ("company_revision", "company_revision_akta")

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|true|false|\d+")
_CODE_LINE = re.compile(r"^    '([a-z0-9_]+)',?$")


def _batch() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["cards"]


def _by_code() -> dict[str, dict]:
    return {c["code"]: c for c in _batch()}


def _halves() -> tuple[str, str]:
    forward, rollback = MIGRATION.read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _statements(half: str) -> list[str]:
    """The statements of a half, comment lines dropped."""
    code = "\n".join(line for line in half.splitlines() if not line.lstrip().startswith("--"))
    return [s.strip() for s in code.split(";\n") if s.strip()]


def _parse_row(line: str) -> list:
    body = line.strip().rstrip(",")
    assert body.startswith("(") and body.endswith(")"), line
    values: list = []
    for tok in _TOKEN.findall(body[1:-1]):
        if tok == "NULL":
            values.append(None)
        elif tok[0] == "'":
            values.append(tok[1:-1].replace("''", "'"))
        else:
            values.append(int(tok))
    return values


def _rows(statement: str) -> list[list]:
    return [_parse_row(line) for line in statement.splitlines() if line.startswith("    ('")]


def _forward() -> tuple[str, str]:
    cards, documents = _statements(_halves()[0])
    assert cards.startswith("INSERT INTO service_cards"), cards[:80]
    assert documents.startswith("INSERT INTO service_card_documents"), documents[:80]
    return cards, documents


def _code_lists(sql: str) -> list[list[str]]:
    """Every ``pt.code IN (...)`` list of a half, in order."""
    lists: list[list[str]] = []
    current: list[str] | None = None
    for line in sql.splitlines():
        if line.rstrip().endswith("pt.code IN ("):
            current = []
        elif current is not None:
            match = _CODE_LINE.match(line)
            if match:
                current.append(match.group(1))
            else:
                lists.append(current)
                current = None
    return lists


def _earlier_cards() -> list[dict]:
    cards: list[dict] = []
    for name in EARLIER:
        cards += json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]
    return cards


def _asked(card: dict) -> list[dict]:
    return [d for d in card["documents"] if d["condition_text"] is None]


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == BATCH_SHA256
    assert f"(sha256 {BATCH_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_forward_card_rows_equal_the_reviewed_cards() -> None:
    cards, _ = _forward()
    assert _rows(cards) == [
        [c["code"], c["block"], c["visa_type_code"], c["stage"]] for c in _batch()
    ]
    assert {c["visa_type_code"] for c in _batch()} == {None}
    assert "true, 'migration_414'" in cards
    assert all(c["active"] is True for c in _batch())


def test_forward_document_rows_equal_the_reviewed_list_per_card_in_order() -> None:
    _, documents = _forward()
    assert _rows(documents) == [
        [c["code"], *(d[k] for k in STORED), position]
        for c in _batch()
        for position, d in enumerate(c["documents"], start=1)
    ]
    assert len(_rows(documents)) == 45


def test_every_statement_is_scoped_to_exactly_the_eight_codes_of_the_batch() -> None:
    forward, rollback = _halves()
    codes = [c["code"] for c in _batch()]
    assert codes == CODES
    assert len(codes) == len(set(codes)) == 8
    cards, documents = _forward()
    assert sorted({row[0] for row in _rows(cards)}) == sorted(codes)
    assert sorted({row[0] for row in _rows(documents)}) == sorted(codes)
    assert _code_lists(forward) == []
    assert [sorted(codes_) for codes_ in _code_lists(rollback)] == [sorted(codes)] * 3


def test_no_code_of_the_batch_is_a_card_of_an_earlier_batch() -> None:
    earlier = {c["code"] for c in _earlier_cards()}
    assert earlier
    assert not earlier & set(CODES)


def test_rows_fit_the_columns_and_the_checks_of_396() -> None:
    for card in _batch():
        assert (card["block"], card["stage"]) == ("company", "new"), card["code"]
        keys = [d["document_type"] for d in card["documents"]]
        assert keys and len(keys) == len(set(keys)), card["code"]
        for d in card["documents"]:
            where = (card["code"], d["document_type"])
            assert re.fullmatch(r"[a-z][a-z0-9_]{1,49}", d["document_type"]), where
            assert 0 < len(d["label"]) <= 75, where
            assert d["client_text"].strip(), where
            assert d["provider"] in ("client", "us"), where
            assert d["reuse"] in ("client_file", "fresh"), where
            assert d["source"] in ("official", "house"), where


def test_the_new_document_types_are_exactly_the_keys_no_earlier_card_has() -> None:
    earlier = {d["document_type"] for c in _earlier_cards() for d in c["documents"]}
    used = {d["document_type"] for c in _batch() for d in c["documents"]}
    declared = json.loads(FIXTURE.read_text(encoding="utf-8"))["vocabulary_added"]
    assert set(declared) == used - earlier
    assert not used & earlier
    assert len(declared) == len(used) == 29
    assert all(isinstance(text, str) and text.strip() for text in declared.values())


def test_a_paper_the_firm_drafts_tells_the_client_so() -> None:
    seen = 0
    for card in _batch():
        for d in card["documents"]:
            if d["provider"] == "us":
                seen += 1
                assert "we prepare" in d["client_text"].lower(), (card["code"], d["document_type"])
    assert seen


def test_a_conditional_row_opens_with_its_condition_and_no_other_row_does() -> None:
    for card in _batch():
        for d in card["documents"]:
            where = (card["code"], d["document_type"])
            condition = d["condition_text"]
            assert condition is None or condition.startswith("only when "), where
            assert d["client_text"].startswith("Only if ") is (condition is not None), where
            if condition is None:
                assert not d["client_text"].lstrip().startswith("Only if"), where


def test_the_client_text_carries_no_staff_only_wording_and_no_price() -> None:
    banned = re.compile(
        r"\bPasal\b|\bArt\.|\bArticle\b|\bRp\b|\bhouse practice\b|\bfact check\b", re.IGNORECASE
    )
    amount = re.compile(r"\b(?:Rp|IDR|USD)\s*\d", re.IGNORECASE)
    for card in _batch():
        for d in card["documents"]:
            where = (card["code"], d["document_type"])
            for field in ("client_text", "label"):
                assert not banned.search(d[field]), where
                assert not amount.search(d[field]), where


def test_the_paired_cards_ask_the_same_documents() -> None:
    cards = _by_code()
    assert cards["company_revision"]["documents"] == cards["company_revision_akta"]["documents"]
    assert cards["company_revision"]["documents"]
    hotel, villa = cards["company_sls_hotel"], cards["company_sls_villa"]
    assert _asked(hotel) == _asked(villa)
    assert len(_asked(hotel)) == 6
    conditional = lambda card: [d for d in card["documents"] if d["condition_text"]]  # noqa: E731
    assert len(conditional(hotel)) == len(conditional(villa)) == 2
    assert conditional(hotel) != conditional(villa)


def test_only_the_two_revision_cards_ask_nothing_of_every_client() -> None:
    # A decision, not an accident: a revision is entirely "only when", staff add rows one by one.
    cards = _by_code()
    assert [len(_asked(c)) for c in _batch()] == ASKED_OF_EVERY_CLIENT
    for code in REVISIONS:
        assert _asked(cards[code]) == [], code
    for code, card in cards.items():
        if code not in REVISIONS:
            assert _asked(card), code
    assert sum(len(_asked(c)) for c in _batch()) == 20


GROUPS = {
    "inspection": (
        "nppbkc_location_inspection_request",
        "premises_site_plan",
        "premises_floor_plan",
        "building_permit",
    ),
    "renewal": ("nppbkc_certificate", "slhs_certificate", "building_permit_or_slf"),
    "new_registration": (
        "nppbkc_application_letter",
        "nppbkc_presentation_readiness_letter",
        "nitku_registration_proof",
        "nppbkc_sworn_statement",
    ),
}


def test_the_batch_has_nine_condition_sentences_each_naming_one_case() -> None:
    sentences = {
        d["condition_text"] for c in _batch() for d in c["documents"] if d["condition_text"]
    }
    assert len(sentences) == 9
    assert not [s for s in sentences if ", or " in s], "a sentence joins two cases"
    alcohol = {d["document_type"]: d for d in _by_code()["company_alcohol_bc"]["documents"]}
    used = {d["condition_text"] for d in alcohol.values() if d["condition_text"]}
    assert len(used) == 3
    assert set().union(*GROUPS.values()) == {k for k, d in alcohol.items() if d["condition_text"]}
    for name, keys in GROUPS.items():
        assert len({alcohol[k]["condition_text"] for k in keys}) == 1, name
    assert len({alcohol[keys[0]]["condition_text"] for keys in GROUPS.values()}) == 3


def test_the_migration_is_data_only_and_never_deletes_by_code_alone() -> None:
    forward, rollback = _halves()
    assert MIGRATION.read_text(encoding="utf-8").startswith("-- depends: 396\n")
    code_sql = "\n".join(_statements(forward) + _statements(rollback))
    statements_only = "\n".join(
        line for line in code_sql.splitlines() if not line.startswith("    ('")
    )
    for word in ("CREATE ", "ALTER ", "DROP ", "TRUNCATE ", "GRANT "):
        assert word not in statements_only.upper(), word
    cards, documents = _forward()
    assert (
        "JOIN service_cards sc ON sc.practice_type_id = pt.id AND sc.updated_by = 'migration_414'"
        in documents
    )
    assert "ON CONFLICT (practice_type_id) DO NOTHING" in cards
    statements = _statements(rollback)
    assert len(statements) == 3
    for statement in statements:
        assert "created_by" in statement, statement[:80]
    assert statements[0].startswith("UPDATE service_cards")
    assert statements[1].startswith("DELETE FROM service_cards")
    assert "created_by IS DISTINCT FROM 'migration_414'" in statements[1]
    assert "<>" not in statements[1]
    assert statements[2].startswith("DELETE FROM service_card_documents")
    assert "d.created_by = 'migration_414'" in statements[2]

"""Service cards, batch 5 (migration 417, the first card of the tax block): the file against its list.

Parsed, not executed: the executed form is ``tests/db/test_service_cards_batch5_pg.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
FIXTURE = FIXTURES / "tax_cards_batch5.json"
EARLIER = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
    "visa_cards_batch3.json",
    "company_cards_batch4.json",
)
MIGRATION = (
    Path(__file__).resolve().parents[4] / "db" / "migrations_v2" / "417_service_cards_tax.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this batch, not a credential.
BATCH_SHA256 = (
    "3bce68e2e452048a14b9862de939dcfa1499f3c7e76eb8243e5c6efe37e2a1e3"  # pragma: allowlist secret
)
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")
CODE = "tax_annual_company"
KEYS = ["financial_statement", "withholding_slip_received"]
LABELS = [
    "Income statement and balance sheet for the tax year",
    "Income tax withholding or collection slips received",
]

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|true|false|\d+")
_CODE_LINE = re.compile(r"^    '([a-z0-9_]+)',?$")


def _batch() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["cards"]


def _card() -> dict:
    (card,) = _batch()
    return card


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


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == BATCH_SHA256
    assert f"(sha256 {BATCH_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_the_batch_is_one_active_tax_card_with_two_rows_asked_of_every_client() -> None:
    card = _card()
    assert card["code"] == "tax_annual_company"
    assert (card["block"], card["stage"], card["visa_type_code"]) == ("tax", "new", None)
    assert card["active"] is True
    assert [d["document_type"] for d in card["documents"]] == [
        "financial_statement",
        "withholding_slip_received",
    ]
    assert [d["label"] for d in card["documents"]] == [
        "Income statement and balance sheet for the tax year",
        "Income tax withholding or collection slips received",
    ]
    for d in card["documents"]:
        assert d["condition_text"] is None, d["document_type"]
        assert (d["provider"], d["source"], d["reuse"]) == ("client", "official", "fresh")


def test_forward_card_rows_equal_the_reviewed_card() -> None:
    cards, _ = _forward()
    assert _rows(cards) == [["tax_annual_company", "tax", None, "new"]]
    assert "true, 'migration_417'" in cards


def test_forward_document_rows_equal_the_reviewed_list_in_order() -> None:
    _, documents = _forward()
    assert _rows(documents) == [
        [CODE, *(d[k] for k in STORED), position]
        for position, d in enumerate(_card()["documents"], start=1)
    ]
    assert len(_rows(documents)) == 2
    assert [row[1] for row in _rows(documents)] == KEYS
    assert [row[2] for row in _rows(documents)] == LABELS
    assert [row[-1] for row in _rows(documents)] == [1, 2]


def test_every_statement_is_scoped_to_exactly_the_one_code_of_the_batch() -> None:
    forward, rollback = _halves()
    assert [c["code"] for c in _batch()] == [CODE]
    cards, documents = _forward()
    assert {row[0] for row in _rows(cards)} == {CODE}
    assert {row[0] for row in _rows(documents)} == {CODE}
    assert _code_lists(forward) == []
    assert _code_lists(rollback) == [[CODE]] * 3


def test_the_code_is_not_a_card_of_an_earlier_batch() -> None:
    earlier = {c["code"] for c in _earlier_cards()}
    assert earlier
    assert CODE not in earlier


def test_rows_fit_the_columns_and_the_checks_of_396() -> None:
    card = _card()
    keys = [d["document_type"] for d in card["documents"]]
    assert len(keys) == len(set(keys))
    for d in card["documents"]:
        where = (card["code"], d["document_type"])
        assert re.fullmatch(r"[a-z][a-z0-9_]{1,49}", d["document_type"]), where
        assert 0 < len(d["label"]) <= 75, where
        assert d["client_text"].strip(), where
        assert d["provider"] in ("client", "us"), where
        assert d["reuse"] in ("client_file", "fresh"), where
        assert d["source"] in ("official", "house"), where


def test_the_two_document_types_are_new_and_exactly_the_declared_vocabulary() -> None:
    earlier = {d["document_type"] for c in _earlier_cards() for d in c["documents"]}
    used = {d["document_type"] for d in _card()["documents"]}
    declared = json.loads(FIXTURE.read_text(encoding="utf-8"))["vocabulary_added"]
    assert used == set(KEYS)
    assert set(declared) == used - earlier == set(KEYS)
    assert not used & earlier
    assert all(isinstance(text, str) and text.strip() for text in declared.values())


def test_the_client_text_carries_no_staff_only_wording_and_no_price() -> None:
    banned = re.compile(
        r"\bPasal\b|\bArt\.|\bArticle\b|\bRp\b|\bhouse practice\b|\bfact check\b", re.IGNORECASE
    )
    amount = re.compile(r"\b(?:Rp|IDR|USD)\s*\d", re.IGNORECASE)
    for d in _card()["documents"]:
        for field in ("client_text", "label"):
            assert not banned.search(d[field]), d["document_type"]
            assert not amount.search(d[field]), d["document_type"]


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
        "JOIN service_cards sc ON sc.practice_type_id = pt.id AND sc.updated_by = 'migration_417'"
        in documents
    )
    assert "ON CONFLICT (practice_type_id) DO NOTHING" in cards
    statements = _statements(rollback)
    assert len(statements) == 3
    for statement in statements:
        assert "created_by" in statement, statement[:80]
    assert statements[0].startswith("UPDATE service_cards")
    assert statements[1].startswith("DELETE FROM service_cards")
    assert "created_by IS DISTINCT FROM 'migration_417'" in statements[1]
    assert "<>" not in statements[1]
    assert statements[2].startswith("DELETE FROM service_card_documents")
    assert "d.created_by = 'migration_417'" in statements[2]

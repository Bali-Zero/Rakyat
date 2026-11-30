"""Service cards, batch 3 (migration 411): the file against its reviewed list.

Parsed, not executed: the executed form is ``tests/db/test_service_cards_batch3_pg.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
FIXTURE = FIXTURES / "visa_cards_batch3.json"
EARLIER = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
)
MIGRATION = (
    Path(__file__).resolve().parents[4] / "db" / "migrations_v2" / "411_service_cards_batch_3.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this batch, not a credential.
BATCH_SHA256 = (
    "8541cb55db7176dc55c6a525e0c586a997a3722e0d1600374a6c91ffff0f31eb"  # pragma: allowlist secret
)
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")
NOT_ASKED_OF_EVERYONE = ("other_passport_5yr", "other_epassport_5yr")
TEN_YEAR = ("other_passport_10yr", "other_epassport_10yr")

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


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == BATCH_SHA256
    assert f"(sha256 {BATCH_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_forward_card_rows_equal_the_reviewed_cards() -> None:
    cards, _ = _forward()
    assert _rows(cards) == [
        [c["code"], c["block"], c["visa_type_code"], c["stage"]] for c in _batch()
    ]
    assert [c["visa_type_code"] for c in _batch()] == [None] * 7
    assert "true, 'migration_411'" in cards
    assert all(c["active"] is True for c in _batch())


def test_forward_document_rows_equal_the_reviewed_list_per_card_in_order() -> None:
    _, documents = _forward()
    assert _rows(documents) == [
        [c["code"], *(d[k] for k in STORED), position]
        for c in _batch()
        for position, d in enumerate(c["documents"], start=1)
    ]
    assert len(_rows(documents)) == 86


def test_every_statement_is_scoped_to_exactly_the_seven_codes() -> None:
    forward, rollback = _halves()
    codes = [c["code"] for c in _batch()]
    assert len(codes) == len(set(codes)) == 7
    cards, documents = _forward()
    assert sorted({row[0] for row in _rows(cards)}) == sorted(codes)
    assert sorted({row[0] for row in _rows(documents)}) == sorted(codes)
    assert _code_lists(forward) == []
    assert [sorted(codes_) for codes_ in _code_lists(rollback)] == [sorted(codes)] * 3


def test_the_batch_creates_cards_and_replaces_none() -> None:
    earlier = {c["code"] for c in _earlier_cards()}
    assert earlier
    assert not earlier & {c["code"] for c in _batch()}


def test_rows_fit_the_columns_and_the_checks_of_396() -> None:
    for card in _batch():
        assert (card["block"], card["stage"]) == ("visa", "new"), card["code"]
        keys = [d["document_type"] for d in card["documents"]]
        assert keys and len(keys) == len(set(keys)), card["code"]
        for d in card["documents"]:
            where = (card["code"], d["document_type"])
            assert re.fullmatch(r"[a-z][a-z0-9_]{1,49}", d["document_type"]), where
            assert 0 < len(d["label"]) <= 75, where
            assert d["client_text"].strip(), where
            assert d["provider"] in ("client", "us", "sponsor"), where
            assert d["reuse"] in ("client_file", "fresh"), where
            assert d["source"] in ("official", "house"), where


def test_the_new_document_types_are_exactly_the_keys_no_earlier_card_has() -> None:
    earlier = {d["document_type"] for c in _earlier_cards() for d in c["documents"]}
    used = {d["document_type"] for c in _batch() for d in c["documents"]}
    declared = json.loads(FIXTURE.read_text(encoding="utf-8"))["vocabulary_added"]
    assert set(declared) == used - earlier
    assert all(isinstance(text, str) and text.strip() for text in declared.values())


def test_a_paper_the_firm_drafts_tells_the_client_so() -> None:
    drafted = re.compile(r"\bWe prepare\b")
    seen = 0
    for card in _batch():
        for d in card["documents"]:
            if d["provider"] == "us":
                seen += 1
                assert drafted.search(d["client_text"]), (card["code"], d["document_type"])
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


def test_the_client_text_carries_no_staff_only_wording() -> None:
    banned = re.compile(
        r"\bPasal\b|\bArt\.|\bArticle\b|\bRp\b|\bhouse practice\b|\bfact check\b", re.IGNORECASE
    )
    for card in _batch():
        for d in card["documents"]:
            assert not banned.search(d["client_text"]), (card["code"], d["document_type"])
            assert not banned.search(d["label"]), (card["code"], d["document_type"])


def test_the_paired_cards_ask_the_same_documents() -> None:
    cards = _by_code()
    for a, b in (
        ("visa_c22_internship_60d", "visa_c22_internship_180d"),
        ("other_passport_5yr", "other_epassport_5yr"),
        ("other_passport_10yr", "other_epassport_10yr"),
    ):
        assert cards[a]["documents"] == cards[b]["documents"], (a, b)
        assert cards[a]["documents"]


def test_a_ten_year_passport_card_has_no_row_of_a_child_under_17() -> None:
    cards = _by_code()
    for code in TEN_YEAR:
        documents = cards[code]["documents"]
        keys = {d["document_type"] for d in documents}
        assert not keys & {"birth_certificate", "parent_id_cards", "parent_passport"}, code
        assert not [d for d in documents if "under 17" in d["client_text"]], code
        asked = [d for d in documents if d["condition_text"] is None]
        assert [d["document_type"] for d in asked] == ["id_card"], code
        assert "17 or older, or married" in asked[0]["client_text"], code


def test_only_the_two_five_year_passport_cards_ask_nothing_of_every_applicant() -> None:
    # A decision, not an accident: a new passport and a replacement, an adult and a child, ask
    # different papers, so no paper is asked of everyone on these two cards.
    for card in _batch():
        asked = [d for d in card["documents"] if d["condition_text"] is None]
        if card["code"] in NOT_ASKED_OF_EVERYONE:
            assert not asked, card["code"]
        else:
            assert asked, card["code"]


def test_the_migration_is_data_only_and_never_deletes_by_code_alone() -> None:
    forward, rollback = _halves()
    assert MIGRATION.read_text(encoding="utf-8").startswith("-- depends: 396\n")
    code_sql = "\n".join(_statements(forward) + _statements(rollback))
    statements_only = "\n".join(
        line for line in code_sql.splitlines() if not line.startswith("    ('")
    )
    for word in ("CREATE ", "ALTER ", "DROP ", "TRUNCATE ", "GRANT "):
        assert word not in statements_only.upper(), word
    _, documents = _forward()
    assert (
        "JOIN service_cards sc ON sc.practice_type_id = pt.id AND sc.updated_by = 'migration_411'"
        in (documents)
    )
    assert "ON CONFLICT (practice_type_id) DO NOTHING" in _forward()[0]
    statements = _statements(rollback)
    assert len(statements) == 3
    for statement in statements:
        assert "created_by" in statement, statement[:80]
    assert statements[1].startswith("DELETE FROM service_cards")
    assert "created_by IS DISTINCT FROM 'migration_411'" in statements[1]
    assert "<>" not in statements[1]
    assert statements[2].startswith("DELETE FROM service_card_documents")
    assert "d.created_by = 'migration_411'" in statements[2]

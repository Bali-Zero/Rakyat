"""Service cards, batch 2 of the held cards (migration 408): the file against its reviewed list.

Parsed, not executed: the executed form is ``tests/db/test_service_cards_batch2_pg.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
FIXTURE = HERE / "fixtures" / "visa_cards_batch2.json"
SEED_396 = HERE / "fixtures" / "visa_cards_seed.json"
MIGRATION = (
    Path(__file__).resolve().parents[4]
    / "db"
    / "migrations_v2"
    / "408_service_cards_held_batch_2.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this batch, not a credential.
BATCH_SHA256 = (
    "9f6b73143f938b3b59f9a8fa3d7ebce3dffeb30cf350386ad23b0b2d04d3e241"  # pragma: allowlist secret
)
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|true|false|\d+")
_CODE_LINE = re.compile(r"^    '([a-z0-9_]+)',?$")


def _batch() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["cards"]


def _seed_396() -> dict[str, dict]:
    cards = json.loads(SEED_396.read_text(encoding="utf-8"))["cards"]
    return {c["code"]: c for c in cards}


def _halves() -> tuple[str, str]:
    forward, rollback = MIGRATION.read_text(encoding="utf-8").split(MARK)
    return forward, rollback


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


def _doc_rows(sql: str) -> list[list]:
    return [_parse_row(line) for line in sql.splitlines() if line.startswith("    ('")]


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


def _expected(cards: list[dict], documents_of) -> list[list]:
    return [
        [c["code"], *(d[k] for k in STORED), position]
        for c in cards
        for position, d in enumerate(documents_of(c), start=1)
    ]


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    digest = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    assert digest == BATCH_SHA256
    assert f"(sha256 {BATCH_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_forward_rows_equal_the_reviewed_list() -> None:
    forward, _ = _halves()
    assert _doc_rows(forward) == _expected(_batch(), lambda c: c["documents"])


def test_rollback_rows_equal_what_396_seeded_for_the_same_cards() -> None:
    _, rollback = _halves()
    seed = _seed_396()
    cards = [seed[c["code"]] for c in _batch()]
    assert _doc_rows(rollback) == _expected(cards, lambda c: c["documents"])


def test_every_statement_is_scoped_to_exactly_the_batch() -> None:
    forward, rollback = _halves()
    codes = [c["code"] for c in _batch()]
    assert len(codes) == len(set(codes)) == 25
    assert _code_lists(forward) == [codes, codes, codes]
    assert _code_lists(rollback) == [codes, codes]
    for statement in re.split(r";\s*\n", forward + rollback):
        if re.match(r"\s*(?:--[^\n]*\n\s*)*(DELETE|UPDATE)\b", statement, re.IGNORECASE):
            assert "pt.code IN (" in statement, statement[:120]


def test_the_batch_is_made_of_cards_396_left_inactive_and_keeps_their_link_to_the_law() -> None:
    seed = _seed_396()
    for card in _batch():
        was = seed[card["code"]]
        assert was["active"] is False, card["code"]
        assert card["active"] is True, card["code"]
        assert (card["block"], card["visa_type_code"], card["stage"]) == (
            was["block"],
            was["visa_type_code"],
            was["stage"],
        ), card["code"]


def test_rows_fit_the_columns_and_the_checks_of_396() -> None:
    for card in _batch():
        assert card["documents"], card["code"]
        keys = [d["document_type"] for d in card["documents"]]
        assert len(keys) == len(set(keys)), card["code"]
        for d in card["documents"]:
            where = (card["code"], d["document_type"])
            # The pattern the document-request loop accepts for a document type.
            assert re.fullmatch(r"[a-z][a-z0-9_]{1,49}", d["document_type"]), where
            # A label is one line of a list: kept well under the column's 100.
            assert 0 < len(d["label"]) <= 75, where
            assert d["client_text"].strip(), where
            assert d["provider"] in ("client", "us", "sponsor"), where
            assert d["reuse"] in ("client_file", "fresh"), where
            assert d["source"] in ("official", "house"), where
            condition = d["condition_text"]
            assert condition is None or condition.startswith("only when "), where
            # A conditional row opens by telling the client when it applies; no other row does.
            assert d["client_text"].startswith("Only if ") is (condition is not None), where


def test_every_card_of_the_batch_asks_at_least_one_document_of_every_applicant() -> None:
    for card in _batch():
        assert any(d["condition_text"] is None for d in card["documents"]), card["code"]


def test_a_dependent_practice_asks_the_family_papers_of_every_applicant() -> None:
    # The dependent product is the spouse and the children of a foreigner who holds a stay permit:
    # the relative's permit, the relative's passport and a marriage certificate are never
    # conditional there, or a new practice would be seeded without them.
    cards = {c["code"]: {d["document_type"]: d for d in c["documents"]} for c in _batch()}
    dependent = sorted(code for code in cards if "_dependent_" in code)
    assert len(dependent) == 5
    for code in dependent:
        for key in ("family_member_permit", "family_member_passport", "marriage_certificate"):
            assert cards[code][key]["condition_text"] is None, (code, key)


def test_the_new_document_types_are_exactly_the_keys_no_earlier_card_has() -> None:
    fixtures = HERE / "fixtures"
    earlier: set[str] = set()
    for name in (
        "visa_cards_seed.json",
        "visa_cards_batch1.json",
        "visa_cards_batch1_followup.json",
    ):
        for card in json.loads((fixtures / name).read_text(encoding="utf-8"))["cards"]:
            earlier |= {d["document_type"] for d in card["documents"]}
    used = {d["document_type"] for card in _batch() for d in card["documents"]}
    declared = json.loads(FIXTURE.read_text(encoding="utf-8"))["vocabulary_added"]
    assert set(declared) == used - earlier
    assert all(isinstance(text, str) and text.strip() for text in declared.values())


def test_a_paper_the_firm_drafts_tells_the_client_so() -> None:
    drafted = re.compile(r"\b[Ww]e (prepare|and your employer arrange)\b")
    for card in _batch():
        for d in card["documents"]:
            if d["provider"] == "us":
                assert drafted.search(d["client_text"]), (card["code"], d["document_type"])


def test_the_client_text_carries_no_staff_only_wording() -> None:
    banned = re.compile(
        r"\bPasal\b|\bArt\.|\bArticle\b|\bRp\b|\bhouse practice\b|\bfact check\b", re.IGNORECASE
    )
    for card in _batch():
        for d in card["documents"]:
            assert not banned.search(d["client_text"]), (card["code"], d["document_type"])
            assert not banned.search(d["label"]), (card["code"], d["document_type"])


def test_the_migration_is_data_only_and_keeps_reviewer_rows() -> None:
    forward, rollback = _halves()
    code_sql = "\n".join(
        line for line in (forward + rollback).splitlines() if not line.lstrip().startswith("--")
    )
    statements_only = "\n".join(
        line for line in code_sql.splitlines() if not line.startswith("    ('")
    )
    for word in ("CREATE ", "ALTER ", "DROP ", "TRUNCATE ", "GRANT "):
        assert word not in statements_only.upper(), word
    assert "visa_type_code" not in statements_only.lower()
    assert MIGRATION.read_text(encoding="utf-8").startswith("-- depends: 396\n")
    # Exactly four statements, the cards first: the lock order of the document-request loop.
    activate, delete, insert, move = [s for s in forward.split(";\n") if s.strip()]
    assert "UPDATE service_cards sc" in activate
    assert "SET active = true, updated_by = 'migration_408'" in activate
    assert "DELETE FROM service_card_documents" in delete and "d.source <> 'request'" in delete
    assert "ON CONFLICT (practice_type_id, document_type) DO NOTHING" in insert
    assert "v.sort_order, true, 'migration_408'" in insert
    assert "JOIN service_cards sc ON sc.practice_type_id = pt.id" in insert
    assert "SET sort_order = d.sort_order + listed.last_position" in move
    assert "WHERE l.created_by = 'migration_408'" in move and "d.source = 'request'" in move
    assert len([s for s in rollback.split(";\n") if s.strip()]) == 3
    assert "SET active = false, updated_by = 'migration_396', updated_at = now()" in rollback
    assert "d.created_by = 'migration_408'" in rollback
    assert "v.sort_order, true, 'migration_396'" in rollback
    # The rollback restores rows only for a practice type that has a card.
    assert "JOIN service_cards sc ON sc.practice_type_id = pt.id" in rollback

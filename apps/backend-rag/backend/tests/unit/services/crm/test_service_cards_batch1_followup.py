"""Service cards, follow-up to batch 1 (migration 406): the file against its reviewed list.

Twelve cards of migration 405 get a corrected list. Parsed, not executed: the executed form is
``tests/db/test_service_cards_batch1_followup_pg.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
FIXTURE = HERE / "fixtures" / "visa_cards_batch1_followup.json"
BATCH_1 = HERE / "fixtures" / "visa_cards_batch1.json"
MIGRATION = (
    Path(__file__).resolve().parents[4]
    / "db"
    / "migrations_v2"
    / "406_service_cards_batch_1_followup.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this follow-up, not a credential.
BATCH_SHA256 = (
    "bef647064f69e8dff34e310929eadb591e9de19bfc34cacaefd6753bebb8e796"  # pragma: allowlist secret
)
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|true|false|\d+")
_CODE_LINE = re.compile(r"^    '([a-z0-9_]+)',?$")


def _batch() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["cards"]


def _batch_1() -> dict[str, dict]:
    cards = json.loads(BATCH_1.read_text(encoding="utf-8"))["cards"]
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


def test_rollback_rows_equal_what_405_gave_the_same_cards() -> None:
    _, rollback = _halves()
    before = _batch_1()
    cards = [before[c["code"]] for c in _batch()]
    assert _doc_rows(rollback) == _expected(cards, lambda c: c["documents"])


def test_every_statement_is_scoped_to_exactly_the_follow_up() -> None:
    forward, rollback = _halves()
    codes = [c["code"] for c in _batch()]
    assert len(codes) == len(set(codes)) == 12
    assert _code_lists(forward) == [codes, codes, codes]
    assert _code_lists(rollback) == [codes, codes, codes]
    for statement in re.split(r";\s*\n", forward + rollback):
        if re.match(r"\s*(?:--[^\n]*\n\s*)*(DELETE|UPDATE)\b", statement, re.IGNORECASE):
            assert "pt.code IN (" in statement, statement[:120]


def test_the_follow_up_is_made_of_cards_of_batch_1_in_its_order_and_keeps_their_link_to_the_law() -> (
    None
):
    before = _batch_1()
    codes = [c["code"] for c in _batch()]
    assert codes == [code for code in before if code in set(codes)]
    for card in _batch():
        was = before[card["code"]]
        assert card["active"] is True and was["active"] is True, card["code"]
        assert (card["block"], card["visa_type_code"], card["stage"]) == (
            was["block"],
            was["visa_type_code"],
            was["stage"],
        ), card["code"]
        assert card["documents"] != was["documents"], card["code"]


def test_no_document_type_is_new_to_the_cards() -> None:
    known = {d["document_type"] for c in _batch_1().values() for d in c["documents"]}
    used = {d["document_type"] for c in _batch() for d in c["documents"]}
    assert used <= known, sorted(used - known)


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


def test_a_paper_the_firm_drafts_tells_the_client_so() -> None:
    drafted = re.compile(r"\bWe (prepare|and your employer arrange)\b")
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


def _always(card: dict) -> list[str]:
    return [d["document_type"] for d in card["documents"] if d["condition_text"] is None]


def test_the_two_family_products_ask_their_proof_of_every_applicant() -> None:
    cards = {c["code"]: c for c in _batch()}
    for code in ("kitas_spouse_1yr_offshore", "kitas_spouse_2yr_offshore"):
        # Spouse: the foreign spouse of an Indonesian citizen, and nobody else.
        keys = [d["document_type"] for d in cards[code]["documents"]]
        assert {"application_letter", "marriage_certificate"} <= set(_always(cards[code])), code
        assert "family_member_permit" not in keys, code
    for code in ("kitas_dependent_1yr_offshore", "kitas_dependent_2yr_offshore"):
        # Dependent: the foreign spouse and children of a foreigner who holds a stay permit.
        always = set(_always(cards[code]))
        assert {"sponsor_letter", "family_member_permit", "marriage_certificate"} <= always, code
        conditional = [d for d in cards[code]["documents"] if d["condition_text"] is not None]
        assert [d["document_type"] for d in conditional] == ["birth_certificate"], code
    for one, two in (
        ("kitas_spouse_1yr_offshore", "kitas_spouse_2yr_offshore"),
        ("kitas_dependent_1yr_offshore", "kitas_dependent_2yr_offshore"),
    ):
        assert cards[one]["documents"] == cards[two]["documents"], one


def test_the_exit_permits_ask_the_sponsors_two_papers_of_every_applicant() -> None:
    cards = {c["code"]: c for c in _batch()}
    for code in ("other_epo", "other_erp"):
        assert [d["document_type"] for d in cards[code]["documents"]][:2] == [
            "sponsor_letter",
            "sponsor_id",
        ], code
        assert {"sponsor_letter", "sponsor_id"} <= set(_always(cards[code])), code


def test_the_migration_is_data_only_keeps_the_cards_active_and_keeps_reviewer_rows() -> None:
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
    # No statement switches a card on or off: the only "active" is the documents' own column.
    assert not re.search(r"\bactive\s*=", statements_only, re.IGNORECASE)
    assert MIGRATION.read_text(encoding="utf-8").startswith("-- depends: 405\n")
    # Four statements each way, the cards first: the lock order of the document-request loop.
    stamp, delete, insert, move = [s for s in forward.split(";\n") if s.strip()]
    assert "UPDATE service_cards sc" in stamp
    assert "SET updated_by = 'migration_406', updated_at = now()" in stamp
    assert "DELETE FROM service_card_documents" in delete and "d.source <> 'request'" in delete
    assert "ON CONFLICT (practice_type_id, document_type) DO NOTHING" in insert
    assert "v.sort_order, true, 'migration_406'" in insert
    assert "JOIN service_cards sc ON sc.practice_type_id = pt.id" in insert
    assert "SET sort_order = d.sort_order + listed.last_position" in move
    assert "WHERE l.created_by = 'migration_406'" in move and "d.source = 'request'" in move
    unstamp, undo, restore, move_back = [s for s in rollback.split(";\n") if s.strip()]
    assert "UPDATE service_cards sc" in unstamp
    assert "SET updated_by = 'migration_405', updated_at = now()" in unstamp
    assert "DELETE FROM service_card_documents" in undo
    assert "d.created_by = 'migration_406'" in undo
    assert "ON CONFLICT (practice_type_id, document_type) DO NOTHING" in restore
    assert "v.sort_order, true, 'migration_405'" in restore
    assert "JOIN service_cards sc ON sc.practice_type_id = pt.id" in restore
    assert "SET sort_order = d.sort_order + listed.last_position" in move_back
    assert "WHERE l.created_by = 'migration_405'" in move_back
    assert "d.source = 'request'" in move_back

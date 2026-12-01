"""Service cards, second round of corrections (migration 415): the file against its reviewed list.

Parsed, not executed: the executed form is ``tests/db/test_service_cards_round2_415_pg.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
FIXTURE = FIXTURES / "visa_cards_round2.json"
SITUATION = FIXTURES / "situation_413.json"
EARLIER = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
)
BATCH_3 = "visa_cards_batch3.json"
WORDING_409 = "visa_cards_wording_409.json"
MIGRATION = (
    Path(__file__).resolve().parents[4] / "db" / "migrations_v2" / "415_service_cards_round2.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this migration, not a credential.
LIST_SHA256 = (
    "59f4244ff0a5aa911bd42559aec1fce522c71d5a71d9a2362b585e9d3bd21c93"  # pragma: allowlist secret
)
FIELDS = ("label", "client_text", "condition_text", "active")
TEXT_FIELDS = ("label", "client_text", "condition_text")

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|true|false|\d+")

UPDATE_GUARDS = (
    "AND d.source <> 'request'",
    "AND d.label = v.old_label",
    "AND d.client_text = v.old_client_text",
    "AND d.condition_text IS NOT DISTINCT FROM v.old_condition_text::text",
    "AND d.active = v.old_active",
)
NEW_STATE_GUARDS = (
    "d.source <> 'request'",
    "d.label = v.new_label AND d.client_text = v.new_client_text",
    "d.condition_text = v.new_condition_text AND d.active",
)


def _rows() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["rows"]


def _halves() -> tuple[str, str]:
    forward, rollback = MIGRATION.read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _statements(half: str) -> list[str]:
    """The statements of a half, comment lines dropped, split on a `;` outside a quoted text."""
    code = "\n".join(line for line in half.splitlines() if not line.lstrip().startswith("--"))
    statements: list[str] = []
    start, quoted = 0, False
    for position, char in enumerate(code):
        if char == "'":
            quoted = not quoted  # a doubled quote closes and reopens: the state is right after it
        elif char == ";" and not quoted:
            statements.append(code[start:position].strip())
            start = position + 1
    assert not quoted and not code[start:].strip()
    return [s for s in statements if s]


def _parse_row(line: str) -> list:
    values: list = []
    for tok in _TOKEN.findall(line.strip().rstrip(",")[1:-1]):
        if tok == "NULL":
            values.append(None)
        elif tok in ("true", "false"):
            values.append(tok == "true")
        elif tok[0] == "'":
            values.append(tok[1:-1].replace("''", "'"))
        else:
            values.append(int(tok))
    return values


def _value_rows(statement: str) -> list[list]:
    return [_parse_row(line) for line in statement.splitlines() if line.startswith("    ('")]


def _statement(half: str, prefix: str) -> str:
    (found,) = [s for s in _statements(half) if s.startswith(prefix)]
    return found


def _forward_update() -> str:
    return _statement(_halves()[0], "UPDATE service_card_documents d")


def _forward_insert() -> str:
    return _statement(_halves()[0], "INSERT INTO service_card_document_conditions")


def _rollback_delete() -> str:
    return _statement(_halves()[1], "DELETE FROM service_card_document_conditions")


def _rollback_update() -> str:
    return _statement(_halves()[1], "UPDATE service_card_documents d")


def _state(*, with_409: bool = True) -> dict[str, dict]:
    """The cards as the earlier fixtures leave them, in order: seed, batch 1, its follow-up,
    batch 2, the wording of 409, then batch 3."""
    cards: dict[str, dict] = {}

    def load(name: str) -> None:
        for card in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]:
            cards[card["code"]] = json.loads(json.dumps(card))

    for name in EARLIER:
        load(name)
    if with_409:
        for row in json.loads((FIXTURES / WORDING_409).read_text(encoding="utf-8"))["rows"]:
            doc = _document(cards, row)
            doc.update(row["new"])
    load(BATCH_3)
    return cards


def _document(cards: dict[str, dict], row: dict) -> dict:
    found = [
        d for d in cards[row["code"]]["documents"] if d["document_type"] == row["document_type"]
    ]
    assert len(found) == 1, (row["code"], row["document_type"])
    return found[0]


def _condition_rows() -> list[dict]:
    return [r for r in _rows() if r["condition"] is not None]


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == LIST_SHA256
    assert f"(sha256 {LIST_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_the_list_has_the_reviewed_size_and_no_row_twice() -> None:
    rows = _rows()
    assert len(rows) == 19 and len({r["code"] for r in rows}) == 13
    assert Counter(r["kind"] for r in rows) == {
        "reword": 6,
        "deactivate": 4,
        "make_conditional": 9,
    }
    keys = [(r["code"], r["document_type"]) for r in rows]
    assert len(keys) == len(set(keys))
    assert len(_condition_rows()) == 9
    assert all(r["condition"] is None for r in rows if r["kind"] != "make_conditional")


def test_forward_rows_equal_the_list_and_the_rollback_exchanges_old_and_new() -> None:
    rows = _rows()
    want = [
        [
            r["code"],
            r["document_type"],
            *(r["old"][k] for k in FIELDS),
            *(r["new"][k] for k in FIELDS),
        ]
        for r in rows
    ]
    assert _value_rows(_forward_update()) == want
    assert _value_rows(_rollback_update()) == [row[:2] + row[6:] + row[2:6] for row in want]


def test_the_nine_condition_rows_equal_the_list_and_the_rollback_delete_names_the_same_nine() -> (
    None
):
    rows = _condition_rows()
    insert = [
        [
            r["code"],
            r["document_type"],
            r["new"]["label"],
            r["new"]["client_text"],
            r["new"]["condition_text"],
            cond["key"],
            "{" + ",".join(cond["answers"]) + "}",
        ]
        for r in rows
        for cond in r["condition"]
    ]
    assert len(insert) == 9
    assert _value_rows(_forward_insert()) == insert
    assert _value_rows(_rollback_delete()) == [row[:6] for row in insert]


def test_per_kind_only_what_the_kind_may_change_changes() -> None:
    for row in _rows():
        where = (row["code"], row["document_type"])
        old, new = row["old"], row["new"]
        assert old["label"] == new["label"], where
        changed = {k for k in FIELDS if old[k] != new[k]}
        if row["kind"] == "reword":
            assert changed == {"client_text"}, where
        elif row["kind"] == "deactivate":
            assert changed == {"active"}, where
            assert old["active"] is True and new["active"] is False, where
        else:
            assert row["kind"] == "make_conditional", where
            assert changed == {"client_text", "condition_text"}, where
            assert old["condition_text"] is None and new["condition_text"], where
            assert old["active"] is True and new["active"] is True, where
        if row["kind"] != "deactivate":
            assert new["active"] is True, where


def test_the_rules_of_a_card_hold_on_every_new_row() -> None:
    for row in _rows():
        where = (row["code"], row["document_type"])
        new = row["new"]
        assert 1 <= len(new["label"]) <= 75, where
        assert new["client_text"].strip(), where
        if new["condition_text"] is not None:
            assert new["condition_text"].startswith("only when "), where
            assert new["client_text"].startswith("Only if "), where
        else:
            assert not new["client_text"].lstrip().startswith("Only if"), where


def test_the_client_text_carries_no_staff_only_wording_and_no_price() -> None:
    staff = re.compile(
        r"\bPasal\b|\bArt\.|\bArticle\b|\bRp\b|\bhouse practice\b|\bfact check\b", re.IGNORECASE
    )
    price = re.compile(r"\bIDR\b|\bUSD\b|\bEUR\b|[$€£]|\d{1,3}(?:[.,]\d{3})+")
    for row in _rows():
        for side in ("old", "new"):
            for field in ("label", "client_text", "condition_text"):
                text = row[side][field]
                if text is None:
                    continue
                where = (row["code"], row["document_type"], side, field)
                assert not staff.search(text), where
                assert not price.search(text), where


def test_the_structured_conditions_use_the_vocabulary_and_the_sentences_of_413() -> None:
    data = json.loads(SITUATION.read_text(encoding="utf-8"))
    closed = {q["key"]: {a["value"] for a in q["answers"]} for q in data["questions"]}
    by_sentence: dict[str, list[list[dict]]] = {}
    for listed in data["conditions"]:
        by_sentence.setdefault(listed["condition_text"], []).append(listed["conditions"])
    sentences = set()
    for row in _condition_rows():
        where = (row["code"], row["document_type"])
        for cond in row["condition"]:
            assert cond["key"] in closed, where
            assert cond["answers"] and len(set(cond["answers"])) == len(cond["answers"]), where
            assert set(cond["answers"]) <= closed[cond["key"]], where
        sentence = row["new"]["condition_text"]
        sentences.add(sentence)
        assert sentence in by_sentence, where
        assert by_sentence[sentence], where
        for known in by_sentence[sentence]:
            assert known == row["condition"], where
    assert len(sentences) == 2


def test_old_is_the_repository_record_of_every_row() -> None:
    state = _state()
    for row in _rows():
        doc = _document(state, row)
        found = {k: doc[k] for k in TEXT_FIELDS} | {"active": doc.get("active", True)}
        assert found == row["old"], (row["code"], row["document_type"])


def test_the_forward_half_is_one_update_and_one_insert_both_guarded() -> None:
    forward, _ = _halves()
    update, insert = _statements(forward)
    assert (update, insert) == (_forward_update(), _forward_insert())
    for guard in UPDATE_GUARDS:
        assert guard in update, guard
    assert (
        "SET label = v.new_label, client_text = v.new_client_text,\n"
        "    condition_text = v.new_condition_text::text, active = v.new_active\nFROM (VALUES"
    ) in update
    assert "JOIN practice_types pt ON pt.code = v.code" in update
    assert "WHERE d.practice_type_id = pt.id\n" in update
    assert "AND d.document_type = v.document_type\n" in update
    assert "JOIN practice_types pt ON pt.code = v.code" in insert
    assert "JOIN situation_questions sq ON sq.key = v.key" in insert
    assert (
        "JOIN service_card_documents d ON d.practice_type_id = pt.id "
        "AND d.document_type = v.document_type"
    ) in insert
    for guard in NEW_STATE_GUARDS:
        assert guard in insert, guard
    assert insert.rstrip().endswith("ON CONFLICT (document_id, key) DO NOTHING")


def test_the_rollback_is_the_delete_of_the_nine_then_the_exchanged_update() -> None:
    _, rollback = _halves()
    delete, update = _statements(rollback)
    assert (delete, update) == (_rollback_delete(), _rollback_update())
    assert "WHERE c.document_id = d.id AND c.key = v.key\n" in delete
    for guard in NEW_STATE_GUARDS:
        assert guard in delete, guard
    for guard in UPDATE_GUARDS:
        assert guard in update, guard
    assert (
        "SET label = v.new_label, client_text = v.new_client_text,\n"
        "    condition_text = v.new_condition_text::text, active = v.new_active\nFROM (VALUES"
    ) in update


def test_the_migration_is_data_only_and_writes_nothing_else() -> None:
    text = MIGRATION.read_text(encoding="utf-8")
    assert text.startswith("-- depends: 409, 411, 413\n")
    forward, rollback = _halves()
    assert len(_statements(forward)) == len(_statements(rollback)) == 2
    statements = _statements(forward) + _statements(rollback)
    for statement in statements:
        assert "d.source <> 'request'" in statement, statement[:60]
    body = "\n".join(
        line for s in statements for line in s.splitlines() if not line.startswith("    ('")
    )
    upper = body.upper()
    for word in ("CREATE", "ALTER", "DROP", "TRUNCATE", "GRANT"):
        assert not re.search(rf"\b{word}\b", upper), word
    assert not re.search(
        r"\b(UPDATE|INSERT INTO|DELETE FROM)\s+(service_cards|situation_questions"
        r"|practice_situation)\b",
        body,
    )
    assert "practice_situation" not in body
    assert Counter(re.findall(r"\b(UPDATE|INSERT INTO|DELETE FROM)\s+(\w+)", body)) == {
        ("UPDATE", "service_card_documents"): 2,
        ("INSERT INTO", "service_card_document_conditions"): 1,
        ("DELETE FROM", "service_card_document_conditions"): 1,
    }

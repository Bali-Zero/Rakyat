"""Service cards, company block follow-up (migration 416): the file against its reviewed list.

Parsed, not executed: the executed form is ``tests/db/test_service_cards_followup_416_pg.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
FIXTURE = FIXTURES / "company_cards_followup_416.json"
BATCH_4 = FIXTURES / "company_cards_batch4.json"
MIGRATION = (
    Path(__file__).resolve().parents[4]
    / "db"
    / "migrations_v2"
    / "416_service_cards_company_followup.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this migration, not a credential.
LIST_SHA256 = (
    "9dc94ba28899b2343c2a841a1ca39d9071959604e9ef16dedd8039896fe61412"  # pragma: allowlist secret
)
ADD_FIELDS = ("label", "client_text", "provider", "condition_text", "reuse", "source", "active")
OLD_FIELDS = ("label", "client_text", "condition_text", "active")
HOTEL, VILLA = "company_sls_hotel", "company_sls_villa"
REVISIONS = ("company_revision", "company_revision_akta")

TRAINING = "only when the KBLI is 55110, 55194, 55120 or 55193"
BRIEFING = "only when the KBLI is 55130, 55192, 55900, 55199 or 55191"
TRAINING_KEYS = (
    "food_safety_training_certificate_handlers",
    "accommodation_cleaning_staff_training_certificate",
)
BRIEFING_KEYS = ("food_handler_health_briefing_letter", "accommodation_cleanliness_briefing_letter")

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|true|false|\d+")


def _rows() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["rows"]


def _adds() -> list[dict]:
    return [r for r in _rows() if r["kind"] == "add"]


def _rewords() -> list[dict]:
    return [r for r in _rows() if r["kind"] == "reword"]


def _batch() -> dict[str, dict]:
    cards = json.loads(BATCH_4.read_text(encoding="utf-8"))["cards"]
    return {c["code"]: c for c in cards}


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


def _forward() -> tuple[str, str]:
    insert, update = _statements(_halves()[0])
    return insert, update


def _rollback() -> tuple[str, str]:
    update, delete = _statements(_halves()[1])
    return update, delete


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == LIST_SHA256
    assert f"(sha256 {LIST_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_the_list_has_the_reviewed_size_and_no_row_twice() -> None:
    rows = _rows()
    assert len(rows) == 6 and len({r["code"] for r in rows}) == 4
    assert Counter(r["kind"] for r in rows) == {"add": 4, "reword": 2}
    keys = [(r["code"], r["document_type"]) for r in rows]
    assert len(keys) == len(set(keys))
    assert sorted((r["code"], r["sort_order"]) for r in _adds()) == [
        (HOTEL, 9),
        (HOTEL, 10),
        (VILLA, 9),
        (VILLA, 10),
    ]


def test_the_sql_rows_equal_the_list() -> None:
    insert, update = _forward()
    assert _value_rows(insert) == [
        [
            r["code"],
            r["document_type"],
            *(r["new"][k] for k in ADD_FIELDS[:-1]),
            r["sort_order"],
            r["new"]["active"],
        ]
        for r in _adds()
    ]
    want = [
        [r["code"], r["document_type"], *(r[a][k] for a in ("old", "new") for k in OLD_FIELDS)]
        for r in _rewords()
    ]
    assert _value_rows(update) == want
    back_update, delete = _rollback()
    assert _value_rows(back_update) == [row[:2] + row[6:] + row[2:6] for row in want]
    assert _value_rows(delete) == [
        [
            r["code"],
            r["document_type"],
            r["new"]["label"],
            r["new"]["client_text"],
            r["new"]["condition_text"],
        ]
        for r in _adds()
    ]


def test_the_forward_half_is_one_insert_then_one_guarded_update() -> None:
    insert, update = _forward()
    assert insert.startswith("INSERT INTO service_card_documents (practice_type_id,")
    assert "'migration_416'" in insert
    assert "JOIN practice_types pt ON pt.code = v.code\n" in insert
    assert "JOIN service_cards sc ON sc.practice_type_id = pt.id\n" in insert
    assert "migration_414" not in insert
    assert insert.endswith("ON CONFLICT (practice_type_id, document_type) DO NOTHING")
    assert update.startswith("UPDATE service_card_documents d\n")
    for guard in (
        "AND d.source <> 'request'",
        "AND d.label = v.old_label",
        "AND d.client_text = v.old_client_text",
        "AND d.condition_text IS NOT DISTINCT FROM v.old_condition_text::text",
        "AND d.active = v.old_active",
    ):
        assert guard in update, guard
    assert "WHERE d.practice_type_id = pt.id\n  AND d.document_type = v.document_type\n" in update
    assert len(_statements(_halves()[0])) == 2


def test_the_rollback_is_the_exchanged_update_then_the_guarded_delete() -> None:
    forward_update = _forward()[1]
    update, delete = _rollback()
    assert _statements(_halves()[1]) == [update, delete]
    assert update.startswith("UPDATE service_card_documents d\n")
    for guard in (
        "AND d.source <> 'request'",
        "AND d.label = v.old_label",
        "AND d.client_text = v.old_client_text",
        "AND d.condition_text IS NOT DISTINCT FROM v.old_condition_text::text",
        "AND d.active = v.old_active",
    ):
        assert guard in update, guard
    # The statement text is the forward one but for its values.
    strip = re.compile(r"^    \('.*$", re.MULTILINE)
    assert strip.sub("", update) == strip.sub("", forward_update)
    assert delete.startswith("DELETE FROM service_card_documents d\nUSING (VALUES")
    for guard in (
        "AND d.created_by = 'migration_416'",
        "AND d.source <> 'request'",
        "AND d.label = v.label AND d.client_text = v.client_text",
        "AND d.condition_text = v.condition_text",
        "JOIN practice_types pt ON pt.code = v.code",
        "AND d.document_type = v.document_type",
    ):
        assert guard in delete, guard


def test_the_migration_is_data_only_and_writes_nothing_else() -> None:
    text = MIGRATION.read_text(encoding="utf-8")
    assert text.startswith("-- depends: 414\n")
    forward, rollback = _halves()
    statements = _statements(forward) + _statements(rollback)
    assert len(statements) == 4
    body = "\n".join(
        line for s in statements for line in s.splitlines() if not line.startswith("    ('")
    )
    for word in ("CREATE", "ALTER", "DROP", "TRUNCATE", "GRANT"):
        assert not re.search(rf"\b{word}\b", body.upper()), word
    assert Counter(re.findall(r"\b(UPDATE|INSERT INTO|DELETE FROM)\s+(\w+)", body)) == {
        ("UPDATE", "service_card_documents"): 2,
        ("INSERT INTO", "service_card_documents"): 1,
        ("DELETE FROM", "service_card_documents"): 1,
    }
    for name in ("situation_questions", "practice_situation", "conditions"):
        assert name not in body, name


def test_old_is_the_batch_four_record_and_an_added_key_is_absent_from_its_card() -> None:
    cards = _batch()
    for row in _rewords():
        (found,) = [
            d for d in cards[row["code"]]["documents"] if d["document_type"] == row["document_type"]
        ]
        assert {k: found[k] for k in OLD_FIELDS if k != "active"} == {
            k: row["old"][k] for k in OLD_FIELDS if k != "active"
        }
        assert row["old"]["active"] is True
    for row in _adds():
        assert row["document_type"] not in {
            d["document_type"] for d in cards[row["code"]]["documents"]
        }
        assert row["sort_order"] in (
            len(cards[row["code"]]["documents"]) + 1,
            len(cards[row["code"]]["documents"]) + 2,
        )


def _after() -> dict[str, list[dict]]:
    """The documents of the two accommodation cards after the four rows are added, in order."""
    cards = _batch()
    after = {code: [dict(d) for d in cards[code]["documents"]] for code in (HOTEL, VILLA)}
    for row in _adds():
        after[row["code"]].append({"document_type": row["document_type"], **row["new"]})
    return after


def test_each_accommodation_card_carries_both_pairs_all_four_conditional() -> None:
    for code in (HOTEL, VILLA):
        conditional = {
            d["document_type"]: d["condition_text"]
            for d in _after()[code]
            if d["condition_text"] is not None
        }
        assert set(conditional) == set(TRAINING_KEYS) | set(BRIEFING_KEYS), code
        for key in TRAINING_KEYS:
            assert conditional[key] == TRAINING, (code, key)
        for key in BRIEFING_KEYS:
            assert conditional[key] == BRIEFING, (code, key)
        assert len(conditional) == 4
        asked = [d["document_type"] for d in _after()[code] if d["condition_text"] is None]
        assert len(asked) == 6, code
    # The rows asked of every client are the same before and after.
    cards = _batch()
    for code in (HOTEL, VILLA):
        assert [d for d in _after()[code] if d["condition_text"] is None] == [
            d for d in cards[code]["documents"] if d["condition_text"] is None
        ]


def test_an_added_row_is_word_for_word_the_row_of_the_same_key_on_the_other_card() -> None:
    cards = _batch()
    other = {HOTEL: VILLA, VILLA: HOTEL}
    for row in _adds():
        (twin,) = [
            d
            for d in cards[other[row["code"]]]["documents"]
            if d["document_type"] == row["document_type"]
        ]
        for key in ("label", "client_text", "provider", "condition_text", "reuse", "source"):
            assert row["new"][key] == twin[key], (row["code"], row["document_type"], key)
        assert row["new"]["active"] is True


def test_the_new_resolution_names_the_articles_the_directors_and_the_meeting() -> None:
    rewords = _rewords()
    assert [r["code"] for r in rewords] == list(REVISIONS)
    assert all(r["document_type"] == "shareholders_resolution" for r in rewords)
    assert rewords[0]["new"] == rewords[1]["new"]
    assert rewords[0]["old"] == rewords[1]["old"]
    new = rewords[0]["new"]
    sentence = (
        "only when the revision amends the articles of association, changes the directors "
        "or commissioners, or records the annual general meeting of shareholders (RUPST)"
    )
    assert new["condition_text"] == sentence
    for phrase in (
        "articles of association",
        "directors or commissioners",
        "annual general meeting",
    ):
        assert phrase in new["condition_text"], phrase
        assert phrase in new["client_text"], phrase
    assert len(new["label"]) <= 75
    assert new["client_text"].startswith("Only if ")
    assert new["active"] is True
    assert "directors or commissioners" not in rewords[0]["old"]["condition_text"]


def test_the_rules_of_a_card_hold_on_every_added_and_reworded_row() -> None:
    staff = re.compile(
        r"\bPasal\b|\bArt\.|\bArticle\b|\bRp\b|\bhouse practice\b|\bfact check\b", re.IGNORECASE
    )
    price = re.compile(r"\bIDR\b|\bUSD\b|\bEUR\b|[$€£]|\d{1,3}(?:[.,]\d{3})+")
    for row in _rows():
        where = (row["code"], row["document_type"])
        new = row["new"]
        assert 1 <= len(new["label"]) <= 75, where
        assert new["condition_text"].startswith("only when "), where
        assert new["client_text"].startswith("Only if "), where
        for side in ("old", "new"):
            if side in row:
                for field in ("label", "client_text", "condition_text"):
                    assert not staff.search(row[side][field]), (where, side, field)
                    assert not price.search(row[side][field]), (where, side, field)

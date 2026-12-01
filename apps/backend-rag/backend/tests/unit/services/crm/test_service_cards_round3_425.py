"""Service cards, visa round 3 (migration 425): the file against its reviewed list.

Parsed, not executed: the executed form is ``tests/db/test_service_cards_round3_425_pg.py``.
Three parts in one file: eight rows changed in place, three new cards, two services retired.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
FIXTURE = FIXTURES / "visa_cards_round3.json"
SITUATION = FIXTURES / "situation_413.json"
EARLIER = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
)
BATCH_3 = "visa_cards_batch3.json"
WORDING_409 = "visa_cards_wording_409.json"
ROUND_2 = "visa_cards_round2.json"
OTHER_BATCHES = ("company_cards_batch4.json", "tax_cards_batch5.json")
MIGRATION = (
    Path(__file__).resolve().parents[4]
    / "db"
    / "migrations_v2"
    / "425_service_cards_visa_round3.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this migration, not a credential.
LIST_SHA256 = (
    "16f646037d217321cb9466330b0ce6ce6ae815b4071d721643a334c8e204fdcb"  # pragma: allowlist secret
)
FIELDS = ("label", "client_text", "condition_text", "active")
TEXT_FIELDS = ("label", "client_text", "condition_text")
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")
TAG = "migration_425"

DRIVING = "other_driving_license"
EPASSPORT_5 = "other_epassport_5yr"
EPASSPORT_10 = "other_epassport_10yr"
NEW_CODES = [DRIVING, EPASSPORT_5, EPASSPORT_10]
RETIRED = ["other_passport_5yr", "other_passport_10yr"]
BIRTH_CARDS = ("other_born_report", "other_lapor_lahir_under", "other_lapor_lahir_up")

SPONSOR_ID_LABELS = {
    "kitas_born": "Sponsor's identity card (KTP)",
    "other_born_report": "Sponsor identity card (KTP)",
    "other_lapor_lahir_under": "Sponsor identity card (KTP)",
    "other_lapor_lahir_up": "Sponsor identity card (KTP)",
}
SPONSOR_ID_TEXT = (
    "Only if the baby's father or mother has a sponsor (the person or company that guarantees "
    "their stay permit): a copy of that sponsor's identity card (KTP, the Indonesian ID card). "
    "If the sponsor is a company, it is the card of an Indonesian representative of the company: "
    "usually its director or its HR manager; if the company's owner is a foreigner, an Indonesian "
    "staff member. We confirm with you whose."
)
SPONSOR_LETTER_LABEL = "Sponsor request letter"
SPONSOR_LETTER_TEXT = (
    "Only if you have a sponsor (the person or company that guarantees your stay permit): a "
    "request letter from your sponsor. We prepare it for the sponsor to sign."
)
SPONSOR_SENTENCE = "only when the baby's father or mother has a sponsor (penjamin)"
MARRIAGE_LABEL = "Parents' marriage certificate or marriage book"
MARRIAGE_TEXT = (
    "Only if the child's parents are formally married: their marriage certificate or marriage "
    "book, in the original language and, unless it is in Indonesian or English, with a "
    "translation into Indonesian by a sworn translator."
)
MARRIAGE_SENTENCE = "only when the parents are formally married"
DRIVING_LABEL = "Your details for the driving licence form"
DRIVING_TEXT = (
    "For your Indonesian driving licence application: the names of your parents, your blood "
    "type, height, weight and marital status. A short note with these details is enough."
)

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|true|false|\d+")
_CODE_LINE = re.compile(r"^\s+'([a-z0-9_]+)',?$")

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
ANSWER_IN_LIST = (
    "AND v.answers::text[] <@ ARRAY(SELECT a.value ->> 'value' "
    "FROM jsonb_array_elements(sq.answers) AS a)"
)


def _fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _rows() -> list[dict]:
    return _fixture()["rows"]


def _cards() -> list[dict]:
    return _fixture()["cards"]


def _card(code: str) -> dict:
    (found,) = [c for c in _cards() if c["code"] == code]
    return found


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


def _forward_statements() -> list[str]:
    return _statements(_halves()[0])


def _rollback_statements() -> list[str]:
    return _statements(_halves()[1])


def _code_list(statement: str, after: str) -> list[str]:
    """The codes of the first ``IN (...)`` list that follows ``after`` in a statement."""
    tail = statement[statement.index(after) :]
    block = tail[tail.index("IN (") :].split(")", 1)[0]
    return re.findall(r"'([a-z0-9_]+)'", block)


def _state() -> dict[str, dict]:
    """The cards as the repository's fixtures leave them before this migration, in order: seed,
    batch 1, its follow-up, batch 2, the wording of 409, batch 3, then the rows of round 2 (415)."""
    cards: dict[str, dict] = {}

    def load(name: str) -> None:
        for card in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]:
            cards[card["code"]] = json.loads(json.dumps(card))

    for name in EARLIER:
        load(name)
    for row in json.loads((FIXTURES / WORDING_409).read_text(encoding="utf-8"))["rows"]:
        _document(cards, row).update(row["new"])
    load(BATCH_3)
    for row in json.loads((FIXTURES / ROUND_2).read_text(encoding="utf-8"))["rows"]:
        _document(cards, row).update(row["new"])
    return cards


def _document(cards: dict[str, dict], row: dict) -> dict:
    found = [
        d for d in cards[row["code"]]["documents"] if d["document_type"] == row["document_type"]
    ]
    assert len(found) == 1, (row["code"], row["document_type"])
    return found[0]


def _earlier_keys() -> set[str]:
    keys = {d["document_type"] for c in _state().values() for d in c["documents"]}
    for name in OTHER_BATCHES:
        data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        keys |= {d["document_type"] for c in data["cards"] for d in c["documents"]}
    return keys


# ------------------------------------------------------------------ the list


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == LIST_SHA256
    assert f"(sha256 {LIST_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_the_list_has_the_reviewed_size_and_no_row_twice() -> None:
    rows = _rows()
    assert len(rows) == 8 and len({r["code"] for r in rows}) == 4
    assert Counter(r["kind"] for r in rows) == {"reword": 7, "make_conditional": 1}
    keys = [(r["code"], r["document_type"]) for r in rows]
    assert len(keys) == len(set(keys))
    assert [r for r in rows if r["condition"] is not None] == [
        r for r in rows if r["kind"] == "make_conditional"
    ]
    assert [c["code"] for c in _cards()] == NEW_CODES
    assert [len(c["documents"]) for c in _cards()] == [1, 52, 52]
    assert [c["code"] for c in _fixture()["catalogue"]] == RETIRED
    assert all(c["is_active"] is False for c in _fixture()["catalogue"])
    assert set(_fixture()) == {"generated_on", "rows", "cards", "catalogue", "vocabulary_added"}


# ------------------------------------------------------------------ part 1: eight rows in place


def test_forward_rows_equal_the_list_and_the_rollback_exchanges_old_and_new() -> None:
    want = [
        [
            r["code"],
            r["document_type"],
            *(r["old"][k] for k in FIELDS),
            *(r["new"][k] for k in FIELDS),
        ]
        for r in _rows()
    ]
    forward_update = _forward_statements()[0]
    rollback_update = _rollback_statements()[1]
    assert forward_update.startswith("UPDATE service_card_documents d")
    assert rollback_update.startswith("UPDATE service_card_documents d")
    assert _value_rows(forward_update) == want
    assert _value_rows(rollback_update) == [row[:2] + row[6:] + row[2:6] for row in want]


def test_the_one_condition_row_equals_the_list_and_the_rollback_delete_names_the_same() -> None:
    (row,) = [r for r in _rows() if r["condition"] is not None]
    assert (row["code"], row["document_type"]) == ("kitas_born", "marriage_certificate")
    (cond,) = row["condition"]
    assert cond == {"key": "parents_married", "answers": ["yes"]}
    cells = [
        row["code"],
        row["document_type"],
        row["new"]["label"],
        row["new"]["client_text"],
        row["new"]["condition_text"],
        cond["key"],
        "{yes}",
    ]
    insert = _forward_statements()[1]
    delete = _rollback_statements()[0]
    assert insert.startswith("INSERT INTO service_card_document_conditions")
    assert delete.startswith("DELETE FROM service_card_document_conditions")
    assert _value_rows(insert) == [cells]
    assert _value_rows(delete) == [cells]


def test_per_kind_only_what_the_kind_may_change_changes() -> None:
    for row in _rows():
        where = (row["code"], row["document_type"])
        old, new = row["old"], row["new"]
        assert old["label"] == new["label"], where
        assert old["active"] is True and new["active"] is True, where
        changed = {k for k in FIELDS if old[k] != new[k]}
        if row["kind"] == "reword":
            assert changed == {"client_text"}, where
            assert old["condition_text"] == new["condition_text"], where
        else:
            assert changed == {"client_text", "condition_text"}, where
            assert old["condition_text"] is None and new["condition_text"], where


def test_the_marriage_certificate_changes_client_text_and_condition_text_only() -> None:
    (row,) = [r for r in _rows() if r["document_type"] == "marriage_certificate"]
    assert row["code"] == "kitas_born"
    assert row["old"]["label"] == row["new"]["label"] == MARRIAGE_LABEL
    assert row["old"]["condition_text"] is None
    assert row["new"]["condition_text"] == MARRIAGE_SENTENCE
    assert row["new"]["client_text"] == MARRIAGE_TEXT
    assert row["old"]["active"] is True and row["new"]["active"] is True


def test_the_seven_reworded_client_texts_are_the_literals_word_for_word() -> None:
    by_key = {(r["code"], r["document_type"]): r for r in _rows() if r["kind"] == "reword"}
    assert len(by_key) == 7
    for code, label in SPONSOR_ID_LABELS.items():
        row = by_key[(code, "sponsor_id")]
        assert row["new"]["label"] == label, code
        assert row["new"]["client_text"] == SPONSOR_ID_TEXT, code
        assert row["new"]["condition_text"] == SPONSOR_SENTENCE, code
    for code in BIRTH_CARDS:
        row = by_key[(code, "sponsor_letter")]
        assert row["new"]["label"] == SPONSOR_LETTER_LABEL, code
        assert row["new"]["client_text"] == SPONSOR_LETTER_TEXT, code
        assert row["new"]["condition_text"] == SPONSOR_SENTENCE, code
    assert set(by_key) == {(c, "sponsor_id") for c in SPONSOR_ID_LABELS} | {
        (c, "sponsor_letter") for c in BIRTH_CARDS
    }


def test_the_structured_condition_uses_the_vocabulary_and_the_sentence_of_413() -> None:
    data = json.loads(SITUATION.read_text(encoding="utf-8"))
    closed = {q["key"]: {a["value"] for a in q["answers"]} for q in data["questions"]}
    (row,) = [r for r in _rows() if r["condition"] is not None]
    (cond,) = row["condition"]
    assert cond["key"] in closed and set(cond["answers"]) <= closed[cond["key"]]
    known = [
        listed
        for listed in data["conditions"]
        if listed["condition_text"] == row["new"]["condition_text"]
    ]
    assert len(known) >= 3
    for listed in known:
        assert listed["conditions"] == row["condition"], listed["code"]
    # the three birth-report cards already carry the same marriage-certificate sentence
    assert {listed["code"] for listed in known} >= set(BIRTH_CARDS)


def test_old_is_the_repository_record_of_every_changed_row() -> None:
    state = _state()
    for row in _rows():
        doc = _document(state, row)
        found = {k: doc[k] for k in TEXT_FIELDS} | {"active": doc.get("active", True)}
        assert found == row["old"], (row["code"], row["document_type"])


def test_the_changed_rows_obey_the_rules_of_a_card_and_carry_no_staff_wording_or_price() -> None:
    for row in _rows():
        where = (row["code"], row["document_type"])
        new = row["new"]
        assert 1 <= len(new["label"]) <= 75, where
        if new["condition_text"] is not None:
            assert new["condition_text"].startswith("only when "), where
            assert new["client_text"].startswith("Only if "), where
        else:
            assert not new["client_text"].lstrip().startswith("Only if"), where
    _no_staff_wording_or_price(
        text
        for row in _rows()
        for side in ("old", "new")
        for text in (row[side]["label"], row[side]["client_text"], row[side]["condition_text"])
        if text is not None
    )


def _no_staff_wording_or_price(texts) -> None:
    staff = re.compile(
        r"\bPasal\b|\bArt\.|\bArticle\b|\bRp\b|\bhouse practice\b|\bfact check\b|\binternal\b",
        re.IGNORECASE,
    )
    price = re.compile(r"\bIDR\b|\bUSD\b|\bEUR\b|\bRp\b|[$€£]|\d{1,3}(?:[.,]\d{3})+")
    for text in texts:
        assert not staff.search(text), text
        assert not price.search(text), text


# ------------------------------------------------------------------ part 2: three new cards


def test_the_three_cards_are_active_visa_cards_of_the_new_stage_without_a_visa_code() -> None:
    for card in _cards():
        assert (card["block"], card["visa_type_code"], card["stage"]) == ("visa", None, "new")
        assert card["active"] is True, card["code"]
    earlier = {c["code"]: c for c in _state().values()}
    assert not set(NEW_CODES) & set(earlier)
    assert {(c["block"], c["visa_type_code"], c["stage"]) for c in earlier.values()} >= {
        ("visa", None, "new")
    }
    assert all(
        (earlier[c]["block"], earlier[c].get("visa_type_code")) == ("visa", None)
        for c in earlier
        if c.startswith("other_")
    )


def test_the_driving_licence_card_has_one_row_asked_of_everyone() -> None:
    (doc,) = _card(DRIVING)["documents"]
    assert doc["document_type"] == "driving_licence_details"
    assert doc["label"] == DRIVING_LABEL
    assert doc["client_text"] == DRIVING_TEXT
    assert doc["condition_text"] is None
    assert (doc["provider"], doc["reuse"], doc["source"]) == ("client", "fresh", "house")


def test_each_passport_card_has_fifty_two_rows_none_asked_of_everyone_and_the_two_lists_agree() -> (
    None
):
    five, ten = _card(EPASSPORT_5)["documents"], _card(EPASSPORT_10)["documents"]
    assert len(five) == len(ten) == 52
    assert five == ten
    for docs in (five, ten):
        assert len({d["document_type"] for d in docs}) == 52
        for d in docs:
            where = d["document_type"]
            assert d["condition_text"] is not None, where
            assert d["condition_text"].startswith("only when "), where
            assert d["client_text"].startswith("Only if "), where
            assert d["provider"] in ("client", "us", "sponsor"), where
            assert d["reuse"] in ("client_file", "fresh"), where
            assert d["source"] in ("official", "house"), where


FIRST_PASSPORT_CHILD = {
    "parents_ekta_fp_child": (
        "only when the applicant is a child under 17 applying for a first passport, and is not "
        "a child with dual nationality living in or present in Indonesia",
        "Only if the applicant is a child under 17 applying for a first passport, and not a child "
        "with dual nationality who lives in or is present in Indonesia (that child has its own "
        "papers): the e-KTP of both parents. The domicile of both parents must be the same.",
    ),
    "parent_passport_fp_child": (
        "only when the applicant is a child under 17 applying for a first passport, is not a "
        "child with dual nationality living in or present in Indonesia, and a parent holds a "
        "passport",
        "Only if the applicant is a child under 17 applying for a first passport, and not a child "
        "with dual nationality who lives in or is present in Indonesia (that child has its own "
        "papers), and a parent holds a passport: the parent's passport.",
    ),
    "parents_marriage_fp_child": (
        "only when the applicant is a child under 17 applying for a first passport, and is not "
        "a child with dual nationality living in or present in Indonesia",
        "Only if the applicant is a child under 17 applying for a first passport, and not a child "
        "with dual nationality who lives in or is present in Indonesia (that child has its own "
        "papers): the parents' marriage certificate (Akta Perkawinan).",
    ),
    "foreign_parent_permit_fp_child": (
        "only when the applicant is a child under 17 applying for a first passport of a mixed "
        "marriage, and is not a child with dual nationality living in or present in Indonesia",
        "Only if the applicant is a child under 17 applying for a first passport of a mixed "
        "marriage, and not a child with dual nationality who lives in or is present in Indonesia "
        "(that child has its own papers): the stay permit of the parent who is a foreigner.",
    ),
    "parents_statement_fp_child": (
        "only when the applicant is a child under 17 applying for a first passport, and is not "
        "a child with dual nationality living in or present in Indonesia",
        "Only if the applicant is a child under 17 applying for a first passport, and not a child "
        "with dual nationality who lives in or is present in Indonesia (that child has its own "
        "papers): the statement letter of the parents (Surat Pernyataan Orang Tua).",
    ),
    "parents_divorce_fp_child": (
        "only when the applicant is a child under 17 applying for a first passport whose parents "
        "are divorced, and is not a child with dual nationality living in or present in Indonesia",
        "Only if the applicant is a child under 17 applying for a first passport whose parents "
        "are divorced, and not a child with dual nationality who lives in or is present in "
        "Indonesia (that child has its own papers): the parents' divorce certificate (Akta Cerai).",
    ),
    "custody_ruling_fp_child": (
        "only when the applicant is a child under 17 applying for a first passport whose parents "
        "are divorced, and is not a child with dual nationality living in or present in Indonesia",
        "Only if the applicant is a child under 17 applying for a first passport whose parents "
        "are divorced, and not a child with dual nationality who lives in or is present in "
        "Indonesia (that child has its own papers): the court decision on who has custody of the "
        "child.",
    ),
}


def test_every_general_first_passport_child_row_of_both_passport_cards_excludes_dual_nationality() -> (
    None
):
    for code in (EPASSPORT_5, EPASSPORT_10):
        docs = {d["document_type"]: d for d in _card(code)["documents"]}
        general = sorted(k for k in docs if k.endswith("_fp_child") and "dual" not in k)
        assert general == sorted(FIRST_PASSPORT_CHILD), code
        for key, (sentence, text) in FIRST_PASSPORT_CHILD.items():
            assert docs[key]["condition_text"] == sentence, (code, key)
            assert docs[key]["client_text"] == text, (code, key)
            assert "not a child with dual nationality" in text, (code, key)
            assert "is not a child with dual nationality" in sentence, (code, key)


def test_every_new_row_fits_the_columns_and_carries_no_staff_wording_or_price() -> None:
    for card in _cards():
        for d in card["documents"]:
            where = (card["code"], d["document_type"])
            assert re.fullmatch(r"[a-z][a-z0-9_]{1,49}", d["document_type"]), where
            assert 1 <= len(d["label"]) <= 75, where
            assert d["client_text"].strip(), where
    _no_staff_wording_or_price(
        text
        for card in _cards()
        for d in card["documents"]
        for text in (d["label"], d["client_text"], d["condition_text"])
        if text is not None
    )


def test_every_new_key_is_new_and_none_differs_from_an_existing_key_only_by_case_or_underscore() -> (
    None
):
    used = {d["document_type"] for c in _cards() for d in c["documents"]}
    earlier = _earlier_keys()
    assert earlier
    assert len(used) == 53
    assert not used & earlier
    squashed = Counter(k.replace("_", "").lower() for k in used | earlier)
    assert [k for k in used if squashed[k.replace("_", "").lower()] != 1] == []
    declared = _fixture()["vocabulary_added"]
    assert set(declared) == used
    assert all(isinstance(text, str) and text.strip() for text in declared.values())


def test_forward_card_and_document_rows_equal_the_list_in_order() -> None:
    cards, documents = _forward_statements()[2:4]
    assert cards.startswith("INSERT INTO service_cards")
    assert documents.startswith("INSERT INTO service_card_documents")
    assert _value_rows(cards) == [[c["code"], c["block"], None, c["stage"]] for c in _cards()]
    assert _value_rows(documents) == [
        [card["code"], *(d[k] for k in STORED), position]
        for card in _cards()
        for position, d in enumerate(card["documents"], start=1)
    ]
    assert f"true, '{TAG}'" in cards
    assert f"v.sort_order, true, '{TAG}'" in documents
    assert f"JOIN service_cards sc ON sc.practice_type_id = pt.id AND sc.updated_by = '{TAG}'" in (
        documents
    )
    assert "ON CONFLICT (practice_type_id) DO NOTHING" in cards
    assert "ON CONFLICT (practice_type_id, document_type) DO NOTHING" in documents


# ------------------------------------------------------------------ part 3: two services retired


def test_part_three_switches_off_only_active_rows_of_the_two_codes() -> None:
    retire = _forward_statements()[4]
    assert retire.startswith("UPDATE practice_types\nSET is_active = false\nWHERE code IN (")
    assert retire.endswith("\n  AND is_active")
    assert _code_list(retire, "WHERE") == RETIRED


def test_the_rollback_of_part_three_is_guarded_by_the_rows_this_migration_wrote() -> None:
    back = _rollback_statements()[2]
    assert back.startswith("UPDATE practice_types\nSET is_active = true\nWHERE code IN (")
    assert _code_list(back, "WHERE") == RETIRED
    assert "\n  AND NOT is_active\n" in back
    assert "AND EXISTS (" in back
    assert f"WHERE d.created_by = '{TAG}'" in back
    assert "JOIN practice_types c ON c.id = d.practice_type_id" in back
    assert _code_list(back, "c.code") == NEW_CODES


# ------------------------------------------------------------------ the statements


def test_the_forward_half_is_five_statements_in_order_with_the_guards_of_the_model() -> None:
    update, insert, cards, documents, retire = _forward_statements()
    assert len(_forward_statements()) == 5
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
    assert "\n  AND sq.active\n" in insert
    assert ANSWER_IN_LIST in insert
    assert insert.rstrip().endswith("ON CONFLICT (document_id, key) DO NOTHING")
    assert "JOIN practice_types pt ON pt.code = v.code" in cards
    assert "JOIN practice_types pt ON pt.code = v.code" in documents
    assert retire.startswith("UPDATE practice_types")


def test_the_rollback_is_six_statements_part_one_then_part_three_then_part_two() -> None:
    delete, update, back, deactivate, drop_cards, drop_docs = _rollback_statements()
    assert len(_rollback_statements()) == 6
    assert "WHERE c.document_id = d.id AND c.key = v.key AND c.answers = v.answers::text[]\n" in (
        delete
    )
    for guard in NEW_STATE_GUARDS:
        assert guard in delete, guard
    for guard in UPDATE_GUARDS:
        assert guard in update, guard
    assert (
        "SET label = v.new_label, client_text = v.new_client_text,\n"
        "    condition_text = v.new_condition_text::text, active = v.new_active\nFROM (VALUES"
    ) in update
    assert back.startswith("UPDATE practice_types")
    assert deactivate.startswith("UPDATE service_cards sc\nSET active = false, updated_at = now()")
    assert drop_cards.startswith("DELETE FROM service_cards sc")
    assert drop_docs.startswith("DELETE FROM service_card_documents d")
    for statement in (deactivate, drop_cards, drop_docs):
        assert f"d.created_by = '{TAG}'" in statement, statement[:60]
        assert _code_list(statement, "pt.code") == NEW_CODES
    assert f"d.created_by IS DISTINCT FROM '{TAG}'" in drop_cards
    assert "<>" not in drop_cards


def test_the_migration_is_data_only_and_writes_nothing_else() -> None:
    text = MIGRATION.read_text(encoding="utf-8")
    assert text.startswith("-- depends: 396, 405, 406, 408, 409, 411, 413, 415\n")
    statements = _forward_statements() + _rollback_statements()
    body = "\n".join(
        line for s in statements for line in s.splitlines() if not line.startswith("    ('")
    )
    upper = body.upper()
    for word in ("CREATE", "ALTER", "DROP", "TRUNCATE", "GRANT"):
        assert not re.search(rf"\b{word}\b", upper), word
    assert not re.search(
        r"\b(UPDATE|INSERT INTO|DELETE FROM)\s+(situation_questions|practice_situation"
        r"|practices|practice_required_documents)\b",
        body,
    )
    assert Counter(re.findall(r"\b(UPDATE|INSERT INTO|DELETE FROM)\s+(\w+)", body)) == {
        ("UPDATE", "service_card_documents"): 2,
        ("INSERT INTO", "service_card_document_conditions"): 1,
        ("DELETE FROM", "service_card_document_conditions"): 1,
        ("INSERT INTO", "service_cards"): 1,
        ("INSERT INTO", "service_card_documents"): 1,
        ("UPDATE", "practice_types"): 2,
        ("UPDATE", "service_cards"): 1,
        ("DELETE FROM", "service_cards"): 1,
        ("DELETE FROM", "service_card_documents"): 1,
    }
    for s in statements:
        if s.startswith("UPDATE service_card_documents") or "service_card_document_conditions" in s:
            assert "d.source <> 'request'" in s, s[:60]


# ------------------------------------------------------------------ what an existing practice keeps


def test_the_practice_read_and_the_required_documents_read_do_not_filter_on_the_catalogue() -> None:
    import inspect

    from backend.app.routers import crm_practices
    from backend.services.crm import card_documents

    for function in (
        crm_practices.get_practice,
        crm_practices.get_required_documents,
        card_documents.practice_card_state,
        card_documents.card_documents_for_practice,
    ):
        assert "is_active" not in inspect.getsource(function), function.__name__
    assert "is_active" not in crm_practices.REQUIRED_DOCUMENTS_SQL


class _Catalogue:
    """A connection whose ``practice_types`` lookups honour the ``is_active`` filter of the SQL."""

    IDS = {"other_passport_10yr": 72, "other_epassport_10yr": 74}

    def __init__(self, active: dict[str, bool]) -> None:
        self.active = active
        self.lookups: list[str] = []
        self.updates: list[tuple[str, tuple]] = []
        self.conn = MagicMock()
        self.conn.fetchrow = AsyncMock(side_effect=self._fetchrow)
        self.conn.fetchval = AsyncMock(return_value=None)
        self.conn.fetch = AsyncMock(return_value=[])
        self.conn.execute = AsyncMock(return_value=None)

        class _Context:
            async def __aenter__(_self):
                return self.conn

            async def __aexit__(_self, *exc):
                return False

        self.conn.transaction = MagicMock(return_value=_Context())
        self.pool = MagicMock()
        self.pool.acquire = MagicMock(return_value=_Context())

    async def _fetchrow(self, sql: str, *args):
        if "FROM practice_types" in sql:
            code = args[0]
            self.lookups.append(code)
            if code not in self.active:
                return None
            if "is_active = true" in sql and not self.active[code]:
                return None
            return {"id": self.IDS[code], "base_price": None, "required_documents": None}
        if "UPDATE practices" in sql:
            self.updates.append((sql, args))
            return {
                "id": 1,
                "status": "on_process",
                "client_visible": True,
                "practice_type_id": 72,
                "client_id": 42,
                "practice_type_code": "other_passport_10yr",
                "practice_type_name": "Passport 10 Years",
                "completion_date": None,
            }
        return {
            "status": "on_process",
            "client_id": 42,
            "client_visible": True,
            "created_by": "creator@example.test",
            "assigned_to": "assignee@example.test",
            "practice_type_code": "other_passport_10yr",
        }


async def _update(catalogue: _Catalogue, **fields):
    from backend.app.routers.crm_practices import PracticeUpdate, update_practice

    with (
        patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
        patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
        patch("backend.app.routers.crm_practices.to_jsonb", return_value="{}"),
    ):
        return await update_practice(
            request=MagicMock(),
            practice_id=1,
            updates=PracticeUpdate(**fields),
            db_pool=catalogue.pool,
            current_user={"id": "u1", "email": "admin@example.test", "role": "admin"},
        )


@pytest.mark.asyncio
async def test_an_update_of_a_practice_of_a_retired_service_that_does_not_carry_the_type_goes_through() -> (
    None
):
    catalogue = _Catalogue({"other_passport_10yr": False, "other_epassport_10yr": True})
    result = await _update(catalogue, notes="Waiting for the new photo.")
    assert result["practice_type_code"] == "other_passport_10yr"
    assert catalogue.lookups == []


@pytest.mark.asyncio
async def test_an_update_that_carries_the_retired_code_is_refused_and_an_active_one_is_accepted() -> (
    None
):
    catalogue = _Catalogue({"other_passport_10yr": False, "other_epassport_10yr": True})
    with pytest.raises(HTTPException) as refused:
        await _update(catalogue, practice_type_code="other_passport_10yr")
    assert refused.value.status_code == 404
    assert catalogue.lookups == ["other_passport_10yr"]
    assert catalogue.updates == []

    await _update(catalogue, practice_type_code="other_epassport_10yr")
    assert catalogue.lookups == ["other_passport_10yr", "other_epassport_10yr"]
    ((sql, args),) = catalogue.updates
    assert "practice_type_id = $" in sql
    # the type written is the active one that was sent (74), never the retired one (72)
    assert 74 in args and 72 not in args

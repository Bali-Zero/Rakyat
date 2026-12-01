"""The situation of a practice (migration 413): the files against the reviewed list.

Parsed, not executed: the executed form is ``tests/db/test_situation_413_pg.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
FIXTURE = HERE / "fixtures" / "situation_413.json"
MIGRATION = Path(__file__).resolve().parents[4] / "db" / "migrations_v2" / "413_situation.sql"
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this migration, not a credential.
LIST_SHA256 = (
    "23f8c53d2a56d30d005390d2f4571e3f86217d315f283bc280e0351f07c34325"  # pragma: allowlist secret
)
KEY = re.compile(r"^[a-z][a-z0-9_]{1,39}$")

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|\d+")


def _data() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _halves() -> tuple[str, str]:
    forward, rollback = MIGRATION.read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _statements(half: str) -> list[str]:
    """The statements of a half, comment lines dropped, split on a `;` outside a quoted text."""
    code = "\n".join(line for line in half.splitlines() if not line.lstrip().startswith("--"))
    statements: list[str] = []
    start, quoted = 0, False
    in_dollar = False
    position = 0
    while position < len(code):
        char = code[position]
        if code.startswith("$$", position):
            in_dollar = not in_dollar
            position += 2
            continue
        if char == "'" and not in_dollar:
            quoted = not quoted  # a doubled quote closes and reopens: the state is right after it
        elif char == ";" and not quoted and not in_dollar:
            statements.append(code[start:position].strip())
            start = position + 1
        position += 1
    assert not quoted and not in_dollar and not code[start:].strip()
    return [s for s in statements if s]


def _parse_row(line: str) -> list:
    values: list = []
    for tok in _TOKEN.findall(line.strip().rstrip(",")[1:-1]):
        if tok == "NULL":
            values.append(None)
        elif tok[0] == "'":
            values.append(tok[1:-1].replace("''", "'"))
        else:
            values.append(int(tok))
    return values


def _value_rows(statement: str) -> list[list]:
    return [_parse_row(line) for line in statement.splitlines() if line.startswith("    ('")]


def _insert(prefix: str) -> str:
    (found,) = [s for s in _statements(_halves()[0]) if s.startswith(prefix)]
    return found


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == LIST_SHA256
    assert f"(sha256 {LIST_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_the_list_has_the_reviewed_size() -> None:
    data = _data()
    conditions = data["conditions"]
    assert len(data["questions"]) == 13
    assert len(conditions) == 104
    assert sum(len(row["conditions"]) for row in conditions) == 105
    assert sum(1 for row in conditions if len(row["conditions"]) == 2) == 1
    assert all(1 <= len(row["conditions"]) <= 2 for row in conditions)


def test_every_key_matches_the_pattern_and_every_question_is_used() -> None:
    data = _data()
    keys = [q["key"] for q in data["questions"]]
    assert len(keys) == len(set(keys))
    assert all(KEY.match(key) for key in keys)
    used = {c["key"] for row in data["conditions"] for c in row["conditions"]}
    assert used == set(keys)
    for row in data["conditions"]:
        assert len({c["key"] for c in row["conditions"]}) == len(row["conditions"])


def test_every_answer_of_a_condition_is_in_the_closed_list_of_its_key() -> None:
    data = _data()
    closed = {q["key"]: {a["value"] for a in q["answers"]} for q in data["questions"]}
    for q in data["questions"]:
        assert len(q["answers"]) >= 2 and q["fact_of"] in {"person", "company", "practice"}
        assert len(closed[q["key"]]) == len(q["answers"])
        for answer in q["answers"]:
            assert isinstance(answer["label"], str) and answer["label"].strip(), (q["key"], answer)
    for row in data["conditions"]:
        for cond in row["conditions"]:
            assert cond["answers"], row
            assert len(set(cond["answers"])) == len(cond["answers"])
            assert set(cond["answers"]) <= closed[cond["key"]], (row["code"], cond)


def test_no_card_row_is_listed_twice_and_every_sentence_opens_with_only_when() -> None:
    conditions = _data()["conditions"]
    pairs = Counter((row["code"], row["document_type"]) for row in conditions)
    assert max(pairs.values()) == 1
    for row in conditions:
        assert row["condition_text"].startswith("only when "), row["condition_text"]


def test_the_migration_values_equal_the_list_row_for_row() -> None:
    data = _data()
    want_questions = [
        [
            q["key"],
            q["question"],
            json.dumps(q["answers"], ensure_ascii=False, separators=(", ", ": ")),
            q["fact_of"],
            position,
        ]
        for position, q in enumerate(data["questions"], 1)
    ]
    want_conditions = [
        [
            row["code"],
            row["document_type"],
            row["condition_text"],
            cond["key"],
            "{" + ",".join(cond["answers"]) + "}",
        ]
        for row in data["conditions"]
        for cond in row["conditions"]
    ]
    assert _value_rows(_insert("INSERT INTO situation_questions")) == want_questions
    assert _value_rows(_insert("INSERT INTO service_card_document_conditions")) == want_conditions


def test_the_condition_statement_is_guarded_on_the_sentence_and_the_source() -> None:
    statement = _insert("INSERT INTO service_card_document_conditions")
    assert "JOIN practice_types pt ON pt.code = v.code" in statement
    assert (
        "JOIN service_card_documents d ON d.practice_type_id = pt.id "
        "AND d.document_type = v.document_type"
    ) in statement
    assert "WHERE d.condition_text = v.condition_text\n" in statement
    assert "AND d.source <> 'request'" in statement
    assert statement.rstrip().endswith("ON CONFLICT (document_id, key) DO NOTHING")


def test_the_migration_writes_no_other_table_and_changes_no_existing_one() -> None:
    forward, rollback = _halves()
    created = {"situation_questions", "service_card_document_conditions", "practice_situation"}
    statements = _statements(forward)
    inserted = {
        re.match(r"INSERT INTO (\w+)", s).group(1) for s in statements if s.startswith("INSERT")
    }
    assert inserted == {"situation_questions", "service_card_document_conditions"}
    assert {m for s in statements for m in re.findall(r"CREATE TABLE (\w+)", s)} == created
    code = "\n".join(
        line for s in statements for line in s.splitlines() if not line.startswith("    ('")
    )
    code = code.replace("ON DELETE CASCADE", "")
    for word in ("ALTER", "UPDATE", "DELETE", "DROP", "TRUNCATE"):
        assert not re.search(rf"\b{word}\b", code.upper()), word
    assert [s for s in statements if s.startswith("GRANT")] == []
    assert sum("GRANT SELECT ON TABLE" in s for s in statements) == 1
    assert _statements(rollback) == [
        "DROP TABLE practice_situation",
        "DROP TABLE service_card_document_conditions",
        "DROP TABLE situation_questions",
    ]


def test_the_migration_names_every_migration_whose_sentences_the_list_expects() -> None:
    first = MIGRATION.read_text(encoding="utf-8").splitlines()[0]
    assert first == "-- depends: 396, 405, 406, 408, 409, 411"


# The map of the rows the first review corrected, written as literals: checked in the list and in
# the migration, so a list and a migration that agree on a wrong map fail here.
PINNED = {
    ("kitap_dependent_merp", "integration_statement"): {
        "applicant_age": ["adult", "married_minor"]
    },
    ("kitas_dependent_1yr_extend", "integration_statement"): {
        "applicant_age": ["adult", "married_minor"]
    },
    ("kitas_dependent_2yr_extend", "integration_statement"): {
        "applicant_age": ["adult", "married_minor"]
    },
    ("kitap_dependent_merp", "birth_certificate"): {
        "family_tie": ["child"],
        "applicant_age": ["married_minor", "unmarried_minor"],
    },
    ("other_epo", "work_permit_rptka"): {"holder_permit_kind": ["limited_work"]},
    ("other_epo", "dkptka_payment_proof"): {
        "holder_permit_kind": ["limited_work", "permanent_work"]
    },
    ("other_erp", "work_permit_rptka"): {"holder_permit_kind": ["limited_work"]},
    ("other_erp", "dkptka_payment_proof"): {
        "holder_permit_kind": ["limited_work", "permanent_work"]
    },
}


def test_the_corrected_age_and_work_permit_rows_carry_the_pinned_answers() -> None:
    data = _data()
    questions = {q["key"]: [a["value"] for a in q["answers"]] for q in data["questions"]}
    assert questions["applicant_age"] == ["adult", "married_minor", "unmarried_minor"]
    assert questions["holder_permit_kind"][:2] == ["limited_work", "permanent_work"]
    assert "work" not in questions["holder_permit_kind"]
    listed = {
        (row["code"], row["document_type"]): {c["key"]: c["answers"] for c in row["conditions"]}
        for row in data["conditions"]
    }
    sql: dict[tuple, dict] = {}
    for code, doc, _text, key, answers in _value_rows(
        _insert("INSERT INTO service_card_document_conditions")
    ):
        sql.setdefault((code, doc), {})[key] = answers.strip("{}").split(",")
    for pair, want in PINNED.items():
        assert listed[pair] == want, pair
        assert sql[pair] == want, pair

"""Service cards, wording corrections (migration 409): the file against its reviewed list.

Parsed, not executed: the executed form is ``tests/db/test_service_cards_wording_409_pg.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
FIXTURE = FIXTURES / "visa_cards_wording_409.json"
EARLIER = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
)
MIGRATION = (
    Path(__file__).resolve().parents[4] / "db" / "migrations_v2" / "409_service_cards_wording.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this migration, not a credential.
LIST_SHA256 = (
    "d9fc99e6f00b2230d14cafcfa821e68d8c7c64d23e2c0a3eb014a829f65365ad"  # pragma: allowlist secret
)
FIELDS = ("label", "client_text", "condition_text")

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|\d+")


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
        elif tok[0] == "'":
            values.append(tok[1:-1].replace("''", "'"))
        else:
            values.append(int(tok))
    return values


def _value_rows(half: str) -> list[list]:
    return [_parse_row(line) for line in half.splitlines() if line.startswith("    ('")]


def _state(*, applied: bool = False) -> dict[str, dict]:
    """The cards as the earlier fixtures leave them, in order; optionally with the list applied."""
    cards: dict[str, dict] = {}
    for name in EARLIER:
        for card in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cards"]:
            cards[card["code"]] = json.loads(json.dumps(card))
    if applied:
        for row in _rows():
            doc = _document(cards, row)
            doc.update(row["new"])
    return cards


def _document(cards: dict[str, dict], row: dict) -> dict:
    found = [
        d for d in cards[row["code"]]["documents"] if d["document_type"] == row["document_type"]
    ]
    assert len(found) == 1, (row["code"], row["document_type"])
    return found[0]


def _always(card: dict) -> list[str]:
    return [d["document_type"] for d in card["documents"] if d["condition_text"] is None]


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == LIST_SHA256
    assert f"(sha256 {LIST_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_forward_rows_equal_the_list_and_the_rollback_exchanges_old_and_new() -> None:
    forward, rollback = _halves()
    rows = _rows()
    assert len(rows) == 57 and len({r["code"] for r in rows}) == 39
    want = [
        [
            r["code"],
            r["document_type"],
            *(r["old"][k] for k in FIELDS),
            *(r["new"][k] for k in FIELDS),
        ]
        for r in rows
    ]
    assert _value_rows(forward) == want
    assert _value_rows(rollback) == [row[:2] + row[5:] + row[2:5] for row in want]
    keys = [(r["code"], r["document_type"]) for r in rows]
    assert len(keys) == len(set(keys))


def test_the_migration_is_two_guarded_updates_of_the_documents_and_nothing_else() -> None:
    forward, rollback = _halves()
    assert MIGRATION.read_text(encoding="utf-8").startswith("-- depends: 408\n")
    statements = _statements(forward) + _statements(rollback)
    assert len(_statements(forward)) == len(_statements(rollback)) == 1
    for statement in statements:
        assert statement.startswith("UPDATE service_card_documents d\n"), statement[:60]
        assert "AND d.source <> 'request'" in statement
        for guard in (
            "d.label = v.old_label",
            "d.client_text = v.old_client_text",
            "d.condition_text IS NOT DISTINCT FROM v.old_condition_text::text",
        ):
            assert guard in statement, guard
        assert (
            "SET label = v.new_label, client_text = v.new_client_text,\n"
            "    condition_text = v.new_condition_text::text\nFROM (VALUES"
        ) in statement
        assert "JOIN practice_types pt ON pt.code = v.code" in statement
        assert "WHERE d.practice_type_id = pt.id\n" in statement
        assert "AND d.document_type = v.document_type\n" in statement
    body = "\n".join(
        line for s in statements for line in s.splitlines() if not line.startswith("    ('")
    ).upper()
    for word in ("INSERT", "DELETE", "CREATE", "ALTER", "DROP", "TRUNCATE", "GRANT"):
        assert not re.search(rf"\b{word}\b", body), word
    assert "UPDATE SERVICE_CARDS" not in body


def test_old_is_the_repository_record_of_every_row() -> None:
    state = _state()
    for row in _rows():
        doc = _document(state, row)
        assert {k: doc[k] for k in FIELDS} == row["old"], (row["code"], row["document_type"])


def test_the_change_is_in_the_words_only_in_the_sql_rows_too() -> None:
    forward, rollback = _halves()
    for half in (forward, rollback):
        rows = _value_rows(half)
        assert len(rows) == 57
        for row in rows:
            assert (row[4] is None) is (row[7] is None), row[:2]
    assert any(";" in row[3] for row in _value_rows(forward))


def test_the_change_is_in_the_words_only() -> None:
    for row in _rows():
        where = (row["code"], row["document_type"])
        assert row["old"] != row["new"], where
        assert (row["old"]["condition_text"] is None) is (row["new"]["condition_text"] is None), (
            where
        )
    after, before = _state(applied=True), _state()
    for code, card in after.items():
        for new, old in zip(card["documents"], before[code]["documents"], strict=True):
            for key in new:
                if key not in FIELDS:
                    assert new[key] == old[key], (code, new["document_type"], key)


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


SIX_MONTHS = (
    "visa_d1_tourism_1yr",
    "visa_d1_tourism_2yr",
    "visa_d1_tourism_5yr",
    "visa_d2_business_1yr",
    "visa_d2_business_2yr",
    "visa_d2_business_5yr",
)
TWELVE_MONTHS = (
    "visa_c1_tourism",
    "visa_c2_business",
    "visa_c10_speaker",
    "visa_c18_work_trial",
    "visa_d12_business_1yr",
    "visa_d12_business_2yr",
)


def test_one_paper_one_text_across_the_cards() -> None:
    texts: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for row in _rows():
        key = (row["document_type"], row["old"]["client_text"])
        texts[key][row["new"]["client_text"]].add(row["code"])
    drifting = {key: found for key, found in texts.items() if len(found) > 1}
    # The one declared exception: the passport rows that shared one old text split in exactly two
    # groups, by what the source asks (6 months of a national passport and no number for another travel document on the D1 and D2 pages,
    # 12 months on the single-entry visas and D12). Any other split fails.
    assert [key[0] for key in drifting] == ["passport"]
    groups = sorted(sorted(codes) for codes in next(iter(drifting.values())).values())
    assert groups == sorted([sorted(SIX_MONTHS), sorted(TWELVE_MONTHS)])


def test_after_the_migration_the_passport_text_promises_only_what_its_source_states() -> None:
    cards = _state(applied=True)

    def passports(code: str) -> list[dict]:
        return [d for d in cards[code]["documents"] if d["document_type"] == "passport"]

    for code in cards:
        if code.startswith(("visa_d1_", "visa_d2_")):
            for d in passports(code):
                assert "12" not in d["client_text"], code
                assert "at least 6 more months" in d["client_text"], code
                # No number is promised for a non-national travel document: no source states one.
                assert "we will confirm" in d["client_text"], code
    for code in (*TWELVE_MONTHS, "visa_b1_voa"):
        assert passports(code), code
        for d in passports(code):
            assert d["client_text"].endswith("for at least 12 months."), code
    for code, card in cards.items():
        for d in card["documents"]:
            assert not d["client_text"].endswith("for at least 12."), (code, d["document_type"])


def test_after_the_migration_the_one_year_and_two_year_cards_ask_the_same_documents() -> None:
    cards = _state(applied=True)
    pairs = [
        (code, code.replace("_1yr_", "_2yr_"))
        for code in cards
        if "_1yr_" in code and code.replace("_1yr_", "_2yr_") in cards
    ]
    assert pairs
    for one, two in pairs:
        assert cards[one]["documents"] == cards[two]["documents"], (one, two)


def test_after_the_migration_the_two_family_products_stay_apart() -> None:
    cards = _state(applied=True)
    spouse = [c for c in cards if c.startswith("kitas_spouse_")]
    dependent = [
        c for c in cards if c.startswith("kitas_dependent_") or c == "kitap_dependent_merp"
    ]
    assert spouse and dependent
    for code in spouse:
        # Spouse: the foreign spouse of an Indonesian citizen, and nobody else.
        assert "family_member_permit" not in [d["document_type"] for d in cards[code]["documents"]]
    for code in dependent:
        # Dependent: the family of a foreigner who holds a stay permit.
        assert {"family_member_permit", "marriage_certificate"} <= set(_always(cards[code])), code

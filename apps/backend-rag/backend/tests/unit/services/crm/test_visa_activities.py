"""The generator of migration 401 and the master it reads: contract 2.a to 2.d, acceptance 6.a.

No database. Refusals run on temporary copies of the master, of the card files and of the
migration history: a card file or a committed migration is never edited here.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil

import pytest

from backend.services.crm import visa_activities as va

CODES = {"B1", "BRIDGING", "C1", "C10", "C18", "C2", "D1", "D12", "D2", "E23", "E28A", "E33G"}
LAST = va.MIGRATIONS[-1][0]
COMMITTED = va.MIGRATIONS_DIR / LAST
INITIAL = va.MIGRATIONS_DIR / va.MIGRATIONS[0][0]
HEX64 = re.compile(r"[0-9a-f]{64}")
PRAGMA = "  -- pragma: allowlist secret"


def master() -> dict:
    return va.load_master()


@pytest.fixture
def world(tmp_path):
    """A temporary master, card root and migration history, all copies of the real ones."""
    m = master()
    cards = tmp_path / "law"
    for code, item in m["visas"].items():
        target = cards / item["family"]
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy(va.card_path(item["family"], code), target / f"{code}.json")
    migs = tmp_path / "migs"
    migs.mkdir()
    (migs / LAST).write_text("\n".join(va.forward_statements()))

    class World:
        pass

    w = World()
    w.master, w.cards, w.migs, w.tmp = m, cards, migs, tmp_path
    w.master_path = tmp_path / "master.json"

    def save(data=None):
        w.master_path.write_text(json.dumps(m if data is None else data))

    w.save = save
    save()

    def kw(**over):
        base = {
            "master_path": w.master_path,
            "card_root": w.cards,
            "migrations_dir": w.migs,
            "migrations": ((LAST, ()),),
        }
        base.update(over)
        return base

    w.kw = kw
    return w


# ---- the committed file and the master ----------------------------------------------------------


def test_the_committed_migration_equals_the_generator_byte_for_byte():
    assert COMMITTED.read_text() == va.emit_sql()
    assert va.emit_sql() == va.emit_sql()


def test_the_d12_reread_only_changes_its_binding_and_keeps_the_initial_schema():
    forward, rollback = COMMITTED.read_text().split(f"\n{va.ROLLBACK_MARKER}\n")
    assert "-- reread_codes: D12\n" in forward
    for sql in (forward, rollback):
        assert re.findall(r"^WHERE code = '([^']+)'$", sql, re.M) == ["D12"]
        assert "ALTER TABLE" not in sql
    assert va.bound_hashes(forward) == {"D12": va.card_sha256("D", "D12")}


def test_check_says_zero_on_the_committed_file_and_one_on_a_changed_copy(tmp_path, capsys):
    assert va.main(["--check", str(COMMITTED)]) == 0
    assert capsys.readouterr().err == ""
    changed = tmp_path / LAST
    changed.write_text(COMMITTED.read_text().replace("UPDATE visa_types", "UPDATE  visa_types", 1))
    assert va.main(["--check", str(changed)]) == 1
    assert "DRIFT:" in capsys.readouterr().err


def test_emit_sql_through_main_writes_the_same_text(capsys):
    assert va.main(["--emit-sql"]) == 0
    assert capsys.readouterr().out == COMMITTED.read_text()


def test_the_master_holds_exactly_the_twelve_codes_in_english_with_no_hash_or_date():
    m = master()
    assert set(m) == {"lang", "visas"} and m["lang"] == "en"
    assert set(m["visas"]) == CODES
    text = json.dumps(m)
    assert not HEX64.search(text)
    assert not re.search(r"20\d\d-\d\d-\d\d", text)
    for item in m["visas"].values():
        assert set(item) == {"family", "allowed", "not_allowed"}


def test_every_hash_in_the_migration_is_the_sha256_of_its_card_file_and_every_card_is_verified():
    m = master()
    bound = {}
    for filename, _ in va.MIGRATIONS:
        bound.update(va.bound_hashes((va.MIGRATIONS_DIR / filename).read_text()))
    assert set(bound) == CODES
    for code, sha in bound.items():
        path = va.card_path(m["visas"][code]["family"], code)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
        assert va.card_sha256(m["visas"][code]["family"], code) == sha
        assert json.loads(path.read_bytes())["status"] == "VERIFIED_FROM_SOURCE"


def test_the_texts_in_the_migration_are_the_masters_character_for_character():
    m = master()
    for stmt in va.forward_statements():
        code = re.search(r"WHERE code = '([^']+)'", stmt).group(1)
        body = re.search(r"\$(j+)\$(\{.*\})\$\1\$::jsonb", stmt).group(2)
        stored = json.loads(body)
        assert stored["allowed"] == _cell(m["visas"][code]["allowed"])
        assert stored["not_allowed"] == _cell(m["visas"][code]["not_allowed"])
        assert stored["lang"] == "en" and set(stored) == {
            "allowed",
            "card_sha256",
            "lang",
            "not_allowed",
        }


def _cell(cell):
    return None if cell is None else {"detail": cell["detail"], "main": cell["main"]}


def test_the_forward_part_holds_exactly_twelve_updates_each_guarded_by_its_code_and_hash():
    sql = "\n".join(va.forward_statements())
    forward = sql.split(f"\n{va.ROLLBACK_MARKER}\n", 1)[0]
    stmts = va.forward_statements()
    assert len(stmts) == 12
    assert forward.count("UPDATE ") == 12
    assert re.findall(r"^(?:INSERT|DELETE|TRUNCATE|CREATE TABLE|DROP) ", forward, re.M) == []
    bound = va.bound_hashes(sql)
    for stmt in stmts:
        assert stmt.startswith("UPDATE visa_types SET house_activities =\n")
        assert re.findall(r"\bSET\s+(\w+)\s*=", stmt) == ["house_activities"]
        assert re.search(r"^WHERE code = '[A-Z0-9]+'$", stmt, re.M)
        code = re.search(r"WHERE code = '([^']+)'", stmt).group(1)
        assert f"\n  AND card_sha256 = '{bound[code]}'" in stmt
        assert "\n  AND house_activities IS DISTINCT FROM\n" in stmt
        assert stmt.count("SET ") == 1 and stmt.count("house_activities =") == 1
        assert stmt.rstrip().endswith(PRAGMA)
        # the literal appears twice, identical
        literals = re.findall(r"^\$j\$\{.*\}\$j\$::jsonb", stmt, re.M)
        assert len(literals) == 2 and literals[0] == literals[1]
    for column in ("allowed_activities", "restrictions", "law_card", "duration", "extensions"):
        assert column not in sql
    assert sorted(bound) == [re.search(r"WHERE code = '([^']+)'", s).group(1) for s in stmts]


def test_the_migration_adds_the_column_and_the_check_idempotently_and_rolls_back_with_ignores():
    sql = INITIAL.read_text()
    forward, rollback = sql.split(f"\n{va.ROLLBACK_MARKER}\n", 1)
    assert "ALTER TABLE visa_types ADD COLUMN IF NOT EXISTS house_activities JSONB;" in forward
    assert "conname = 'vt_house_activities_chk'" in forward
    assert ") IS TRUE);" in forward
    assert "SET lock_timeout = '5s';" in forward and "SET statement_timeout = '60s';" in forward
    assert "GENERATED" in forward and "DO NOT EDIT BY HAND" in forward
    assert "python backend/services/crm/visa_activities.py --emit-sql" in forward
    assert "visa_house_activities_en.json" in forward and "Visa Oracle lane" in forward
    assert "-- squawk-ignore ban-drop-constraint" in rollback
    assert "DROP CONSTRAINT IF EXISTS vt_house_activities_chk" in rollback
    assert "-- squawk-ignore ban-drop-column" in rollback
    assert "DROP COLUMN IF EXISTS house_activities" in rollback


def test_no_line_with_a_hash_lacks_the_pragma_and_the_pragma_follows_the_closing_tag():
    lines = INITIAL.read_text().splitlines()
    holding = [ln for ln in lines if HEX64.search(ln)]
    assert len(holding) == 3 * 12
    lines += COMMITTED.read_text().splitlines()
    holding = [ln for ln in lines if HEX64.search(ln)]
    for line in holding:
        assert line.endswith(PRAGMA), line[:60]
    for line in lines:
        if line.startswith("$j$"):
            assert re.search(r"\$j\$::jsonb;?" + re.escape(PRAGMA) + "$", line)


def test_a_text_holding_the_dollar_tag_gets_a_longer_one(world):
    world.master["visas"]["C1"]["allowed"]["detail"] = "Cost $j$ appears."
    world.save()
    sql = va.emit_sql(**world.kw())
    assert "$jj${" in sql and "$j$Cost" not in sql
    assert va.forward_statements(**world.kw())[2].count("$jj$::jsonb") == 2


# ---- the refusals of 2.b ----------------------------------------------------------------------


def _refused(world, match):
    with pytest.raises(ValueError, match=match):
        va.emit_sql(**world.kw())
    with pytest.raises(ValueError, match=match):
        va.forward_statements(**world.kw())


def test_a_code_with_no_card_file_is_refused_by_name(world):
    (world.cards / "C" / "C1.json").unlink()
    _refused(world, r"C1: no card file")


def test_a_card_that_is_not_verified_is_refused_by_name(world):
    path = world.cards / "D" / "D2.json"
    card = json.loads(path.read_text())
    card["status"] = "NOT_FOUND"
    path.write_text(json.dumps(card))
    _refused(world, r"D2: its card is not VERIFIED_FROM_SOURCE")


@pytest.mark.parametrize("main", ["", "   ", None, 5])
def test_an_empty_or_missing_main_is_refused(world, main):
    world.master["visas"]["C10"]["not_allowed"]["main"] = main
    world.save()
    _refused(world, r"C10: not_allowed main is empty")


def test_a_main_of_nine_words_is_refused_and_eight_is_taken(world):
    world.master["visas"]["B1"]["allowed"]["main"] = "one two three four five six seven eight nine"
    world.save()
    _refused(world, r"B1: allowed main has more than 8 words")
    world.master["visas"]["B1"]["allowed"]["main"] = "one two three four five six seven eight"
    world.save()
    assert "eight" in va.emit_sql(**world.kw())


def test_a_detail_of_twenty_six_words_is_refused_and_twenty_five_is_taken(world):
    world.master["visas"]["E23"]["allowed"]["detail"] = " ".join(["w"] * 26)
    world.save()
    _refused(world, r"E23: allowed detail has more than 25 words")
    world.master["visas"]["E23"]["allowed"]["detail"] = "w\t" + "\n".join(["w"] * 24)
    world.save()
    assert va.emit_sql(**world.kw())


def test_a_detail_that_is_not_a_string_is_refused(world):
    world.master["visas"]["C2"]["allowed"]["detail"] = 12
    world.save()
    _refused(world, r"C2: allowed detail")


def test_a_visa_with_both_cells_null_is_refused(world):
    world.master["visas"]["D1"]["allowed"] = None
    world.master["visas"]["D1"]["not_allowed"] = None
    world.save()
    _refused(world, r"D1: both cells are null")


def test_one_null_cell_is_taken_and_stored_as_json_null(world):
    world.master["visas"]["D1"]["allowed"] = None
    world.save()
    stmt = [s for s in va.forward_statements(**world.kw()) if "code = 'D1'" in s][0]
    assert '{"allowed": null, "card_sha256"' in stmt


@pytest.mark.parametrize("lang", ["fr", "EN", "", None])
def test_a_lang_other_than_en_is_refused(world, lang):
    world.master["lang"] = lang
    world.save()
    _refused(world, r"lang must be 'en'")


# ---- a card changed since the previous migration -------------------------------------------------

SECOND = "402_visa_types_house_activities_reread.sql"


def _two(world, reread=()):
    return {"migrations": ((LAST, ()), (SECOND, tuple(reread)))}


def _change_card(world, family, code):
    path = world.cards / family / f"{code}.json"
    path.write_bytes(path.read_bytes() + b"\n")


def test_a_changed_card_is_refused_unless_its_code_is_named_in_reread_codes(world):
    _change_card(world, "C", "C1")
    with pytest.raises(ValueError, match=r"C1: card changed since the previous migration"):
        va.emit_sql(**world.kw(**_two(world)))
    with pytest.raises(ValueError, match=r"C1"):
        va.forward_statements(**world.kw(**_two(world)))
    with pytest.raises(ValueError, match=r"C1"):
        va.emit_sql(**world.kw(**_two(world, reread=("D2",))))  # another code does not do
    sql = va.emit_sql(**world.kw(**_two(world, reread=("C1",))))
    assert va.bound_hashes(sql)["C1"] == va.card_sha256("C", "C1", card_root=world.cards)
    assert va.bound_hashes(sql)["C1"] != va.bound_hashes((world.migs / LAST).read_text())["C1"]
    assert "-- reread_codes: C1\n" in sql


def test_every_changed_code_is_named_in_the_refusal(world):
    _change_card(world, "C", "C1")
    _change_card(world, "D", "D2")
    with pytest.raises(ValueError) as err:
        va.emit_sql(**world.kw(**_two(world)))
    assert "C1" in str(err.value) and "D2" in str(err.value)
    assert "B1" not in str(err.value)


def test_a_code_the_previous_migration_did_not_bind_is_new_and_not_compared(world):
    previous = va.forward_statements(**world.kw())
    kept = [s for s in previous if "code = 'D2'" not in s]
    (world.migs / LAST).write_text("\n".join(kept))
    _change_card(world, "D", "D2")
    sql = va.emit_sql(**world.kw(**_two(world)))
    assert va.bound_hashes(sql)["D2"] == va.card_sha256("D", "D2", card_root=world.cards)


def test_a_card_that_did_not_change_needs_no_reread(world):
    sql = va.emit_sql(**world.kw(**_two(world)))
    assert va.bound_hashes(sql) == {}


def test_check_names_each_drifted_code_on_its_own_line_even_when_the_generator_refuses(
    world, capsys
):
    _change_card(world, "C", "C1")
    _change_card(world, "E28", "E28A")
    committed = world.migs / LAST
    assert va.main(["--check", str(committed)], **world.kw()) == 1
    err = capsys.readouterr().err
    for code, family in (("C1", "C"), ("E28A", "E28")):
        assert (
            f"DRIFT: {code} card changed since its house reading (law/{family}/{code}.json); "
            "read it again, edit the master if needed, then append a migration\n"
        ) in err
    assert "DRIFT: B1" not in err
    # a refusal (two migrations, nobody named) still prints the DRIFT lines first
    shutil.copy(committed, world.migs / SECOND)  # the file of the second migration, as it is
    assert va.main(["--check", str(committed)], **world.kw(**_two(world))) == 1
    err = capsys.readouterr().err
    assert err.index("DRIFT: C1 card changed") < err.index("REFUSED:")
    assert "C1" in err and "E28A" in err


def test_check_with_real_cards_prints_no_drift(capsys):
    assert va.drift_lines() == []
    assert va.main(["--check", str(COMMITTED)]) == 0
    assert capsys.readouterr().err == ""


def test_the_refusals_leave_the_real_files_alone(world):
    before = {p: p.read_bytes() for p in (va.MASTER_PATH, COMMITTED)}
    _change_card(world, "C", "C1")
    with pytest.raises(ValueError):
        va.emit_sql(**world.kw(**_two(world)))
    assert {p: p.read_bytes() for p in before} == before

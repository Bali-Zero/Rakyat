"""Migration 489 (visa_types, fields proved wrong against the official page or the law): text contract.

No database: the SQL text is parsed into per-row UPDATEs and checked. The Postgres half (apply, a second apply
changes nothing, a row changed by someone else is skipped while the others change, rollback) is
``test_visa_types_proved_fields_pg.py``, which imports ``parse`` and the sections from here.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

PATH = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "489_visa_types_proved_fields.sql"
)
MARKER = "\n-- === ROLLBACK ===\n"
DATA_COLS = {"name", "benefits", "allowed_activities", "restrictions", "requirements"}
EXPECTED_ROWS = 24
EXPECTED_FIELDS = {
    "benefits": 11,
    "name": 1,
    "allowed_activities": 2,
    "restrictions": 2,
    "requirements": 12,
}

_UPDATE = re.compile(
    r"    UPDATE visa_types SET\n(?P<sets>.*?)\n    WHERE code = '(?P<code>[A-Z0-9]+)'\n"
    r"(?P<guards>.*?);\n    GET DIAGNOSTICS n = ROW_COUNT;\n    IF n = 0 THEN\n(?P<raise>.*?)\n    END IF;\n    total := total \+ n;\n",
    re.DOTALL,
)
_SET = re.compile(r"^ {8}(\w+) = (.*?),?$", re.MULTILINE)
_GUARD = re.compile(r"^ {6}AND (\w+) IS NOT DISTINCT FROM (.*)$", re.MULTILINE)
_STR = re.compile(r"'((?:[^']|'')*)'")


def literal(text: str):
    text = text.strip()
    if text.startswith("ARRAY["):
        assert text.endswith("]::text[]"), text[:60]
        return [m.replace("''", "'") for m in _STR.findall(text)]
    match = _STR.fullmatch(text)
    assert match, text[:60]
    return match.group(1).replace("''", "'")


def parse(section: str) -> dict[str, dict]:
    """code -> {"id", "set", "guard", "raise"} for every UPDATE of a section."""
    out: dict[str, dict] = {}
    for m in _UPDATE.finditer(section):
        code = m.group("code")
        assert code not in out, f"two UPDATEs for {code}"
        out[code] = {
            "set": {
                c: literal(v) if c != "last_updated" else v
                for c, v in _SET.findall(m.group("sets"))
            },
            "guard": {c: literal(v) for c, v in _GUARD.findall(m.group("guards"))},
            "raise": m.group("raise"),
        }
    return out


TEXT = PATH.read_text(encoding="utf-8")
FORWARD_TEXT, ROLLBACK_TEXT = TEXT.split(MARKER)
FORWARD = parse(FORWARD_TEXT)
ROLLBACK = parse(ROLLBACK_TEXT)

KITAP = "Path to KITAP"
PLACEHOLDER = [
    "Passport valid min 6 months",
    "Passport photo 4x6 red background",
    "Return/onward ticket",
]
BENEFIT_ROWS = {"E26", "E29", "E30", "E30A", "E30B", "E30E", "E30F", "E33G", "E34", "E35", "E35A"}
#: code -> number of elements of the list of the official page, general and special.
LIST_LENGTHS = {
    "E29": 7,
    "E31B": 10,
    "E31C": 9,
    "E31D": 10,
    "E31E": 9,
    "E31H": 8,
    "E32A": 22,
    "E32B": 30,
    "E32C": 13,
    "E32D": 17,
    "E35": 7,
}


def _data(entry: dict) -> dict:
    return {c: v for c, v in entry["set"].items() if c != "last_updated"}


def test_number_is_489_and_there_is_one_rollback_section():
    assert PATH.name.startswith("489_")
    assert TEXT.count("-- === ROLLBACK ===") == 1


def test_exactly_24_rows_and_28_fields_by_column():
    assert len(FORWARD) == EXPECTED_ROWS == len(ROLLBACK)
    assert FORWARD_TEXT.count("UPDATE visa_types") == EXPECTED_ROWS
    counts = dict.fromkeys(EXPECTED_FIELDS, 0)
    for entry in FORWARD.values():
        for col in _data(entry):
            counts[col] += 1
    assert counts == EXPECTED_FIELDS
    assert sum(counts.values()) == 28
    head = TEXT.split("SET lock_timeout")[0]
    assert "24 rows" in head and "28 fields" in head


def test_the_rows_touched_are_exactly_the_decided_ones():
    assert set(FORWARD) == BENEFIT_ROWS | {"C11", "C7C", "C7", "C22A"} | set(LIST_LENGTHS)
    # Left alone on purpose: saved page without a body, and rows with a placeholder and no page.
    for code in ("E32E", "E32F", "E31A", "E31F", "E31G", "E31J", "E33", "E33A"):
        assert code not in FORWARD, code


def test_only_five_text_columns_and_last_updated_are_written():
    for section in (FORWARD, ROLLBACK):
        for code, entry in section.items():
            assert set(entry["set"]) <= DATA_COLS | {"last_updated"}, code
            assert entry["set"]["last_updated"] == "now()"
            assert set(entry["guard"]) == set(_data(entry)), code
    code_lines = (line for line in TEXT.splitlines() if not line.lstrip().startswith("--"))
    body = re.sub(r"'(?:[^']|'')*'", "''", "\n".join(code_lines))
    for banned in (
        "house_activities",
        "law_card",
        "card_sha256",
        "processing_",
        "duration",
        "extensions",
        "cost_",
        "metadata",
        "process_steps",
        "total_stay",
        "DELETE",
        "DROP",
        "TRUNCATE",
        "INSERT",
    ):
        assert banned not in body, banned


def test_a_changed_or_missing_row_is_skipped_with_a_notice_and_nothing_raises():
    # Guilty test: apply-all runs this file on a fresh database in CI and in every deploy; one exception stops them all.
    assert "RAISE EXCEPTION" not in TEXT
    assert "RAISE" in TEXT and TEXT.count("RAISE NOTICE") == 2 * EXPECTED_ROWS + 2
    for section in (FORWARD, ROLLBACK):
        for code, entry in section.items():
            assert f"row {code} " in entry["raise"] and "skipped" in entry["raise"], code
    assert "489 forward: % of 24 rows changed" in FORWARD_TEXT
    assert "489 rollback: % of 24 rows changed" in ROLLBACK_TEXT
    assert "SET lock_timeout = '5s';" in TEXT


def test_each_update_is_keyed_by_code_and_the_production_id_is_in_the_comment():
    assert not re.search(r"WHERE id\b", TEXT)
    assert (
        len(re.findall(r"^    -- [A-Z0-9]+ \(id \d+\)$", FORWARD_TEXT, re.MULTILINE))
        == EXPECTED_ROWS
    )
    assert "-- E35 (id 282)" in FORWARD_TEXT


def test_rollback_is_the_exact_mirror():
    assert set(FORWARD) == set(ROLLBACK)
    for code, fwd in FORWARD.items():
        back = ROLLBACK[code]
        assert set(_data(back)) == set(_data(fwd)), code
        assert back["guard"] == _data(fwd), f"{code}: rollback must be guarded on the new values"
        assert _data(back) == fwd["guard"], f"{code}: rollback must restore the guarded old values"
        for col, new in _data(fwd).items():
            assert new != fwd["guard"][col], (code, col)


def test_benefits_lose_path_to_kitap_and_nothing_else():
    for code in BENEFIT_ROWS:
        old = FORWARD[code]["guard"]["benefits"]
        new = FORWARD[code]["set"]["benefits"]
        assert old == ["Legal stay in Indonesia", "Multiple entry/exit", KITAP], code
        assert new == ["Legal stay in Indonesia", "Multiple entry/exit"], code
        assert new == [x for x in old if x != KITAP]
    for code, entry in FORWARD.items():
        for col, new in _data(entry).items():
            items = [new] if isinstance(new, str) else new
            assert KITAP not in items, (code, col)


def test_e35_is_the_working_holiday_visa_in_the_form_of_its_neighbour():
    f = FORWARD["E35"]
    assert f["guard"]["name"] == "E35 - Second Home KITAS (Variant)"
    assert f["set"]["name"] == "E35 - Working Holiday KITAS"
    assert "Second Home" not in f["set"]["name"]


def test_c11_exhibitor_and_the_sentence_of_the_page():
    f = FORWARD["C11"]
    assert f["set"]["allowed_activities"][0].startswith("Taking part in meetings, incentives")
    assert "exhibitor" in f["set"]["allowed_activities"][0]
    assert not any("social" in i.lower() for i in f["set"]["allowed_activities"])
    old, new = f["guard"]["restrictions"], f["set"]["restrictions"]
    assert old == ["No work permitted", "No business activities", "Cannot exceed validity period"]
    assert new[0] == old[0] and new[2] == old[2]
    assert "No business activities" not in new
    assert (
        "wages" in new[1]
        and "; must not sell goods or services, except as needed for the exhibition joined"
        in new[1]
    )


def test_c7_may_be_paid_for_the_activity_but_not_employed():
    f = FORWARD["C7"]
    old, new = f["guard"]["restrictions"], f["set"]["restrictions"]
    assert old == ["Event-based permit", "Cannot receive Indonesian salary"]
    assert new[0] == old[0] and len(new) == 2
    assert new[1].startswith("May receive payment or facilities for the activity")
    assert "must not work in an employment relationship" in new[1]


def test_c22a_states_the_stay_of_the_page_and_keeps_its_activities():
    f = FORWARD["C22A"]
    old, new = f["guard"]["allowed_activities"], f["set"]["allowed_activities"]
    assert old[-1] == "Valid 60 days, extendable to 180 days"
    assert new[:-1] == old[:-1] and len(new) == 5
    assert new[-1] == (
        "First stay of up to 180 days from arrival; extendable by 180 days each time, up to 12 months in total"
    )


def test_c7c_changes_only_the_third_requirement():
    f = FORWARD["C7C"]
    old, new = f["guard"]["requirements"], f["set"]["requirements"]
    assert old[2] == "Portfolio or proof of talent" and len(new) == 3
    assert new[:2] == old[:2]
    assert new[2].startswith("Surat undangan dari penyelenggara kegiatan")
    assert "impresariat" in new[2] and "kontrak kerja sama" in new[2]


@pytest.mark.parametrize("code", sorted(LIST_LENGTHS))
def test_each_list_is_the_page_list_not_the_placeholder(code):
    f = FORWARD[code]
    assert f["guard"]["requirements"] == PLACEHOLDER
    new = f["set"]["requirements"]
    assert len(new) == LIST_LENGTHS[code]
    assert len(set(new)) == len(new), "a repeated element"
    assert not set(new) & set(PLACEHOLDER)
    assert not any("4x6" in i or "Return/onward" in i for i in new)
    assert any(i.startswith("Persyaratan khusus") for i in new)
    assert not any(i.startswith("Persyaratan khusus") for i in new[:3])
    assert all(i == i.strip() and i for i in new)


def test_the_lists_hold_the_items_that_make_the_pages_different():
    f = {c: FORWARD[c]["set"]["requirements"] for c in LIST_LENGTHS}
    # the page of E31B opens with the line of E31A (an Indonesian spouse); the law (22/2023 art. 44) asks the guarantee and the permit
    assert not any("warga negara indonesia" in i.lower() for i in f["E31B"])
    assert (
        f["E31B"][0]
        == "Bukti penjaminan dari Penjamin atau bukti Jaminan Keimigrasian suami atau istrinya"
    )
    assert f["E31B"][-1].startswith(
        "Persyaratan khusus: Izin Tinggal Terbatas atau Izin Tinggal Tetap suami atau istri yang sah"
    )
    assert not any(i.endswith("Detail") for v in f.values() for i in v), (
        "the label of a link is not a requirement"
    )
    assert "Kartu Keluarga (KK) ayah/ibu Warga Negara Indonesia." in f["E31C"][-1]
    assert any("US$25.000" in i for i in f["E32A"])
    assert any("Visa 5 Tahun" in i and "US$30.000" in i for i in f["E32B"])
    assert any("Visa 10 Tahun" in i and "US$60.000" in i for i in f["E32B"])
    assert any("US$10.000" in i for i in f["E32D"])
    assert any(i.endswith("Izin dari Badan Riset dan Inovasi Nasional") for i in f["E29"])
    assert any("Surat rekomendasi dari Badan Imigrasi" in i for i in f["E35"])
    assert f["E32C"][2].endswith("atau jumlah yang setara")


def test_no_processing_time_or_stay_wording_is_written():
    pattern = re.compile(r"processing|pemrosesan|turnaround|express|hari kerja|working days?", re.I)
    for section in (FORWARD, ROLLBACK):
        for code, entry in section.items():
            for col, value in _data(entry).items():
                for item in [value] if isinstance(value, str) else value:
                    assert not pattern.search(item), (code, col, item)


# Fingerprints of the values as they were reviewed next to their sources on 2026-12-16. One changed word anywhere turns this
# red: the new value must then be read again next to its source before the pin moves.
REVIEWED = {
    ("C22A", "allowed_activities"): 230043473170647,
    ("C7", "restrictions"): 110578040753292,
    ("C11", "allowed_activities"): 194443756915762,
    ("C11", "restrictions"): 269775769510494,
    ("C7C", "requirements"): 194637578332058,
    ("E29", "requirements"): 190242086344064,
    ("E31B", "requirements"): 10658998386993,
    ("E31C", "requirements"): 51800435366724,
    ("E31D", "requirements"): 156671911588405,
    ("E31E", "requirements"): 73987315101601,
    ("E31H", "requirements"): 254164369487513,
    ("E32A", "requirements"): 115553098364592,
    ("E32B", "requirements"): 13449388461313,
    ("E32C", "requirements"): 263979882294666,
    ("E32D", "requirements"): 221731381376474,
    ("E35", "name"): 157198544409053,
    ("E35", "requirements"): 141579950302172,
}


def _digest(value) -> int:
    """First 48 bits of the SHA-256, as a number: a hex string here reads as a secret to the scanner."""
    text = "\n".join([value] if isinstance(value, str) else value)
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:6], "big")


def test_every_new_value_is_the_reviewed_one():
    found = {
        (code, col): _digest(value)
        for code, entry in FORWARD.items()
        for col, value in _data(entry).items()
        if col
        != "benefits"  # pinned word for word by test_benefits_lose_path_to_kitap_and_nothing_else
    }
    assert found == REVIEWED


# Fingerprints of the OLD values, taken from the rows production served on 2026-12-16 (GET /api/knowledge/visa) and not from
# this migration: a guard that does not hold the served value would skip its row in silence.
SERVED_BEFORE = {
    ("C11", "allowed_activities"): 99838900181919,
    ("C11", "restrictions"): 190587540527160,
    ("C22A", "allowed_activities"): 171451836579970,
    ("C7", "restrictions"): 228010184191828,
    ("C7C", "requirements"): 122950191078615,
    ("E26", "benefits"): 54061199663039,
    ("E29", "benefits"): 54061199663039,
    ("E29", "requirements"): 207146743225410,
    ("E30", "benefits"): 54061199663039,
    ("E30A", "benefits"): 54061199663039,
    ("E30B", "benefits"): 54061199663039,
    ("E30E", "benefits"): 54061199663039,
    ("E30F", "benefits"): 54061199663039,
    ("E31B", "requirements"): 207146743225410,
    ("E31C", "requirements"): 207146743225410,
    ("E31D", "requirements"): 207146743225410,
    ("E31E", "requirements"): 207146743225410,
    ("E31H", "requirements"): 207146743225410,
    ("E32A", "requirements"): 207146743225410,
    ("E32B", "requirements"): 207146743225410,
    ("E32C", "requirements"): 207146743225410,
    ("E32D", "requirements"): 207146743225410,
    ("E33G", "benefits"): 54061199663039,
    ("E34", "benefits"): 54061199663039,
    ("E35", "benefits"): 54061199663039,
    ("E35", "name"): 6859798919024,
    ("E35", "requirements"): 207146743225410,
    ("E35A", "benefits"): 54061199663039,
}


def test_every_old_value_is_the_one_production_served():
    for section, part in ((FORWARD, "guard"), (ROLLBACK, "set")):
        found = {
            (code, col): _digest(section[code][part][col])
            for code, entry in FORWARD.items()
            for col in _data(entry)
        }
        assert found == SERVED_BEFORE, part


# (row, words of the regulation that must be there, words of the page that must not)
LAW_OVER_PAGE = [
    # Permenkumham 11/2024 art. 50(1)(b): the parent joins the child, so the guarantee is the child's
    ("E31H", "bukti Jaminan Keimigrasian anaknya", "komitmen orang tua"),
    ("E31H", "Akta kelahiran anak yang", "Akta kelahiran yang"),  # art. 50(2)(a)
    # Permenkumham 11/2024 art. 65(1)(b), (2) and art. 1 no. 19: the guarantee is in place of a sponsor
    ("E35", "Surat rekomendasi dari Badan Imigrasi", "Penjamin"),
    # Permenkumham 22/2023 art. 45(2)(b)(1)
    ("E31C", "penerjemah tersumpah kecuali bahasa Inggris", "tersumpah*"),
    (
        "E31E",
        "Akta perkawinan atau buku nikah orang tua yang",
        "Surat keterangan nikah",
    ),  # art. 47(2)(b)
    ("E31E", "Akta kelahiran yang", "Surat keterangan lahir"),  # art. 47(2)(a)
    # art. 54(2), 53(2) and 55(2), 52(2): the 90 days run from the permit
    ("E32A", "sejak tanggal diberikannya Izin Tinggal Terbatas", "tanggal masuk"),
    ("E32B", "sejak tanggal diberikannya Izin Tinggal Terbatas", "tanggal masuk"),
    ("E32D", "sejak tanggal diberikannya Izin Tinggal Terbatas", "tanggal masuk"),
    ("E32B", "akta kelahiran;", "akta kelahiran; dan"),  # art. 53(3), 55(3): alternatives
]


@pytest.mark.parametrize(("code", "law", "page"), LAW_OVER_PAGE)
def test_where_page_and_regulation_disagree_the_words_are_those_of_the_regulation(code, law, page):
    text = "\n".join(FORWARD[code]["set"]["requirements"])
    assert law in text and page not in text


def test_an_asterisk_has_its_note_in_the_same_list():
    for code in LIST_LENGTHS:
        text = "\n".join(FORWARD[code]["set"]["requirements"])
        if "*" in text:
            assert "tidak diperlukan jika dokumen" in text, code


def test_the_former_citizen_rows_follow_the_law_where_the_page_contradicts_itself():
    """Permenkumham 22/2023 art. 51 (E32C), 52 (E32D) and 54 (E32A): a former citizen WAS Indonesian."""
    f = {c: FORWARD[c]["set"]["requirements"] for c in ("E32A", "E32C", "E32D")}
    for code, items in f.items():
        proof = [i for i in items if "yang membuktikan bahwa Orang Asing" in i]
        assert len(proof) == 1 and "tersebut pernah menjadi warga negara Indonesia" in proof[0], (
            code
        )
        assert not any("adalah warga negara" in i or "orang tuanya" in i for i in items), code
    assert f["E32C"][0] == "Bukti penjaminan dari Penjamin"
    assert f["E32D"][0] == "Bukti Jaminan Keimigrasian"
    # the line belongs to the child of a permit holder, and stays there
    assert "orang tuanya (WNA)" in FORWARD["E31E"]["set"]["requirements"][0]

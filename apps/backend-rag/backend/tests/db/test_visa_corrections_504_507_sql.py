"""Migrations 504-507 (D7 stay, the two RPTKA prices, the fee steps of seven cards, the passport line of nine), 508 (the State
charges of the E23) and 509 (the two services that close a company): text contract.

The Postgres half is ``test_visa_corrections_504_507_pg.py``, which imports the sections from here.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[2]
_FOLDER = _BACKEND / "db" / "migrations_v2"
_SHEET = _BACKEND / "data" / "bali_zero_official_prices_2026.json"
FILES = {
    504: "504_visa_types_d7_stay_30_days.sql",
    505: "505_practice_types_rptka_only_prices.sql",
    506: "506_visa_types_fee_steps_and_prices.sql",
    507: "507_service_cards_kitas_passport_six_months.sql",
    508: "508_visa_types_e23_state_charges_included.sql",
    509: "509_practice_types_two_closing_services.sql",
}
TEXTS = {number: (_FOLDER / name).read_text(encoding="utf-8") for number, name in FILES.items()}
MARKER = "-- === ROLLBACK ==="

#: table and rows that each file may touch
ROWS = {
    504: ("visa_types", ["D7"]),
    505: ("practice_types", ["other_imta_rptka_only_12mo", "other_imta_rptka_only_6mo_or_less"]),
    506: ("visa_types", ["C1", "C22A", "D12", "E23", "E33E", "E33F", "E33G"]),
    507: (
        "service_card_documents",
        [
            "kitas_working_offshore",
            "kitas_investor_2yr_offshore",
            "kitas_remote_worker_offshore",
            "kitas_freelance_offshore",
            "kitas_retirement_offshore",
            "kitas_spouse_1yr_offshore",
            "kitas_spouse_2yr_offshore",
            "kitas_dependent_1yr_offshore",
            "kitas_dependent_2yr_offshore",
        ],
    ),
    508: ("visa_types", ["E23"]),
    509: ("practice_types", ["company_dissolving", "tax_close_pma_company"]),
}
_UPDATE_RE = re.compile(r"    UPDATE (\w+) SET\n(.*?)\n    WHERE (.*?);\n", re.DOTALL)
_STAMPS = (
    "last_updated = now()",
    "last_updated = CURRENT_TIMESTAMP",
    "updated_at = CURRENT_TIMESTAMP",
)


def sections(number: int) -> tuple[str, str]:
    forward, rollback = TEXTS[number].split(MARKER)
    return forward, rollback


def updates(section: str) -> dict[str, dict]:
    """code -> table, the columns that are set and the columns that are guarded, both as SQL text."""
    found: dict[str, dict] = {}
    for table, body, where in _UPDATE_RE.findall(section):
        lines = [line.strip().rstrip(",") for line in body.splitlines()]
        written = dict(line.split(" = ", 1) for line in lines if line not in _STAMPS)
        guard = dict(
            re.findall(r"AND (\w+) IS NOT DISTINCT FROM (.*?)(?=\n      AND |\Z)", where, re.DOTALL)
        )
        [code] = re.findall(r"\bcode = '([^']+)'", where)
        assert code not in found
        found[code] = {"table": table, "set": written, "guard": guard, "where": where}
    return found


#: What production held on 2026-12-25 (read-only), written here by hand: the guards of 508 and 509 are compared with it.
E23_STEPS = [
    "Perusahaan sponsor mengajukan RPTKA ke Kemenaker",
    "Setelah RPTKA disetujui, ajukan IMTA",
    "Apply visa E23 di evisa.imigrasi.go.id",
    "Bayar PNBP dan DKP-TKA (US$100/bulan)",
    "KITAS terbit setelah masuk Indonesia",
]
TAX_CLOSURE_TEXT = (
    "Range Rp 6.000.000 – 7.500.000. Full closure and deregistration of an Indonesian PT PMA, including notarial deed, "
    "BKPM and tax authority deregistration. Process up to 1 year."
)


def _code_of(section: str) -> str:
    return "\n".join(
        x for x in section.splitlines() if x.strip() and not x.lstrip().startswith("--")
    )


@pytest.mark.parametrize("number", sorted(FILES))
def test_each_file_touches_its_rows_only_and_the_way_back_mirrors_it(number: int) -> None:
    assert TEXTS[number].count(MARKER) == 1
    table, codes = ROWS[number]
    forward, rollback = (updates(section) for section in sections(number))
    assert sorted(forward) == sorted(rollback) == sorted(codes)
    for code in codes:
        there, back = forward[code], rollback[code]
        assert there["table"] == back["table"] == table
        assert set(there["set"]) == set(there["guard"])
        assert (back["set"], back["guard"]) == (there["guard"], there["set"])
        row = f"code = '{code}'"
        if table == "service_card_documents":
            row = f"document_type = 'passport' AND active AND practice_type_id = (SELECT id FROM practice_types WHERE {row})"
        for one in (
            there,
            back,
        ):  # the row and its old values, and nothing else that could stop the UPDATE
            old = "".join(
                f"\n      AND {column} IS NOT DISTINCT FROM {value}"
                for column, value in one["guard"].items()
            )
            assert one["where"] == row + old and not re.search(
                r"\b(AND|OR)\b\s*(?i:false|true|null)\b", one["where"]
            )


@pytest.mark.parametrize("number", sorted(FILES))
def test_no_other_statement_hides_in_a_file(number: int) -> None:
    for section, mode in zip(sections(number), ("forward", "rollback"), strict=True):
        code, rows = _code_of(section), len(ROWS[number][1])
        assert (
            len(re.findall(r"\bUPDATE\b", code, re.IGNORECASE)) == rows and code.count("DO $$") == 1
        )
        banned = r"\b(DELETE|DROP|TRUNCATE|INSERT|MERGE|ALTER|CREATE|GRANT|EXCEPTION|EXECUTE|PERFORM|CALL)\b"
        assert not re.search(banned, code, re.IGNORECASE)
        assert (
            mode == "rollback"
            or "SET lock_timeout = '5s';\nSET statement_timeout = '60s';\n" in code
        )
        assert (
            code.count("GET DIAGNOSTICS n = ROW_COUNT;")
            == code.count("total := total + n;")
            == rows
        )
        assert f"RAISE NOTICE '{number} {mode}: % of {rows} rows changed', total;" in code
        assert all(
            f"RAISE NOTICE '{number} {mode}: row {one} (id " in code for one in ROWS[number][1]
        )


def test_a_stay_on_d7_is_30_days_and_no_60_is_left() -> None:
    row = updates(sections(504)[0])["D7"]
    assert row["set"] == {
        "duration": "'30 days per entry (1/2 year validity)'",
        "benefits": "ARRAY['Multiple entries for arts performances', 'Max 30 days per visit']::text[]",
    }
    assert {k: v.replace("60 days", "30 days") for k, v in row["guard"].items()} == row["set"]


def test_the_two_rptka_prices_are_the_ones_of_the_price_sheet() -> None:
    sheet = json.loads(_SHEET.read_text(encoding="utf-8"))["services"]["other_process"]
    rows = updates(sections(505)[0])
    for code, key in (
        ("other_imta_rptka_only_12mo", "Process IMTA & RPTKA Only (12 Months)"),
        ("other_imta_rptka_only_6mo_or_less", "Process IMTA & RPTKA Only (6 Months or Less)"),
    ):
        price = sheet[key]["price"].removesuffix(" IDR").replace(".", "")
        assert rows[code]["set"] == {"base_price": price}
    assert rows["other_imta_rptka_only_12mo"]["set"] == {"base_price": "6000000"}


def test_no_card_tells_the_client_to_pay_the_state_and_the_other_steps_stay() -> None:
    paid = "Biaya pemerintah (PNBP) dibayar oleh Bali Zero dan sudah termasuk dalam harga"
    for code, row in updates(sections(506)[0]).items():
        if code == "E23":
            assert "process_steps" not in row["set"]
            continue
        old, new = (re.findall(r"'([^']*)'", row[k]["process_steps"]) for k in ("guard", "set"))
        changed = [(a, b) for a, b in zip(old, new, strict=True) if a != b]
        assert len(changed) == 1 and changed[0][0].startswith("Bayar ") and changed[0][1] == paid, (
            code
        )
        assert not any(step.startswith("Bayar ") for step in new)


def test_the_two_prices_of_506_are_the_ones_of_the_price_sheet() -> None:
    kitas = json.loads(_SHEET.read_text(encoding="utf-8"))["services"]["kitas_permits"]
    rows = updates(sections(506)[0])
    assert (
        rows["E33E"]["set"]["cost_visa"]
        == f"'{kitas['E33E Second Home Senior (5 Years)']['price']}'"
    )
    assert rows["E33E"]["set"]["duration"] == "'5 years'"
    # The range of the sheet of its day; migration 512 moves it for 2027.
    assert rows["E23"]["set"] == {"cost_visa": "'25.800.000 - 36.500.000 IDR'"}


def test_the_nine_passport_lines_say_six_months_and_promise_an_answer_for_other_documents() -> None:
    new = (
        "'Your passport photo page. A national passport must be valid for at least 6 more months; if you hold another "
        "travel document, we will confirm validity and eligibility before filing.'"
    )
    old = (
        "'Your passport photo page, with enough validity left for the permit. We will confirm the exact validity "
        "needed.'"
    )
    for code, row in updates(sections(507)[0]).items():
        assert (row["set"], row["guard"]) == ({"client_text": new}, {"client_text": old}), code


def test_the_e23_card_says_that_both_state_charges_are_inside_and_its_other_steps_stay() -> None:
    row = updates(sections(508)[0])["E23"]
    old, new = (re.findall(r"'([^']*)'", row[k]["process_steps"]) for k in ("guard", "set"))
    assert old == E23_STEPS
    assert [(a, b) for a, b in zip(old, new, strict=True) if a != b] == [
        (
            "Bayar PNBP dan DKP-TKA (US$100/bulan)",
            "Biaya pemerintah (PNBP dan DKP-TKA US$100/bulan) dibayar oleh Bali Zero dan sudah termasuk dalam harga",
        )
    ]


def test_each_closing_says_what_the_price_sheet_says_and_that_the_other_is_separate() -> None:
    services = json.loads(_SHEET.read_text(encoding="utf-8"))["services"].values()
    sheet = {name: row.get("description_en") for group in services for name, row in group.items()}
    rows = updates(sections(509)[0])
    assert [rows[code]["guard"] for code in ("company_dissolving", "tax_close_pma_company")] == [
        {"description": "NULL"},
        {"description": f"'{TAX_CLOSURE_TEXT}'"},
    ]
    company, tax = (
        rows[code]["set"]["description"] for code in ("company_dissolving", "tax_close_pma_company")
    )
    assert company == f"'{sheet['Dissolving Company']}'"
    assert (
        tax
        == f"'Range Rp 6.000.000 – 7.500.000. {sheet['Close PMA Company']} Process up to 1 year.'"
    )
    assert company.endswith("The tax closure is a separate service.'")
    assert "The notarial deed and the closing of the licences are a separate service." in tax

"""Service cards, tax round 3 (migration 427): the file against its reviewed list.

Parsed, not executed: the executed form is ``tests/db/test_service_cards_round3_427_pg.py``.
Two parts in one file: 24 new cards of the tax block (two lists written once and given to nine
tiers each) and one service retired from the catalogue. Every conditional row of this migration
carries a free-text condition only: no structured condition exists for a tax question.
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
FIXTURE = FIXTURES / "tax_cards_round3.json"
MIGRATION = (
    Path(__file__).resolve().parents[4]
    / "db"
    / "migrations_v2"
    / "427_service_cards_tax_round3.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this migration, not a credential.
LIST_SHA256 = (
    "017c1dd8234870b33136b64bea26c4ed523bc3d4be1c0d119e219ad5cdf8ad63"  # pragma: allowlist secret
)
STORED = ("document_type", "label", "client_text", "provider", "condition_text", "reuse", "source")
TAG = "migration_427"
RETIRED = "tax_efin_application"
LIVE_TAX_CARD = "tax_annual_company"
EARLIER_CARDS = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
    "visa_cards_batch3.json",
    "company_cards_batch4.json",
    "tax_cards_batch5.json",
)
EARLIER_ROWS = (
    "visa_cards_wording_409.json",
    "visa_cards_round2.json",
    "company_cards_followup_416.json",
)

SINGLE = [
    "tax_npwpd_registration",
    "tax_npwp_personal_coretax",
    "tax_npwp_personal_no_kitas",
    "tax_bpjs_employee",
    "tax_lkpm_yearly",
    "tax_annual_personal",
]
BASIC = [
    "tax_monthly_basic_0_50",
    "tax_monthly_basic_50_100",
    "tax_monthly_basic_100_150",
    "tax_monthly_basic_150_200",
    "tax_monthly_basic_200_250",
    "tax_monthly_basic_250_300",
    "tax_monthly_basic_300_350",
    "tax_monthly_basic_350_400",
    "tax_monthly_basic_400_plus",
]
BUNDLED = [
    "tax_monthly_bundled_0_50",
    "tax_monthly_bundled_50_100",
    "tax_monthly_bundled_100_150",
    "tax_monthly_bundled_150_200",
    "tax_monthly_bundled_200_250",
    "tax_monthly_bundled_250_300",
    "tax_monthly_bundled_300_350",
    "tax_monthly_bundled_350_400",
    "tax_monthly_bundled_400_plus",
]
ALL_CODES = SINGLE + BASIC + BUNDLED
LEGACY_TIERS = [
    "tax_monthly_basic_100_200",
    "tax_monthly_basic_200_plus",
    "tax_monthly_bundled_100_200",
    "tax_monthly_bundled_200_plus",
]
LIST_OF = {
    **{code: code for code in SINGLE},
    **dict.fromkeys(BASIC, "tax_monthly_basic"),
    **dict.fromkeys(BUNDLED, "tax_monthly_bundled"),
}

KEYS = {
    "tax_npwpd_registration": [
        "npwpd_business_details",
        "npwpd_owner_id",
        "business_front_photo",
        "company_npwp",
        "business_permit_proof",
        "signed_npwpd_registration_form",
    ],
    "tax_npwp_personal_coretax": [
        "current_stay_permit",
        "passport",
        "personal_contact_details",
        "photo",
    ],
    "tax_npwp_personal_no_kitas": [
        "passport",
        "photo",
        "photo_holding_passport",
        "personal_contact_details",
    ],
    "tax_bpjs_employee": [
        "company_npwp",
        "business_licence_or_application_proof",
        "worker_wage_data",
        "employee_passport",
        "worker_e_ktp",
        "owner_e_ktp",
        "family_card",
        "previous_bpjs_tk_member_number",
    ],
    "tax_lkpm_yearly": [
        "lkpm_investment_labor_revenue_data",
    ],
    "tax_annual_personal": [
        "assets_and_debts_list",
        "employer_income_tax_slip",
    ],
    "tax_monthly_basic": [
        "company_bank_statement",
        "sales_purchase_records",
        "payroll_records",
        "withholding_slip_received",
    ],
    "tax_monthly_bundled": [
        "company_bank_statement",
        "sales_purchase_records",
        "payroll_records",
        "withholding_slip_received",
        "lkpm_investment_labor_revenue_data",
        "assets_and_debts_list",
    ],
}
EVERYONE = {
    "tax_npwpd_registration": [
        "npwpd_business_details",
        "npwpd_owner_id",
        "business_front_photo",
    ],
    "tax_npwp_personal_coretax": [
        "current_stay_permit",
        "passport",
        "personal_contact_details",
        "photo",
    ],
    "tax_npwp_personal_no_kitas": [
        "passport",
        "photo",
        "photo_holding_passport",
        "personal_contact_details",
    ],
    "tax_bpjs_employee": [
        "company_npwp",
        "business_licence_or_application_proof",
        "worker_wage_data",
    ],
    "tax_lkpm_yearly": [
        "lkpm_investment_labor_revenue_data",
    ],
    "tax_annual_personal": [
        "assets_and_debts_list",
    ],
    "tax_monthly_basic": [
        "company_bank_statement",
        "sales_purchase_records",
    ],
    "tax_monthly_bundled": [
        "company_bank_statement",
        "sales_purchase_records",
    ],
}

# Every row of every list, word for word: key, label, client text, condition, provider, reuse,
# source.
LISTS = {
    "tax_npwpd_registration": [
        (
            "npwpd_business_details",
            "Business and tax-object details for the NPWPD form",
            "The business name, type and full address, your email and phone, when the business started operating, how many employees it has and what payment devices it uses. NPWPD is the regional tax number of a business.",
            None,
            "client",
            "fresh",
            "house",
        ),
        (
            "npwpd_owner_id",
            "ID of the business owner or person in charge",
            "The ID of the business owner or person in charge: an e-KTP (Indonesian ID card) for an Indonesian, or a KITAS (limited stay permit), KITAP (permanent stay permit) or passport for a foreigner.",
            None,
            "client",
            "client_file",
            "house",
        ),
        (
            "business_front_photo",
            "Photo of the front of the business premises",
            "A photo of the front of your business premises (shop, villa or restaurant frontage).",
            None,
            "client",
            "fresh",
            "house",
        ),
        (
            "company_npwp",
            "Company NPWP",
            "Only if the business is run through a PT or CV (a company): your company's NPWP, the tax number card.",
            "only when the business is run through a PT or CV and not by an individual owner",
            "client",
            "client_file",
            "house",
        ),
        (
            "business_permit_proof",
            "Licences your business already holds",
            "Only if you already hold licences for this business: a copy of each one.",
            "only when the business already holds licences",
            "client",
            "client_file",
            "house",
        ),
        (
            "signed_npwpd_registration_form",
            "Signed NPWPD registration form",
            "Only if your business is in Gianyar, Badung or Denpasar regency: we prepare the regency's NPWPD registration form for the owner to sign. Please return a scan or photo of the signed form.",
            "only when the business is in Gianyar, Badung or Denpasar regency",
            "us",
            "fresh",
            "official",
        ),
    ],
    "tax_npwp_personal_coretax": [
        (
            "current_stay_permit",
            "Active KITAS",
            "Your current KITAS (the limited stay permit card). This service is for someone who already holds one.",
            None,
            "client",
            "client_file",
            "house",
        ),
        (
            "passport",
            "Passport",
            "Your passport photo page (the current valid passport).",
            None,
            "client",
            "client_file",
            "house",
        ),
        (
            "personal_contact_details",
            "Active email address and mobile number",
            "An email address and a mobile phone number you can use right now, for your tax registration.",
            None,
            "client",
            "fresh",
            "house",
        ),
        (
            "photo",
            "Recent photo",
            "A recent colour photo.",
            None,
            "client",
            "client_file",
            "house",
        ),
    ],
    "tax_npwp_personal_no_kitas": [
        (
            "passport",
            "Passport",
            "Your passport photo page (the current valid passport).",
            None,
            "client",
            "client_file",
            "official",
        ),
        (
            "photo",
            "Recent photo",
            "A recent colour photo.",
            None,
            "client",
            "fresh",
            "official",
        ),
        (
            "photo_holding_passport",
            "Photo of you holding your passport",
            "A colour photo of you holding your open passport, so that your face and the photo page can both be seen.",
            None,
            "client",
            "fresh",
            "official",
        ),
        (
            "personal_contact_details",
            "Active email address and mobile number",
            "An email address and a mobile phone number you can use right now, for your tax registration.",
            None,
            "client",
            "fresh",
            "official",
        ),
    ],
    "tax_bpjs_employee": [
        (
            "company_npwp",
            "Company NPWP",
            "A copy of your company's NPWP (tax identification number).",
            None,
            "client",
            "client_file",
            "official",
        ),
        (
            "business_licence_or_application_proof",
            "Business licence, or proof that you applied for it",
            "Your company's business licence and/or temporary evidence from the competent authority that the licence is being processed.",
            None,
            "client",
            "client_file",
            "official",
        ),
        (
            "worker_wage_data",
            "Worker headcount and wage data",
            "The number of workers and their wages, for the employment social security agency's form. These data are submitted after the employer is registered.",
            None,
            "client",
            "fresh",
            "official",
        ),
        (
            "employee_passport",
            "Passport of a foreign worker",
            "Only if a worker is a foreign national who works in Indonesia for at least 6 months: a copy of their passport.",
            "only when a worker being registered is a foreign national employed in Indonesia for at least 6 months",
            "client",
            "client_file",
            "official",
        ),
        (
            "worker_e_ktp",
            "e-KTP of an Indonesian worker",
            "Only if your company has an Indonesian worker to register: a copy of their e-KTP (Indonesian identity card).",
            "only when the company has an Indonesian worker to register",
            "client",
            "client_file",
            "official",
        ),
        (
            "owner_e_ktp",
            "e-KTP of the company owner",
            "Only if the owner of the company is Indonesian: a copy of the owner's e-KTP (Indonesian identity card).",
            "only when the owner of the company is Indonesian",
            "client",
            "client_file",
            "official",
        ),
        (
            "family_card",
            "Family card (Kartu Keluarga) of the company owner",
            "Only if the owner of the company is Indonesian: a copy of the owner's family card (Kartu Keluarga).",
            "only when the owner of the company is Indonesian",
            "client",
            "client_file",
            "official",
        ),
        (
            "previous_bpjs_tk_member_number",
            "Earlier BPJS Ketenagakerjaan membership number",
            "Only if an employee was already a member of BPJS Ketenagakerjaan (the employment social security agency) through a previous employer: their earlier membership number.",
            "only when an employee was already a BPJS Ketenagakerjaan member through a previous employer",
            "client",
            "fresh",
            "house",
        ),
    ],
    "tax_lkpm_yearly": [
        (
            "lkpm_investment_labor_revenue_data",
            "Investment, labour and revenue data for the LKPM report",
            "The data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.",
            None,
            "client",
            "fresh",
            "house",
        ),
    ],
    "tax_annual_personal": [
        (
            "assets_and_debts_list",
            "List of your assets and debts",
            "A list of everything you own and everything you owe, for the tax year. It goes into your personal annual tax return.",
            None,
            "client",
            "fresh",
            "house",
        ),
        (
            "employer_income_tax_slip",
            "Employer's income tax withholding slip",
            "Only if you were employed in Indonesia during the tax year: the income tax withholding slip your employer gave you (bukti potong PPh Pasal 21).",
            "only when the person was employed in Indonesia during the tax year",
            "client",
            "fresh",
            "house",
        ),
    ],
    "tax_monthly_basic": [
        (
            "company_bank_statement",
            "Company bank statements for the month",
            "The month's statements of all your company's bank accounts.",
            None,
            "client",
            "fresh",
            "house",
        ),
        (
            "sales_purchase_records",
            "Sales and purchase records for the month",
            "Your company's sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.",
            None,
            "client",
            "fresh",
            "house",
        ),
        (
            "payroll_records",
            "Payroll for the month",
            "Only if your company has employees: the month's payroll list or payslips (who was paid and how much).",
            "only when the company has employees",
            "client",
            "fresh",
            "house",
        ),
        (
            "withholding_slip_received",
            "Income tax withholding or collection slips received",
            "Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.",
            "only when a customer withheld or collected income tax from a payment to the company",
            "client",
            "fresh",
            "house",
        ),
    ],
    "tax_monthly_bundled": [
        (
            "company_bank_statement",
            "Company bank statements for the month",
            "The month's statements of all your company's bank accounts.",
            None,
            "client",
            "fresh",
            "house",
        ),
        (
            "sales_purchase_records",
            "Sales and purchase records for the month",
            "Your company's sales and purchase records for the month: invoices, receipts and cash records of what the company sold and bought.",
            None,
            "client",
            "fresh",
            "house",
        ),
        (
            "payroll_records",
            "Payroll for the month",
            "Only if your company has employees: the month's payroll list or payslips (who was paid and how much).",
            "only when the company has employees",
            "client",
            "fresh",
            "house",
        ),
        (
            "withholding_slip_received",
            "Income tax withholding or collection slips received",
            "Only if a customer withheld or collected income tax from a payment to your company: the withholding or collection slips (bukti pemotongan atau pemungutan PPh) you received for the month.",
            "only when a customer withheld or collected income tax from a payment to the company",
            "client",
            "fresh",
            "house",
        ),
        (
            "lkpm_investment_labor_revenue_data",
            "Investment, labour and revenue data for the LKPM report",
            "Only if an LKPM report is due for your company: the data for your LKPM (the periodic investment activity report filed through the OSS online licensing system): your investment spending (equipment, buildings, vehicles, land, working capital, other costs), your Indonesian and foreign staff counts, your revenue for the period and the cumulative figure, and any obstacles you faced.",
            "only when an LKPM investment report is due for the company",
            "client",
            "fresh",
            "house",
        ),
        (
            "assets_and_debts_list",
            "List of your assets and debts",
            "Only if your personal annual tax return is being prepared (it is included in your plan): a list of everything you own and everything you owe, for the tax year.",
            "only when the owner's personal annual tax return is being prepared",
            "client",
            "fresh",
            "house",
        ),
    ],
}

# Provider, reuse and source of every row, in the order of its list.
PROVIDER_REUSE_SOURCE = {
    "tax_npwpd_registration": [
        ("client", "fresh", "house"),
        ("client", "client_file", "house"),
        ("client", "fresh", "house"),
        ("client", "client_file", "house"),
        ("client", "client_file", "house"),
        ("us", "fresh", "official"),
    ],
    "tax_npwp_personal_coretax": [
        ("client", "client_file", "house"),
        ("client", "client_file", "house"),
        ("client", "fresh", "house"),
        ("client", "client_file", "house"),
    ],
    "tax_npwp_personal_no_kitas": [
        ("client", "client_file", "official"),
        ("client", "fresh", "official"),
        ("client", "fresh", "official"),
        ("client", "fresh", "official"),
    ],
    "tax_bpjs_employee": [
        ("client", "client_file", "official"),
        ("client", "client_file", "official"),
        ("client", "fresh", "official"),
        ("client", "client_file", "official"),
        ("client", "client_file", "official"),
        ("client", "client_file", "official"),
        ("client", "client_file", "official"),
        ("client", "fresh", "house"),
    ],
    "tax_lkpm_yearly": [
        ("client", "fresh", "house"),
    ],
    "tax_annual_personal": [
        ("client", "fresh", "house"),
        ("client", "fresh", "house"),
    ],
    "tax_monthly_basic": [
        ("client", "fresh", "house"),
        ("client", "fresh", "house"),
        ("client", "fresh", "house"),
        ("client", "fresh", "house"),
    ],
    "tax_monthly_bundled": [
        ("client", "fresh", "house"),
        ("client", "fresh", "house"),
        ("client", "fresh", "house"),
        ("client", "fresh", "house"),
        ("client", "fresh", "house"),
        ("client", "fresh", "house"),
    ],
}

NEW_KEYS = [
    "npwpd_business_details",
    "npwpd_owner_id",
    "business_front_photo",
    "business_permit_proof",
    "signed_npwpd_registration_form",
    "personal_contact_details",
    "business_licence_or_application_proof",
    "worker_wage_data",
    "employee_passport",
    "worker_e_ktp",
    "owner_e_ktp",
    "previous_bpjs_tk_member_number",
    "lkpm_investment_labor_revenue_data",
    "assets_and_debts_list",
    "employer_income_tax_slip",
    "sales_purchase_records",
    "payroll_records",
    "photo_holding_passport",
]
REUSED_KEYS = [
    "passport",
    "photo",
    "company_npwp",
    "family_card",
    "current_stay_permit",
    "company_bank_statement",
    "withholding_slip_received",
]
# Every figure, period or deadline that a text of a row carries, by (list, key): a new one goes red.
FIGURES = {
    ("tax_bpjs_employee", "employee_passport"): ["6 months", "6 months"],
    ("tax_annual_personal", "employer_income_tax_slip"): ["21"],
}

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|true|false|\d+")
_CODE_LINE = re.compile(r"^\s+'([a-z0-9_]+)',?$")
_FIGURE = re.compile(r"\d+(?:\s+(?:day|week|month|year)s?)?")


def _fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _cards() -> list[dict]:
    return _fixture()["cards"]


def _card(code: str) -> dict:
    (found,) = [c for c in _cards() if c["code"] == code]
    return found


def _rows(code: str) -> list[tuple]:
    """The rows of a card in the order of the literals."""
    order = (
        "document_type",
        "label",
        "client_text",
        "condition_text",
        "provider",
        "reuse",
        "source",
    )
    return [tuple(d[k] for k in order) for d in _card(code)["documents"]]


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


def _earlier_keys() -> set[str]:
    keys: set[str] = set()
    for name in EARLIER_CARDS:
        data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        keys |= {d["document_type"] for c in data["cards"] for d in c["documents"]}
    for name in EARLIER_ROWS:
        data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        keys |= {row["document_type"] for row in data["rows"]}
    return keys


def _no_staff_wording_or_price(texts) -> None:
    # "PPh Pasal 21" is the name of the paper a client holds; any other Pasal is a legal citation.
    staff = re.compile(
        r"(?<!PPh )\bPasal\b|\bArt\.|\bArticle\b|\bRp\b|\bhouse practice\b|\bfact check\b|\binternal\b",
        re.IGNORECASE,
    )
    price = re.compile(r"\bIDR\b|\bUSD\b|\bEUR\b|\bRp\b|[$€£]|\d{1,3}(?:[.,]\d{3})+")
    for text in texts:
        assert not staff.search(text), text
        assert not price.search(text), text


# ------------------------------------------------------------------ the list


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == LIST_SHA256
    assert f"(sha256 {LIST_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_the_cards_are_the_twenty_four_codes_written_out_in_order() -> None:
    assert len(ALL_CODES) == len(set(ALL_CODES)) == 24
    assert [c["code"] for c in _cards()] == ALL_CODES
    assert len(BASIC) == len(BUNDLED) == 9
    assert not set(LEGACY_TIERS) & set(ALL_CODES)
    assert LIVE_TAX_CARD not in ALL_CODES


def test_every_card_is_an_active_tax_card_of_the_new_stage_without_a_visa_code() -> None:
    for card in _cards():
        assert (card["block"], card["visa_type_code"], card["stage"]) == ("tax", None, "new")
        assert card["active"] is True, card["code"]


def test_no_code_is_a_card_of_an_earlier_batch() -> None:
    earlier: set[str] = set()
    for name in EARLIER_CARDS:
        data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        earlier |= {c["code"] for c in data["cards"]}
    assert LIVE_TAX_CARD in earlier
    assert not set(ALL_CODES) & earlier
    assert RETIRED not in earlier and RETIRED not in ALL_CODES


def test_per_card_the_keys_in_order_and_which_are_asked_of_everyone() -> None:
    assert set(KEYS) == set(EVERYONE) == set(LISTS) == set(LIST_OF.values())
    for card in _cards():
        name = LIST_OF[card["code"]]
        assert [d["document_type"] for d in card["documents"]] == KEYS[name], card["code"]
        asked = [d["document_type"] for d in card["documents"] if d["condition_text"] is None]
        assert asked == EVERYONE[name], card["code"]
        assert [row[0] for row in LISTS[name]] == KEYS[name]
        assert [row[0] for row in LISTS[name] if row[3] is None] == EVERYONE[name]
    assert sum(len(KEYS[LIST_OF[code]]) for code in ALL_CODES) == 115
    assert sum(len(EVERYONE[LIST_OF[code]]) for code in ALL_CODES) == 52


def test_every_row_equals_its_literal_word_for_word() -> None:
    for code in ALL_CODES:
        assert _rows(code) == LISTS[LIST_OF[code]], code


def test_the_nine_basic_cards_are_equal_row_for_row_and_so_are_the_nine_bundled() -> None:
    for tiers in (BASIC, BUNDLED):
        first = _card(tiers[0])["documents"]
        for code in tiers[1:]:
            assert _card(code)["documents"] == first, code


def test_a_bundled_card_has_every_row_of_a_basic_card_plus_its_own() -> None:
    basic = _card(BASIC[0])["documents"]
    bundled = _card(BUNDLED[0])["documents"]
    assert bundled[: len(basic)] == basic
    assert [d["document_type"] for d in bundled[len(basic) :]] == [
        "lkpm_investment_labor_revenue_data",
        "assets_and_debts_list",
    ]
    assert len(basic) == 4 and len(bundled) == 6


# ------------------------------------------------------------------ the rules of a row


def test_every_conditional_row_opens_only_when_and_its_client_text_only_if() -> None:
    offers = 0
    for card in _cards():
        for d in card["documents"]:
            if d["condition_text"] is None:
                continue
            offers += 1
            where = (card["code"], d["document_type"])
            assert d["condition_text"].startswith("only when "), where
            assert d["client_text"].startswith("Only if "), where
    assert offers == 63


def test_a_row_asked_of_everyone_never_opens_only_if() -> None:
    for card in _cards():
        for d in card["documents"]:
            where = (card["code"], d["document_type"])
            if d["condition_text"] is None:
                assert not d["client_text"].lstrip().lower().startswith("only if"), where


def test_every_row_fits_the_columns_and_the_checks_of_396() -> None:
    for card in _cards():
        keys = [d["document_type"] for d in card["documents"]]
        assert len(keys) == len(set(keys)), card["code"]
        for d in card["documents"]:
            where = (card["code"], d["document_type"])
            assert re.fullmatch(r"[a-z][a-z0-9_]{1,49}", d["document_type"]), where
            assert 0 < len(d["label"]) <= 75, where
            assert d["client_text"].strip(), where
            assert d["provider"] in ("client", "us", "sponsor"), where
            assert d["reuse"] in ("client_file", "fresh"), where
            assert d["source"] in ("official", "house"), where
            assert d["source"] != "request", where


def test_provider_source_and_reuse_of_every_row_are_the_literals() -> None:
    for code in ALL_CODES:
        name = LIST_OF[code]
        in_fixture = [(d["provider"], d["reuse"], d["source"]) for d in _card(code)["documents"]]
        assert in_fixture == PROVIDER_REUSE_SOURCE[name], code
    _, documents, _ = _forward_statements()
    in_sql: dict[str, list[tuple]] = {}
    for row in _value_rows(documents):
        in_sql.setdefault(row[0], []).append((row[4], row[6], row[7]))
    assert list(in_sql) == ALL_CODES
    for code in ALL_CODES:
        assert in_sql[code] == PROVIDER_REUSE_SOURCE[LIST_OF[code]], code
    assert PROVIDER_REUSE_SOURCE["tax_npwpd_registration"][-1] == ("us", "fresh", "official")
    assert sum(1 for rows in PROVIDER_REUSE_SOURCE.values() for r in rows if r[0] != "client") == 1


def test_the_client_text_carries_no_staff_wording_and_no_price() -> None:
    _no_staff_wording_or_price(
        text
        for card in _cards()
        for d in card["documents"]
        for text in (d["label"], d["client_text"], d["condition_text"])
        if text is not None
    )


def test_no_figure_period_or_deadline_appears_that_the_list_does_not_pin() -> None:
    found: dict[tuple[str, str], list[str]] = {}
    for card in _cards():
        name = LIST_OF[card["code"]]
        for d in card["documents"]:
            texts = (d["label"], d["client_text"], d["condition_text"] or "")
            figures = [f for text in texts for f in _FIGURE.findall(text)]
            if figures:
                found[(name, d["document_type"])] = figures
    assert found == FIGURES
    deadline = re.compile(r"deadline|due date|no later than|within \d|before the \d", re.I)
    for card in _cards():
        for d in card["documents"]:
            for text in (d["label"], d["client_text"], d["condition_text"] or ""):
                assert not deadline.search(text), (card["code"], d["document_type"])


def test_the_new_keys_are_new_and_the_reused_keys_are_live_and_exactly_the_declared_ones() -> None:
    used = {d["document_type"] for c in _cards() for d in c["documents"]}
    earlier = _earlier_keys()
    assert earlier
    assert len(NEW_KEYS) == len(set(NEW_KEYS)) == 18
    assert used == set(NEW_KEYS) | set(REUSED_KEYS)
    assert not set(NEW_KEYS) & earlier
    assert set(REUSED_KEYS) <= earlier
    squashed = Counter(k.replace("_", "").lower() for k in used | earlier)
    assert [k for k in NEW_KEYS if squashed[k.replace("_", "").lower()] != 1] == []
    declared = _fixture()["vocabulary_added"]
    assert set(declared) == set(NEW_KEYS)
    assert all(isinstance(text, str) and text.strip() for text in declared.values())


def test_the_fixture_carries_no_working_note() -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    for word in ("internal_why", "reading_mine", "source_note", "held", "subject", "links"):
        assert f'"{word}"' not in text, word
    assert set(_fixture()) == {"generated_on", "cards", "catalogue", "vocabulary_added"}
    for card in _cards():
        assert set(card) == {"code", "block", "visa_type_code", "stage", "active", "documents"}
        for d in card["documents"]:
            assert tuple(d) == STORED


def test_the_catalogue_names_one_service_and_switches_it_off() -> None:
    assert _fixture()["catalogue"] == [{"code": RETIRED, "is_active": False}]


# ------------------------------------------------------------------ the migration file


def test_forward_card_and_document_rows_equal_the_list_in_order() -> None:
    cards, documents, _ = _forward_statements()
    assert cards.startswith("INSERT INTO service_cards")
    assert documents.startswith("INSERT INTO service_card_documents")
    assert _value_rows(cards) == [[code, "tax", None, "new"] for code in ALL_CODES]
    assert _value_rows(documents) == [
        [card["code"], *(d[k] for k in STORED), position]
        for card in _cards()
        for position, d in enumerate(card["documents"], start=1)
    ]
    assert len(_value_rows(documents)) == 115
    assert f"true, '{TAG}'" in cards
    assert f"v.sort_order, true, '{TAG}'" in documents
    assert f"JOIN service_cards sc ON sc.practice_type_id = pt.id AND sc.updated_by = '{TAG}'" in (
        documents
    )
    assert "JOIN practice_types pt ON pt.code = v.code" in cards
    assert "JOIN practice_types pt ON pt.code = v.code" in documents
    assert "ON CONFLICT (practice_type_id) DO NOTHING" in cards
    assert "ON CONFLICT (practice_type_id, document_type) DO NOTHING" in documents


def test_part_two_switches_off_only_the_active_row_of_the_one_code() -> None:
    retire = _forward_statements()[2]
    assert retire == (
        "UPDATE practice_types\nSET is_active = false\nWHERE code = 'tax_efin_application'\n"
        "  AND is_active"
    )


def test_the_rollback_of_part_two_is_guarded_by_the_rows_this_migration_wrote() -> None:
    back = _rollback_statements()[0]
    assert back.startswith(
        "UPDATE practice_types\nSET is_active = true\nWHERE code = 'tax_efin_application'\n"
        "  AND NOT is_active\n  AND EXISTS ("
    )
    assert f"WHERE d.created_by = '{TAG}'" in back
    assert "JOIN practice_types c ON c.id = d.practice_type_id" in back
    assert _code_list(back, "c.code") == ALL_CODES


def test_the_forward_half_is_three_statements_and_the_rollback_four() -> None:
    assert len(_forward_statements()) == 3
    deactivate, drop_cards, drop_docs = _rollback_statements()[1:]
    assert len(_rollback_statements()) == 4
    assert deactivate.startswith("UPDATE service_cards sc\nSET active = false, updated_at = now()")
    assert drop_cards.startswith("DELETE FROM service_cards sc")
    assert drop_docs.startswith("DELETE FROM service_card_documents d")
    for statement in (deactivate, drop_cards, drop_docs):
        assert f"d.created_by = '{TAG}'" in statement, statement[:60]
        assert _code_list(statement, "pt.code") == ALL_CODES
    assert f"d.created_by IS DISTINCT FROM '{TAG}'" in drop_cards
    assert "<>" not in drop_cards
    assert not re.search(r"\bpt\.code\s*=", "\n".join(_rollback_statements()[1:]))


def test_the_migration_is_data_only_and_writes_nothing_else() -> None:
    text = MIGRATION.read_text(encoding="utf-8")
    assert text.startswith("-- depends: 396\n")
    statements = _forward_statements() + _rollback_statements()
    body = "\n".join(
        line for s in statements for line in s.splitlines() if not line.startswith("    ('")
    )
    upper = body.upper()
    for word in ("CREATE", "ALTER", "DROP", "TRUNCATE", "GRANT"):
        assert not re.search(rf"\b{word}\b", upper), word
    assert Counter(re.findall(r"\b(UPDATE|INSERT INTO|DELETE FROM)\s+(\w+)", body)) == {
        ("INSERT INTO", "service_cards"): 1,
        ("INSERT INTO", "service_card_documents"): 1,
        ("UPDATE", "practice_types"): 2,
        ("UPDATE", "service_cards"): 1,
        ("DELETE FROM", "service_cards"): 1,
        ("DELETE FROM", "service_card_documents"): 1,
    }
    for name in (
        "service_card_document_conditions",
        "situation_questions",
        "practice_situation",
        "practices",
        "practice_required_documents",
    ):
        assert name not in text, name
    assert LIVE_TAX_CARD not in text
    for code in LEGACY_TIERS:
        assert code not in text, code


def test_the_file_carries_no_working_note_nor_a_private_value() -> None:
    text = MIGRATION.read_text(encoding="utf-8")
    for word in ("internal_why", "reading_mine", "source_note", "conductor", "/Users/"):
        assert word not in text, word
    assert "@" not in text


# ------------------------------------------------------------------ what an existing practice keeps


def test_the_practice_read_and_the_required_documents_read_do_not_filter_on_the_catalogue() -> None:
    import inspect

    from backend.app.routers import crm_practices
    from backend.services.crm import card_documents, practice_situation

    for function in (
        crm_practices.get_practice,
        crm_practices.get_required_documents,
        card_documents.practice_card_state,
        card_documents.card_documents_for_practice,
        practice_situation.situation_for_practice,
    ):
        assert "is_active" not in inspect.getsource(function), function.__name__
    assert "is_active" not in crm_practices.REQUIRED_DOCUMENTS_SQL


TYPE_IDS = {RETIRED: 117, "tax_sertel": 118, "tax_monthly_basic_0_50": 24}
CODE_OF_ID = {value: key for key, value in TYPE_IDS.items()}


class _Catalogue:
    """A connection whose ``practice_types`` lookups honour the ``is_active`` filter of the SQL."""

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
            return {"id": TYPE_IDS[code], "base_price": None, "required_documents": None}
        if "UPDATE practices" in sql:
            self.updates.append((sql, args))
            ids = [a for a in args if isinstance(a, int) and a in CODE_OF_ID]
            written = ids[0] if ids else TYPE_IDS[RETIRED]
            return {
                "id": 1,
                "status": "on_process",
                "client_visible": True,
                "practice_type_id": written,
                "client_id": 42,
                "practice_type_code": CODE_OF_ID[written],
                "practice_type_name": "A service",
                "completion_date": None,
            }
        return {
            "status": "on_process",
            "client_id": 42,
            "client_visible": True,
            "created_by": "creator@example.test",
            "assigned_to": "assignee@example.test",
            "practice_type_code": RETIRED,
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
async def test_an_update_of_a_practice_of_the_retired_service_without_the_type_goes_through() -> (
    None
):
    catalogue = _Catalogue({RETIRED: False, "tax_sertel": True})
    result = await _update(catalogue, notes="Waiting for the tax office.")
    assert result["practice_type_code"] == RETIRED
    assert catalogue.lookups == []
    ((sql, args),) = catalogue.updates
    assert "practice_type_id = $" not in sql
    assert not [a for a in args if isinstance(a, int) and a in CODE_OF_ID]


@pytest.mark.asyncio
async def test_an_update_that_carries_the_retired_code_is_refused_an_active_one_accepted() -> None:
    catalogue = _Catalogue({RETIRED: False, "tax_sertel": True})
    with pytest.raises(HTTPException) as refused:
        await _update(catalogue, practice_type_code=RETIRED)
    assert refused.value.status_code == 404
    assert catalogue.lookups == [RETIRED]
    assert catalogue.updates == []

    accepted = await _update(catalogue, practice_type_code="tax_sertel")
    assert catalogue.lookups == [RETIRED, "tax_sertel"]
    ((sql, args),) = catalogue.updates
    assert "practice_type_id = $" in sql
    assert [a for a in args if isinstance(a, int) and a in CODE_OF_ID] == [TYPE_IDS["tax_sertel"]]
    assert accepted["practice_type_code"] == "tax_sertel"


@pytest.mark.asyncio
async def test_changing_the_type_to_an_active_service_seeds_the_slots_of_its_card() -> None:
    catalogue = _Catalogue({RETIRED: False, "tax_monthly_basic_0_50": True})
    seeder = AsyncMock(return_value=2)
    with patch("backend.app.routers.crm_practices.seed_required_documents_from_card", new=seeder):
        await _update(catalogue, practice_type_code="tax_monthly_basic_0_50")
    seeder.assert_awaited_once_with(catalogue.conn, 1, 24, "admin@example.test")
    assert catalogue.lookups == ["tax_monthly_basic_0_50"]

    seeder.reset_mock()
    with (
        patch("backend.app.routers.crm_practices.seed_required_documents_from_card", new=seeder),
        pytest.raises(HTTPException),
    ):
        await _update(catalogue, practice_type_code=RETIRED)
    seeder.assert_not_awaited()

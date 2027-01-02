"""Synthetic evidence and quotations, not legal guidance or approved prices."""

from copy import deepcopy

import pytest

from backend.services.integrations.wa_price_evidence import accepts_amounts

ROW = {
    "price": "750.000 IDR",
    "notes": "USD 130,000 deposit and USD 3,000/month income",
}
BLOCK = {"results": {"permits": {"example": ROW}}, "search_query": "USD 3,500"}
WIRE = {
    "pricing_block": BLOCK,
    "chunks": [
        {"text": "Minimum paid-up capital: IDR 2.5 billion. Investment value: IDR 10 billion."},
        {"text": "Bank statement of at least USD 2,000. Overstay fine: IDR 1,000,000 daily."},
        {"text": "Gross turnover up to IDR 4.8 billion. Tax threshold IDR 60 million."},
        {"text": "Old setup offer Rp 25.000.000. Other offer USD 750,000."},
    ],
}


@pytest.mark.parametrize(
    "detail",
    [
        "You need proof of income of at least USD 3,000/month.",
        "Requires a USD 130,000 deposit.",
        "Bank deposit required, at least USD 130,000.",
        "Deposits of USD 130,000.",
        "You need a minimum paid-up capital of IDR 2.5 billion.",
        "The minimum investment value is more than Rp 10 billion.",
        "Investasi minimum Rp 10 miliar.",
        "Investimento minimo di IDR 10 miliardi.",
        "You need a bank statement of at least USD 2,000.",
        "Funds: USD 2,000.",
        "Bank balance USD 2,000.",
        "Saldo minimo di USD 2,000.",
        "Rekening koran minimal USD 2,000.",
        "Overstay fines are IDR 1,000,000 per day.",
        "The fine for overstaying is IDR 1,000,000 per day.",
        "Penalty: IDR 1,000,000.",
        "Denda Rp 1 juta.",
        "Multa di IDR 1 milione.",
        "The final income tax rate is 0.5% for gross turnover up to IDR 4.8 billion.",
        "- 5% up to IDR 60 million",
    ],
)
def test_requirement_and_service_charge_have_independent_sources(detail):
    assert accepts_amounts(f"Price: Rp 750.000. {detail}", WIRE, BLOCK)


@pytest.mark.parametrize(
    "reference",
    [
        "KBLI 56101",
        "KBLI code 56101",
        "KBLI 56101 and 56301",
        "KBLI 2025 code 56101",
        "56101 (KBLI)",
        "31.12.2026",
        "CAP 00000",
        "postal code 00000",
        "+00 0000 0000 0000",
        "+000000000000",
    ],
)
def test_references_are_not_bare_prices(reference):
    assert accepts_amounts(f"PT PMA with {reference}: Rp 750.000.", WIRE, BLOCK)
    assert not accepts_amounts(f"PT PMA with {reference}: Rp 25.000.000.", WIRE, BLOCK)


@pytest.mark.parametrize(
    "text",
    [
        "Our fee is USD 130,000.",
        "Our fee includes a USD 130,000 deposit.",
        "A USD 130,000 deposit is required. Our price is USD 130,000.",
        "Our service fee is IDR 10 billion for capital registration.",
        "You need a minimum paid-up capital of IDR 10 billion.",
        "Our fee is USD 750,000.",
        "The price is IDR 4.8 billion.",
        "You need proof of income of at least USD 4,000/month.",
        "Bank deposit USD 3,500.",
        "Deposit USD 3,000.",
        "Investment IDR 2.5 billion.",
        "The price is Rp 750.000, plus a government fee of Rp 750.000.",
        "PNBP Rp 750.000.",
        "PT PMA setup with minimum paid-up capital of IDR 2.5 billion: Rp 25.000.000.",
        "The price is 12 M.",
        "Price 12m",
        "Total 3200000",
        "900 dollars",
        "2,000 dollars",
    ],
)
def test_reject_unsupported_or_mislabelled_amounts(text):
    assert not accepts_amounts(text, WIRE, BLOCK)


def test_stale_synthetic_price_chunk_cannot_authorize_money():
    from backend.services.rag.agentic.wa_package_builder import _append_pricing_evidence_chunk

    chunks = []
    _append_pricing_evidence_chunk(chunks, BLOCK)
    wire = {"pricing_block": BLOCK, "chunks": chunks}
    current = deepcopy(BLOCK)
    current["results"]["permits"]["example"]["price"] = "950.000 IDR"
    assert not accepts_amounts("KITAS (income proof required): Rp 750.000.", wire, current)
    chunks[0]["text"] = "Income: Rp 750.000."
    assert not accepts_amounts("Income: Rp 750.000.", wire, current)


def test_changed_or_missing_row_and_expired_notes():
    for current in [
        None,
        {},
        {"results": {"permits": {"renamed": ROW}}},
        {"results": {"other": {"example": ROW}}},
    ]:
        assert not accepts_amounts("Price Rp 750.000", WIRE, current)
    current = deepcopy(BLOCK)
    current["results"]["permits"]["example"]["notes"] = "USD 4,000 income"
    assert not accepts_amounts("Income USD 3,000", WIRE, current)
    assert accepts_amounts("Price Rp 750.000", WIRE, current)
    assert accepts_amounts("Do you mean 30 or 60 days in 2027?", {}, None)


def test_total_requires_two_shown_service_rows_and_stable_tiers():
    block = deepcopy(BLOCK)
    block["results"]["permits"]["second"] = {"tier_range": ["850.000 IDR", "950.000 IDR"]}
    wire = {"pricing_block": block}
    text = "First Rp 750.000 and second Rp 850.000, total Rp 1.600.000."
    assert accepts_amounts(text, wire, block)
    assert not accepts_amounts(text.replace("1.600", "1.650"), wire, block)
    assert not accepts_amounts(
        text.replace("850.000", "750.000").replace("1.600", "1.500"), wire, block
    )
    current = deepcopy(block)
    current["results"]["permits"]["second"]["tier_range"].pop()
    assert not accepts_amounts(text, wire, current)


def test_currency_markers_and_charges_cannot_be_hidden_by_reference_labels():
    assert not accepts_amounts("Our price is Rp 56101 (KBLI)", WIRE, BLOCK)
    assert not accepts_amounts("USD 130,000 deposit is our fee", WIRE, BLOCK)
    assert accepts_amounts("Price: Rp 750,000, requires a USD 130,000 deposit.", WIRE, BLOCK)
    assert accepts_amounts("The boat is 12 m long.", {}, None)


def test_year_exception_is_local_and_never_covers_a_fee():
    assert accepts_amounts("In 2027, the price is Rp 750,000.", WIRE, BLOCK)
    assert not accepts_amounts("In 2027, our fee is 2027.", WIRE, BLOCK)
    assert not accepts_amounts("Our fee is 2000.", WIRE, BLOCK)


def test_live_public_service_notes_are_requirements_not_price_fields():
    from backend.services.integrations.wa_price_evidence import check_answer
    from backend.services.pricing.pricing_service import get_pricing_service
    from backend.services.rag.agentic.wa_package_builder import _sanitize_pricing_block

    question = "How much is a Second Home visa?"
    block = _sanitize_pricing_block(get_pricing_service().search_service(question))
    assert block
    entry = next(
        row
        for row in block["results"]["kitas_permits"].values()
        if "USD 130,000 deposit" in (row.get("notes") or "")
    )
    wire = {"pricing_block": block}
    assert check_answer(f"Price: {entry['price']}. Requires a USD 130,000 deposit.", question, wire)
    assert not check_answer("Our fee is USD 130,000.", question, wire)


@pytest.mark.parametrize(
    "reference",
    [
        "Source: PP 48/2021, Article 123",
        "UU 63/2024",
        "UU PPh No. 36/2008, Pasal 26",
        "PP 28/2025",
        "Permenkumham 22/2023",
        "2026-01-01",
        "4 August 2023",
        "KBLI 2025",
        "2026 price list",
    ],
)
def test_citations_and_calendar_dates_never_authorize_a_second_number(reference):
    assert accepts_amounts(reference, {}, None)
    assert accepts_amounts(f"{reference}. Price Rp 750.000.", WIRE, BLOCK)
    assert not accepts_amounts(f"{reference}. Price 3200000.", WIRE, BLOCK)


@pytest.mark.parametrize(
    "text",
    [
        "Our fee: a USD 130,000 deposit.",
        "Price: minimum deposit USD 130,000.",
        "Biaya jasa: modal minimal IDR 2.5 billion.",
        "PNBP: deposit USD 130,000.",
        "La nostra tariffa: deposito di *USD 130,000*.",
    ],
)
def test_charge_label_survives_colon(text):
    assert not accepts_amounts(text, WIRE, BLOCK)


def test_whatsapp_formatting_does_not_change_a_fact():
    wire = {
        "chunks": [
            {"text": "Paid-up capital: **IDR 2.5 billion**. Requires a _USD 130,000_ deposit."}
        ]
    }
    assert accepts_amounts("Minimum capital is *IDR 2.5 billion*.", wire, None)
    assert accepts_amounts("Requires a *USD 130,000* deposit.", wire, None)
    assert accepts_amounts("Minimum capital (IDR 2.5 billion).", wire, None)
    assert not accepts_amounts("Our fee: *USD 130,000* deposit.", wire, None)


@pytest.mark.parametrize(
    "name",
    [
        "Compliance Takeover",
        "Compliance Core Retainer",
        "Compliance Employer Retainer",
        "PSE Registration",
        "PMSE VAT Assessment",
    ],
)
def test_compliance_disclosure_is_not_a_separate_charge(name):
    from backend.services.integrations.wa_price_evidence import check_answer
    from backend.services.pricing.pricing_service import get_pricing_service
    from backend.services.rag.agentic.wa_package_builder import _sanitize_pricing_block

    query = "Price " + name
    block = _sanitize_pricing_block(get_pricing_service().search_service(query))
    assert block
    price = next(
        row["price"]
        for row in block["results"]["compliance_retainers"].values()
        if name in row["name"]
    )
    wire = {"pricing_block": block}
    for notice in (
        " (government fees excluded)",
        ", government fees not included",
        " (government fees are extra)",
    ):
        assert check_answer(name + ": " + price + notice, query, wire)
    assert not check_answer(f"{price} (government fees excluded) + PNBP {price}", query, wire)
    assert not check_answer("PNBP: " + price, query, wire)


def test_reference_words_and_mixed_amounts_stay_local():
    assert not accepts_amounts("Please pay in 2000 dollars.", WIRE, BLOCK)
    assert not accepts_amounts("Our total: USD 130,000 deposit.", WIRE, BLOCK)
    assert accepts_amounts("Price Rp 750000 with USD 130,000 deposit.", WIRE, BLOCK)


@pytest.mark.parametrize(
    "reference",
    [
        "price list 2026",
        "listino 2026",
        "daftar harga 2026",
        "2026 official price list",
        "Law No. 63 of 2024",
        "Legge n. 63 del 2024",
        "from 2025",
        "for 2026",
        "before 2023",
        "after 2023",
        "dal 2024",
        "sejak 2024",
        "mulai 2025",
    ],
)
def test_calendar_years_in_prose(reference):
    assert accepts_amounts(f"{reference}.", {}, None)
    assert accepts_amounts(f"{reference}: Rp 750,000.", WIRE, BLOCK)


@pytest.mark.parametrize(
    "text",
    [
        "Our fee is 17m USD.",
        "Our fee is USD 17m.",
        "17 M USD",
        "Our fee is 2 million dollars.",
        "2 juta USD",
        "2 milioni di dollari",
        "Please pay in 2000 euro.",
        "Please pay in 2000$.",
        "Please pay in 2000 USD.",
        "Cost may 2000 USD.",
        "Our fee is 2,000,000 USD.",
        "Price: 2 million euros",
        "2 million GBP",
        "USD 2000000",
    ],
)
def test_explicit_currency_survives_normalization_and_reference_detection(text):
    block = {
        "results": {
            "permits": {"one": {"price": "17.000.000 IDR"}, "two": {"price": "2.000.000 IDR"}}
        }
    }
    assert not accepts_amounts(text, {"pricing_block": block}, block)


@pytest.mark.parametrize(
    "text",
    [
        "Minimum paid-up capital is IDR 2.5 billion (our fee is Rp 750.000).",
        "Requires a USD 130,000 deposit — Bali Zero fee is Rp 750.000.",
        "Price: Rp 750.000. Must be 100 m from a school.",
        "Modal minimal 2,5 miliar rupiah.",
    ],
)
def test_local_role_and_unit_boundaries(text):
    assert accepts_amounts(text, WIRE, BLOCK)


@pytest.mark.parametrize(
    "suffix",
    [
        "/month (government fees excluded).",
        " per month (government fees excluded).",
        " per legal entity (government fees excluded).",
        " (government fees excluded, per legal entity).",
        "/month per legal entity, government fees excluded.",
    ],
)
def test_compliance_unit_does_not_change_the_charge(suffix):
    block = {
        "results": {
            "compliance_retainers": {"compliance_core_retainer_monthly": {"price": "9.500.000 IDR"}}
        }
    }
    wire = {"pricing_block": block}
    assert accepts_amounts("9.500.000 IDR" + suffix, wire, block)
    assert not accepts_amounts("9.500.000 IDR" + suffix + " PNBP Rp 9.500.000.", wire, block)


def test_a_different_catalogue_price_is_not_the_sum_of_two_services():
    block = {
        "results": {
            "group": {
                "first": {"price": "750.000 IDR"},
                "second": {"price": "850.000 IDR"},
                "third": {"price": "950.000 IDR"},
            }
        }
    }
    text = "First Rp 750.000 plus second Rp 850.000, total Rp 950.000."
    assert not accepts_amounts(text, {"pricing_block": block}, block)


@pytest.mark.parametrize("word", ["USD", "EUR", "AUD", "SGD", "GBP", "$", "€", "£"])
@pytest.mark.parametrize("value", ["17000000", "17m", "17 M", "17 million"])
def test_foreign_markers_on_either_side_never_match_an_idr_row(word, value):
    block = {"results": {"permits": {"one": {"price": "17.000.000 IDR"}}}}
    for amount in (f"{word} {value}", f"{value} {word}"):
        assert not accepts_amounts("Fee: " + amount, {"pricing_block": block}, block)


@pytest.fixture
def reference_offer():
    row = {"price": "750.000 IDR", "notes": "Requires a USD 130,000 deposit."}
    current = {"results": {"permits": {"example": row}}}
    return {"pricing_block": current}, current


@pytest.mark.parametrize(
    "reference",
    [
        "Listino prezzi 2026",
        "KBLI 56101, 56102, and 56301",
        "Source: PP 48/2021, Article 123",
        "Legge n. 63 del 2024",
        "CAP 98765",
        "Postal code 54321",
        "+00 2345 6789 1234",
        "+00234567891234",
    ],
)
def test_reference_does_not_hide_a_separate_price(reference_offer, reference):
    # The invalid +00 country code and nonzero groups exercise the numeric floor.
    wire, current = reference_offer
    assert accepts_amounts(f"{reference}: Rp 750.000.", wire, current)
    assert not accepts_amounts(f"{reference}: Rp 850.000.", wire, current)


@pytest.mark.parametrize(
    "text",
    [
        "The fee is around 2000.",
        "We charge a 2000 fee.",
        "Price Rp 750.000 + 2000.",
        "Source: PP 48/2021. The fee is around 2021.",
    ],
)
def test_year_shaped_charge_is_still_money(reference_offer, text):
    wire, current = reference_offer
    assert not accepts_amounts(text, wire, current)


@pytest.mark.parametrize(
    "text",
    [
        "9.500.000 IDR/month (excluding government fees).",
        "9.500.000 IDR/bulan (belum termasuk biaya pemerintah).",
        "9.500.000 IDR al mese (costi governativi esclusi).",
    ],
)
def test_localized_retainer_notice_preserves_numeric_government_charges(text):
    row = {"price": "9.500.000 IDR", "validity": "monthly"}
    current = {"results": {"compliance_retainers": {"compliance_core_retainer_monthly": row}}}
    wire = {"pricing_block": current}
    assert accepts_amounts(text, wire, current)
    assert not accepts_amounts(f"{text} PNBP Rp 9.500.000.", wire, current)


def test_ascii_dash_separates_a_deposit_and_a_charge(reference_offer):
    wire, current = reference_offer
    prefix = "Requires a USD 130,000 deposit - Bali Zero fee is "
    assert accepts_amounts(prefix + "Rp 750.000.", wire, current)
    assert not accepts_amounts(prefix + "USD 130,000.", wire, current)


def test_mixed_capital_and_setup_price_have_independent_evidence():
    current = {"results": {"setup": {"example": {"price": "20.000.000 IDR"}}}}
    wire = {
        "pricing_block": current,
        "chunks": [{"text": "Paid-up capital: IDR 2.5 billion. Old setup price Rp 25.000.000."}],
    }
    assert accepts_amounts("Capitale minimo di 2,5 miliardi di rupiah.", wire, current)
    prefix = "PT PMA setup with minimum paid-up capital of IDR 2.5 billion: "
    assert accepts_amounts(prefix + "Rp 20.000.000.", wire, current)
    assert not accepts_amounts(prefix + "Rp 25.000.000.", wire, current)


def test_senior_deposit_and_bank_statement_cannot_supply_service_prices():
    row = {"price": "750.000 IDR", "notes": "Required bank deposit: USD 50,000."}
    current = {"results": {"permits": {"senior_example": row}}}
    wire = {"pricing_block": current, "chunks": [{"text": "Bank statement: USD 5,000."}]}
    assert accepts_amounts("Fee Rp 750.000. Requires a USD 50,000 deposit.", wire, current)
    assert accepts_amounts("You need a bank statement of at least USD 5,000.", wire, current)
    for amount in ("USD 50,000", "USD 5,000"):
        assert not accepts_amounts(f"Our fee is {amount}.", wire, current)
    assert not accepts_amounts("You need a deposit of USD 5,000.", wire, current)


@pytest.mark.parametrize("short", ["Rp 2,5 M", "Rp2,5M", "2.5m IDR"])
def test_short_source_cannot_prove_an_expanded_capital_amount(short):
    wire = {"chunks": [{"text": f"Modal minimal {short}."}]}
    for amount in ("Rp 2.500.000", "Rp 2.500.000.000"):
        assert not accepts_amounts(f"Modal minimal {amount}.", wire, None)


def test_indonesian_short_reply_needs_independent_capital_evidence():
    answer = "Modal minimal Rp 2,5 M."
    wire = {"chunks": [{"text": "Minimum paid-up capital: IDR 2.5 billion."}]}
    assert accepts_amounts(answer, wire, None)
    for wrong in (
        "Investment: IDR 2.5 billion.",
        "Capital: USD 2.5 billion.",
        "Capital: IDR 3 billion.",
    ):
        assert not accepts_amounts(answer, {"chunks": [{"text": wrong}]}, None)


@pytest.mark.parametrize(
    "detail", ["Must be 100m from a school.", "The boat is 12m long.", "Valid for 6m."]
)
def test_attached_m_in_distance_length_or_duration_is_not_money(detail):
    block = {"results": {"example": {"permit": {"price": "750.000 IDR"}}}}
    assert accepts_amounts(detail, {}, None)
    assert accepts_amounts("Price: Rp 750.000. " + detail, {"pricing_block": block}, block)
    assert not accepts_amounts("Price: 12m. " + detail, {"pricing_block": block}, block)


@pytest.mark.parametrize("gap", ["", " "])
def test_regional_dollar_signs_have_distinct_currency_families(gap):
    us, sg = (f"{prefix}{gap}130,000" for prefix in ("US$", "S$"))
    for code, right, wrong in (("USD", us, sg), ("SGD", sg, us)):
        block = {"results": {"example": {"permit": {"price": f"{code} 130,000"}}}}
        assert accepts_amounts(f"Our fee is {right}.", {"pricing_block": block}, block)
        assert not accepts_amounts(f"Our fee is {wrong}.", {"pricing_block": block}, block)
        wire = {"chunks": [{"text": f"Bank deposit: {code} 130,000."}]}
        assert accepts_amounts(f"Requires a deposit of {right}.", wire, None)
        assert not accepts_amounts(f"Requires a deposit of {wrong}.", wire, None)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "C1 Tourism is Rp 2.300.000 (extendable to 180 days in total), "
            "B1 VOA is Rp 750.000, and extension is Rp 850.000.",
            True,
        ),
        (
            "First Rp 750.000 + second Rp 850.000 = Rp 1.600.000. "
            "Alternatively, third is Rp 2.300.000.",
            True,
        ),
        (
            "First Rp 750.000 + second Rp 850.000 = Rp 1.600.000. "
            "Alternatively, third is Rp 2.400.000.",
            False,
        ),
        ("Total price for B1 VOA (Rp 750.000) and extension (Rp 850.000) is Rp 1.600.000.", True),
        ("Total price for B1 VOA (Rp 750.000) and extension (Rp 850.000) is Rp 2.300.000.", False),
        ("First Rp 750.000 plus second Rp 850.000, in tutto Rp 1.600.000.", True),
        ("First Rp 750.000 plus second Rp 850.000, in tutto Rp 2.300.000.", False),
        (
            "First Rp 750.000 + second Rp 850.000 = Rp 1.600.000. "
            "Third Rp 2.300.000 + fourth Rp 950.000 = Rp 3.250.000.",
            True,
        ),
        (
            "First Rp 750.000 + second Rp 850.000 = Rp 1.600.000. "
            "Third Rp 2.300.000 + fourth Rp 950.000 = Rp 1.600.000.",
            False,
        ),
    ],
)
def test_sums_belong_to_their_own_quote(text, expected):
    block = {
        "results": {
            "permits": {
                "first": {"price": "750.000 IDR"},
                "second": {"price": "850.000 IDR"},
                "third": {"price": "2.300.000 IDR"},
                "fourth": {"price": "950.000 IDR"},
            }
        }
    }
    assert accepts_amounts(text, {"pricing_block": block}, block) is expected


def test_an_unquoted_alternative_cannot_supply_the_requirement():
    block = deepcopy(BLOCK)
    block["results"]["permits"]["alternative"] = {
        "price": "850.000 IDR",
        "notes": "Deposit USD 50,000.",
    }
    wire = {"pricing_block": block}
    assert not accepts_amounts("Rp 750.000. Deposit: USD 50,000.", wire, block)
    assert accepts_amounts("Rp 850.000. Deposit: USD 50,000.", wire, block)


@pytest.mark.parametrize("stop", ["\n", "; ", ". ", " — alternatively, "])
def test_disjoint_equations_cannot_rebind_the_previous_result(stop):
    rows = {str(v): {"price": f"Rp {v}"} for v in (750000, 850000, 2300000, 950000)}
    block = {"results": {"examples": rows}}
    wire = {"pricing_block": block}
    text = "Rp 750000 + Rp 850000 = Rp 1600000" + stop + "Rp 2300000 + Rp 950000 = Rp 3250000."
    assert accepts_amounts(text, wire, block)
    assert not accepts_amounts(text.replace("1600000", "3250000"), wire, block)
    assert not accepts_amounts(text.replace("3250000", "1600000"), wire, block)


def test_total_heading_stops_at_sentence_boundary():
    rows = {str(v): {"price": f"Rp {v}"} for v in (750000, 850000, 2300000)}
    block = {"results": {"examples": rows}}
    text = "Here is the total for your visa. B1 VOA is Rp 750000, extension is Rp 850000, and C1 is Rp 2300000."
    assert accepts_amounts(text, {"pricing_block": block}, block)
    assert not accepts_amounts(text.replace("2300000", "1600000"), {"pricing_block": block}, block)


@pytest.mark.parametrize(
    "text",
    [
        "Our fee: bank deposit required, at least USD 130,000.",
        "Price: minimum deposit, USD 130,000.",
        "USD 130,000 deposit: our fee.",
        "2000 + Rp 750.000.",
        "2000 = Rp 750.000.",
    ],
)
def test_local_punctuation_cannot_hide_a_charge(text):
    assert not accepts_amounts(text, WIRE, BLOCK)


@pytest.mark.parametrize(
    "trailer",
    [
        ": our fee in 2027.",
        ": our fee (2027).",
        ": our fee for KBLI 56101.",
        ", our fee in 2027.",
        ": our fee (plus Rp 750.000).",
        ": our fee at CAP 54321.",
        ": our fee, per 2027.",
        ": our fee on 31.12.2027.",
    ],
)
def test_a_reference_cannot_own_a_charge_label(trailer):
    assert not accepts_amounts("USD 130,000 deposit" + trailer, WIRE, BLOCK)


@pytest.mark.parametrize("boundary", ["; ", "\n", ". ", " — alternatively, "])
def test_each_offer_owns_its_own_total(boundary):
    rows = {str(v): {"price": f"Rp {v}"} for v in (750000, 850000, 2300000)}
    block = {"results": {"examples": rows}}
    wire = {"pricing_block": block}
    pair = "B1 VOA Rp 750000 + extension Rp 850000"
    first = "C1 total: Rp 2300000"
    last = "C1 total is Rp 2300000"
    lines = ["B1 VOA is Rp 750000", "extension is Rp 850000", last]
    for message in [
        first + boundary + pair,
        first + boundary + pair + " = Rp 1600000",
        boundary.join(lines),
    ]:
        assert accepts_amounts(message, wire, block)
        assert not accepts_amounts(message.replace("2300000", "1600000"), wire, block)


@pytest.mark.parametrize("expression", ["Rp 750.000 plus 2000.", "2000 x Rp 750.000."])
def test_arithmetic_reference_on_either_side(expression):
    assert not accepts_amounts(expression, WIRE, BLOCK)


def test_two_independently_supported_scales_still_leave_short_rupiah_ambiguous():
    wire = {"chunks": [{"text": "Capital: Rp 2.500.000."}, {"text": "Capital: Rp 2.500.000.000."}]}
    assert not accepts_amounts("Modal minimal Rp 2,5 M.", wire, None)
    assert accepts_amounts("Modal minimal Rp 2,5 miliar.", wire, None)


@pytest.mark.parametrize("label", ["B1", "C1", "*C1*", "D12", "KBLI 56101", "KBLI 2025 code 56101"])
def test_a_currency_prefix_cannot_be_claimed_by_an_identifier(label):
    for marker in ("Rp", "Rp.", "IDR"):
        assert accepts_amounts(f"{label} {marker} 750.000", WIRE, BLOCK)
        assert not accepts_amounts(f"{label} {marker} 760.000", WIRE, BLOCK)
    assert not accepts_amounts(f"{label} USD 750.000", WIRE, BLOCK)


def test_coded_requirements_and_sum():
    wire = {"chunks": [{"text": "Deposit for E33 USD 130,000."}]}
    assert accepts_amounts("Deposit for E33 USD 130,000.", wire, None)
    assert not accepts_amounts("E33 USD 130,000.", wire, None)
    rows = {"B1": {"price": "750.000 IDR"}, "C1": {"price": "2.300.000 IDR"}}
    block = {"results": {"visa": rows}}
    text = "B1 Rp 750.000 + C1 Rp 2.300.000 = Rp 3.050.000."
    assert accepts_amounts(text, {"pricing_block": block}, block)
    assert not accepts_amounts(text.replace("3.050", "3.150"), {"pricing_block": block}, block)


def test_public_codes_with_currency_before_and_after_the_price():
    import re

    from backend.services.integrations.wa_finalize import _currency_amounts
    from backend.services.pricing.pricing_service import _iter_service_entries, get_pricing_service
    from backend.services.rag.agentic.wa_package_builder import _sanitize_pricing_block

    service = get_pricing_service()
    seen = set()
    for _, name, row in _iter_service_entries(service.get_pricing_for_clients()["services"]):
        found = re.search(r"\b[A-F]\d+[A-Z]?(?:[,&][A-Z])*\b", name)
        if not found or not row.get("price"):
            continue
        code = found[0]
        block = _sanitize_pricing_block(service.search_service(name))
        assert block
        group, entry = next(
            (category, rows[name]) for category, rows in block["results"].items() if name in rows
        )
        frozen = {"results": {group: {name: entry}}}
        wire = {"pricing_block": frozen}
        for currency, value in _currency_amounts(entry["price"]):
            if currency != "IDR" or not isinstance(value, int):
                continue
            seen.add(code)
            digits = f"{value:,}".replace(",", ".")
            for text in (f"{code} Rp {digits}", f"*{code}* IDR {digits}", f"{code}: {digits} IDR"):
                assert accepts_amounts(text, wire, block), code
            assert not accepts_amounts(f"{code} Rp {value + 987654321}", wire, block)
    assert {"B1", "C1", "D12", "E33", "E33G", "E23"} <= seen


def test_price_with_trailing_currency_before_a_duration_keeps_its_marker():
    assert accepts_amounts("B1: 750,000 IDR 30 days", WIRE, BLOCK)
    assert not accepts_amounts("B1: 750,000 USD 30 days", WIRE, BLOCK)


def test_the_shared_veto_changes_only_the_whatsapp_price_scan():
    from backend.services.integrations.wa_finalize import _codex_egress_veto

    text = "Deposit for E33 USD 130,000"
    options = {
        "price_sources": ["Bank deposit: USD 130,000"],
        "price_rows": (),
        "secret_scan": True,
        "canary_tokens": (),
        "thread_id": 7,
    }
    assert _codex_egress_veto(text, **options) is not None
    assert _codex_egress_veto(text, whatsapp=True, **options) is None
    assert _codex_egress_veto(text.replace("130", "150"), whatsapp=True, **options) is not None


def test_short_codes_with_citations_contacts_and_measurements():
    for text in (
        "E33. Contact 0800-0000-0000.",
        "Minimum land 1,000 sqm.",
        "See wa.me/000000000000.",
    ):
        assert accepts_amounts(text, {}, None)
        assert not accepts_amounts(text + " Fee Rp 25.000.000.", WIRE, BLOCK)
    assert accepts_amounts("Capital must be at least IDR 2.5 billion.", WIRE, BLOCK)
    assert accepts_amounts("Investment must exceed IDR 10 billion.", WIRE, BLOCK)


@pytest.mark.parametrize("label", ["C1 =", "C1 total", "C1 total is", "C1 price ="])
def test_an_assignment_list_does_not_make_a_third_service_the_sum(label):
    rows = {str(v): {"price": f"Rp {v}"} for v in (750000, 850000, 2300000)}
    block = {"results": {"examples": rows}}
    wire = {"pricing_block": block}
    text = f"B1 = Rp 750.000, extension = Rp 850.000, {label} Rp 2.300.000."
    assert accepts_amounts(text, wire, block)
    assert not accepts_amounts(text.replace("2.300", "1.600"), wire, block)


def test_front_total_and_comparison_prefixes():
    block = {"results": {"group": {"A": {"price": "750.000 IDR"}, "B": {"price": "850.000 IDR"}}}}
    wire = {"pricing_block": block}
    assert accepts_amounts(
        "Total Rp 1.600.000 = B1 Rp 750.000 + extension Rp 850.000.", wire, block
    )
    assert accepts_amounts("Tier 0-50 Rp 750.000.", wire, block)
    assert accepts_amounts("Price list 2026 Rp 750.000.", wire, block)
    assert accepts_amounts("B1 Rp 750000 + extension Rp 850000, total = Rp 1600000.", wire, block)
    assert not accepts_amounts("Tier 0-50 Rp 760.000.", wire, block)
    assert accepts_amounts("Minimum land 1.000 m2.", {}, None)
    assert accepts_amounts("Bank balance 2000 USD 3 months.", WIRE, BLOCK)


@pytest.mark.parametrize(
    ("phrase", "source", "wrong_type"),
    [
        ("Estratto conto con almeno USD 4.600", "Bank statement: USD 4,600", "Deposit: USD 4,600"),
        (
            "Estratto conto degli ultimi 3 mesi con almeno USD 4.600",
            "Bank statement of at least USD 4,600",
            "Income: USD 4,600",
        ),
        (
            "Prova della tua quota personale di almeno Rp 7 miliardi",
            "Shareholding: IDR 7 billion",
            "Capital: IDR 7 billion",
        ),
        (
            "Una quota personale nella società di almeno IDR 7 miliardi",
            "Shareholding: Rp 7 miliar",
            "Investment: IDR 7 billion",
        ),
        ("Rp 7 miliardi di quote", "Shareholding: IDR 7 billion", "Turnover: IDR 7 billion"),
        (
            "Prova di reddito o pensione ricorrente di almeno USD 4.600 al mese",
            "Monthly income: USD 4,600",
            "Deposit: USD 4,600",
        ),
        ("Impegno a depositare almeno USD 4.600", "Bank deposit: USD 4,600", "Balance: USD 4,600"),
    ],
)
def test_requirement_wording_needs_matching_independent_evidence(phrase, source, wrong_type):
    def evaluate(answer, evidence):
        wire = {**WIRE, "chunks": [{"text": evidence}]}
        return accepts_amounts(answer, wire, BLOCK)

    assert evaluate(phrase, source)
    assert evaluate(phrase + ". Prezzo: Rp 750.000.", source)
    assert not evaluate(phrase, "")
    assert not evaluate(phrase, wrong_type)
    assert not evaluate(
        phrase, source.replace("USD", "EUR").replace("IDR", "USD").replace("Rp", "USD")
    )
    assert not evaluate(phrase, source.replace("4,600", "4,610").replace("7", "8"))
    assert not evaluate("Il nostro prezzo: " + phrase, source)
    assert not evaluate("Il nostro preventivo: " + phrase, source)
    assert not evaluate(phrase + ". Prezzo: Rp 760.000.", source)
    assert not evaluate(
        phrase + ". Our quote: " + ("USD 4,600" if "USD" in phrase else "IDR 7 billion"), source
    )
    assert not accepts_amounts(
        phrase, {"chunks": [{"collection": "pricing", "text": source}]}, None
    )


def test_equity_wording_does_not_disable_the_english_quote_guard():
    wire = {"chunks": [{"text": "Shareholding: IDR 7 billion."}]}
    for text in (
        "Our quote: Rp 7 miliardi di quote",
        "Rp 7 miliardi di quote, our fee",
        "Quote: IDR 7 billion",
        "IDR 7 billion di quote di servizio",
    ):
        assert not accepts_amounts(text, wire, None)


@pytest.mark.parametrize("link", [", ", " e ", ") e "])
def test_shareholding_suffix_belongs_only_to_the_previous_amount(link):
    first = "Rp 7 miliardi di quote"
    second = "impegno a depositare almeno USD 4.600"
    joined = first + link + second
    wire = {**WIRE, "chunks": [{"text": joined}]}
    assert accepts_amounts(joined, wire, BLOCK)
    assert accepts_amounts("Shareholding: IDR 7 billion. Deposit: USD 4,600.", wire, BLOCK)
    assert accepts_amounts(first + link + "prezzo: Rp 750.000", wire, BLOCK)
    assert not accepts_amounts(first + link + "prezzo: Rp 710.000", wire, BLOCK)
    assert not accepts_amounts(first + link + "Rp 7 miliardi", wire, BLOCK)
    assert not accepts_amounts(first + link + "our quote is USD 4,600", wire, BLOCK)


@pytest.mark.parametrize("label", ["preventivo", "onorario", "corrispettivo"])
def test_italian_quote_label_applies_to_the_local_charge(label):
    evidence = "Estratto conto degli ultimi 3 mesi con almeno USD 4.600"
    wire = {**WIRE, "chunks": [{"text": evidence}]}
    assert accepts_amounts(f"{evidence}, {label}: Rp 750.000", wire, BLOCK)
    assert not accepts_amounts(f"{label}: {evidence}", wire, BLOCK)
    assert not accepts_amounts(f"Il nostro {label} è 2026", wire, BLOCK)
    assert not accepts_amounts(f"{evidence}, {label}: USD 4,600", wire, BLOCK)

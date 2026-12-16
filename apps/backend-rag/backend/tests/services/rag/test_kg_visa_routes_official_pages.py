"""The visa routes of the assistant say what the official pages say.

Sources: imigrasi.go.id/id/detail-visa pages read on 2026-12-16 (D1, D2, D12, E23, E31A to E31J, E33E, E33F, E33G,
C7, C7A, C7B), the pages of C1, C2, C7C, C10 and E33 as saved in October 2026, and Permenkumham 22/2023 and
11/2024 for the KITAP sentences.
"""

from __future__ import annotations

import pytest

from backend.services.rag.kg_enhanced_retrieval import KGEnhancedRetrieval

ROUTES = KGEnhancedRetrieval.GOLDEN_ROUTES

REWRITTEN = (
    "kitas_work",
    "visa_tourism_c1_d1",
    "visa_business_c2_d2",
    "visa_pre_investment_d12",
    "visa_digital_nomad_e33g",
    "visa_spouse_family_e31",
    "visa_retirement_e33e",
    "visa_second_home",
    "visa_performing_event_c7_c10_c11",
)
KITAS_ROUTES = (
    "kitas_work",
    "visa_digital_nomad_e33g",
    "visa_spouse_family_e31",
    "visa_retirement_e33e",
    "visa_second_home",
)


def _text(route_id: str) -> str:
    r = ROUTES[route_id]
    return "\n".join([r.name, r.description, *r.path, *r.key_conditions])


@pytest.mark.parametrize("route_id", REWRITTEN)
@pytest.mark.parametrize(
    "old",
    (
        "18+",
        "SKTT",
        "IMTA",
        "SPKP",
        "molina",
        "VITAS",
        "iometric",  # not on the pages
        "ealth insurance",  # not on the pages
        "within 60 days",
        "Silver Hair",
        "After 3 consecutive years",
    ),
)
def test_no_visa_route_repeats_what_no_official_page_says(route_id, old):
    assert old not in _text(route_id)


@pytest.mark.parametrize("route_id", REWRITTEN)
def test_every_visa_route_asks_a_passport_valid_six_months(route_id):
    assert "passport valid for at least 6 months before its expiry" in _text(route_id)


@pytest.mark.parametrize("route_id", KITAS_ROUTES)
def test_the_kitas_is_issued_at_the_checkpoint_and_never_converted_at_an_office(route_id):
    text = _text(route_id)
    assert "issued automatically when the immigration officer lets you in" in text
    assert "within 90 days from the issue of the visa" in text
    assert "onvert to KITAS" not in text and "at immigration office" not in text


def test_hire_foreign_worker_issues_the_kitas_at_the_checkpoint_and_never_at_an_office():
    # The hire route speaks of the worker, not of "you", so it cannot join the KITAS_ROUTES check
    # above; what matters is the same E23 fact: ITAS issued automatically at entry (E23:96), the
    # visa valid 90 days (E23:94), and never a conversion at an immigration office.
    text = _text("hire_foreign_worker")
    assert "issued automatically" in text
    assert "within 90 days" in text
    assert "onvert" not in text
    assert "immigration office" not in text


@pytest.mark.parametrize(
    ("route_id", "fact"),
    [
        ("kitas_work", "A sponsor is required"),
        ("kitas_work", "Stay of 180 days, 1 year or 2 years"),
        ("kitas_work", "work authorization from the Ministry of Manpower"),
        (
            "visa_tourism_c1_d1",
            "C1: stay of up to 60 days from arrival, extendable several times up to 180 days",
        ),
        (
            "visa_tourism_c1_d1",
            "D1: stay of up to 60 days from each arrival, extendable several times up to 180",
        ),
        ("visa_tourism_c1_d1", "No sponsor is needed, except"),
        ("visa_business_c2_d2", "No sponsor is needed, except"),
        (
            "visa_business_c2_d2",
            "C2: stay of up to 60 days from arrival, extendable several times up to 180 days",
        ),
        ("visa_business_c2_d2", "D2 also forbids continuous supervision of production or sales"),
        ("visa_pre_investment_d12", "Stay of up to 180 days from each arrival"),
        ("visa_pre_investment_d12", "extended once, up to a total of 12 months or 2 years"),
        ("visa_pre_investment_d12", "at least USD 5,000"),
        ("visa_pre_investment_d12", "No sponsor is needed"),
        ("visa_digital_nomad_e33g", "at least USD 60,000 a year"),
        ("visa_digital_nomad_e33g", "does not mention freelancers"),
        (
            "visa_retirement_e33e",
            "Stay of up to 5 years; it can be extended online, up to 10 years in total",
        ),
        ("visa_retirement_e33e", "deposit at least USD 50,000"),
        ("visa_retirement_e33e", "at least USD 3,000 a month"),
        ("visa_retirement_e33e", "within 90 days from your entry"),
        ("visa_second_home", "at least USD 130,000"),
        ("visa_second_home", "apartment worth at least USD 1,000,000"),
        ("visa_second_home", "bank statements of the last 3 months with at least USD 2,000"),
        (
            "visa_performing_event_c7_c10_c11",
            "C7 family: stay of up to 30 days from arrival, with no extension",
        ),
        (
            "visa_performing_event_c7_c10_c11",
            "C10: stay of up to 60 days from arrival, extendable up to 180",
        ),
        ("visa_performing_event_c7_c10_c11", "C10 (speakers and presenters"),
        (
            "visa_performing_event_c7_c10_c11",
            "only for non-commercial events: C8A (athletes) and C8B",
        ),
        ("visa_business_c2_d2", "it accepts one from your Indonesian husband, wife or parent"),
        (
            "visa_spouse_family_e31",
            "the valid KITAS, KITAP or limited stay visa of the relative you join (E31E, E31H, E31J)",
        ),
        (
            "visa_spouse_family_e31",
            "E31C and E31D allow work or study once reported to Immigration",
        ),
        (
            "visa_spouse_family_e31",
            "E31E and E31H cannot be used to join a golden visa holder as a family dependant",
        ),
        (
            "visa_pre_investment_d12",
            "pre-investment activities or to start a business",
        ),
        (
            "visa_pre_investment_d12",
            "the official page says the sponsor does the extension online",
        ),
        (
            "visa_second_home",
            "Fulfil the guarantee and report it within 90 days from the stay permit",
        ),
        (
            "visa_performing_event_c7_c10_c11",
            "the pages of C7, C7A and C10 forbid an employment relationship in Indonesia",
        ),
    ],
)
def test_the_route_states_the_fact_of_its_official_page(route_id, fact):
    assert fact in _text(route_id)


def test_each_e31_code_names_the_relative_of_its_own_page():
    # The age and marriage limits are in art. 33(2)(h) of Permenkumham 22/2023 as amended by 11/2024.
    wife, child, parent = ROUTES["visa_spouse_family_e31"].path[:3]
    assert "E31A (of an Indonesian citizen) or E31B (of a KITAS/KITAP holder)" in wife
    for fact in (
        "E31C (born from the legal marriage of a foreigner and an Indonesian)",
        "E31D (brought by the foreigner into a marriage with an Indonesian)",
        "E31E (under 18 and not married, of a KITAS/KITAP holder)",
        "E31F (joining an Indonesian parent, with a legal tie)",
        "E31J (under 18 and not married, joining a brother or sister who holds a KITAS/KITAP)",
    ):
        assert fact in child
    assert "E31G (of an Indonesian child aged 21 or older)" in parent
    assert "E31H (of a child who holds a KITAS/KITAP)" in parent
    for code in ("E31G", "E31H"):
        assert code not in child
    for code in ("E31C", "E31D", "E31E", "E31F", "E31J"):
        assert code not in parent and code not in wife


def test_the_family_route_gives_the_kitap_rule_of_article_179():
    text = _text("visa_spouse_family_e31")
    assert "no 3-year wait" in text and "art. 179(2)" in text
    assert "the marriage must be at least 2 years old (art. 179(3))" in text


def test_the_bar_on_four_family_cases_covers_the_visa_and_the_kitap():
    # Permenkumham 11/2024: art. 33(7) bars the visa, art. 120(6) the KITAP, for the same four cases.
    bar = next(c for c in ROUTES["visa_spouse_family_e31"].key_conditions if "120(6)" in c)
    assert bar.startswith("E31B, E31E, E31H and E31J: neither the visa nor the KITAP can be asked")
    assert "art. 33(7)" in bar


def test_the_family_route_lists_the_documents_the_pages_ask():
    path = ROUTES["visa_spouse_family_e31"].path
    assert "CV, travel itinerary" in next(p for p in path if p.startswith("Documents"))
    letter = next(p for p in path if p.startswith("Also a visa request letter"))
    assert "E31A, E31C, E31D, E31F, E31G" in letter and "E31E, E31H, E31J" in letter


@pytest.mark.parametrize("route_id", ("visa_second_home", "visa_retirement_e33e"))
def test_the_second_home_routes_say_the_family_can_come_and_work_needs_a_report(route_id):
    text = _text(route_id)
    assert "Your family can live in Indonesia with you" in text
    assert "only after you report dual activities" in text


def test_the_bank_statement_amount_is_only_where_the_page_gives_one():
    # C2 and the C7 family ask for the statements of the last 3 months and name no amount.
    business = next(p for p in ROUTES["visa_business_c2_d2"].path if p.startswith("Documents"))
    assert "(D2: at least USD 2,000)" in business
    c7 = next(
        p for p in ROUTES["visa_performing_event_c7_c10_c11"].path if p.startswith("C7 family doc")
    )
    assert "last 3 months" in c7 and "USD" not in c7


@pytest.mark.parametrize("route_id", REWRITTEN)
def test_no_visa_route_states_a_fee_or_a_processing_time(route_id):
    # Prices come only from the official price list, processing times are the owner's decision.
    text = _text(route_id)
    assert "working days" not in text
    assert "IDR" not in text.replace("at least IDR 10 billion", "")


def test_the_family_route_says_the_spouse_of_an_indonesian_may_work():
    # UU 6/2011 art. 61: the holders of art. 52(e)-(f) and of art. 54(1)(b) and (d) may work or do business.
    line = next(c for c in ROUTES["visa_spouse_family_e31"].key_conditions if "art. 61" in c)
    assert line.startswith(
        "The husband or wife of an Indonesian citizen may work or run a business"
    )
    assert "KITAS (E31A) or the KITAP" in line and "does not cover E31B" in line

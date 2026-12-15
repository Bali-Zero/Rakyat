"""The assistant picks the route of the visa the client names, and no route when there is none.

The route goes whole into the model's context, so a wrong pick tells the client the facts of another visa.
"""

from __future__ import annotations

import re

import pytest

from backend.services.rag.kg_enhanced_retrieval import KGEnhancedRetrieval

KG = KGEnhancedRetrieval(db_pool=object())
WORK, INVESTOR = "kitas_work", "investor_kitas_retirement"
TOURISM, BUSINESS, PRE_INVESTMENT = (
    "visa_tourism_c1_d1",
    "visa_business_c2_d2",
    "visa_pre_investment_d12",
)
NOMAD, FAMILY, RETIREMENT = (
    "visa_digital_nomad_e33g",
    "visa_spouse_family_e31",
    "visa_retirement_e33e",
)
SECOND_HOME, GOLDEN, EVENTS = "visa_second_home", "visa_golden", "visa_performing_event_c7_c10_c11"
VISA_ROUTES = {
    *(WORK, INVESTOR, TOURISM, BUSINESS, PRE_INVESTMENT, NOMAD),
    *(FAMILY, RETIREMENT, SECOND_HOME, GOLDEN, EVENTS),
}


def _route(question: str) -> str | None:
    route = KG.match_golden_route(question)
    return route.route_id if route else None


def _text(route_id: str) -> str:
    r = KG.GOLDEN_ROUTES[route_id]
    return "\n".join([r.name, r.description, *r.path, *r.key_conditions])


CODES = {
    "E23": WORK, "C1": TOURISM, "D1": TOURISM, "C2": BUSINESS, "D2": BUSINESS,
    "D12": PRE_INVESTMENT, "E33G": NOMAD, "E33E": RETIREMENT, "E33": SECOND_HOME,
    "E28A": INVESTOR, "E33F": INVESTOR, "E31": FAMILY,
    **{f"E31{c}": FAMILY for c in "ABCDEFGHJ"},
    **{f"E28{c}": GOLDEN for c in "BCDF"},
    **dict.fromkeys(("C7", "C7A", "C7B", "C7C", "C10", "C11"), EVENTS),
}  # fmt: skip


@pytest.mark.parametrize("question", ("visa {lower}", "{code} visa requirements", "Visto {code}?"))
@pytest.mark.parametrize(("code", "route_id"), CODES.items())
def test_an_official_code_picks_the_route_that_names_it(code, route_id, question):
    assert re.search(rf"\b{code}\b", _text(route_id))
    assert _route(question.format(code=code, lower=code.lower())) == route_id


@pytest.mark.parametrize(
    ("question", "route_id"),
    [
        ("E31-J visa", FAMILY),
        ("What documents for the E33 G visa?", NOMAD),
        ("Cos'e' l'E33 e quanto costa il visto?", SECOND_HOME),
        ("What is D12's longest stay?", PRE_INVESTMENT),
        ("Con l'E33 c'e' un deposito per il visto?", SECOND_HOME),
        ("Posso lavorare con il visto D12?", PRE_INVESTMENT),  # "posso" holds "oss"
        ("E33G for a software developer", NOMAD),
        ("berapa biaya KITAS E33G?", NOMAD),
        ("From a B1 visa to an E33G", NOMAD),
        ("E28 investor KITAS eligibility", INVESTOR),  # E28 alone is a family of codes
        ("Compare D1 and C1 for multiple entry", TOURISM),
        ("E31A e E33G differenza", FAMILY),  # two codes: the first one named
        ("visa E33G or E31A?", NOMAD),
        ("E33_G", NOMAD),
        ("VISTO E33 E COSTI", SECOND_HOME),  # in capitals "E" is the Italian "and"
        ("visto C7 all'aperto", EVENTS),
        ("visa C1 dalam bahasa Inggris", TOURISM),  # the language of the answer, not a level
        ("C1 visa in English please", TOURISM),
    ],
)
def test_the_code_wins_over_every_keyword(question, route_id):
    assert _route(question) == route_id


@pytest.mark.parametrize(
    "question",
    [
        "visa B1 perpanjangan",
        "visa C12 pra investasi",
        "KITAS E29 for researchers",
        "E33A golden visa for talents",
        "visto E30A per mio figlio",
        "C8A visa for an athlete at an event",
        "visa E33 B",
        "E33 A visa for talents",
        "From B1 to spouse visa",
    ],
)
def test_a_code_with_no_route_never_gets_the_facts_of_another_visa(question):
    assert _route(question) not in VISA_ROUTES


def test_a_code_with_no_route_still_leaves_the_business_route():
    assert _route("Can I open a restaurant with a B1 visa?") == "restaurant_foreigner"


@pytest.mark.parametrize(
    ("question", "route_id"),
    [
        ("digital nomad", NOMAD),
        ("Come funziona il visto per nomadi digitali?", NOMAD),
        ("What is important for the digital nomad visa?", NOMAD),
        ("retirement visa", RETIREMENT),
        ("Sono un pensionato, che visto posso chiedere?", RETIREMENT),
        ("visa second home senior", RETIREMENT),
        ("second home visa", SECOND_HOME),
        ("visa rumah kedua", SECOND_HOME),
        ("investor KITAS", INVESTOR),
        ("investment visa", INVESTOR),
        ("pre-investment visa", PRE_INVESTMENT),
        ("visa kunjungan bisnis", BUSINESS),
        ("visto per ricongiungimento con mia moglie", FAMILY),
        ("spouse KITAS", FAMILY),
        ("I am a speaker at a conference in Bali, which visa?", EVENTS),
        ("Sono un musicista, quale visto?", EVENTS),
        ("Do I need a hotel booking for the tourist visa?", TOURISM),
        ("visa 10 tahun", GOLDEN),
        ("work visa Indonesia", WORK),
        ("My IELTS is C1 and I want a work visa", WORK),
        ("golden visa 5 tahun", GOLDEN),
        ("visa kunjungan usaha", BUSINESS),
        ("digital nomad visa for a software developer", NOMAD),  # "digital" is not a business here
        ("musician visa for a concert", EVENTS),
        (
            "Can I open a restaurant on a tourist visa?",
            TOURISM,
        ),  # a tie: the client asks about a visa
        ("Can you quote PT PMA setup plus investor KITAS?", INVESTOR),
    ],
)
def test_the_name_of_a_visa_picks_its_route(question, route_id):
    assert _route(question) == route_id


@pytest.mark.parametrize(
    "question",
    [
        "How much does a KITAS cost?",  # issued for E23, E28, E31 and E33
        "What is a KITAP?",
        "Ho un certificato di inglese C1, posso insegnare?",
        "Unit C2 in the apartment block is for sale",
        "Il 1 dicembre e 31 gennaio siete aperti?",
        "BPJS pensiun untuk karyawan lokal",
        "Employer retirement contributions in Indonesia",
        "How do I prevent visa problems?",  # "prevent visa" holds "event visa"
        "Vorrei comprare una seconda casa a Bali",
        "Can my son with C1 English apply for a student visa?",
        "I have a C1 English certificate, can I get a KITAS?",
        "Ho visto il lotto C7 in vendita",  # "I have seen"
        "Visto che ho il livello C1",  # "since"
        "Unit D2 for sale",
        "Where can I buy vitamin D2?",
        "gate E31",
        "Flight E23 from Doha",
        "BMW E31 import",
        "error code E31",
        "KBLI C11",
        "visa kunjungan jurnalistik",
        "work and holiday visa",
    ],
)
def test_a_question_that_names_no_visa_gets_no_visa_route(question):
    assert _route(question) not in VISA_ROUTES


@pytest.mark.parametrize(
    ("question", "route_id"),
    [
        ("How do I set up a PT PMA?", "pt_pma_setup"),
        ("cara daftar OSS", "nib_oss"),
        ("restorannya butuh izin apa?", "restaurant_foreigner"),
        ("Two cafes in Ubud", "restaurant_foreigner"),
        ("Voglio importare vino in Indonesia", "import_export_business"),
        ("cara mengimpor mesin", "import_export_business"),
        ("digital agency in Bali", "tech_company_digital"),
        ("foreign worker quota", "hire_foreign_worker"),
        ("Affittare villas su Airbnb", "villa_rental_business"),
        ("perhotelan izin, hotel bintang 5", "hotel_business"),
        ("pengembangan perumahan", "real_estate_developer"),
        ("property management company", "property_management"),
        ("Can a foreigner buy land in Bali?", "buy_property_foreigner"),
        # The words of a visa, in questions that never speak of a visa.
        ("I want to open a cafe for digital nomads", "restaurant_foreigner"),
        ("membuka cafe untuk digital nomad", "restaurant_foreigner"),
        ("restoran dengan musisi live, izin apa?", "restaurant_foreigner"),
        ("Do I need a licence for musicians in my bar?", "restaurant_foreigner"),
        ("I am a musician and want to open a bar", "restaurant_foreigner"),
        ("speaker at my restaurant", "restaurant_foreigner"),
        ("remote work policy for my PT PMA employees", "pt_pma_setup"),
        ("software company with remote work staff", "tech_company_digital"),
        ("villa for a family reunion in Ubud", "villa_rental_business"),
        ("hotel in pensione completa a Sanur", "hotel_business"),
    ],
)
def test_the_business_routes_keep_their_questions(question, route_id):
    assert _route(question) == route_id


def test_every_keyword_list_and_code_points_to_a_real_route():
    assert set(KG.ROUTE_KEYWORDS) == set(KG.GOLDEN_ROUTES)
    assert set(KG.VISA_CODE_ROUTES.values()) == VISA_ROUTES

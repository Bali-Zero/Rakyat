"""The assistant picks the route of the visa the client names, and no route when there is none.

The route goes whole into the model's context, so a wrong pick tells the client the facts of another visa.
"""

from __future__ import annotations

import re
import time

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
        ("KITAS E33 E", RETIREMENT),
        ("KITAS E33 G BERAPA", NOMAD),
        ("E33 F", INVESTOR),
        ("With an E33 I can stay how long?", SECOND_HOME),
        ("visto E33 a Bali", SECOND_HOME),
        ("E33G for a villa owner", NOMAD),
        ("E33 retirement visa", RETIREMENT),  # E33 alone is a family too
        ("E33 digital nomad", NOMAD),
        ("visto turistico C1, posso prorogare?", TOURISM),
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
        "VISA E33 B",
        "My B1 visa expired, can I get a tourist visa?",
    ],
)
def test_a_code_with_no_route_never_gets_the_facts_of_another_visa(question):
    assert _route(question) not in VISA_ROUTES


@pytest.mark.parametrize(
    "question",
    [
        "Posso pagare con carta?",  # "posso" holds "oss"
        "Is it possible to pay by card?",
        "Ada barang kiriman untuk saya?",  # "barang" holds "bar"
        "What is the most important document?",
        "Qual è l'importo del deposito in Indonesia?",
        "Affitto a lungo termine, importo mensile",
    ],
)
def test_a_word_inside_another_word_is_not_a_keyword(question):
    assert _route(question) is None


def test_a_longer_business_keyword_also_matches_inside_a_word():
    assert _route("Can I open a cafeteria?") == "restaurant_foreigner"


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
        ("explore business visa", PRE_INVESTMENT),  # the longest name wins over "business visa"
        ("tourist visa as a digital nomad", NOMAD),
        ("work visa Indonesia", WORK),
        ("My IELTS is C1 and I want a work visa", WORK),
        ("golden visa 5 tahun", GOLDEN),
        ("visa kunjungan usaha", BUSINESS),
        ("digital nomad visa for a software developer", NOMAD),  # "digital" is not a business here
        ("musician visa for a concert", EVENTS),
        ("Do I need a business visa to set up a PT PMA?", BUSINESS),  # a tie: the visa is asked
        ("My B1 expired, can I get a tourist visa?", TOURISM),
        ("Can you quote PT PMA setup plus investor KITAS?", INVESTOR),
        ("From a B1 visa to a spouse visa", FAMILY),  # one starts from a visa on arrival
        ("Which tourist visas are there?", TOURISM),
        ("How do I get work permits for my restaurant staff?", WORK),
        ("Do I print the A4 documents for the tourist visa?", TOURISM),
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
        "My flat is C1, I need a visa",
        "My unit is E31, where do I park?",
        "Ho visto C7 in vendita",
        "Can I get a visa with C1 English?",
        "perpanjang sewa kos C1",
        "extend my lease for the shop C2",
        "perpanjang kontrak rumah D1",
        "counter C2 immigration",
        "section C1 of the visa application form",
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
        ("Orang asing mau beli rumah kedua di Bali", "buy_property_foreigner"),
        ("Visto che lavoro da remoto, apro un bar", "restaurant_foreigner"),
        ("sewa ruko E23 untuk restoran", "restaurant_foreigner"),
        ("import a car, model E31 BMW", "import_export_business"),
        ("importo vino dall'Italia, serve una licenza?", "import_export_business"),
        ("importo mobili in Indonesia", "import_export_business"),
        # The visa one already has is not what the question is about.
        ("Can I open a restaurant on a tourist visa?", "restaurant_foreigner"),
        ("saya punya E33G mau buka restoran", "restaurant_foreigner"),
        ("E33G holder wants to import coffee", "import_export_business"),
        ("Can I buy property with an E33G visa?", "buy_property_foreigner"),
        ("beli tanah dengan visa E33", "buy_property_foreigner"),
        ("Apakah E33E bisa beli properti?", "buy_property_foreigner"),
        ("Ho un E33E e vorrei una villa", "villa_rental_business"),
        # The RPTKA is the procedure of the employer.
        ("biaya DKPTKA", "hire_foreign_worker"),
        ("How do I get an RPTKA to employ foreigners?", "hire_foreign_worker"),
        ("RPTKA untuk tenaga kerja asing", "hire_foreign_worker"),
        ("RPTKA for the staff of my restaurant", "hire_foreign_worker"),
    ],
)
def test_the_business_routes_keep_their_questions(question, route_id):
    assert _route(question) == route_id


def _second(question):
    route = KG.second_route(question)
    return route.route_id if route else None


# The same visa and the same place: once the visa is asked, once the business. The words do not
# tell them apart, so both texts go into the context.
PAIRS = [
    ("E33G digital nomad visa: can I work from a bar with my E33G?", "restaurant_foreigner", NOMAD),
    ("I have an E33G digital nomad visa, can I open a bar?", "restaurant_foreigner", NOMAD),
    ("Can I work remotely from a cafe in Canggu with an E33G?", "restaurant_foreigner", NOMAD),
    ("As a remote worker on an E33G visa, can I rent a villa?", "villa_rental_business", NOMAD),
    ("With an E33G can I open a cafe in Canggu?", "restaurant_foreigner", NOMAD),
    ("With a spouse visa E31A can I work in a restaurant?", "restaurant_foreigner", FAMILY),
    ("With a spouse visa E31A can I open a restaurant?", "restaurant_foreigner", FAMILY),
    ("Ho un E33G da nomade digitale, posso lavorare da un bar?", "restaurant_foreigner", NOMAD),
    ("Ho un E33G da nomade digitale, posso aprire un bar?", "restaurant_foreigner", NOMAD),
    ("Punya visa pasangan E31A, boleh kerja di restoran?", "restaurant_foreigner", FAMILY),
    ("Saya punya visa pasangan E31A, mau buka restoran", "restaurant_foreigner", FAMILY),
    ("I have an E33E retirement visa, can I rent a villa?", "villa_rental_business", RETIREMENT),
    ("I have an E33E retirement visa, can I buy land?", "buy_property_foreigner", RETIREMENT),
    ("With a pre-investment visa can I open a bar?", "restaurant_foreigner", PRE_INVESTMENT),
    ("I have a work permit for a restaurant, can I change job?", "restaurant_foreigner", WORK),
]


@pytest.mark.parametrize(("question", "business", "visa"), PAIRS)
def test_a_visa_and_a_business_in_one_question_give_both_texts(question, business, visa):
    assert {_route(question), _second(question)} == {business, visa}


def test_the_business_comes_first_when_the_visa_is_one_already_held():
    assert _route("open a bar with an E33G") == "restaurant_foreigner"
    assert _second("open a bar with an E33G visa") == NOMAD
    assert _route("Do I need a business visa to set up a PT PMA?") == BUSINESS
    assert _second("Do I need a business visa to set up a PT PMA?") == "pt_pma_setup"


def test_a_visa_not_yet_held_comes_first_unless_the_business_has_more_words():
    question = "Do I need an investor KITAS to open a restaurant with a bar and a cafe?"
    assert (_route(question), _second(question)) == ("restaurant_foreigner", INVESTOR)


@pytest.mark.parametrize(
    ("question", "route_id"),
    [
        ("Berapa biaya visa turisnya?", TOURISM),
        ("Apa syarat visa lansianya?", RETIREMENT),
        ("Bagaimana cara buka restorannya?", "restaurant_foreigner"),
    ],
)
def test_the_indonesian_suffix_nya_does_not_hide_a_word(question, route_id):
    assert _route(question) == route_id


@pytest.mark.parametrize(
    "question",
    [
        "What is the E33G digital nomad visa?",
        "a cafe for digital nomads",  # no visa is spoken of
        "I have an E33G, how do I extend it?",  # no business
        "Can I open a restaurant with a B1 visa?",  # a code with no text of its own
        "How do I open a restaurant?",
        "What is the weather in Bali?",
    ],
)
def test_every_other_question_gets_one_text_at_most(question):
    assert _second(question) is None


def test_the_context_carries_the_first_route_and_then_the_other():
    kg = KG
    question = "I have an E33G digital nomad visa, can I open a bar?"
    bar, visa = kg.match_golden_route(question), kg.second_route(question)
    text = kg.build_graph_summary([], [], [], bar, second_route=visa)
    note = "The question also names this:"
    assert (
        text.index(f"[GOLDEN ROUTE: {bar.name}]")
        < text.index(note)
        < text.index(f"[GOLDEN ROUTE: {visa.name}]")
    )
    assert text.count("[GOLDEN ROUTE:") == 2
    assert note not in kg.build_graph_summary([], [], [], bar)


@pytest.mark.asyncio
async def test_the_context_of_a_question_holds_both_texts(monkeypatch):
    kg = KGEnhancedRetrieval(db_pool=object())
    monkeypatch.setattr(kg, "extract_entities_from_query", lambda query: [])

    async def no_chunks(ids):
        return []

    monkeypatch.setattr(kg, "get_source_chunks", no_chunks)
    both = await kg.get_context_for_query("Can I work remotely from a cafe with an E33G?")
    assert both.golden_route.route_id == "restaurant_foreigner"
    assert both.graph_summary.count("[GOLDEN ROUTE:") == 2
    one = await kg.get_context_for_query("How do I open a cafe?")
    assert one.graph_summary.count("[GOLDEN ROUTE:") == 1


@pytest.mark.parametrize("permit", ["work permits", "stay permits", "residence permits"])
def test_the_plural_of_a_permit_is_a_visa_word(permit):
    assert KG.names_a_visa(f"How do {permit} work?")


def test_every_keyword_list_and_code_points_to_a_real_route():
    assert set(KG.ROUTE_KEYWORDS) == set(KG.GOLDEN_ROUTES)
    assert set(KG.VISA_CODE_ROUTES.values()) == VISA_ROUTES


def test_every_code_in_every_way_of_writing_it():
    for code, route_id in KG.VISA_CODE_ROUTES.items():
        base, letter = re.fullmatch(r"([A-Z]\d+)([A-Z]?)", code).groups()
        ways = {code, code.lower()}
        if letter:
            ways |= {f"{base}-{letter}", f"{base} {letter}", f"{base} {letter}".lower()}
        for way in ways:
            for question in (f"visa {way}", f"KITAS {way}?", f"VISTO {way} 2026".upper()):
                assert _route(question) == route_id, question


BUSINESS_KEYWORDS = sorted(
    {kw for route, kws in KG.ROUTE_KEYWORDS.items() if route not in VISA_ROUTES for kw in kws}
)


@pytest.mark.parametrize("keyword", BUSINESS_KEYWORDS)
def test_the_words_of_a_visa_never_take_a_business_question(keyword):
    route = _route(keyword)
    assert route and route not in VISA_ROUTES
    for question in (
        f"{keyword} for digital nomads",
        f"{keyword} with remote work staff",
        f"{keyword} for a family reunion, with musicians",
        f"{keyword} E23",
    ):
        assert _route(question) == route, question


def test_a_very_long_message_does_not_block_the_server():
    for piece in ("E33 ", "unit E33 ", "E33 E ", "E33-", "visa C1 ", "importo ", "ho visto "):
        started = time.perf_counter()
        _route("visa " + piece * (20_000 // len(piece)))
        assert time.perf_counter() - started < 2, piece

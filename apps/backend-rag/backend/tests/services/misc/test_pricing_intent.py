from __future__ import annotations

import pytest

from backend.services.misc.pricing_intent import catalogue_query, has_pricing_intent


@pytest.mark.parametrize(
    "query",
    [
        "is remote work permitted on a D12 visa?",
        # Scar #3 word-boundary trap: "fee" is a substring of "coffee", "rate"
        # is a substring of "corporate" — neither is a real price-intent word
        # here, so this must NOT match.
        "what a nice coffee shop and corporate strategy discussion",
        "what documents do I need for a KITAS?",
        "",
    ],
)
def test_has_pricing_intent_guilt_false_on_non_price_questions(query: str) -> None:
    assert has_pricing_intent(query) is False


@pytest.mark.parametrize(
    "query",
    [
        "quanto costa un D12?",
        "how much is the E33G",
        "berapa harga KITAS",
        "what's the price for a PT PMA setup?",
        "quanto viene una KITAP?",
        "biaya tarif untuk NPWP",
    ],
)
def test_has_pricing_intent_innocence_true_on_price_questions(query: str) -> None:
    assert has_pricing_intent(query) is True


def test_has_pricing_intent_is_case_insensitive() -> None:
    assert has_pricing_intent("HOW MUCH does a D12 cost?") is True


def test_has_pricing_intent_none_query_is_false() -> None:
    assert has_pricing_intent(None) is False  # type: ignore[arg-type]


class TestBerapaIsNotAlwaysAboutMoney:
    """`berapa` is Indonesian for "how many/how much" — not for "what does it cost".

    GUILT, measured on production code and the production price list
    (2026-09-17): "Berapa lama proses pendirian PT PMA?" — a question about
    TIME — was classified as price intent, so the turn was handed the price
    list. That cost little while the list was payload only; since #6674 made
    it count as EVIDENCE, the same false positive gave a timing question a 0.3
    evidence score and a chunk carrying "84.000.600 IDR".

    Scar family #3 from the OVER-match side: the guard was judging a generic
    WORD instead of an entity.
    """

    @pytest.mark.parametrize(
        "query",
        [
            "Berapa lama proses pendirian PT PMA?",
            "berapa lama KITAS keluar",
            "Prosesnya berapa hari?",
            "berapa minggu untuk NPWP",
            "berapa bulan masa berlaku KITAS",
            "berapa tahun visa ini berlaku",
            "berapa orang yang dibutuhkan untuk PT PMA",
            "berapa kali harus lapor pajak",
        ],
    )
    def test_a_berapa_question_about_a_non_monetary_unit_is_not_price_intent(
        self, query: str
    ) -> None:
        assert has_pricing_intent(query) is False

    @pytest.mark.parametrize(
        "query",
        [
            # The neutralisation removes a PHRASE, never the rest of the
            # sentence: a question that asks both still matches on its own
            # price word.
            "Berapa lama dan berapa biayanya?",
            "berapa lama prosesnya, dan harga PT PMA berapa?",
            # Bare `berapa` keeps its old answer — nothing is narrowed beyond
            # the seven units named.
            "Berapa harga PT PMA?",
            "PT PMA berapa?",
            "berapa persen pajak penghasilan",
        ],
    )
    def test_innocence_a_real_price_question_still_matches(self, query: str) -> None:
        assert has_pricing_intent(query) is True


@pytest.mark.parametrize(
    "query",
    [
        "Quanto chiede Bali Zero per costituire una PT PMA?",
        "Quanto chiede Bali Zero per il visto, visto che è urgente?",
        "Quanto chiede Bali Zero per il servizio di richiesta dell’Investor KITAS?",
        "Quanto chiedete per la pratica del KITAS investitore?",
        "Ho un locale a Bali, quanto mi chiede Bali Zero per il KITAS?",
        "Vorrei sapere quanto ci chiede BaliZero per la consulenza.",
        "Puoi dirmi quanto chiede BALI   ZERO per un visto?",
        "Quanto chiedete per rinnovare il permesso?",
        "E quanto mi chiedete per il servizio annuale?",
    ],
)
def test_italian_service_quote(query: str) -> None:
    assert has_pricing_intent(query)


@pytest.mark.parametrize(
    "query",
    [
        "Quanto tempo chiede Bali Zero per il permesso?",
        "Che documenti chiede Bali Zero per una PT PMA?",
        "Quanto chiede il proprietario per il locale?",
        "Ogni quanto chiede Bali Zero per iscritto i documenti?",
        "Da quanto chiedete per iscritto la conferma?",
        "Quanto chiede Bali Zero per iscritto?",
        "Quanto chiede Bali Zero per legge come capitale minimo?",
        "Quanto chiede Bali Zero per",
        "Quanto chiede Bali Zero perizia tecnica?",
        # The shared gate only sees this utterance. It cannot resolve a
        # pronoun to a service and otherwise supplies unrelated prices.
        "Quanto chiede Bali Zero per quel servizio?",
        "Quanto mi chiedete per questo?",
        "Quanto chiede Bali Zero per la cena?",
        "Quanto chiede Bali Zero per quel servizio che ho visto sul sito?",
        "Quanto mi chiedete per questo, visto che è urgente?",
        "Quanto chiede Bali Zero per una stanza in hotel, visto che arrivo domani?",
        "Quanto chiede Bali Zero per questo se è permesso?",
        "Quanto chiede Bali Zero per  legge per una PT PMA?",
        "Quanto chiedete per   iscritto per un visto?",
        "Quanto mi chiedete per la cena con il consulente KITAS?",
        "Quanto chiede Bali Zero per una stanza in hotel?",
        "Quanto chiede Bali Zero per la PT PMA come capitale minimo?",
    ],
)
def test_other_requests_do_not_count_as_italian_quotes(query: str) -> None:
    assert not has_pricing_intent(query)


def test_provider_noise_does_not_hide_an_independent_service_or_product_name() -> None:
    mixed = "Quanto chiede Bali Zero per il visto? E il prezzo del KITAS?"
    terms = catalogue_query(mixed)
    assert terms and "KITAS" in terms and "Zero" not in terms
    assert catalogue_query("Price of Annual Company ZERO?") == "Price of Annual Company ZERO?"
    assert catalogue_query("Quanto chiede Bali Zero per una PTPMA?") == "PT PMA?"
    repeated = catalogue_query("Quanto chiede Bali Zero per il KITAS con Bali Zero?")
    assert repeated and "KITAS" in repeated and "Zero" not in repeated

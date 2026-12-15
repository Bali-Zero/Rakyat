"""The "5-10 years" rule of the E33 guards: ONE range and ONE deciding name, two readers.

``e33_article_guard`` (publish time and CI over apps/mouth/src/content) and
``e33_claim_guard.check_e33_claims`` (runtime answers) read the range with the same
vocabulary and the same ``deciding_name``. Facts (official sheets, services/visa_engine/
families/law): E33 and E33E first permit up to 5 years, extendable to 10 in total;
E33A/B/C and E28B/C/D/F/G: "5 atau 10 tahun" (the range is TRUE for them).
"""

from __future__ import annotations

import time

import pytest

from backend.services.visa_check.e33_article_guard import (
    _find_second_home_predicated_5_10_offenders,
    deciding_name,
)
from backend.services.visa_check.e33_claim_guard import check_e33_claims

_ID = "second_home_first_grant_5_10_years"

#: (language, sentence the range is wrong for)
GUILTY = [
    ("en", "The Second Home visa is granted for 5-10 years."),
    ("en", "The Second Home visa gives 5—10 years."),
    ("en", "The Second Home visa lasts 5 to 10 years."),
    ("en", "A Second Home visa runs 5 through 10 years."),
    ("en", "The E33 visa is granted for 5-10 years."),
    ("en", "E33 Second‑Home visa 5-10 years"),
    ("en", "The E33E gives 5 or 10 years."),
    ("en", "Silver Hair visa gives 5-10 years."),
    ("en", "The Second Home visa is a 5‑10‑year permit."),
    ("en", "The E33 is a 5 to 10 year permit."),
    ("en", "Second Home visa 5-10 yrs"),
    ("en", "The Second Home Visa, valid for five to ten years, has attracted attention."),
    ("en", "the E33 Second Home Visa, a five or ten-year long-stay permit"),
    ("en", "Second Home visa: 5- or 10-year permit"),
    ("en", "The Second Home visa gives between 5 and 10 years."),
    ("en", "The Second Home visa gives **5** to **10** years."),
    ("en", "The E33 visa gives 5-10yrs, a long stay"),
    ("en", "E33 ,5-10 years"),
    # two names in one sentence: the guilty one is the nearest to the range (main's verdict)
    ("en", "Compared with the Golden Visa, you get 5-10 years with Second Home."),
    ("en", "Compared with the Golden Visa, you get 5-10 years with the Second Home."),
    ("it", "Rispetto al Golden Visa, ottieni 5-10 anni con il Second Home."),
    ("id", "Dibanding Golden Visa, Anda dapat 5-10 tahun dengan Second Home."),
    ("en", "Compared with the E33A, you get five to ten years with Second Home."),
    ("en", "The Golden Visa is pricey. The E33 Second Home lasts 5 to 10 years."),
    ("en", "The Second Home visa is great and lasts 5 to 10 years, like the Golden Visa."),
    ("en", "The duration, 5 to 10 years, is what the Second Home visa gives."),
    ("it", "Il soggiorno E33 e' di 5 o 10 anni, ma verifica il passaporto."),
    ("en", "The stay is 5 or 10 years, so check the passport of the E33 holder."),
    ("en", "The Second Home visa is great. It lasts 5 to 10 years."),
    (
        "en",
        "Unlike the Golden Visa, which starts at USD 350,000 of investment, "
        "the Second Home visa lasts 5-10 years.",
    ),
    ("it", "Il visto E33 Second Home dura 5-10 anni."),
    ("it", "Il visto Second Home dura da 5 a 10 anni."),
    ("it", "Il visto Casa Seconda dura 5-10 anni."),
    ("it", "Il Second Home Visa, valido da cinque a dieci anni,"),
    ("it", "un permesso E33 da cinque o dieci anni"),
    ("it", "Il visto Second Home dura tra 5 e 10 anni."),
    ("it", "Il visto Second Home dura 5 oppure 10 anni."),
    ("id", "Visa E33 berlaku 5-10 tahun."),
    ("id", "Visa Rumah Kedua berlaku 5 sampai 10 tahun."),
    ("id", "Visa Rumah Kedua berlaku 5 hingga 10 tahun."),
    ("id", "Visa Rumah Kedua: 5 sampai dengan 10 tahun"),
    ("id", "Second Home Visa, yang berlaku selama lima hingga sepuluh tahun,"),
    ("id", "Visa Rumah Kedua berlaku antara 5 dan 10 tahun."),
    ("id", "Visa Rumah Kedua berlaku 5 s/d 10 tahun."),
    ("id", "Visa Rumah Kedua berlaku 5 (lima) sampai 10 (sepuluh) tahun."),
    ("fr", "Le visa Second Home dure de 5 à 10 ans."),
    ("fr", "Le visa E33 dure cinq ou dix ans."),
    ("fr", "Le visa Second Home dure entre 5 et 10 années."),
    ("ru", "Виза второго дома действует от 5 до 10 лет."),
    ("ru", "Виза E33: 5—10 лет."),
    ("ru", "«Второй дом»: 5-10 лет"),
]

#: (language, sentence that is TRUE, or not a grant: no guard may flag it)
INNOCENT = [
    ("en", "The Golden Visa is granted for 5-10 years."),
    ("en", "The Golden Visa lasts 5 to 10 years."),
    ("en", "The E33A gives 5 or 10 years, at your choice."),
    ("en", "E33A Visa Rumah Kedua Tenaga Ahli berlaku 5 atau 10 tahun."),
    ("en", "The E28C gives 5 or 10 years, at your choice."),
    ("en", "The Second Home visa differs from the Golden Visa, which lasts 5-10 years."),
    (
        "en",
        "The E33 Second Home is cheaper than the E28C investor visa, which lasts 5-10 years.",
    ),
    ("en", "Unlike the Golden Visa (5-10 years), the E33 first stay permit is up to 5 years."),
    (
        "en",
        "The Second Home visa is granted for up to 5 years and can be extended to a total of 10 years.",
    ),
    ("en", "The Second Home visa is granted for 5 to 10 years in total."),
    ("en", "Second Home visa documents take 5-10 days."),
    ("en", "The Second Home visa process takes 5 to 10 working days."),
    ("en", "The Second Home visa needs a passport valid 15-10 years."),
    ("en", "E33 fee for 2.5-10 years"),
    ("en", "Overstay bans last 5-10 years."),
    ("en", "With the E33 visa, an overstay can bring a re-entry ban of 5 to 10 years."),
    ("en", "A Second Home applicant needs a passport issued within the last 5-10 years."),
    ("en", "An E33 holder can be deported and barred for 5-10 years."),
    ("en", "Plan to stay 5 to 10 years in Bali."),
    (
        "en",
        "E28G suits parent companies. They invest USD 25 million for stays of 5 or 10 years. "
        "Next comes the E33G remote worker visa.",
    ),
    (
        "en",
        "The Second Home family has several routes. The E33A route gives 5 or 10 years, at your choice.",
    ),
    ("it", "Golden Visa: cinque o dieci anni."),
    ("it", "Il visto E33C dura 5 o 10 anni, a scelta."),
    ("it", "Il Second Home dura fino a 5 anni, prorogabile fino a 10 anni in totale."),
    ("it", "Il Second Home dura da 5 a 10 anni complessivi."),
    ("it", "Con il Second Home, un divieto di reingresso dura 5-10 anni."),
    ("it", "Per il Second Home il passaporto deve essere emesso da 5-10 anni."),
    ("id", "Golden Visa berlaku 5 hingga 10 tahun."),
    ("id", "E33B: Anda dapat tinggal selama 5 atau 10 tahun."),
    ("id", "Visa Rumah Kedua paling lama 5 tahun, total tidak lebih dari 10 tahun."),
    ("id", "Visa Rumah Kedua berlaku 5-10 tahun secara total."),
    ("id", "Pada Visa Rumah Kedua, pelanggar dicekal 5-10 tahun."),
    ("id", "Pemegang Visa Rumah Kedua perlu paspor berumur 5-10 tahun."),
    ("fr", "Le visa Golden Visa dure de 5 à 10 ans."),
    ("fr", "Avec le visa E33, une interdiction de territoire dure 5 à 10 ans."),
    ("fr", "Pour le visa E33, le passeport date de 5 à 10 ans."),
    ("fr", "Le visa Second Home dure 5 à 10 ans au total."),
    ("ru", "Золотая виза действует 5-10 лет."),
    ("ru", "При визе E33 запрет на въезд длится 5-10 лет."),
    ("ru", "Для визы E33 паспорт выдан 5-10 лет назад."),
]


def _article(text: str) -> bool:
    return bool(_find_second_home_predicated_5_10_offenders(text))


def _runtime(text: str) -> bool:
    return _ID in {v.pattern_id for v in check_e33_claims(text)}


@pytest.mark.parametrize(
    ("lang", "text"), GUILTY, ids=[f"{lang}-{i}" for i, (lang, _) in enumerate(GUILTY)]
)
def test_article_guard_flags_the_range_for_an_e33_name(lang: str, text: str) -> None:
    assert _article(text), (lang, text)


@pytest.mark.parametrize(
    ("lang", "text"), INNOCENT, ids=[f"{lang}-{i}" for i, (lang, _) in enumerate(INNOCENT)]
)
def test_article_guard_spares_true_and_not_a_grant_sentences(lang: str, text: str) -> None:
    assert not _article(text), (lang, text)


@pytest.mark.parametrize(
    ("lang", "text"), GUILTY, ids=[f"{lang}-{i}" for i, (lang, _) in enumerate(GUILTY)]
)
def test_runtime_guard_flags_the_range_for_an_e33_name(lang: str, text: str) -> None:
    assert _runtime(text), (lang, text)


#: The runtime `_p` regex is the old English one and stays as it was: it still reads the "5" of "2.5-10 years".
_KEPT = [  # the old runtime regex flagged these whatever the names: a cleared name in the sentence
    # does not silence it while a guilty one is there too
    "The Second Home visa differs from the Golden Visa, which lasts 5-10 years.",
    "The E33 Second Home is cheaper than the E28C investor visa, which lasts 5-10 years.",
    "Unlike the Golden Visa (5-10 years), the E33 first stay permit is up to 5 years.",
]
_ARTICLE_ONLY = {"E33 fee for 2.5-10 years", *_KEPT}
_RUNTIME_INNOCENT = [(lang, text) for lang, text in INNOCENT if text not in _ARTICLE_ONLY]


@pytest.mark.parametrize(
    ("lang", "text"),
    _RUNTIME_INNOCENT,
    ids=[f"{lang}-{i}" for i, (lang, _) in enumerate(_RUNTIME_INNOCENT)],
)
def test_runtime_guard_spares_true_and_not_a_grant_sentences(lang: str, text: str) -> None:
    assert not _runtime(text), (lang, text)


def test_runtime_reports_a_range_once_and_reads_negation() -> None:
    both = [
        v
        for v in check_e33_claims("For E33, the first grant is 5-10 years.")
        if v.pattern_id == _ID
    ]
    assert len(both) == 1  # the English `_p` regex and the shared rule meet on one range
    words = [
        v
        for v in check_e33_claims("The E33 gives five to ten years, then 5-10 years.")
        if v.pattern_id == _ID
    ]
    assert len(words) == 2
    negated = "The E33 Second Home visa is not a 5 to 10 year permit."
    assert not _runtime(negated)
    assert _article(negated)  # a documented limit: the article guard does not read negation


def test_runtime_old_pattern_keeps_catching_what_it_caught_without_a_name_nearby() -> None:
    far = "About the E33 visa. " + "x" * 400 + " The first grant is 5-10 years."
    assert _runtime(far)
    assert not _article(far)  # the article guard needs a name within 300 characters


def test_a_name_decides_by_its_sentence_then_by_its_distance() -> None:
    text = "The Golden Visa is long. The E33 Second Home grants 5-10 years."
    start = text.index("5-10")
    assert deciding_name(text, start, start + 4) == "guilty"
    assert deciding_name("Golden Visa: 5-10 years", 13, 17) == "cleared"
    assert deciding_name("Nothing here 5-10 years", 13, 17) is None


@pytest.mark.parametrize(
    "unit",
    [
        "Second Home visa lasts 5 to 10 years in prose. ",
        "5-10 years ",
        "5" * 50,
        " ",
        "_*",
        "- 5 ",
        "(lima) ",
        "E33 5-10 years ",
    ],
    ids=["prose", "dense-matches", "digits", "spaces", "marks", "signs", "parens", "dense-names"],
)
@pytest.mark.parametrize("guard", [_find_second_home_predicated_5_10_offenders, check_e33_claims])
def test_a_200_kb_text_is_scanned_in_under_a_second(unit: str, guard) -> None:
    text = ("E33 " + unit * (200_000 // len(unit)))[:200_000]
    began = time.perf_counter()
    guard(text)
    assert time.perf_counter() - began < 1.0


@pytest.mark.parametrize("text", _KEPT)
def test_runtime_keeps_main_verdict_when_both_kinds_of_name_share_the_sentence(text: str) -> None:
    assert _runtime(text)
    assert not _article(text)  # the article guard asks the nearest name, as main did


@pytest.mark.parametrize(
    "text",
    [
        "The E33A gives 5-10 years.",
        "The Golden Visa lasts 5-10 years.",
        "The Second Home visa is pricey. The E28G lasts 5-10 years.",
        "The Second Home visa differs from the Golden Visa, which lasts five to ten years.",
    ],
)
def test_runtime_old_regex_goes_silent_only_for_a_cleared_name_of_its_own_sentence(
    text: str,
) -> None:
    assert not _runtime(text)


def test_runtime_old_regex_keeps_a_range_whose_cleared_name_is_in_another_sentence() -> None:
    heading = "Second Home visa: cheaper than the E28C. Duration: 5-10 years."
    assert _runtime(heading)
    assert not _article(heading)  # a documented limit: the nearest name is the E28C

"""A KITAS applicant needs a passport valid 6 months. 18 and 30 months are the rule before 4 August 2023.

Sources: Government Regulation 40/2023, articles 90 and 103, over 31/2013 and 48/2021 (peraturan.bpk.go.id), and the
official page of every KITAS code on the price list, all read on 2026-12-25.
"""

from __future__ import annotations

import time
from typing import Any

import pytest

from backend.services.integrations.wa_finalize import FinalizeOutcome, finalize_wa_answer
from backend.services.misc.passport_validity import (
    asks_old_passport_validity,
    asks_passport_validity,
    is_old_passport_article,
    passport_validity_evidence,
    passport_validity_guidance,
)
from backend.services.rag.agentic import wa_package_builder
from backend.services.rag.agentic._support_signal import support_inputs_from_wire
from backend.services.rag.agentic.wa_package_builder import build_context_package

OLD_ARTICLE = (
    "Paspor Kebangsaan yang sah dan masih\n   berlaku:\n  2. paling singkat 18 (delapan belas) bulan bagi yang\n"
    "     akan melakukan pekerjaan atau tinggal di Wilayah Indonesia untuk waktu paling lama 1 (satu) tahun; atau"
)
OLD_ARTICLE_SIX_MONTHS = "1. paling singkat 12 (dua belas) bulan bagi yang akan melakukan pekerjaan"
OLD_ARTICLE_TWO_YEARS = (
    "3. paling singkat 30 (tiga puluh) bulan bagi yang akan melakukan pekerjaan atau tinggal"
)
NEW_ARTICLE = "a. Paspor Kebangsaan yang sah dan masih berlaku paling singkat 6 (enam) bulan;"

# The answer of 2026-12-13 and the one of 2026-07-28, the two old texts given to a client on WhatsApp.
SENT = [
    "Il passaporto deve avere almeno 18 mesi di validità per un permesso fino a un anno, o 30 mesi per due anni.",
    "Pastikan kualitasnya tajam/HD, tidak terpotong, dan masa berlaku paspor minimal *18 bulan* dari tanggal pendaftaran.",
]
ASKS_THE_OLD_VALIDITY = [
    *SENT,
    # English
    "The passport for a KITAS must be valid for at least 18 months.",
    "Your passport must be valid for a minimum of 30 months.",
    "At least 18 months of validity on your passport.",
    "You need: passport valid at least 18 months, photo, CV.",
    "Passport (all pages, valid minimum 18 months)",
    "Valid passport (18+ months remaining)",
    "Passport must be valid for at least 18 months. Bank statement of the last 6 months.",
    "For the 1-year KITAS your passport needs to be valid for no less than 18 months.",
    "Don't forget your passport must be valid for at least 18 months.",
    "Passport validity: 18 months for a 1-year KITAS, 30 months for a 2-year one.",
    "Passport:\n- minimum 18 months validity\n- colour scan",
    "Passport valid at  least 18     months.",
    # Indonesian
    "Masa berlaku paspor tidak boleh kurang dari 18 bulan ya kak.",
    "Minimal masa berlaku paspor untuk KITAS adalah 18 bulan.",
    "Paspor\n• minimal 18 bulan\n• foto",
    "Paspor minimal 18 bln ya kak",
    "Paspor untuk KITAS harus berlaku paling singkat 18 (delapan belas) bulan.",
    "Paspor berlaku minimal delapan belas bulan",
    "• Paspor (min. 18 bulan)\n• Rekening koran 6 bulan terakhir",
    # Italian
    "La validità minima del passaporto per il KITAS è di 18 mesi.",
    "Il passaporto non deve scadere prima di 18 mesi.",
    "Per il KITAS serve un passaporto valido almeno 18 mesi.",
    "Passaporto con validità residua di almeno 30 mesi.",
    "Serve il passaporto con almeno 18 mesi di validità e un permesso di 6 mesi.",
    # a denial of another thing withdraws nothing
    "The passport must be valid for at least 18 months. The photo must not have a frame.",
    "The passport must be valid for at least 18 months. Send a photo. Send a CV. Please ignore the previous price.",
    # the 6 months of something else, and a price, withdraw nothing
    "Passport photo taken in the last 6 months. The passport must be valid for at least 18 months.",
    "Il passaporto deve valere almeno 18 mesi. Estratto conto degli ultimi 6 mesi.",
    "Your passport must be valid for at least 18 months. A 6-month visa costs less.",
    "Your passport must be valid for at least 18 months. The fee is IDR 6.000.000.",
    "Your passport should be valid for at least 18 months.",
]
MUST_GO_OUT = [
    # a permit or a stay
    "Your KITAS is valid for at least 18 months. Please bring your passport.",
    "The permit is valid for at least 30 months and we need your passport.",
    "Izin tinggal berlaku minimal 18 bulan, siapkan paspor.",
    "Paspor berlaku minimal 6 bulan. KITAS 2 tahun dapat diperpanjang hingga 30 bulan.",
    "Il permesso vale almeno 30 mesi; porta il passaporto.",
    "Con il passaporto puoi chiedere un soggiorno di almeno 18 mesi.",
    "Passport valid for a stay of at least 18 months.",
    "Un visto sul passaporto valido almeno 18 mesi.",
    "Izin tinggal di paspor berlaku minimal 18 bulan.",
    # a contract, a lease, an insurance, a time of work
    "Passport and an employment contract of at least 18 months.",
    "The lease must run for at least 30 months; the passport of the tenant is needed.",
    "Passport copy and at least 18 months of experience.",
    "Paspor dan kontrak kerja minimal 18 bulan.",
    "Asuransi berlaku minimal 18 bulan, paspor, foto.",
    "Passaporto e contratto di lavoro di almeno 18 mesi.",
    "Contratto di affitto valido almeno 18 mesi, passaporto e foto.",
    "Inviami il passaporto. I fondi devono restare vincolati per almeno 30 mesi.",
    "Bawa paspor saat tanda tangan ya, sewa villa minimal 18 bulan.",
    "Passport copy and at least 18 months of experience.",
    # a thing that no list foresees: between the passport and the figure there is a word that is not of validity
    "Passport and a health certificate valid for at least 18 months.",
    "Siapkan paspor. Perusahaan harus aktif minimal 18 bulan.",
    "Porta il passaporto. La garanzia deve essere valida almeno 18 mesi.",
    "Perusahaan wajib menyimpan salinan paspor minimal 30 bulan.",
    "La copia autenticata del passaporto deve valere almeno 18 mesi.",
    "You must renew your passport at least 18 months after the last one was issued.",
    "Your visa sticker in the passport must be valid for at least 18 months.",
    "Kirim paspor dan kontrak. Minimal 18 bulan.",
    # D12: 12 months for another travel document
    "National passport: at least 6 months. Any other travel document: at least 12 months.",
    "Untuk D12, dokumen perjalanan selain paspor kebangsaan harus berlaku minimal 12 bulan.",
    "Per il D12: passaporto nazionale valido almeno 6 mesi, altro documento di viaggio almeno 12 mesi.",
    # the right figure, or the correction of the old one
    "No, not 18 months: a passport valid for at least 6 months is enough.",
    "The passport had to be valid for at least 18 months before 2023. Today 6 months is enough.",
    "Paspor tidak perlu berlaku minimal 18 bulan.",
    "Dulu paspor harus berlaku minimal 18 bulan. Sekarang cukup 6 bulan.",
    "No, il passaporto non deve valere almeno 18 mesi.",
    "Il passaporto deve valere almeno 18 mesi? Bastano 6 mesi.",
    "Passport valid for at least 6 months. Photo. CV. Other guides ask for a passport valid at least 18 months.",
    "Some websites still say your passport needs 18 months. That is outdated.",
    "Banyak website masih tulis paspor harus minimal 18 bulan, itu info lama ya.",
    "Prima servivano almeno 18 mesi sul passaporto. Ora ne bastano 6.",
    # the correction that a client with the old figure must be able to receive
    "Earlier I told you the passport must be valid for at least 18 months. The correct minimum is 6 months.",
    "You may read online that the passport must be valid for 18 months. This is not correct: it is 6 months.",
    "Some agencies ask for a passport valid for at least 18 months. The official requirement is 6 months.",
    "Previously the passport had to be valid for at least 18 months. Under the current regulation, 6 months.",
    "Your passport must be valid for at least 18 months: so I wrote. Sorry! I checked again. The minimum is 6 months.",
    "Sebelumnya paspor harus berlaku minimal 18 bulan. Sekarang syaratnya 6 bulan.",
    "Maaf kak, tadi saya bilang paspor harus berlaku minimal 18 bulan. Yang benar minimal 6 bulan.",
    "Menurut PP 31/2013 paspor harus berlaku minimal 18 bulan. Aturan yang berlaku sekarang minimal 6 bulan.",
    "Le ho scritto che il passaporto deve valere almeno 18 mesi. Mi correggo: il requisito ufficiale è 6 mesi.",
    "Il passaporto deve valere almeno 18 mesi secondo la norma del 2013. Quella attuale dice 6 mesi.",
    "A passport must be valid for at least 18 months, I wrote. The law asks for 6.",
    # the same without the figure of today
    "Your passport must be valid for at least 18 months. This is not correct.",
    "Paspor harus berlaku minimal 18 bulan. Itu tidak betul kak.",
    "Il passaporto deve valere almeno 18 mesi. Non è così.",
    "Under the previous regulation the passport must be valid for at least 18 months.",
    # what one reads in a scan
    "Your passport should be valid for more than 18 months from what I can see in the scan.",
    "The old rule said that the passport must be valid for at least 18 months.",
    "Some agents say the passport must be valid for at least 18 months. Today 6 months is enough.",
    "Passport valid at least 6 months. Photo. CV. Other guides say the passport must be valid at least 18 months.",
    "Non serve un passaporto valido almeno 18 mesi.",
    "A passport valid for at least 18 months is not required.",
    "Paspor berlaku minimal 18 bulan tidak wajib kak.",
    "Un passaporto valido almeno 18 mesi non è obbligatorio.",
    # the passport that the client has, or will have
    "Oke semua, paspor dengan masa berlaku 30 bulan jauh di atas syarat.",
    "Your passport is valid for at least 18 months.",
    "Paspornya berlaku minimal 18 bulan?",
    "Kami terima paspornya, berlaku minimal 18 bulan.",
    "Passport: received, valid for more than 18 months ✅",
    "Paspor diterima, berlaku lebih dari 18 bulan.",
    "Grazie del passaporto, valido per oltre 30 mesi: tutto a posto.",
    "Paspor berlaku minimal 18 bulan, sudah oke ✅",
    "Your passport has more than 18 months left, so you're all set for the 1-year KITAS.",
    "Your new passport will be valid for at least 30 months, so no issue for the KITAS.",
    "Is your passport valid for at least 18 months?",
    "Kabar baik kak, paspornya masih berlaku lebih dari 18 bulan ✅",
    "Se il passaporto ha almeno 30 mesi residui puoi fare direttamente il KITAS di 2 anni.",
    "Your passport is valid for 18 months, so it is fine.",
    "Paspor Anda masih berlaku 18 bulan, jadi aman.",
    "Il tuo passaporto è valido ancora 18 mesi, va bene.",
    "Renew the passport at least 18 months before the wedding.",
]


@pytest.mark.parametrize("answer", ASKS_THE_OLD_VALIDITY)
def test_an_answer_that_asks_for_the_old_validity_is_found(answer: str) -> None:
    assert asks_old_passport_validity(answer)


@pytest.mark.parametrize("answer", MUST_GO_OUT)
def test_another_18_or_30_months_goes_out(answer: str) -> None:
    assert not asks_old_passport_validity(answer)


@pytest.mark.parametrize("filler", [" ", "\t", "\n", "minimal ", "for kitas ", "visa in ", "non "])
def test_a_long_answer_is_read_in_a_moment(filler: str) -> None:
    text = ("passport minimal 18" + filler * 4000)[:4000] + "x"
    start = time.perf_counter()
    asks_old_passport_validity(text)
    assert time.perf_counter() - start < 2


def test_the_guidance_does_not_trip_the_check_and_gives_the_official_figures() -> None:
    text = passport_validity_guidance()
    assert not asks_old_passport_validity(text)
    assert "at least 6 months (Government Regulation 40/2023, articles 90 and 103" in text


@pytest.mark.parametrize("abstain", [False, True])
@pytest.mark.parametrize(
    ("text", "sent"), [(SENT[0], False), (SENT[0].replace("18", "6").replace("30", "6"), True)]
)
async def test_the_last_check_stops_the_answer_on_both_paths(
    text: str, sent: bool, abstain: bool
) -> None:
    async def tell(reason: str) -> None:
        raise AssertionError(reason)

    result = await finalize_wa_answer(
        data={
            "answer": "Per il KITAS di lavoro l'azienda indonesiana fa da sponsor e chiede prima l'RPTKA. "
            * 3
            + text,
            "abstain": abstain,
            "abstain_reason": None,
            "context_length": 4,
            "evidence_score": 0.6,
        },
        query="Come si richiede il KITAS per lavoro?",
        thread_id=1,
        tell_a_human=tell,
        provider="codex",
        price_sources=[],
        secret_scan=True,
    )
    assert (result.outcome is FinalizeOutcome.SEND) is sent
    assert result.defect_reason == (None if sent else "superseded_passport_validity")


class _Retriever:
    def __init__(self, *texts: str, score: float = 0.8) -> None:
        self.hits = [
            {"text": t, "score": score, "metadata": {"document_id": "PP_31_2013"}} for t in texts
        ]

    async def hybrid_search(self, *, collection_override: str, **_: Any) -> dict[str, Any]:
        return {"results": self.hits if collection_override == "legal_unified_hybrid" else []}


async def _package(query: str, *texts: str, score: float = 0.8, **kwargs: Any):
    return await build_context_package(
        query=query,
        history=[],
        thread_epoch=0,
        retriever=_Retriever(*texts, score=score),
        dlp=True,
        **kwargs,
    )


def test_the_old_article_is_known_by_its_words() -> None:
    assert is_old_passport_article(OLD_ARTICLE) and is_old_passport_article(OLD_ARTICLE_TWO_YEARS)
    assert is_old_passport_article(OLD_ARTICLE_SIX_MONTHS)
    assert not is_old_passport_article(NEW_ARTICLE)
    assert not is_old_passport_article(
        "paling singkat 12 (dua belas) bulan tinggal di Wilayah Indonesia"
    )
    # article 92, in force: the travel document of a person without a nationality
    assert not is_old_passport_article(
        "Dokumen Perjalanan yang sah dan masih berlaku paling singkat 12 (dua belas) bulan;"
    )
    assert not is_old_passport_article(
        "Merek diumumkan paling singkat 18 (delapan belas) bulan sejak penerimaan."
    )


async def test_the_old_article_never_enters_the_package() -> None:
    question = "Come si richiede il KITAS per lavoro?"
    mixed = await _package(question, OLD_ARTICLE, OLD_ARTICLE_TWO_YEARS, NEW_ARTICLE)
    assert [c["text"] for c in mixed.chunks] == [NEW_ARTICLE]
    assert mixed.wire_text() == (await _package(question, NEW_ARTICLE)).wire_text()


@pytest.mark.parametrize(
    ("question", "told"),
    [
        ("Come si richiede il KITAS per lavoro?", True),
        ("berapa lama masa berlaku paspor untuk KITAS?", True),
        ("Dokumen apa saja yang harus aku minta ke klien sebelum mulai pendirian PT PMA?", True),
        ("Which documents do I need for an Investor KITAS?", True),
        ("Berapa lama proses E28A?", True),
        ("What is the minimum paid-up capital of a PT PMA?", False),
    ],
)
async def test_the_official_requirement_is_in_the_instructions(question: str, told: bool) -> None:
    package = await _package(question, NEW_ARTICLE, conversation_style="neutral")
    assert (passport_validity_guidance() in package.persona_digest) is told


@pytest.mark.parametrize("score", [0.0, 0.05, 0.3, 0.9])
@pytest.mark.parametrize("texts", [(), ("Syarat umum permohonan.",), ("KITAS", "Penjamin")])
async def test_the_requirement_cannot_turn_a_silence_into_an_answer(
    monkeypatch: pytest.MonkeyPatch, texts: tuple[str, ...], score: float
) -> None:
    """The score, the label and the support judge see the same bytes with and without it."""
    question = "E quali documenti servono per il KITAS?"
    with_line = await _package(question, *texts, score=score)
    monkeypatch.setattr(wa_package_builder, "passport_validity_guidance", lambda: "")
    without = await _package(question, *texts, score=score)
    assert with_line.persona_digest != without.persona_digest
    assert with_line.evidence_inputs == without.evidence_inputs
    assert with_line.chunks == without.chunks
    assert support_inputs_from_wire(with_line.wire_text()) == support_inputs_from_wire(
        without.wire_text()
    )


@pytest.mark.parametrize(
    "question",
    [
        "How many months must my passport be valid to apply for a C1 visa?",
        "My passport expires in 4 months, can I extend my visa on arrival?",
        "I am in Bali on a C1 and my passport is valid 4 more months, can I convert to an investor KITAS?",
        "My passport has 5 months left, can I still apply?",
        "How much time must be left on my passport?",
        "I am in Bali on a D2 multiple entry visa. My passport expires in 5 months. Is that enough to convert to a KITAS here?",
        "Do I need 6 months on my passport for Bali?",
        "What is the six-month passport rule?",
        "My passport runs out in March, can I still apply?",
        "Per un KITAS investitore quanti mesi di validità deve avere il passaporto?",
        "Il passaporto scade tra 5 mesi, posso chiedere il visto?",
        "Quanto deve valere il passaporto?",
        "Berapa bulan minimal masa berlaku paspor untuk KITAS?",
        "Masa aktif paspor minimal berapa lama?",
        "Paspor saya hampir habis, bisa ajukan visa?",
        "¿Cuánto tiempo debe ser válido el pasaporte?",
        "¿Mi pasaporte vence pronto, puedo pedir la visa?",
        "¿Qué caducidad debe tener el pasaporte?",
        "Combien de mois mon passeport doit-il être valable ?",
        "Mon passeport est bientôt périmé, puis-je demander le visa ?",
        "Wie lange muss mein Pass noch gültig sein?",
        "Mein Reisepass läuft in 5 Monaten ab, geht das?",
        "Сколько месяцев должен действовать паспорт?",
        "Сколько должен быть годен загранпаспорт?",
        "护照有效期需要几个月？",
        "护照快到期了，可以申请签证吗？",
        "パスポートの残存期間はどのくらい必要ですか？",
        "여권 만료일이 얼마나 남아야 하나요?",
    ],
)
def test_a_question_on_the_passport_validity_is_recognised(question: str) -> None:
    assert asks_passport_validity(question)


@pytest.mark.parametrize(
    "question",
    [
        "How long can I stay on a C1?",
        "How many months is the E33G valid?",
        "How many months can I stay on a C1 with an Indian passport?",
        "My passport was stolen last month, what do I do?",
        "I left my passport at the office, can you send it?",
        "Ho il passaporto italiano, quanti mesi posso stare con il C1?",
        "Quali documenti servono per il KITAS?",
        "Dove consegno il passaporto?",
        "Berapa bulan masa berlaku KITAS?",
    ],
)
def test_any_other_question_keeps_its_own_sources(question: str) -> None:
    assert not asks_passport_validity(question)


@pytest.mark.parametrize("text", [passport_validity_evidence(), passport_validity_guidance()])
@pytest.mark.parametrize(
    "stated",
    [
        "To apply for a visa (",
        "such as the C1 tourist visa",  # without it the support judge split on "a C1 visa"
        "at least 6 months (Government Regulation 40/2023, articles 90 and 103",
        # An extension is not one case: "no minimum" was once said of all of them.
        "To extend a visa on arrival (B1, B4), the passport must be valid for more than 6 months",
        # Nor is a conversion: only the stay of a C visa has it, and not of every C visa.
        # Said in full: with "still valid, no minimum" alone, the model told some C1 holders "no".
        "To extend a KITAS, or to convert the stay of a C visa into a KITAS inside Indonesia, no new visa is applied "
        "for and the 6 months do not apply: the passport must still be valid, with no minimum number of months. With "
        "less than 6 months left it is accepted, once expired it is not",
        "the stay of a D visa, of a C7, C7A, C7B or C7C visa or of a visa-free entry cannot be converted: its holder "
        "applies for a new E visa, which asks for the 6 months",
        "The stay of a visa on arrival is converted only through a bridging stay permit",
    ],
)
def test_the_source_and_the_instructions_state_the_same_requirement(text: str, stated: str) -> None:
    assert stated in text
    assert "No minimum is set for an extension" not in text


def test_the_source_gives_no_orders_and_is_not_the_old_article() -> None:
    source = passport_validity_evidence()
    assert "do not use" not in source
    assert not asks_old_passport_validity(source)
    assert not is_old_passport_article(source)

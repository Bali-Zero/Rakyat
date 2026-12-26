"""An Italian question on requirements is answered in Italian, whatever the browser says.

On 2026-12-25 the live chat answered the first question below in English.
"""

from __future__ import annotations

import pytest

from backend.app.routers.visa_oracle import _detect_language


@pytest.mark.parametrize(
    "text",
    [
        "Per un KITAS investitore quanti mesi di validità deve avere il passaporto?",
        "Quali requisiti servono per il C1?",
        "Il passaporto serve sei mesi prima?",
    ],
)
def test_italian_is_detected(text: str) -> None:
    assert _detect_language(text) == "it"


@pytest.mark.parametrize(
    "word",
    "quali quanti mesi servono requisiti passaporto validità".split(),
)
def test_each_new_word_counts(word: str) -> None:
    assert _detect_language(f"il {word} KITAS") == "it"
    assert _detect_language(f"{word} KITAS") == "en"  # one word alone decides nothing


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("How many months must my passport be valid to apply for a C1 visa?", "en"),
        ("¿ cuánto tiempo y que meses necesito para el pasaporte ?", "es"),
        ("saya mau paspor untuk visa", "id"),
        # Portuguese is not a language of the chat: English, never Italian.
        ("Quanto tempo o passaporte deve ser válido?", "en"),
        ("Devo pedir o visto antes de viajar?", "en"),
        ("Combien de mois mon passeport avec cette demande ?", "fr"),
    ],
)
def test_other_languages_are_unchanged(text: str, expected: str) -> None:
    assert _detect_language(text) == expected

"""be-visa-49: Japanese that opens with a kanji is answered in Japanese.

The first-script scan returned "zh" on the first CJK ideograph, so a Japanese
message starting with a kanji (most do) got a Chinese answer: the message
language wins over the browser locale in the chat handler.
"""

from __future__ import annotations

import pytest

from backend.app.routers.visa_oracle import _detect_language


@pytest.mark.parametrize(
    "text",
    [
        "日本からバリに行きます。ビザは必要ですか？",
        "観光ビザの延長はできますか",
        "私はKITASが欲しいです",
        "ビザについて教えてください",
    ],
)
def test_japanese_is_detected_even_when_it_opens_with_kanji(text: str) -> None:
    assert _detect_language(text) == "ja"


@pytest.mark.parametrize(
    "text",
    [
        "我想去巴厘岛旅游，需要签证吗？",
        "旅游签证可以延期吗",
        # The middle dot and the long mark sit in the katakana block but are
        # used in Chinese too: they are not kana letters.
        "我叫约翰・史密斯，需要签证吗",
        "我想办卡ー请问签证要多久",
    ],
)
def test_chinese_without_kana_stays_chinese(text: str) -> None:
    assert _detect_language(text) == "zh"


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Мне нужна виза", "ru"), ("비자가 필요합니까", "ko"), ("I need a visa", "en")],
)
def test_other_scripts_are_unchanged(text: str, expected: str) -> None:
    assert _detect_language(text) == expected

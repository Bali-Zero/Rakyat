"""D7: the served restrictions stop granting the pay that the decree does not give.

The official sheet of D7 says the holder may receive pay or facilities; the rights of D7 in the decree
(Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025, annex, pages 32-33)
give none, and its ban 4 (page 33) is the employment relationship. The route serves that ban in the
place of the sheet sentence, and nothing else changes for any code.
"""

from __future__ import annotations

import pytest

from backend.app.routers import knowledge_visa
from backend.tests.app.routers.test_knowledge_visa_official_lists_k1 import (
    _STORED,
    _row,
    _served,
    _split,
)

SHEET = (
    "Orang Asing dengan izin tinggal dari Visa D7 diperkenankan menerima imbalan atau fasilitas atas "
    "atas aktivitasnya. Namun dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi "
    "di Indonesia"
)
BAN = "Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia"
PAY = ("imbalan", "upah", "fasilitas", "diperkenankan", "payment", "may receive")


def test_the_d7_sheet_still_says_the_sentence_that_is_replaced():
    """The day the official sheet changes it, this fails and the new text is read against the decree."""
    assert SHEET in knowledge_visa._restriction_texts(_row("D7")["law_card"])


def test_d7_serves_the_ban_of_the_decree_in_the_place_of_the_pay():
    head, tail = _split(_served(_row("D7"))["restrictions"])
    assert head[0] == BAN
    assert head.count(BAN) == 1
    assert not any(w in s.casefold() for s in head + tail for w in PAY), head
    assert head[1:] == list(knowledge_visa._DECREE_RESTRICTIONS["D7"])
    assert tail == ["Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggalnya"]


def test_nothing_says_the_pay_is_banned():
    """The decree neither grants nor bans the pay of D7: the row only stops granting it."""
    out = " ".join(_served(_row("D7"))["restrictions"]).casefold()
    assert "dilarang menerima" not in out and "must not receive" not in out


@pytest.mark.parametrize("code", sorted(_STORED))
def test_every_other_code_is_served_as_before(code, monkeypatch):
    now = _served(_row(code))
    monkeypatch.setattr(knowledge_visa, "_SHEET_WIDER_THAN_DECREE", {})
    before = _served(_row(code))
    if code != "D7":
        assert now == before, code
        return
    assert {k for k in now if now[k] != before[k]} == {"restrictions"}
    assert before["restrictions"][0] == SHEET
    assert now["restrictions"] == [BAN, *before["restrictions"][1:]]


def test_the_same_sentence_under_another_code_is_served_as_written():
    """Keyed on the code: the decree gives the pay to other codes (C7, C7A, C7B, C7C, C8...)."""
    card = dict(_row("C7A")["law_card"])
    card["prohibited_or_conditions_verbatim"] = [SHEET]
    out = _served(_row("C7A", law_card=card))["restrictions"]
    assert out[0] == SHEET


def test_only_d7_has_a_sentence_wider_than_the_decree():
    assert set(knowledge_visa._SHEET_WIDER_THAN_DECREE) == {"D7"}
    assert knowledge_visa._SHEET_WIDER_THAN_DECREE["D7"] == {knowledge_visa._norm(SHEET): BAN}

"""A word in bold or in curly quotes is the same word for the evidence score.

WhatsApp sends "*KITAS*" for bold and a phone writes curly quotes. With the signs still on the word the score did not find
it in the source, and the assistant abstained with the right row in front of it (0.08 against a gate of 0.15).
"""

from __future__ import annotations

import pytest

from backend.services.rag.agentic.reasoning_utils import _EDGE_SIGNS, calculate_evidence_score

GATE = 0.15
PRICE = "Investor KITAS 2 Years (Offshore): 17.000.000 IDR. Investor KITAS valid 2 years for shareholders of a PT PMA."
KBLI = "KBLI 56101: business classification code for restaurants."
SIGNS = ["“”", "„“", "‘’", "«»", "……", "––", "——", "**", "__", "~~", "``"]


def _score(question, text=PRICE):
    return calculate_evidence_score([{"score": 0.72}], [text], question)


@pytest.mark.parametrize("signs", SIGNS)
@pytest.mark.parametrize(
    ("question", "text"),
    [
        ("harga {}KITAS{} berapa?", PRICE),
        ("biaya {}investor KITAS{}", PRICE),
        ("syarat {}PMA{}", PRICE),
        ("{}what{} is a kitas", PRICE),
        ("apa itu {}KITAS{}", KBLI),
        ("how much is {}skydiving{}", PRICE),
        ("{}tax{}", "Annual tax report for companies"),
        ("{}KITAS{} restaurants code", KBLI),
    ],
)
def test_a_sign_at_the_edge_counts_like_a_straight_quote(signs, question, text):
    assert _score(question.format(*signs), text) == _score(question.format('"', '"'), text)


@pytest.mark.parametrize("signs", SIGNS)
def test_the_right_row_passes_the_gate_and_another_subject_does_not(signs):
    assert _score("harga {}KITAS{}".format(*signs)) > GATE
    assert _score("harga {}skydiving{}".format(*signs)) < GATE
    assert _score("apa itu {}KITAS{}".format(*signs), KBLI) < GATE


@pytest.mark.parametrize("sign", ["–", "*", "_", "’"])
def test_a_sign_inside_a_word_stays(sign):
    assert _score(f"harga kit{sign}as") < GATE
    assert _score(f"harga kit{sign}as", PRICE + f" kit{sign}as") > GATE


def test_the_list_holds_signs_only():
    """A letter, a digit or a sign with a meaning of its own (a price, a code) would change the word."""
    assert not [c for c in _EDGE_SIGNS if c.isalnum() or c.isspace() or c in "$€%+-/&#@<>="]

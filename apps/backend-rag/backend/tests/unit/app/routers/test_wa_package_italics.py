"""A question written in WhatsApp italics is read like the plain one.

"_" is a letter for a regular expression. "_how much is the D12_" was not a price question, "_D12_" found no price row, and
a passport number between two "_" was not redacted. The marks are removed where the text enters, for all the readers.
"""

from __future__ import annotations

import pytest

from backend.app.routers.wa_package import WaPackageBuildRequest
from backend.services.rag.agentic import wa_package_builder as builder


def _request(text: str) -> WaPackageBuildRequest:
    return WaPackageBuildRequest(
        query=text, history=[{"role": "user", "content": text}], thread_epoch=0
    )


def _package(text: str) -> builder.ContextPackage:
    request = _request(text)
    return builder.seal_evidence(
        builder.PublicEvidence(builder.QueryDomain.GENERAL, [], False),
        user_query=request.query,
        history=[m.model_dump() for m in request.history],
        thread_epoch=0,
        dlp=True,
        conversation_style=None,
    )


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("_how much is the D12_", "how much is the D12"),
        ("how much is the _D12_?", "how much is the D12?"),
        ("_PT_ _PMA_ berapa", "PT PMA berapa"),
        ("*_KITAS_* and _*KITAP*_", "*KITAS* and *KITAP*"),
        ("(_KITAS_), “_KITAP_”", "(KITAS), “KITAP”"),
        ("first _line_\n_second_ line", "first line\nsecond line"),
        ("_x_", "x"),
    ],
)
def test_the_marks_of_italics_are_removed(written, read):
    request = _request(written)
    assert (request.query, request.history[0].content) == (read, read)


@pytest.mark.parametrize(
    "text",
    [
        "how much is the D12?",
        "*bold* ~old~ `code`",
        "scan_of_the_passport.pdf",
        "a _b",
        "_ KITAS _",
        "_KITAS _",
        "_ KITAS_",
        "_first_name",
        "_someone_@example.com",
        "____",
        "_",
        "_one\ntwo_",
        "https://example.com/_next_/page",
        "my_name_@example.com",
        "x_1_ and 5_000_000",
    ],
)
def test_any_other_underscore_stays(text):
    request = _request(text)
    assert (request.query, request.history[0].content) == (text, text)


@pytest.mark.parametrize(
    "question", ["how much is the {}", "_how much is the {}_", "how much is the _{}_"]
)
@pytest.mark.parametrize("subject", ["D12", "E33G", "KITAS investor"])
def test_an_italic_question_gets_the_same_package(question, subject):
    package, plain = _package(question.format(subject)), _package(f"how much is the {subject}")
    assert [c["text"] for c in package.chunks if c["collection"] == "pricing"]
    assert package.package_hash == plain.package_hash


@pytest.mark.parametrize("number", ["X1234567", "01.234.567.8-901.000", "4111 1111 1111 1111"])
def test_a_number_in_italics_is_redacted(number):
    package = _package(f"my passport or card is _{number}_ please")
    assert package.history and number not in str(package.history)

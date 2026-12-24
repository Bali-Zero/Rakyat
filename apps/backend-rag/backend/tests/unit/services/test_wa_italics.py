"""A message written in WhatsApp italics is read like the plain one, by every reader of the turn.

"_" is a letter for a regular expression. "_how much is the D12_" was not a price question, "_D12_" found no price row, and
a passport number between two "_" was not redacted. The marks go away once, where the leg has just read the thread: when
only the package builder removed them, it refused "_ciao_" as a greeting that the leg had not seen, and nobody answered.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from backend.services.integrations import wa_codex_leg
from backend.services.integrations.wa_inbox_bot import BoundThreadContext
from backend.services.integrations.wa_italics import read_plain, without_italics
from backend.services.rag.agentic import wa_package_builder as builder
from backend.tests.unit.services.test_wa_codex_leg import _run, _wire_stubs


def _bound(text: str) -> BoundThreadContext:
    return BoundThreadContext(
        inbound_message_id=830,
        query=text,
        history=[{"role": "user", "content": text}, {"role": "assistant", "content": text}],
        media_type="text",
    )


def _package(text: str) -> builder.ContextPackage:
    bound = read_plain(_bound(text))
    return builder.seal_evidence(
        builder.PublicEvidence(builder.QueryDomain.GENERAL, [], False),
        user_query=bound.query,
        history=bound.history,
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
        ("_KITAS_/_KITAP_._VOA_", "KITAS/KITAP.VOA"),
        ("first _line_\n_second_ line", "first line\nsecond line"),
        ("_the file scan_1 is here_", "the file scan_1 is here"),
        ("_write to me@example.com_", "write to me@example.com"),
        ("https://example.com/_next_/page _here_", "https://example.com/_next_/page here"),
        ("_x_", "x"),
    ],
)
def test_the_marks_of_italics_are_removed(written, read):
    assert without_italics(written) == read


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
        "____",
        "_",
        "",
        "_one\ntwo_",
        "https://example.com/_next_/page",
        "my_name_@example.com",
        "_someone_@example.com",
        "me@example.com/_a_",
        "x_1_ and 5_000_000",
    ],
)
def test_any_other_underscore_stays(text):
    assert without_italics(text) == text


def test_every_turn_is_read_plain_and_nothing_else_changes():
    bound, plain = read_plain(_bound("_KITAS_")), _bound("KITAS")
    assert bound == plain


@pytest.mark.asyncio
@pytest.mark.parametrize("form", ["{}", "_{}_"])
@pytest.mark.parametrize(
    ("query", "served_by"),
    [
        ("ciao", "scripted_greeting"),
        ("Grazie mille! 🙏", "scripted_greeting"),
        ("voglio parlare con una persona", "scripted_human_handoff"),
        ("I want to talk to a human", "scripted_human_handoff"),
        ("who are you", "scripted_identity"),
    ],
)
async def test_a_scripted_turn_in_italics_is_answered(monkeypatch, form, query, served_by):
    stubs = _wire_stubs(monkeypatch, query=form.format(query))
    notify = AsyncMock(return_value=True)
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", notify)

    result = await _run()

    assert result.text and result.served_by == served_by
    assert notify.await_count == (served_by == "scripted_human_handoff")
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_package_is_asked_with_the_plain_text(monkeypatch):
    stubs = _wire_stubs(
        monkeypatch,
        query="_how much is the D12_",
        history=[{"role": "user", "content": "about the _D12_"}],
        media_type="text",
    )
    await _run()
    sent = stubs.rag_client.post.await_args.kwargs["json"]
    assert sent["query"] == "how much is the D12"
    assert sent["history"] == [{"role": "user", "content": "about the D12"}]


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

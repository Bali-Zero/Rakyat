"""A message written in WhatsApp italics is read like the plain one, by every reader of the turn, and redacted like both.

"_" is a letter for a regular expression. "_how much is the D12_" was not a price question, "_D12_" found no price row, and
a passport number between two "_" was not redacted. Every reader takes the marks away with one function: when only the
package builder did, it refused "_ciao_" as a greeting that the leg had not seen, and nobody answered. The redaction reads
the text as written and then without the marks, so nothing that it covered before is left uncovered.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from unittest.mock import AsyncMock

import pytest

from backend.services.integrations import wa_codex_leg
from backend.services.integrations.wa_finalize import finalize_wa_answer
from backend.services.rag.agentic import wa_dlp, wa_tool_planner
from backend.services.rag.agentic import wa_package_builder as builder
from backend.services.rag.agentic.query_planner import QueryPlanner
from backend.services.rag.agentic.wa_italics import plain_turns, redact_twice, without_italics
from backend.tests.unit.services.test_wa_codex_leg import ScriptedConn, _run, _wire_stubs


def _package(text: str) -> builder.ContextPackage:
    return builder.seal_evidence(
        builder.PublicEvidence(builder.QueryDomain.GENERAL, [], False),
        user_query=text,
        history=[{"role": "user", "content": text}, {"role": "assistant", "content": text}],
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
        "http://example.com/_next_/page",
        "my_name_@example.com",
        "_someone_@example.com",
        "me@example.com/_a_",
        "x_1_ and 5_000_000",
    ],
)
def test_any_other_underscore_stays(text):
    assert without_italics(text) == text


def test_every_turn_is_read_plain_and_nothing_else_changes():
    turn = {"role": "assistant", "content": "the _KITAS_", "n": 1}
    assert plain_turns([turn, {"role": "user"}]) == [
        {**turn, "content": "the KITAS"},
        {"role": "user", "content": ""},
    ]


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
async def test_the_package_is_asked_with_the_text_as_written(monkeypatch):
    """The redaction of the builder needs it: "_Rp_" and "Rp" before a card number are not the same to it."""
    history = [{"role": "user", "content": "about the _D12_"}]
    stubs = _wire_stubs(
        monkeypatch, query="_how much is the D12_", history=history, media_type="text"
    )
    await _run()
    sent = stubs.rag_client.post.await_args.kwargs["json"]
    assert (sent["query"], sent["history"]) == ("_how much is the D12_", history)


@pytest.mark.asyncio
@pytest.mark.parametrize("form", ["{}", "_{}_"])
@pytest.mark.parametrize(
    ("query", "reason"),
    [
        ("ciao", "greeting_domain"),
        ("voglio parlare con una persona", "human_handoff_domain"),
        ("who are you", "identity_domain"),
    ],
)
async def test_the_builder_sees_the_same_scripted_turns_as_the_leg(form, query, reason):
    with pytest.raises(builder.PackageUnbuildable, match=reason):
        await builder.build_context_package(
            query=form.format(query), history=[], thread_epoch=0, retriever=None, dlp=True
        )


@pytest.mark.parametrize(
    "question", ["how much is the {}", "_how much is the {}_", "how much is the _{}_"]
)
@pytest.mark.parametrize("subject", ["D12", "E33G", "KITAS investor"])
def test_an_italic_question_gets_the_same_package_without_the_echo(question, subject):
    asked, plain = question.format(subject), f"how much is the {subject}"
    package, expected = (json.loads(_package(text).wire_text()) for text in (asked, plain))
    assert [c["text"] for c in package["chunks"] if c["collection"] == "pricing"]
    echo = package["pricing_block"].pop("search_query")
    assert echo == ("" if "_" in asked else plain)
    assert expected["pricing_block"].pop("search_query") == plain
    assert package == expected


PERSONAL = [
    "X1234567",
    "3171234567890123",
    "3171 2345 6789 0123",
    "01.234.567.8-901.000",
    "4111 1111 1111 1111",
    "+62 812 3456 7890",
    "081234567890",
    "someone@example.com",
]


@pytest.mark.parametrize("number", PERSONAL)
def test_a_number_in_italics_is_redacted(number):
    wire = _package(f"my passport or card is _{number}_ please").wire_text()
    assert number not in wire


@pytest.mark.parametrize("number", PERSONAL)
@pytest.mark.parametrize(
    "form",
    [
        "_Rp_ {}",
        "_harga_ Rp {}",
        "_{}_ {}",
        "_+62 812 3456 7890_ {}",
        "_passport_ {}",
        "_NIK {}",
        "{} _ok_",
        "_Rp {}_",
    ],
)
def test_nothing_that_was_redacted_as_written_is_left_uncovered(form, number):
    text = f"how much is the D12, {form.replace('{}', number)}"
    before = wa_dlp.redact_package_fields([{"role": "user", "content": text}], [])
    package = _package(text)
    for value in before.reversal_map.values():
        assert value in text and value.strip("_") not in package.wire_text()
    left = Counter(re.sub(r"\[PII-[A-Z_]+-\d+\]", "", before.history[0]["content"]))
    assert Counter(re.sub(r"\[PII-[A-Z_]+-\d+\]", "", package.history[-1]["content"])) <= left


def _digits(text: str) -> str:
    return re.sub(r"[\s_.\-+()/]", "", text)


@pytest.mark.parametrize("currency", ["_Rp_", "_IDR_"])
@pytest.mark.parametrize(
    "question",
    [
        "quanto _chiedete_ per KITAS",
        "_quanto chiedete_ per KITAS",
        "quanto chiedete per _KITAS_",
        "_quanto_ mi chiedete per una PT PMA",
        "how much is the _D12_",
        "_berapa harga KITAS_",
    ],
)
def test_no_text_made_from_the_question_shows_a_covered_number(question, currency):
    """The price search cuts the clean question, and a card number is covered after "_Rp_", not after "Rp"."""
    package = _package(f"{question}, {currency} 4532 7916 8402 6751")
    assert "4532791684026751" not in _digits(package.wire_text())
    assert package.pricing_block["results"]
    assert package.pricing_block["search_query"] == ""


@pytest.mark.parametrize(
    ("question", "number"),
    [
        (
            "quanto chiede Bali Zero per il visa _come_ capitale, costo 1234509876"
            + " Bali Zero" * 5
            + " rekening",
            "1234509876",
        ),
        (
            "quanto chiede Bali Zero per il visa _di_ capitale, costo passport"
            + " Bali Zero" * 3
            + " no7654321",
            "no7654321",
        ),
    ],
)
def test_the_echo_shows_nothing_that_only_the_cut_of_the_search_covered(question, number):
    """The search takes "Bali Zero" away, so a number comes near the word that makes the redaction cover it."""
    package = _package(question)
    assert package.pricing_block["search_query"] == ""
    assert package.wire_text().count(number) == sum(
        t["content"].count(number) for t in package.history
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("subject", ["D12", "_D12_"])
async def test_an_answer_may_repeat_an_amount_of_the_client(monkeypatch, subject):
    """The check of the prices reads the echo of the question; with italics the echo is empty, and it reads the question."""
    query = f"how much is the {subject}, is 9.000.000 IDR right?"
    package = _package(query)
    rows = next(iter(package.pricing_block["results"].values()))
    price = next(iter(rows.values()))["price"]
    answer = f"No, not 9.000.000 IDR: the D12 is {price}."
    build = {
        "package_wire": package.wire_text(),
        "package_hash": package.package_hash,
        "unbuildable": None,
    }
    stubs = _wire_stubs(monkeypatch, query=query, media_type="text", build=build, consume=answer)
    monkeypatch.setattr(wa_codex_leg, "finalize_wa_answer", finalize_wa_answer)
    conn = ScriptedConn(fetchrow_results=[{"human_handling": False, "handling_version": 3}])
    assert (await _run(conn=conn)).text == answer
    assert stubs.rag_client.post.await_args.kwargs["json"]["query"] == query


@pytest.mark.asyncio
@pytest.mark.parametrize("product", ["la PT PMA", "_la PT PMA_"])
async def test_an_amount_that_the_search_cuts_off_is_no_price(monkeypatch, product):
    """The search keeps "PT PMA?" of this question: the amount of somebody else is not a source of our price."""
    query = f"Il mio agente dice Rp 9.999.000. Quanto chiede Bali Zero per {product}?"
    package = _package(query)
    assert package.pricing_block["results"]
    build = {
        "package_wire": package.wire_text(),
        "package_hash": package.package_hash,
        "unbuildable": None,
    }
    answer = "La PT PMA costa Rp 9.999.000."
    _wire_stubs(monkeypatch, query=query, media_type="text", build=build, consume=answer)
    monkeypatch.setattr(wa_codex_leg, "finalize_wa_answer", finalize_wa_answer)
    conn = ScriptedConn(fetchrow_results=[{"human_handling": False, "handling_version": 3}])
    result = await _run(conn=conn)
    assert result.text is None
    assert result.reason.startswith("finalize:")


def test_a_turn_without_italics_is_read_once():
    """A second reading would take the name of a placeholder for a word of the client, and cover the amount after it."""
    plain = "B7654321 rp1500000 sudah saya bayar, berapa sisanya?"
    result = redact_twice(
        [{"role": "user", "content": "_ok_"}, {"role": "user", "content": plain}], []
    )
    once = wa_dlp.redact_package_fields([{"role": "user", "content": plain}], [])
    assert result.history[-1]["content"] == once.history[0]["content"]
    assert "rp1500000" in once.history[0]["content"]


def test_two_values_never_share_a_placeholder():
    text = "_Rp_ 4111 1111 1111 1111 and _5500 0000 0000 0004_"
    result = redact_twice([{"role": "user", "content": text}], [], text)
    assert set(result.reversal_map.values()) == {"4111 1111 1111 1111", "5500 0000 0000 0004"}
    assert wa_dlp.restore_text(
        result.history[0]["content"], result.reversal_map
    ) == without_italics(text)
    assert result.search_query == result.history[0]["content"]


def test_the_count_of_the_redaction_is_logged_without_a_value(caplog):
    caplog.set_level("INFO")
    for text in ("X1234567 and 4111 1111 1111 1111", "_X1234567_ and _4111 1111 1111 1111_"):
        redact_twice([{"role": "user", "content": text}], [])
    plain, italic = [r.getMessage() for r in caplog.records if "wa_dlp: redacted" in r.getMessage()]
    assert plain == italic
    assert "4111" not in italic and "X1234567" not in italic


def test_without_italics_it_is_the_redaction_of_today():
    history = [
        {"role": "user", "content": "my_file X1234567"},
        {"role": "assistant", "content": "081234567890"},
    ]
    chunks = [{"text": "call _me_ at someone@example.com", "score": 1}]
    assert redact_twice(history, chunks, "X1234567") == wa_dlp.redact_package_fields(
        history, chunks, "X1234567"
    )
    marked = redact_twice([*history, {"role": "user", "content": "_ok_"}], chunks, "X1234567")
    assert marked.chunks == wa_dlp.redact_package_fields([], chunks).chunks


def test_the_planner_gets_no_turn_with_personal_data(monkeypatch):
    """It leaves the turn alone when the redaction finds something, in either form of the text."""
    monkeypatch.setenv("WA_MODEL_TOOLS_ENABLED", "true")
    history = [
        {"role": "user", "content": "I want to open a PT PMA company"},
        {"role": "assistant", "content": "A PT PMA needs a NIB."},
    ]
    query = "what documents does my spouse need for a visa {}"

    def planned(end):
        text = query.format(end)
        return wa_tool_planner.planning_input(
            text, history, QueryPlanner().plan(without_italics(text))
        )

    for scripted in ("what can you do", "_what can you do_"):
        plan = QueryPlanner().plan(without_italics(scripted))
        assert wa_tool_planner.planning_input(scripted, history, plan) is None
    assert planned("_please_") == planned("please")
    assert planned("please") is not None
    assert planned("_X1234567_") is None
    assert planned("_Rp_ 4111 1111 1111 1111") is None

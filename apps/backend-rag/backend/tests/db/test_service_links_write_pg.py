"""The situation write (D5a): a question that a link asks about the practice's service is accepted
where the card has no row for it, or no usable card at all. The scratch schema and the helpers are
those of ``test_service_links_pg.py``; nothing here touches the public tables. Invented names only.
"""

from __future__ import annotations

import pytest

from backend.app.core.config import settings
from backend.services.crm import practice_situation
from backend.services.crm.card_documents import CardDocumentRefused
from backend.services.crm.practice_situation import answer_situation
from backend.tests.db.query_counter import CountingConnection
from backend.tests.db.test_service_links_pg import (
    answer,
    arm,
    group,
    link,
    practice,
    question,
    type_id,
)

OTHER = "other_epo"
INTERN = "visa_c22_internship_60d"
NOCARD = "zz_nocard_type"
USER = "staff@example.test"
FAMILY_SPOUSE = ["marriage_certificate", "family_member_passport", "family_member_permit"]


async def _world(conn, monkeypatch) -> tuple[int, int]:
    """OTHER (a usable card) and a type with no card at all, both asked ``zz_q1`` by one link."""
    await arm(conn, monkeypatch, extra_codes=(NOCARD,))
    await question(conn, "zz_q1", 101)
    other = await type_id(conn, OTHER)
    nocard = await type_id(conn, NOCARD)
    await group(conn, "zz_from", other, nocard)
    await group(conn, "zz_to", await type_id(conn, "zz_to_type"))
    await link(conn, "zz_from", "zz_to", conditions=(("zz_q1", ["yes"]),))
    return other, nocard


async def _slots(conn, practice_id: int) -> list[str]:
    rows = await conn.fetch(
        "SELECT document_type FROM practice_required_documents WHERE practice_id = $1 ORDER BY id",
        practice_id,
    )
    return [r["document_type"] for r in rows]


async def _footprint(conn, practice_id: int) -> tuple:
    answers = await conn.fetch(
        "SELECT * FROM practice_situation WHERE practice_id = $1 ORDER BY key", practice_id
    )
    slots = await conn.fetch(
        "SELECT * FROM practice_required_documents WHERE practice_id = $1 ORDER BY id",
        practice_id,
    )
    row = await conn.fetchrow("SELECT * FROM practices WHERE id = $1", practice_id)
    return (
        [tuple(r.values()) for r in answers],
        [tuple(r.values()) for r in slots],
        tuple(row.values()) if row else (),
    )


async def _stored(conn, practice_id: int, key: str) -> tuple | None:
    row = await conn.fetchrow(
        "SELECT value, source, answered_by FROM practice_situation "
        "WHERE practice_id = $1 AND key = $2",
        practice_id,
        key,
    )
    return tuple(row.values()) if row else None


async def _refused(conn, practice_id: int, key: str, value: str) -> str:
    before = await _footprint(conn, practice_id)
    with pytest.raises(CardDocumentRefused) as caught:
        await answer_situation(conn, practice_id, key, value, USER)
    assert await _footprint(conn, practice_id) == before
    return caught.value.code


@pytest.mark.asyncio
async def test_a_key_a_link_asks_and_no_card_row_names_is_stored_on_a_usable_card(
    db_tx, monkeypatch
) -> None:
    other, _ = await _world(db_tx, monkeypatch)
    pid = await practice(db_tx, other)
    result = await answer_situation(db_tx, pid, "zz_q1", "yes", USER)
    assert result == {"key": "zz_q1", "value": "yes", "added": [], "no_longer_applies": []}
    assert await _stored(db_tx, pid, "zz_q1") == ("yes", "confirmed", USER)
    assert await _slots(db_tx, pid) == []


@pytest.mark.asyncio
async def test_the_same_key_is_stored_where_the_card_is_not_usable_and_no_slot_is_made(
    db_tx, monkeypatch
) -> None:
    other, nocard = await _world(db_tx, monkeypatch)
    # No card at all.
    first = await practice(db_tx, nocard)
    assert (await answer_situation(db_tx, first, "zz_q1", "no", USER))["added"] == []
    assert await _stored(db_tx, first, "zz_q1") == ("no", "confirmed", USER)
    # A card that is switched off.
    await db_tx.execute(
        "UPDATE service_cards sc SET active = false FROM practice_types pt "
        "WHERE pt.id = sc.practice_type_id AND pt.code = $1",
        OTHER,
    )
    second = await practice(db_tx, other)
    assert (await answer_situation(db_tx, second, "zz_q1", "yes", USER))["added"] == []
    assert await _stored(db_tx, second, "zz_q1") == ("yes", "confirmed", USER)
    await db_tx.execute(
        "UPDATE service_cards sc SET active = true FROM practice_types pt "
        "WHERE pt.id = sc.practice_type_id AND pt.code = $1",
        OTHER,
    )
    # A card whose code the seeding setting does not list.
    monkeypatch.setattr(settings, "service_cards_seeding_codes", INTERN)
    third = await practice(db_tx, other)
    assert (await answer_situation(db_tx, third, "zz_q1", "yes", USER))["added"] == []
    assert await _stored(db_tx, third, "zz_q1") == ("yes", "confirmed", USER)
    for pid in (first, second, third):
        assert await _slots(db_tx, pid) == []


@pytest.mark.asyncio
async def test_a_key_no_link_and_no_card_row_asks_is_refused_as_before_and_writes_nothing(
    db_tx, monkeypatch
) -> None:
    other, nocard = await _world(db_tx, monkeypatch)
    usable = await practice(db_tx, other)
    unusable = await practice(db_tx, nocard)
    # family_tie is asked by no link and by no row of this card.
    assert await _refused(db_tx, usable, "family_tie", "child") == "not_a_question"
    assert await _refused(db_tx, unusable, "family_tie", "child") == "no_card"
    assert await _refused(db_tx, usable, "zz_unknown_key", "yes") == "not_a_question"
    assert await _refused(db_tx, unusable, "zz_unknown_key", "yes") == "no_card"
    # An answer that is not one of the question's, on the card and without it.
    assert await _refused(db_tx, usable, "zz_q1", "maybe") == "invalid_answer"
    assert await _refused(db_tx, unusable, "zz_q1", "maybe") == "invalid_answer"
    # A closed practice.
    closed = await practice(db_tx, other, status="cancelled")
    assert await _refused(db_tx, closed, "zz_q1", "yes") == "practice_closed"
    # A question that is switched off, though a link names it.
    await db_tx.execute("UPDATE situation_questions SET active = false WHERE key = 'zz_q1'")
    assert await _refused(db_tx, usable, "zz_q1", "yes") == "not_a_question"
    # (the link is hidden by it, so without a usable card the first refusal is no_card)
    assert await _refused(db_tx, unusable, "zz_q1", "yes") == "no_card"
    # A practice that does not exist.
    assert await _refused(db_tx, 2_000_000_000, "zz_q1", "yes") == "practice_not_found"


@pytest.mark.asyncio
async def test_a_key_asked_only_by_an_inactive_link_is_not_accepted(db_tx, monkeypatch) -> None:
    other, nocard = await _world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE service_links SET active = false")
    assert await _refused(db_tx, await practice(db_tx, other), "zz_q1", "yes") == "not_a_question"
    assert await _refused(db_tx, await practice(db_tx, nocard), "zz_q1", "yes") == "no_card"


@pytest.mark.asyncio
async def test_a_key_asked_only_by_a_link_the_read_hides_is_not_accepted(
    db_tx, monkeypatch
) -> None:
    other, nocard = await _world(db_tx, monkeypatch)
    # Hidden because another condition of the link names a switched-off question.
    await question(db_tx, "zz_off", 102, active=False)
    await db_tx.execute(
        "INSERT INTO service_link_conditions (link_id, key, answers) "
        "SELECT id, 'zz_off', '{yes}' FROM service_links"
    )
    assert await _refused(db_tx, await practice(db_tx, other), "zz_q1", "yes") == "not_a_question"
    assert await _refused(db_tx, await practice(db_tx, nocard), "zz_q1", "yes") == "no_card"
    await db_tx.execute("DELETE FROM service_link_conditions WHERE key = 'zz_off'")
    pid = await practice(db_tx, nocard)
    assert (await answer_situation(db_tx, pid, "zz_q1", "yes", USER))["added"] == []


@pytest.mark.asyncio
async def test_a_key_asked_only_by_a_link_with_no_active_target_type_is_not_accepted(
    db_tx, monkeypatch
) -> None:
    other, nocard = await _world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE practice_types SET is_active = false WHERE code = 'zz_to_type'")
    assert await _refused(db_tx, await practice(db_tx, other), "zz_q1", "yes") == "not_a_question"
    assert await _refused(db_tx, await practice(db_tx, nocard), "zz_q1", "yes") == "no_card"
    await db_tx.execute("UPDATE practice_types SET is_active = true WHERE code = 'zz_to_type'")
    await db_tx.execute("DELETE FROM service_group_members WHERE group_key = 'zz_to'")
    assert await _refused(db_tx, await practice(db_tx, other), "zz_q1", "yes") == "not_a_question"


@pytest.mark.asyncio
async def test_a_key_a_link_asks_for_another_type_is_not_accepted_here(db_tx, monkeypatch) -> None:
    other, nocard = await _world(db_tx, monkeypatch)
    await db_tx.execute("DELETE FROM service_group_members WHERE practice_type_id = $1", other)
    assert await _refused(db_tx, await practice(db_tx, other), "zz_q1", "yes") == "not_a_question"
    # The type that is still a member is accepted.
    pid = await practice(db_tx, nocard)
    assert (await answer_situation(db_tx, pid, "zz_q1", "yes", USER))["added"] == []


@pytest.mark.asyncio
async def test_a_key_that_a_card_row_and_a_link_both_ask_still_creates_the_card_slots(
    db_tx, monkeypatch
) -> None:
    await arm(db_tx, monkeypatch)
    other = await type_id(db_tx, OTHER)
    await group(db_tx, "zz_from", other)
    await group(db_tx, "zz_to", await type_id(db_tx, "zz_to_type"))
    await link(db_tx, "zz_from", "zz_to", conditions=(("holder_permit_kind", ["family_spouse"]),))
    pid = await practice(db_tx, other)
    result = await answer_situation(db_tx, pid, "holder_permit_kind", "family_spouse", USER)
    assert [slot["document_type"] for slot in result["added"]] == FAMILY_SPOUSE
    assert await _slots(db_tx, pid) == FAMILY_SPOUSE
    assert await _stored(db_tx, pid, "holder_permit_kind") == ("family_spouse", "confirmed", USER)


@pytest.mark.asyncio
async def test_a_key_a_card_row_names_creates_no_slot_when_the_card_is_not_usable(
    db_tx, monkeypatch
) -> None:
    await arm(db_tx, monkeypatch)
    other = await type_id(db_tx, OTHER)
    await group(db_tx, "zz_from", other)
    await group(db_tx, "zz_to", await type_id(db_tx, "zz_to_type"))
    await link(db_tx, "zz_from", "zz_to", conditions=(("holder_permit_kind", ["family_spouse"]),))
    await db_tx.execute(
        "UPDATE service_cards sc SET active = false FROM practice_types pt "
        "WHERE pt.id = sc.practice_type_id AND pt.code = $1",
        OTHER,
    )
    pid = await practice(db_tx, other)
    result = await answer_situation(db_tx, pid, "holder_permit_kind", "family_spouse", USER)
    assert result["added"] == []
    assert await _slots(db_tx, pid) == []
    assert await _stored(db_tx, pid, "holder_permit_kind") == ("family_spouse", "confirmed", USER)


@pytest.mark.asyncio
async def test_a_link_answer_is_read_back_by_the_leads_to_read_and_changes_no_slot(
    db_tx, monkeypatch
) -> None:
    from backend.services.crm.service_links import leads_to_for_practice

    other, _ = await _world(db_tx, monkeypatch)
    pid = await practice(db_tx, other)
    await answer(db_tx, pid, "zz_q1", "no", source="proposed")
    await answer_situation(db_tx, pid, "zz_q1", "yes", USER)
    read = await leads_to_for_practice(db_tx, pid)
    (only,) = read["links"]
    assert (only["applies"], only["waits_for"]) == ("yes", [])
    assert [(q["key"], q["value"], q["source"]) for q in read["questions"]] == [
        ("zz_q1", "yes", "confirmed")
    ]
    assert await _slots(db_tx, pid) == []


@pytest.mark.asyncio
async def test_a_link_answer_on_a_completed_practice_is_stored_and_creates_no_slot(
    db_tx, monkeypatch
) -> None:
    from backend.services.crm.service_links import leads_to_for_practice

    await arm(db_tx, monkeypatch)
    other = await type_id(db_tx, OTHER)
    await group(db_tx, "zz_from", other)
    await group(db_tx, "zz_to", await type_id(db_tx, "zz_to_type"))
    await link(db_tx, "zz_from", "zz_to", conditions=(("holder_permit_kind", ["family_spouse"]),))
    pid = await practice(db_tx, other, status="completed")
    await db_tx.execute("UPDATE practices SET client_notification_sent = true WHERE id = $1", pid)
    result = await answer_situation(db_tx, pid, "holder_permit_kind", "family_spouse", USER)
    assert result["added"] == result["no_longer_applies"] == []
    assert await _stored(db_tx, pid, "holder_permit_kind") == ("family_spouse", "confirmed", USER)
    assert await _slots(db_tx, pid) == []
    assert (
        await db_tx.fetchval("SELECT client_notification_sent FROM practices WHERE id = $1", pid)
        is True
    )
    assert (await leads_to_for_practice(db_tx, pid))["links"][0]["applies"] == "yes"
    assert await _refused(db_tx, pid, "family_tie", "child") == "practice_closed"
    assert await _refused(db_tx, pid, "holder_permit_kind", "invalid") == "invalid_answer"
    for status in ("cancelled", "canceled"):
        cancelled = await practice(db_tx, other, status=status)
        assert (
            await _refused(db_tx, cancelled, "holder_permit_kind", "family_spouse")
            == "practice_closed"
        )
        assert await _refused(db_tx, cancelled, "family_tie", "child") == "practice_closed"


@pytest.mark.asyncio
async def test_a_question_only_the_card_asks_is_refused_on_a_completed_practice(
    db_tx, monkeypatch
) -> None:
    other, _ = await _world(db_tx, monkeypatch)
    for status in ("completed", "cancelled", "canceled"):
        pid = await practice(db_tx, other, status=status)
        assert (
            await _refused(db_tx, pid, "holder_permit_kind", "family_spouse") == "practice_closed"
        )


@pytest.mark.asyncio
async def test_completed_answer_skips_card_and_untouched_slots_with_open_control(
    db_tx, monkeypatch
):
    await arm(db_tx, monkeypatch)
    tid = await type_id(db_tx, OTHER)
    await group(db_tx, "zz_from", tid)
    await group(db_tx, "zz_to", await type_id(db_tx, "zz_target"))
    await link(db_tx, "zz_from", "zz_to", conditions=(("holder_permit_kind", ["investor"]),))
    for status in ("completed", "in_progress"):
        pid = await practice(db_tx, tid, status=status)
        await db_tx.execute(
            "INSERT INTO practice_required_documents (practice_id, document_type, document_label) VALUES ($1, 'marriage_certificate', 'Zz certificate')",
            pid,
        )
        await db_tx.execute(
            "UPDATE practices SET client_notification_sent = true, updated_at = '2020-01-01 UTC' WHERE id = $1",
            pid,
        )
        before = await _footprint(db_tx, pid)
        counted = CountingConnection(db_tx)
        result = await answer_situation(counted, pid, "holder_permit_kind", "investor", USER)
        assert await _stored(db_tx, pid, "holder_permit_kind") == ("investor", "confirmed", USER)
        if status == "completed":
            assert result["added"] == result["no_longer_applies"] == []
            after = await _footprint(db_tx, pid)
            assert after[1:] == before[1:]
            assert practice_situation._UNTOUCHED_SLOTS_SQL not in counted.fetches
        else:
            assert len(result["added"]) == 3
            assert result["no_longer_applies"] == [
                {"document_type": "marriage_certificate", "label": "Zz certificate"}
            ]
            assert practice_situation._UNTOUCHED_SLOTS_SQL in counted.fetches
            assert (
                await db_tx.fetchval(
                    "SELECT client_notification_sent FROM practices WHERE id = $1", pid
                )
                is False
            )


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [" Completed ", "COMPLETED", "completed "])
async def test_completed_status_variants_skip_card_and_untouched_slots(db_tx, monkeypatch, status):
    await arm(db_tx, monkeypatch)
    tid = await type_id(db_tx, OTHER)
    await group(db_tx, "zz_from", tid)
    await group(db_tx, "zz_to", await type_id(db_tx, "zz_target"))
    await link(db_tx, "zz_from", "zz_to", conditions=(("holder_permit_kind", ["investor"]),))
    pid = await practice(db_tx, tid, status=status)
    await db_tx.execute(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label) "
        "VALUES ($1, 'marriage_certificate', 'Zz certificate')",
        pid,
    )
    before = await _footprint(db_tx, pid)
    counted = CountingConnection(db_tx)
    result = await answer_situation(counted, pid, "holder_permit_kind", "investor", USER)
    assert await _stored(db_tx, pid, "holder_permit_kind") == ("investor", "confirmed", USER)
    assert result["added"] == result["no_longer_applies"] == []
    # the slots and the practice row are what they were: nothing was added, nobody is told
    assert (await _footprint(db_tx, pid))[1:] == before[1:]
    assert practice_situation._UNTOUCHED_SLOTS_SQL not in counted.fetches


@pytest.mark.asyncio
@pytest.mark.parametrize("card", ["absent", "switched_off"])
async def test_open_answer_without_usable_card_skips_untouched_slots(db_tx, monkeypatch, card):
    other, nocard = await _world(db_tx, monkeypatch)
    if card == "switched_off":
        await db_tx.execute(
            "UPDATE service_cards SET active = false WHERE practice_type_id = $1", other
        )
    pid = await practice(db_tx, nocard if card == "absent" else other)
    await db_tx.execute(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label) "
        "VALUES ($1, 'marriage_certificate', 'Zz certificate')",
        pid,
    )
    before = await _slots(db_tx, pid)
    counted = CountingConnection(db_tx)
    result = await answer_situation(counted, pid, "zz_q1", "yes", USER)
    assert await _stored(db_tx, pid, "zz_q1") == ("yes", "confirmed", USER)
    assert result["added"] == result["no_longer_applies"] == []
    assert await _slots(db_tx, pid) == before
    assert practice_situation._UNTOUCHED_SLOTS_SQL not in counted.fetches

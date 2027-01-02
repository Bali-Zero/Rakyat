"""Only synthetic CTEs, including the roster and client book."""

from datetime import timedelta

import pytest

from backend.app.utils.service_accounts import TEAM_ROLES
from backend.services.integrations.wa_followup import BELL, DESK

_FIXTURE = """WITH team_members(email,role,active,name) AS (VALUES
 ('staff','consultant',true,'assigned'),('other','team',true,'peer'),('former','team',false,'off')),
 clients(id,assigned_to,phone,whatsapp,deleted_at) AS (VALUES
 (1,' STAFF ','081000001', '6281000001',NULL::timestamp),
 (2,'other','081000002',NULL,NULL),(3,'staff','081000003',NULL,NULL),
 (4,'other',NULL,'081000003',NULL),(5,'former',NULL,'081000005',NULL),
 (6,'staff',NULL,'081000006',NOW())),
 meta_inbox_threads(thread_id,counterpart_phone,last_customer_at) AS (
 SELECT n, '628100000'||n::text, now() - (n * interval '5 hours') FROM generate_series(1,6) n
 ),
 meta_inbox_messages(id,thread_id,created_at,direction,sender_role,media_type,body,status,error,sent_at) AS (
 SELECT n,n,now()-interval '1 hour','inbound','customer','text','How long?', 'received',NULL::text,NULL::timestamptz FROM generate_series(1,6) n
 UNION ALL SELECT n+10,n,now()-interval '1 hour','outbound','bot',NULL,NULL,'delivered',NULL,now()-interval '59 minutes' FROM generate_series(1,6) n
 UNION ALL SELECT 24,1,now()-interval '30 minutes','outbound','human',NULL,NULL,$5::text,NULL,now()-interval '29 minutes'
 ),
 wa_outbox(id,thread_id,message_id,inbound_message_id,status,served_by,needs_generation,abstained_at,generation_fall_off_reason,created_at) AS (
 SELECT n,n,n+10,n,'done','support_abstain',true,NULL::timestamp,NULL::text,now()-interval '1 hour' FROM generate_series(1,6) n
 )
"""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("viewer", "owner", "reply", "threads"),
    [
        ("staff", False, "sent", [1]),
        ("staff", False, "read", []),
        ("staff", False, "delivered", []),
        ("staff", False, "failed", [1]),
        ("other", False, "sent", [2]),
        ("stranger", False, "sent", []),
        ("owner", True, "sent", [1, 2, 3, 4, 5, 6]),
    ],
)
async def test_whatsapp_visibility_and_receipts(db_conn, viewer, owner, reply, threads):
    args = viewer, owner, sorted(TEAM_ROLES), ["owner"], reply
    rows = await db_conn.fetch(_FIXTURE + " SELECT * FROM (" + DESK + ") x", *args)
    open_rows = [row for row in rows if row["reason"]]
    assert sorted(row["thread_id"] for row in open_rows) == threads
    assert all(
        row["staff_pending"] == (row["thread_id"] == 1 and reply == "sent") for row in open_rows
    )
    if owner:
        assert sorted(row["thread_id"] for row in rows if row["owner_label"] == "Owner") == [
            3,
            4,
            5,
            6,
        ]
    bell = await db_conn.fetchrow(_FIXTURE + " SELECT * FROM (" + BELL + ") x", *args)
    assert bell["pending"] == len(threads)


@pytest.mark.asyncio
@pytest.mark.parametrize("manual", [True, False])
@pytest.mark.parametrize(
    "kind",
    [
        "audio",
        "image",
        "document",
        "video",
        "location",
        "contacts",
        "button",
        "interactive",
        "sticker",
        "unknown",
        None,
        "reaction",
        "system",
    ],
)
async def test_non_text_turns_use_only_the_delivery_record(db_conn, kind, manual):
    fixture = _FIXTURE.replace("'customer','text'", "'customer',$6::text")
    # Leave the other threads in place as controls and to date the first bound turn.
    if manual:
        fixture = fixture.replace(
            "NULL::text,now()-interval '1 hour' FROM generate_series(1,6)",
            "NULL::text,now()-interval '1 hour' FROM generate_series(2,6)",
        )
    else:
        fixture = fixture.replace("'done','support_abstain'", "'failed',NULL::text")
    args = "staff", False, sorted(TEAM_ROLES), ["owner"], "failed", kind
    rows = await db_conn.fetch(fixture + " SELECT * FROM (" + DESK + ") x", *args)
    expected = int(kind not in ("reaction", "system"))
    assert len(rows) == expected
    if expected:
        assert rows[0]["reason"] == ("manual" if manual else "failed")
        assert rows[0]["question"] is None
        assert rows[0]["automatic"] is not manual
    bell = await db_conn.fetchrow(fixture + " SELECT * FROM (" + BELL + ") x", *args)
    assert bell["pending"] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("message_error", "fall_off", "manual"),
    [
        ("aborted_human_takeover", "stand_down_fence_lost", True),
        ("aborted_human_takeover_codex_drift", "stand_down_drift", True),
        ("aborted_focus_drift", "stand_down_drift", False),
    ],
)
async def test_stable_message_error_wins_over_a_late_fall_off_write(
    db_conn, message_error, fall_off, manual
):
    fixture = _FIXTURE.replace("'delivered',NULL,now()", "'failed',$6::text,now()").replace(
        "'done','support_abstain',true,NULL::timestamp,NULL::text",
        "'failed',NULL::text,true,NULL::timestamp,$7::text",
    )
    args = "staff", False, sorted(TEAM_ROLES), ["owner"], "failed", message_error, fall_off
    row = await db_conn.fetchrow(fixture + " SELECT * FROM (" + DESK + ") x", *args)
    assert row["reason"] == ("manual" if manual else "failed")
    assert row["automatic"] is not manual


# A new customer message after the staff send must still show that a
# reply is in flight, independent of earlier questions and their outcome.
_LATER_TURN = """
 UNION ALL SELECT 26,1,now()-interval '10 minutes','outbound','human',NULL,NULL,
                  'sent',NULL,now()-interval '9 minutes'
 UNION ALL SELECT 27,1,now()-interval '1 minute','inbound','customer','text',
                  'Later question','received',NULL,NULL
"""


@pytest.mark.asyncio
@pytest.mark.parametrize("first_turn", ["confirmed", "automatic"])
async def test_in_flight_is_per_thread_even_when_no_older_turn_is_open(db_conn, first_turn):
    fixture = _FIXTURE.replace("\n ),\n wa_outbox", _LATER_TURN + "\n ),\n wa_outbox")
    if first_turn == "automatic":
        fixture = fixture.replace("'support_abstain'", "'codex'")
    args = "owner", True, sorted(TEAM_ROLES), ["owner"], "delivered"
    rows = await db_conn.fetch(fixture + " SELECT * FROM (" + DESK + ") x", *args)
    later = next(r for r in rows if r["id"] == 27)
    assert later["reason"] == "manual" and later["staff_pending"] is True
    assert all(not row["staff_pending"] for row in rows if row["thread_id"] != 1)


# A missing receipt must not suppress a draft forever. A subsequent
# confirmed human reply supersedes that warning, even within the window.
_STAFF_HISTORY = """
 UNION ALL SELECT 25,1,now()-$6::interval,'outbound','human',NULL,NULL,
                  'sent',NULL,now()-$6::interval
 UNION ALL SELECT 27,1,now()-interval '1 minute','inbound','customer','text',
                  'New question','received',NULL,NULL
"""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("age_hours", "newer", "pending"),
    [(1, "delivered", False), (1, "read", False), (1, "failed", True), (25, "failed", False)],
)
async def test_staff_pending_expires_or_is_superseded(db_conn, age_hours, newer, pending):
    fixture = _FIXTURE.replace("\n ),\n wa_outbox", _STAFF_HISTORY + "\n ),\n wa_outbox")
    args = "staff", False, sorted(TEAM_ROLES), ["owner"], newer, timedelta(hours=age_hours)
    rows = await db_conn.fetch(fixture + " SELECT * FROM (" + DESK + ") x", *args)
    later = next(r for r in rows if r["id"] == 27)
    assert later["reason"] == "manual" and later["staff_pending"] is pending
    assert await db_conn.fetchval(fixture + " SELECT pending FROM (" + BELL + ") x", *args) == 1

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from googleapiclient.errors import HttpError
from httplib2 import Response
from starlette.requests import Request

from backend.services.crm import issued_visa_delivery as svc
from backend.services.crm import practice_delivery as final


def body_request(body, secret, stamp=None, wrong=False):
    stamp = str(stamp or int(time.time()))
    sig = hmac.new(
        secret.encode(), (stamp + "." + hashlib.sha256(body).hexdigest()).encode(), hashlib.sha256
    ).hexdigest()
    scope = {
        "type": "http",
        "headers": [
            (b"x-issued-evisa-time", stamp.encode()),
            (b"x-issued-evisa-signature", ("0" * 64 if wrong else sig).encode()),
        ],
    }

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    return Request(scope, receive)


@pytest.mark.asyncio
async def test_signed_request_scope_and_freshness(monkeypatch):
    key = "fixture-key-" * 4
    group = "a" * 64
    monkeypatch.setenv("ISSUED_EVISA_GRANT_KEY", key)
    monkeypatch.setenv("ISSUED_EVISA_GROUP_SHA256", group)
    monkeypatch.setattr(svc, "read_grant", lambda data, attestation: {"proof": True})
    inst = {
        "file_content": base64.b64encode(b"%PDF-synthetic").decode(),
        "client_id": 1,
        "group_hash": group,
        "action": "archive_only",
        "apply": False,
    }

    def request(obj=inst, **kw):
        return body_request(json.dumps(obj).encode(), key, **kw)

    authorized, data, fields = await svc.authenticated_request(request())
    assert authorized.client_id == 1 and data.startswith(b"%PDF") and fields["proof"]
    for r in (
        request(wrong=True),
        request(stamp=int(time.time()) - 301),
        request(dict(inst, group_hash="b" * 64)),
    ):
        with pytest.raises(HTTPException) as err:
            await svc.authenticated_request(r)
        assert err.value.status_code == 403
    monkeypatch.delenv("ISSUED_EVISA_GROUP_SHA256")
    with pytest.raises(HTTPException) as err:
        await svc.authenticated_request(request())
    assert err.value.status_code == 503


@pytest.mark.asyncio
async def test_reserved_id_reused_after_lost_ack():
    data = b"%PDF-synthetic"
    rid = "reserved-test-id"
    folder = "test-folder"
    info = {
        "id": rid,
        "parents": [folder],
        "mimeType": "application/pdf",
        "trashed": False,
        "sha256Checksum": svc.digest(data),
    }
    store = {}

    async def get(fid, checksums):
        if fid not in store:
            raise HttpError(Response({"status": "404"}), b"{}")
        return store[fid]

    async def upload(*args, reserved_file_id):
        assert reserved_file_id == rid
        store[rid] = info
        raise TimeoutError("lost acknowledgement")

    d = MagicMock()
    d.get_file_metadata = AsyncMock(side_effect=get)
    d.upload_file_to_folder = AsyncMock(side_effect=upload)
    receipt = {
        "file_id": rid,
        "folder_id": folder,
        "emission_key": "x" * 64,
        "sha256": svc.digest(data),
    }
    with pytest.raises(TimeoutError):
        await svc.store_original(d, receipt, data)
    assert await svc.store_original(d, receipt, data) == info
    assert d.upload_file_to_folder.await_count == 1
    store[rid] = {**info, "parents": ["wrong-folder"]}
    with pytest.raises(svc.Hold):
        await svc.store_original(d, receipt, data)


@pytest.mark.asyncio
async def test_subject_separates_household_and_contradictory_dob():
    g = {"passport": "X00000009", "name": "TEST HOLDER", "birth_date": "1990-01-02"}
    person = {
        "cid": 1,
        "fid": 8,
        "passport": g["passport"],
        "name": g["name"],
        "dob": date(1990, 1, 2),
        "dob2": None,
        "scan": None,
    }
    c = AsyncMock()
    c.fetch.return_value = [
        {**person, "cid": 7, "fid": None, "name": None, "passport": None, "scan": None},
        person,
    ]
    d = MagicMock()
    r = svc.Instruction(
        group_hash="a" * 64,
        action="repair",
        client_id=1,
        family_member_id=8,
        passport_document_id=None,
        file_content="test",
        apply=False,
    )
    owner, _, strong = await svc.verified_subject(c, r, g, d)
    assert owner == (1, 8) and strong == {owner}
    r.family_member_id = None
    with pytest.raises(svc.Hold):
        await svc.verified_subject(c, r, g, d)
    r.family_member_id = 8
    c.fetch.side_effect = [[{**person, "dob2": date(1990, 2, 2)}], []]
    with pytest.raises(svc.Hold):
        await svc.verified_subject(c, r, g, d)


@pytest.mark.asyncio
async def test_existing_unpaid_slot_does_not_close(monkeypatch):
    done = AsyncMock()
    monkeypatch.setattr(final, "finish", done)
    p = {"id": 4, "status": "on_process", "payment_status": "partial"}
    req = MagicMock(action="deliver", apply=True)
    assert (await svc.existing_outcome(AsyncMock(), p, req, 9, "system"))["outcome"] == "linked"
    done.assert_not_awaited()
    p.update(status="completed")
    assert (await svc.existing_outcome(AsyncMock(), p, req, 9, "system"))[
        "outcome"
    ] == "already_delivered"
    done.assert_not_awaited()


@pytest.mark.asyncio
async def test_paid_completion_is_silent_and_does_not_republish_other_documents(monkeypatch):
    done = AsyncMock()
    monkeypatch.setattr(final, "finish", done)
    monkeypatch.setattr(final, "lock_slot_documents", AsyncMock())
    monkeypatch.setattr(final, "state", AsyncMock(return_value={"proof": True}))
    monkeypatch.setattr(final, "proof_kind", lambda _: "electronic_visa_issued")
    p = {"id": 4, "status": "on_process", "payment_status": "paid"}
    req = MagicMock(action="deliver", apply=True)
    db = AsyncMock()
    assert (await svc.existing_outcome(db, p, req, 3, "system"))["outcome"] == "completed"
    assert done.await_args.kwargs == {"share_documents": False}
    assert "issued_visa_silent" in db.execute.await_args.args[0]


@pytest.mark.asyncio
async def test_occupied_slot_is_never_replaced(monkeypatch):
    monkeypatch.setattr(
        final,
        "state",
        AsyncMock(
            return_value={
                "slots": [{"key": "electronic_visa", "document_id": 90, "waiver_reason": None}]
            }
        ),
    )
    db = AsyncMock()
    with pytest.raises(svc.Hold):
        await svc.write_slot(db, {"status": "completed", "id": 4}, 12, {}, "a" * 64, "service")
    db.execute.assert_not_awaited()


def test_current_accounting_rule_is_unchanged():
    for p in (
        {"status": "sending_invoice", "payment_status": "paid"},
        {"status": "on_process", "payment_status": "partial"},
    ):
        with pytest.raises(HTTPException):
            final.require_open(p)
    final.require_open({"status": "on_process", "payment_status": "paid"})


@pytest.mark.asyncio
async def test_family_ambiguity_verified_by_passport_expiry_or_older_grant(monkeypatch):
    g = {
        "name": "TEST HOLDER",
        "passport": "TESTPASSPORT",
        "birth_date": "1990-01-02",
        "passport_expiry": "2034-04-12",
        "visa_number": "CURRENT-TEST",
        "reference": "TEST-CURRENT",
        "issue_date": "2025-11-02",
    }
    row = {
        "cid": 4,
        "fid": 2,
        "name": g["name"],
        "passport": g["passport"],
        "scan": None,
        "dob": None,
        "dob2": None,
        "passport_expiry": date(2034, 4, 12),
    }
    c = AsyncMock()
    c.fetchval.return_value = False
    c.fetch.return_value = [row]
    req = svc.Instruction(
        group_hash="a" * 64,
        action="archive_only",
        client_id=4,
        family_member_id=2,
        file_content="test",
        apply=False,
    )
    drive = AsyncMock()
    assert (await svc.verified_subject(c, req, g, drive))[2] == {(4, 2)}
    c.fetch.return_value = [{**row, "passport_expiry": None}]
    req = req.model_copy(
        update={"prior_visa_file_id": "fixture-document", "prior_visa_md5": "a" * 32}
    )
    drive.get_file_metadata.return_value = {
        "trashed": False,
        "mimeType": "application/pdf",
        "md5Checksum": "a" * 32,
        "size": 4,
        "owners": [{"emailAddress": "fixture@balizero.com"}],
    }
    drive.download_file_content.return_value = b"test"
    monkeypatch.setattr(
        svc,
        "read_grant",
        lambda _: {
            **g,
            "visa_number": "OLDER",
            "reference": "OLDER-REF",
            "issue_date": "2024-01-01",
        },
    )
    assert (await svc.verified_subject(c, req, g, drive))[2] == {(4, 2)}
    monkeypatch.setattr(svc, "read_grant", lambda _: g)
    c.fetch.side_effect = [[{**row, "passport_expiry": None}], []]
    with pytest.raises(svc.Hold):
        await svc.verified_subject(c, req, g, drive)


def test_private_route_only_skips_generic_auth_on_exact_post():
    from backend.app.auth.public_endpoints import PUBLIC_ENDPOINTS

    url = "/api/crm/internal/issued-evisas/reconcile"
    (route,) = [x for x in PUBLIC_ENDPOINTS if x.prefix == url]
    assert route.matches(url, "POST")
    assert not route.matches(url, "GET") and not route.matches(url + "/other", "POST")


@pytest.mark.asyncio
async def test_silent_milestone_preserves_existing_visibility(monkeypatch):
    publish = AsyncMock()
    bonus = AsyncMock()
    milestone = AsyncMock()
    monkeypatch.setattr(final, "publish", publish)
    monkeypatch.setattr(final, "record_delivery_bonus", bonus)
    monkeypatch.setattr(final, "record_visa_milestone", milestone)
    await final.apply_document_milestone(
        AsyncMock(),
        {"id": 1, "code": "synthetic", "assigned_to": "fixture", "client_visible": True},
        {"bonus_slot": "electronic_visa", "bonus_trigger": "electronic_visa_issued"},
        "electronic_visa",
        issued_on=date(2025, 1, 1),
        share_documents=False,
    )
    publish.assert_not_awaited()
    bonus.assert_awaited_once()
    milestone.assert_awaited_once()


@pytest.mark.asyncio
async def test_changed_database_evidence_rejects_commit():
    conn = AsyncMock()
    conn.fetchval.side_effect = [8, 9]
    data = svc.DatabaseEvidence(conn)
    assert await data.fetchval("SELECT number FROM example WHERE id=$1", 1) == 8
    with pytest.raises(svc.Hold, match="identity_or_destination_changed"):
        await data.recheck()


@pytest.mark.asyncio
async def test_an_incomplete_duplicate_remains_a_competing_destination():
    g = dict(
        name="TEST HOLDER",
        passport="TESTPASSPORT",
        birth_date="1990-01-02",
        visa_type="C1",
        visa_number="V-000001",
        reference="REF-0001",
        issue_date="2025-11-12",
    )
    first = dict(
        cid=1,
        fid=None,
        name=g["name"],
        passport=g["passport"],
        dob=date(1990, 1, 2),
        dob2=None,
        scan=None,
        passport_expiry=None,
    )
    db = AsyncMock()
    db.fetch.return_value = [first, {**first, "cid": 2, "dob": None}]
    req = svc.Instruction(
        group_hash="a" * 64, action="archive_only", client_id=1, file_content="test", apply=False
    )
    owner, possible, competitors = await svc.verified_subject(db, req, g, AsyncMock())
    assert competitors == {(1, None), (2, None)}
    db.fetch.return_value = []
    db.fetchval.return_value = False
    with pytest.raises(svc.Hold):
        await svc.checked_case(db, req, g, owner, possible, competitors)


@pytest.mark.asyncio
async def test_distinct_persisted_bytes_must_agree_on_the_case():
    db = AsyncMock()
    db.fetch.return_value = [{"practice_id": 42}]
    with pytest.raises(svc.Hold, match="other_recorded_practice"):
        await svc.check_recorded_destination(
            db, 15, {"visa_number": "V-000001"}, {"a" * 64, "b" * 64}
        )
    query, hashes, _ = db.fetch.await_args.args
    assert "sha256=ANY" in query and hashes == ["a" * 64, "b" * 64]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "partial",
    [
        {"passport": None, "dob": None},
        {"passport": None, "scan": "TESTPASSPORT", "dob": None},
        {"name": None},
        {"name": "TEST H."},
    ],
)
async def test_partly_empty_cards_cannot_authorize_an_unbound_archive(partial):
    g = dict(name="TEST HOLDER", passport="TESTPASSPORT", birth_date="1990-01-02")
    row = dict(
        cid=1,
        fid=None,
        name=g["name"],
        passport=g["passport"],
        dob=date(1990, 1, 2),
        dob2=None,
        scan=None,
        passport_expiry=None,
    )
    db = AsyncMock()
    db.fetch.return_value = [row, {**row, "cid": 2, **partial}]
    req = svc.Instruction(
        group_hash="a" * 64, action="archive_only", client_id=1, file_content="test", apply=False
    )
    _, _, contenders = await svc.verified_subject(db, req, g, AsyncMock())
    assert contenders == {(1, None), (2, None)}


@pytest.mark.asyncio
@pytest.mark.parametrize("conflict", [{"scan": "OTHER"}, {"passport_expiry": date(2030, 1, 2)}])
async def test_explicit_passport_contradictions_suspend_an_otherwise_matching_target(conflict):
    g = dict(
        name="TEST HOLDER",
        passport="TESTPASSPORT",
        birth_date="1990-01-02",
        passport_expiry="2034-01-02",
    )
    db = AsyncMock()
    db.fetch.return_value = [
        dict(
            dict(
                cid=1,
                fid=None,
                name=g["name"],
                passport=g["passport"],
                dob=date(1990, 1, 2),
                dob2=None,
                scan=None,
                passport_expiry=None,
            ),
            **conflict,
        )
    ]
    req = svc.Instruction(
        group_hash="a" * 64, action="archive_only", client_id=1, file_content="test", apply=False
    )
    with pytest.raises(svc.Hold, match="registered_passport_evidence_differs"):
        await svc.verified_subject(db, req, g, AsyncMock())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "other_case",
    [
        {"client_id": 99, "code": "visa_c1_tourism"},
        {"client_id": 1, "code": "visa_voa"},
    ],
)
async def test_conflicting_global_application_reference_blocks_fallback(other_case):
    db = AsyncMock()
    db.fetch.return_value = [
        dict(id=99, **other_case, family_member_id=None, refs=["REF-0001"], status="on_process")
    ]
    req = svc.Instruction(
        group_hash="a" * 64,
        action="deliver",
        client_id=1,
        practice_id=10,
        file_content="test",
        apply=False,
    )
    g = dict(visa_type="C1", reference="REF-0001", visa_number="TEST", issue_date="2025-01-01")
    with pytest.raises(svc.Hold, match="conflicting_application_reference"):
        await svc.checked_case(db, req, g, (1, None), {(1, None)}, {(1, None)})
    query, *args = db.fetch.await_args.args
    assert "OR EXISTS" in query and args[-1] == g["reference"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", ["Ambiguous Drive folder name", "Drive destination is not a physical folder"]
)
async def test_ambiguous_physical_immigration_folder_is_a_named_hold(monkeypatch, failure):
    db = AsyncMock()
    db.fetchrow.return_value = {"root": "root", "typ": "individual"}
    db.fetchval.return_value = False
    drive = AsyncMock()
    monkeypatch.setattr(svc, "physical_root_layout", lambda *args, **kwargs: "individual")
    drive.find_folder.side_effect = RuntimeError(failure)
    req = svc.Instruction(
        group_hash="a" * 64, action="archive_only", client_id=1, file_content="test", apply=False
    )
    with pytest.raises(svc.Hold, match="immigration_folder_ambiguous_or_missing"):
        await svc.destination(db, req, drive)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", ["changed_bytes", "duplicate_bytes", "duplicate_drive_file", "blank_parent"]
)
async def test_signed_bio_page_cannot_discard_an_unverified_competing_household(failure):
    g = dict(
        name="TEST CHILD",
        passport="TESTPASS",
        birth_date="1990-01-02",
        passport_expiry="2031-01-02",
    )
    rows = [
        dict(
            cid=1,
            fid=5,
            name=g["name"],
            passport=g["passport"],
            scan=None,
            dob=None,
            dob2=None,
            passport_expiry=date(2031, 1, 2),
        ),
        dict(
            cid=1,
            fid=None,
            name="TEST PARENT",
            passport=g["passport"],
            scan=g["passport"],
            dob=date(1990, 1, 2),
            dob2=None,
            passport_expiry=date(2031, 1, 2),
        ),
    ]
    req = svc.Instruction(
        group_hash="a" * 64,
        action="repair",
        client_id=1,
        family_member_id=5,
        practice_id=10,
        file_content="test",
        apply=False,
        passport_document_id=8,
        passport_document_md5="a" * 32,
        full_passport_page=True,
        household_document_id=9,
        household_document_md5="b" * 32,
        household_name_hash=svc.digest(b"TEST PARENT"),
    )
    db = AsyncMock()
    drive = AsyncMock()
    db.fetch.side_effect = [
        rows,
        [{"id": 8, "file_id": "child-file"}],
        [{"id": 9, "file_id": "parent-file"}],
    ]
    drive.get_file_metadata.side_effect = [
        {"trashed": False, "md5Checksum": "a" * 32},
        {"trashed": False, "md5Checksum": "c" * 32},
    ]
    if failure == "duplicate_bytes":
        req.household_document_md5 = req.passport_document_md5
    if failure == "blank_parent":
        rows[1]["name"] = " "
        req.household_name_hash = svc.digest(b"")
    if failure == "duplicate_drive_file":
        db.fetch.side_effect = [rows, [{"id": 8, "file_id": "one"}], [{"id": 9, "file_id": "one"}]]
        drive.get_file_metadata.side_effect = [
            {"trashed": False, "md5Checksum": "a" * 32},
            {"trashed": False, "md5Checksum": "b" * 32},
        ]
    with pytest.raises(svc.Hold, match="competing_household_passport_unverified"):
        await svc.verified_subject(db, req, g, drive)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "",
        "digest",
        "card_name",
        "lost_audit",
        "more_cards",
        "ocr_subject",
        "unassociated",
        "missing_birth",
    ],
)
async def test_same_grant_image_never_counts_as_independent_holder_evidence(change):
    from datetime import date
    from unittest.mock import AsyncMock

    g = dict(
        name="TEST HOLDER", passport="TEST12345", birth_date="1990-01-02", issue_date="2025-01-01"
    )
    req = svc.Instruction(
        group_hash="a" * 64,
        client_id=1,
        practice_id=8 if change != "unassociated" else None,
        action="repair",
        apply=False,
        file_content="fixture",
        copied_grant_image={"document_id": 7, "sha256": "f" * 64},
    )
    card = dict(
        name=g["name"],
        passport=g["passport"],
        dob=date(1990, 1, 2) if change != "missing_birth" else None,
        dob2=None,
    )
    row = dict(
        file_id="fixture-file",
        full_name="OTHER CARD" if change != "card_name" else g["name"],
        passport_number=g["passport"],
        scan_passport=g["passport"],
        scan_birth=g["birth_date"],
        scan_name=g["name"] if change != "ocr_subject" else "OTHER CARD",
    )
    db = AsyncMock()
    db.fetchrow.return_value = row if change != "lost_audit" else None
    drive = AsyncMock()
    drive.get_file_metadata.return_value = {
        "trashed": False,
        "mimeType": "image/jpeg",
        "sha256Checksum": ("0" if change == "digest" else "f") * 64,
    }
    others = {(2, None)} if change != "more_cards" else {(2, None), (3, None)}
    if change:
        with pytest.raises(svc.Hold):
            await svc.copied_card(db, req, g, card, others, drive)
    else:
        assert await svc.copied_card(db, req, g, card, others, drive) == (2, None)

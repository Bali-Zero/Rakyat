import base64
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.crm import issued_visa_delivery
from backend.services.crm.issued_visa_renewal import RenewalEvidence, _hash, verified_renewal
from backend.tests.unit.routers.test_issued_visa_member_page import fixture


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "condition",
    [
        "valid",
        "shared_phone",
        "unexplained_audit_name",
        "unexplained_audit_passport",
        "unexplained_audit_birth",
        "reassigned_phone",
        "other_name_owner",
        "other_old_passport_owner",
        "changed_page",
        "wrong_case_date",
        "different_birthplace",
        "wrong_grant",
        "wrong_expiry",
        "missing_case",
        "different_birth",
        "registered_late",
        "unsigned_origin_altered",
    ],
)
async def test_renewal_requires_live_unique_ownership_and_signed_sources(monkeypatch, condition):
    g, page = fixture()
    data = b"synthetic issued visa"
    sha = issued_visa_delivery.digest(data)
    phone, old = "15550100123", "OLD000001"
    old_expiry = date(2024, 12, 31)
    p = RenewalEvidence(
        old_document_id=9,
        old_document_md5="d" * 32,
        old_passport_hash=_hash(sha, "passport", old),
        phone_hash=_hash(sha, "phone", phone),
        old_birthplace_hash="c" * 64,
        new_birthplace_hash="c" * 64,
        old_issued_on=date(2014, 1, 1),
        old_expiry=old_expiry,
        new_issued_on=date(2024, 12, 2),
        new_page=page,
        grant_sha256=sha,
    )
    req = SimpleNamespace(
        renewal_evidence=p,
        client_id=1,
        family_member_id=None,
        practice_id=None if condition == "missing_case" else 5,
        file_content=base64.b64encode(data).decode(),
    )
    target = {
        "cid": 1,
        "fid": None,
        "passport": old,
        "scan": None,
        "dob": date(1990, 1, 2),
        "dob2": None,
        "name": g["name"],
        "passport_expiry": old_expiry,
    }
    people = [target]
    if condition == "different_birth":
        target["dob2"] = date(1991, 1, 2)
    if condition == "other_name_owner":
        people.append(dict(target, cid=2))
    if condition == "wrong_grant":
        req.file_content = base64.b64encode(b"different grant").decode()
    if condition == "wrong_expiry":
        target["passport_expiry"] = date(2024, 12, 30)
    if condition == "different_birthplace":
        p.new_birthplace_hash = "a" * 64
    if condition == "unsigned_origin_altered":
        p.phone_hash = "0" * 64
    db = AsyncMock()
    old_owners = [{"cid": 1, "fid": None}]
    if condition == "other_old_passport_owner":
        old_owners.append({"cid": 2, "fid": None})
    phone_owners = [{"id": 1}, {"id": 2}] if condition == "shared_phone" else [{"id": 1}]
    record = {"name": g["name"], "passport": old, "dob": g["birth_date"], "dob2": None}
    if condition == "unexplained_audit_name":
        record["name"] = "OTHER HOLDER"
    if condition == "unexplained_audit_passport":
        record["passport"] = "TEST00099"
    if condition == "unexplained_audit_birth":
        record["dob2"] = "1989-01-07"
    db.fetch.side_effect = [old_owners, [record], phone_owners]
    db.fetchval.return_value = date(2025, 1, 10 if condition == "wrong_case_date" else 15)
    db.fetchrow.return_value = {
        "phone": phone if condition != "reassigned_phone" else "15550100999",
        "whatsapp": None,
        "phone_normalized": None,
        "registered": date(2025 if condition == "registered_late" else 2020, 1, 12),
    }
    check = AsyncMock(return_value=None if condition == "changed_page" else "synthetic-file")
    monkeypatch.setattr(issued_visa_delivery, "canonical_passport_page", check)
    result = await verified_renewal(db, None, req, g, target, people)
    assert result is (condition == "valid")
    if condition == "valid":
        check.assert_awaited_once_with(db, None, (1, None), 9, "d" * 32)

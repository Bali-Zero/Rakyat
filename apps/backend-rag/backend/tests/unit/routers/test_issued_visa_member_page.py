from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from backend.services.crm import issued_visa_delivery as svc
from backend.services.crm.issued_visa_member_page import MemberPage, matches_grant


def test_non_ascii_check_digit_is_rejected_at_the_boundary():
    _, page = fixture()
    fields = page.model_dump()
    fields["numbers_line"] = page.numbers_line[:42] + "\u0661" + page.numbers_line[43]
    with pytest.raises(ValidationError):
        MemberPage(**fields)


def check(value):
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return str(
        sum((0 if c == "<" else alphabet.index(c)) * (7, 3, 1)[i % 3] for i, c in enumerate(value))
        % 10
    )


def fixture():
    number, birth, expiry = "TEST00123", "900102", "340412"
    lower = (
        number
        + check(number)
        + "UTO"
        + birth
        + check(birth)
        + "X"
        + expiry
        + check(expiry)
        + "<" * 14
        + "0"
    )
    lower += check(lower[:10] + lower[13:20] + lower[21:43])
    grant = {
        "name": "TEST HOLDER",
        "birth_date": "1990-01-02",
        "issue_date": "2025-02-01",
        "passport": number,
        "passport_expiry": "2034-04-12",
    }
    proof = MemberPage(
        sha256="b" * 64,
        received_on="2025-01-10",
        printed_birth="1990-01-02",
        names_line="P<UTOTEST<<HOLDER".ljust(44, "<"),
        numbers_line=lower,
    )
    return grant, proof


@pytest.mark.parametrize(
    "field,value",
    [
        ("birth_date", "1890-01-02"),
        ("name", "TEST OTHER"),
        ("passport", "OTHER0001"),
        ("passport_expiry", "2034-04-13"),
        ("issue_date", "2025-01-10"),
    ],
)
def test_page_binds_exact_grant_and_earlier_receipt(field, value):
    grant, proof = fixture()
    assert matches_grant(proof, grant)
    assert not matches_grant(proof, {**grant, field: value})
    broken = proof.model_copy(
        update={
            "numbers_line": proof.numbers_line[:-1] + str((int(proof.numbers_line[-1]) + 1) % 10)
        }
    )
    assert not matches_grant(broken, grant)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", ["", "duplicate", "no_registered_number", "other_family", "source_is_grant"]
)
async def test_family_binding_checked_in_live_writer(failure):
    grant, proof = fixture()
    row = {
        "cid": 1,
        "fid": 7,
        "passport": grant["passport"],
        "name": grant["name"],
        "scan": None,
        "dob": None,
        "dob2": None,
        "passport_expiry": None,
    }
    req = svc.Instruction(
        group_hash="a" * 64,
        action="repair",
        client_id=1,
        family_member_id=7,
        practice_id=5,
        file_content="fixture",
        apply=False,
        registered_member_page=proof,
    )
    db = AsyncMock()
    if failure == "no_registered_number":
        row["passport"] = None
    if failure == "other_family":
        row["cid"] = 2
    db.fetch.return_value = [row, dict(row, cid=3)] if failure == "duplicate" else [row]
    if failure == "source_is_grant":
        proof.sha256 = svc.digest(b"original")
        with pytest.raises(svc.Hold, match="source_is_current_grant"):
            await svc.reconcile(None, req, b"original", grant, "fixture")
    elif failure:
        with pytest.raises(svc.Hold):
            await svc.verified_subject(db, req, grant, AsyncMock())
    else:
        owner, possible, eligible = await svc.verified_subject(db, req, grant, AsyncMock())
        assert owner == (1, 7) and possible == eligible == {owner}

"""Validate the signed Pro passport continuity evidence against the current personal dossier."""

import base64
import hashlib
import re
from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from backend.services.crm.issued_visa_fields import normalized
from backend.services.crm.issued_visa_member_page import MemberPage, matches_grant

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class RenewalEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    old_document_id: int = Field(gt=0)
    old_document_md5: str = Field(pattern=r"^[a-f0-9]{32}$")
    old_passport_hash: Digest
    phone_hash: Digest
    old_birthplace_hash: Digest
    new_birthplace_hash: Digest
    old_issued_on: date
    old_expiry: date
    new_issued_on: date
    new_page: MemberPage
    grant_sha256: Digest


def _hash(grant_sha, field, value):
    return hashlib.sha256("\0".join(("renewal/v1", grant_sha, field, value)).encode()).hexdigest()


async def verified_renewal(conn, drive, req, g, target, people) -> bool:
    """Called only after signed_pdf and verified PDF parsing; checked_case still selects the case."""
    from backend.services.crm.issued_visa_delivery import (
        calendar,
        canonical_passport_page,
        norm_pp,
        sql_normalized,
    )

    proof = req.renewal_evidence
    owner = (req.client_id, req.family_member_id)
    if (
        not proof
        or not req.practice_id
        or owner[1] is not None
        or not target
        or (target["cid"], target["fid"]) != owner
        or not matches_grant(proof.new_page, g)
    ):
        return False
    sha = hashlib.sha256(base64.b64decode(req.file_content, validate=True)).hexdigest()
    born, issued, expires = (
        date.fromisoformat(g[k]) for k in ("birth_date", "issue_date", "passport_expiry")
    )
    received = date.fromisoformat(proof.new_page.received_on)
    old = norm_pp(target["passport"])
    if (
        sha != proof.grant_sha256
        or sha == proof.new_page.sha256
        or not old
        or old == g["passport"]
        or _hash(sha, "passport", old) != proof.old_passport_hash
        or norm_pp(target["scan"]) not in {"", old}
        or normalized(target["name"]) != g["name"]
        or {calendar(target["dob"]), calendar(target["dob2"])} - {None} != {born}
        or (target["passport_expiry"] and calendar(target["passport_expiry"]) != proof.old_expiry)
        or proof.old_birthplace_hash != proof.new_birthplace_hash
        or not proof.old_issued_on < proof.new_issued_on <= received < issued <= expires
        or not proof.old_issued_on < proof.old_expiry < issued
    ):
        return False
    if any(
        (p["cid"], p["fid"]) != owner
        and (
            normalized(p["name"]) == g["name"]
            or {old, g["passport"]}.intersection((norm_pp(p["passport"]), norm_pp(p["scan"])))
        )
        for p in people
    ):
        return False
    # verified_subject discovers other cards by the *new* number and name. Also
    # check the old number/scan across every currently active card and dependent.
    old_owners = await conn.fetch(
        f"""SELECT DISTINCT cid,fid FROM (
        SELECT id cid,NULL::bigint fid,passport_number passport,
          passport_ocr_data->'raw_response'->>'passport_number' scan FROM clients WHERE deleted_at IS NULL
        UNION ALL SELECT f.client_id,f.id,f.passport_number,NULL FROM client_family_members f
          JOIN clients c ON c.id=f.client_id WHERE c.deleted_at IS NULL) cards
        WHERE {sql_normalized("passport", remove_spaces=True)}=$1 OR {sql_normalized("scan", remove_spaces=True)}=$1
        ORDER BY cid,fid""",
        old,
    )
    if {(p["cid"], p["fid"]) for p in old_owners} != {owner}:
        return False
    history = await conn.fetch(
        """SELECT state->>'full_name' name, state->>'passport_number' passport,
           state->>'date_of_birth' dob, state->>'birth_date' dob2
           FROM crm_audit_log a CROSS JOIN LATERAL
           (VALUES(a.old_state),(a.new_state)) snapshots(state)
           WHERE entity_type='client' AND entity_id=$1 AND
           state ?| ARRAY['full_name','passport_number','date_of_birth','birth_date']
           ORDER BY a.id,name,passport,dob,dob2""",
        req.client_id,
    )
    for row in history:
        if (
            (row["name"] and normalized(row["name"]) != g["name"])
            or (row["passport"] and norm_pp(row["passport"]) not in {old, g["passport"]})
            or any(v != g["birth_date"] for v in (row["dob"], row["dob2"]) if v)
        ):
            return False
    opening = await conn.fetchval(
        """SELECT (created_at AT TIME ZONE 'Asia/Makassar')::date FROM practices
           WHERE id=$1 AND client_id=$2 AND family_member_id IS NULL""",
        req.practice_id,
        req.client_id,
    )
    if not opening or not received < opening <= issued:
        return False
    card = await conn.fetchrow(
        """SELECT phone,whatsapp,phone_normalized,(created_at AT TIME ZONE 'Asia/Makassar')::date registered
           FROM clients WHERE id=$1 AND deleted_at IS NULL""",
        req.client_id,
    )
    if not card or not card["registered"] or card["registered"] >= received:
        return False
    numbers = {
        re.sub(r"[^0-9]", "", card[k])
        for k in ("phone", "whatsapp", "phone_normalized")
        if re.fullmatch(r"\+?[0-9 ()-]+", card[k] or "")
    }
    matches = [
        n
        for n in numbers
        if re.fullmatch(r"[1-9][0-9]{6,14}", n) and _hash(sha, "phone", n) == proof.phone_hash
    ]
    if len(matches) != 1:
        return False
    owners = await conn.fetch(
        """SELECT DISTINCT c.id FROM clients c CROSS JOIN LATERAL
           unnest(ARRAY[c.phone,c.whatsapp,c.phone_normalized]) v(phone)
           WHERE c.deleted_at IS NULL AND regexp_replace(v.phone,'[^0-9]','','g')=$1 ORDER BY c.id""",
        matches[0],
    )
    if [p["id"] for p in owners] != [req.client_id]:
        return False
    return bool(
        await canonical_passport_page(
            conn, drive, owner, proof.old_document_id, proof.old_document_md5
        )
    )

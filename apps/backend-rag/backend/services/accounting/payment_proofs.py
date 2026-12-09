"""Payment proofs from the WhatsApp groups: validate, reserve, store the original in Drive, answer once.

The proof is kept AS IT IS (file, group, sender, time, caption). Nothing here reads it, matches it or
touches a payment state. Exceptions and log lines carry public codes and the proof id only: never a name,
phone, caption, file name or group id.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

logger = logging.getLogger(__name__)

MAX_FILE = 16 * 1024 * 1024
MAX_BODY = 4 * ((MAX_FILE + 2) // 3) + 65536
AUDIENCE = "POST /api/crm/internal/payment-proofs/ingest\n"
# sha256 of the three group ids (hashes, not personal data); any other hash is refused at the writer.
GROUPS: dict[str, str] = {
    "15a3023df3b329284e4ba425bbc0c7e735b5d88dfd83d8fd5ed10c841bc06b4a": "tax",  # pragma: allowlist secret
    "ffdedd82805d5c162fb5cf61fe4b044de6db2823c66268cd567127881d9d49e3": "visa",  # pragma: allowlist secret
    "8f98c4a5fae8c93dc51af826b2996fbc8b1a237406cbe4bb80ea91b4f59b3c35": "bni",  # pragma: allowlist secret
}
EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf"}
Hex64 = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class Unavailable(Exception):
    """The store failed or is not trustworthy; the caller answers 503 and a retry completes it."""


class Conflict(Exception):
    """The sha is already stored with other metadata."""


class Caption(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seconds: int = Field(ge=-180, le=180)
    text: str = Field(max_length=4096)
    attached: bool


class Poster(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=40)
    email: str | None = Field(None, max_length=200)


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid")
    group_hash: Hex64
    source_sha256: Hex64
    source_message_id: int = Field(gt=0, lt=2**63)
    posted_at: datetime
    poster: Poster
    caption: list[Caption] = Field(max_length=30)
    file_mime: Literal["image/jpeg", "image/png", "image/webp", "application/pdf"]
    file_content: str
    capture_section: Literal["proof", "not_a_proof"] = "proof"
    delivery_mode: Literal["live", "backfill"] = "live"


def parse(body: bytes) -> tuple[Proof, bytes] | None:
    """The schema, the decoded file, its sha256 and its magic bytes; None when any of them is wrong."""
    try:
        proof = Proof.model_validate_json(body)
        data = base64.b64decode(proof.file_content, validate=True)
    except (ValidationError, ValueError, binascii.Error):
        return None
    if not data or len(data) > MAX_FILE or proof.posted_at.tzinfo is None:
        return None
    if hashlib.sha256(data).hexdigest() != proof.source_sha256 or not magic_ok(
        data, proof.file_mime
    ):
        return None
    return proof, data


def magic_ok(data: bytes, mime: str) -> bool:
    if mime == "image/jpeg":
        return data[:3] == b"\xff\xd8\xff"
    if mime == "image/png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    if mime == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return data[:5] == b"%PDF-"


def _same(row: Any, p: Proof, group_key: str, md5: str, size: int) -> bool:
    caption = row["caption"]  # the pool's jsonb codec hands back the decoded list
    return (
        row["group_key"] == group_key
        and row["source_message_id"] == p.source_message_id
        and row["posted_at"] == p.posted_at
        and (row["poster_name"], row["poster_phone"], row["poster_email"])
        == (p.poster.name, p.poster.phone, p.poster.email)
        and caption == [c.model_dump() for c in p.caption]
        and row["file_mime"] == p.file_mime
        and row["file_size"] == size
        and row["file_md5"] == md5
        and row["capture_section"] == p.capture_section
    )


async def _complete(
    pool: Any, drive: Any, folder: str, proof_id: int, p: Proof, data: bytes, md5: str
) -> str:
    """Upload once (found by name when a failed attempt already did) and verify before the row says so."""
    name = f"{p.source_sha256}.{EXT[p.file_mime]}"
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock($1)", proof_id)
        row = await conn.fetchrow(
            "SELECT drive_file_id FROM payment_proofs WHERE id = $1", proof_id
        )
        if row["drive_file_id"]:
            return "already_stored"
        try:
            found = await drive.find_file(name, folder)
            if found is None:
                found = await drive.upload_file_to_folder(
                    folder,
                    data,
                    name,
                    p.file_mime,
                    app_properties={"nz_payment_proof": p.source_sha256},
                )
            meta = await drive.get_file_metadata(found["id"], checksums=True)
        except Exception:
            raise Unavailable("proof_store_failed") from None
        if (
            meta.get("trashed") is not False
            or meta.get("parents") != [folder]
            or meta.get("md5Checksum") != md5
            or int(meta.get("size", -1)) != len(data)
        ):
            raise Unavailable("stored_bytes_or_folder_changed")
        await conn.execute(
            "UPDATE payment_proofs SET drive_file_id = $2 WHERE id = $1", proof_id, meta["id"]
        )
    return "stored"


async def ingest(
    pool: Any, get_drive: Any, folder: str, p: Proof, data: bytes, group_key: str
) -> dict[str, Any]:
    md5 = hashlib.md5(data, usedforsecurity=False).hexdigest()
    async with pool.acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            """INSERT INTO payment_proofs (source_sha256, source_message_id, group_key, posted_at,
                   poster_name, poster_phone, poster_email, caption, file_mime, file_size, file_md5,
                   capture_section, delivery_mode)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
               ON CONFLICT (source_sha256) DO NOTHING RETURNING *""",
            p.source_sha256, p.source_message_id, group_key, p.posted_at,
            p.poster.name, p.poster.phone, p.poster.email,
            [c.model_dump() for c in p.caption],  # native list: the pool codec encodes it once
            p.file_mime, len(data), md5,
            p.capture_section, p.delivery_mode,
        )  # fmt: skip
        if row is None:
            row = await conn.fetchrow(
                "SELECT * FROM payment_proofs WHERE source_sha256 = $1", p.source_sha256
            )
            if not _same(row, p, group_key, md5, len(data)):
                raise Conflict("proof_conflict")
    proof_id = row["id"]
    if row["drive_file_id"]:
        outcome = "already_stored"
    else:
        try:
            drive = await get_drive()
        except Exception:
            raise Unavailable("proof_store_failed") from None
        outcome = await _complete(pool, drive, folder, proof_id, p, data, md5)
    logger.info("payment_proof_ingest outcome=%s proof_id=%s", outcome, proof_id)
    return {"outcome": outcome, "proof_id": proof_id}

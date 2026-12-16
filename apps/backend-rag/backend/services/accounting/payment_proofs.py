"""Payment proofs from the WhatsApp groups: validate, reserve, store the original in Drive, answer once.

The proof is kept AS IT IS (file, group, sender, time, caption). Nothing here reads it, matches it or
touches a payment state. Beside it one suggested amount can be kept, read on the capture side: it is shown
to the accountant and never acted on. Exceptions and log lines carry public codes and the proof id only:
never a name, phone, caption, file name, group id or amount.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from backend.services.accounting.companies import company_key_for_account, statement_company
from backend.services.invoicing.entities import ENTITIES

logger = logging.getLogger(__name__)

MAX_FILE = 16 * 1024 * 1024
MAX_BODY = 4 * ((MAX_FILE + 2) // 3) + 65536
AUDIENCE = "POST /api/crm/internal/payment-proofs/ingest\n"
SUGGEST_AUDIENCE = "POST /api/crm/internal/payment-proofs/suggest-amount\n"
MAX_SUGGEST_BODY = 4096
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


class Suggestion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_sha256: Hex64
    source_message_id: int = Field(gt=0, lt=2**63)
    amount_idr: int | None = Field(ge=1, le=10_000_000_000)  # required; null withdraws
    reader: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$")]


class SuggestionRefused(Exception):
    """The suggestion is not written; `code` is the public reason."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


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
    images = {
        "image/jpeg": data[:3] == b"\xff\xd8\xff",
        "image/png": data[:8] == b"\x89PNG\r\n\x1a\n",
        "image/webp": data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    }
    if mime in images:
        return images[mime]
    # A bank's PDF can carry a line before the header and readers open it: the header may start anywhere in
    # the first 1024 bytes, as the capture reads it. A file that starts as an image is never a PDF.
    is_image = any(images.values())
    return mime == "application/pdf" and not is_image and data.find(b"%PDF-", 0, 1024) >= 0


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


async def suggest_amount(conn: Any, s: Suggestion) -> dict[str, Any]:
    """Keep or withdraw the one suggested amount of a proof; only its three suggestion columns are written."""
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT id, source_message_id, capture_section, drive_file_id, suggested_amount_idr"
            " FROM payment_proofs WHERE source_sha256 = $1 FOR UPDATE",
            s.source_sha256,
        )
        code = None
        if row is None or not row["drive_file_id"]:
            code = "proof_not_stored"
        elif row["source_message_id"] != s.source_message_id:
            code = "proof_mismatch"
        elif row["capture_section"] != "proof":
            code = "not_a_proof"
        elif None not in (s.amount_idr, row["suggested_amount_idr"]) and (
            s.amount_idr != row["suggested_amount_idr"]
        ):
            code = "suggestion_conflict"
        proof_id = row["id"] if row is not None else None
        if code:
            logger.info("payment_proof_suggestion outcome=%s proof_id=%s", code, proof_id)
            raise SuggestionRefused(code)
        if s.amount_idr == row["suggested_amount_idr"]:
            outcome = "nothing_to_withdraw" if s.amount_idr is None else "already_stored"
        else:
            outcome = "withdrawn" if s.amount_idr is None else "stored"
            await conn.execute(
                """UPDATE payment_proofs SET suggested_amount_idr = $2::bigint,
                       suggested_reader = CASE WHEN $2::bigint IS NULL THEN NULL ELSE $3::text END,
                       suggested_at = CASE WHEN $2::bigint IS NULL THEN NULL ELSE now() END
                   WHERE id = $1""",
                proof_id, s.amount_idr, s.reader,
            )  # fmt: skip
    logger.info("payment_proof_suggestion outcome=%s proof_id=%s", outcome, proof_id)
    return {"outcome": outcome, "proof_id": proof_id}


# --- Reading side (U2b-1): the accountant sees every proof as it arrived. Nothing is read from the file. ---

GROUP_WORDS = {
    "tax": "Tax payments group",
    "visa": "Visa payments group",
    "bni": "BNI payments group",
}
# Only these open in the page; the stored mime is one of them by the table's CHECK.
INLINE_MIMES = frozenset(EXT)

# "To link" is the two link columns both NULL and nothing else; only proofs (never the other posts) are listed.
_LIST_SQL = """
SELECT p.id, p.group_key, p.posted_at, p.poster_name, p.poster_phone, p.poster_email, p.caption,
       p.file_mime, (p.drive_file_id IS NOT NULL) AS has_file, p.link_invoice_id, p.link_bank_txn_id,
       p.link_version, p.suggested_amount_idr, i.invoice_number, c.full_name AS client_name,
       bt.txn_date, bt.amount_idr, bs.account_number
FROM payment_proofs p
LEFT JOIN invoices i ON i.id = p.link_invoice_id
LEFT JOIN practices pr ON pr.id = i.practice_id
LEFT JOIN clients c ON c.id = pr.client_id
LEFT JOIN bank_transactions bt ON bt.id = p.link_bank_txn_id
LEFT JOIN bank_statements bs ON bs.id = bt.statement_id
WHERE {where}
ORDER BY p.posted_at DESC, p.id DESC
"""
_TO_LINK = "p.capture_section = 'proof' AND p.link_invoice_id IS NULL AND p.link_bank_txn_id IS NULL"
_LINKED = "p.capture_section = 'proof' AND (p.link_invoice_id IS NOT NULL OR p.link_bank_txn_id IS NOT NULL)"
# The posts the capture classed as not a proof: shown apart, read-only, never attachable (_locked still wants 'proof').
_OTHER = "p.capture_section = 'not_a_proof'"


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _sender(row: Any, team: list[Any]) -> str | None:
    """The team member's name when the email or phone matches one (a lookup), else the WhatsApp name."""
    email = (row["poster_email"] or "").strip().lower()
    phone = _digits(row["poster_phone"])
    for member in team:
        same_mail = email and (member["email"] or "").strip().lower() == email
        same_phone = phone and _digits(member["whatsapp"]) == phone
        if same_mail or same_phone:
            return member["full_name"] or member["name"] or row["poster_name"]
    return row["poster_name"]


def _link_summary(row: Any) -> dict[str, Any] | None:
    if row["link_invoice_id"] is None and row["link_bank_txn_id"] is None:
        return None
    company = statement_company(row["account_number"]) if row["txn_date"] else None
    return {
        "invoice": (
            {"number": row["invoice_number"], "client": row["client_name"]}
            if row["link_invoice_id"] is not None
            else None
        ),
        "transfer": (
            {
                "day": row["txn_date"].isoformat(),
                "amount_idr": int(row["amount_idr"]),
                "account": company["name"] if company else "Another account",
            }
            if row["txn_date"]
            else None
        ),
    }


async def list_proofs(conn: Any, state: Literal["to_link", "linked", "other"]) -> list[dict[str, Any]]:
    return await _cards(conn, {"to_link": _TO_LINK, "linked": _LINKED, "other": _OTHER}[state])


async def _cards(conn: Any, where: str, *args: Any) -> list[dict[str, Any]]:
    rows = await conn.fetch(_LIST_SQL.format(where=where), *args)
    team = await conn.fetch(
        "SELECT email, whatsapp, full_name, name FROM team_members WHERE COALESCE(active, true) = true"
    )
    out = []
    for row in rows:
        caption = row["caption"]  # decoded by the pool's jsonb codec, a list
        out.append(
            {
                "id": row["id"],
                "group": GROUP_WORDS[row["group_key"]],
                "sender": _sender(row, team),
                "posted_at": row["posted_at"].isoformat(),
                "caption": [
                    {"text": c["text"], "with_file": bool(c["attached"]), "seconds": c["seconds"]}
                    for c in caption
                ],
                "has_file": row["has_file"],
                "file_type": "pdf" if row["file_mime"] == "application/pdf" else "image",
                "link": _link_summary(row),
                "version": row["link_version"],
                # Only with an image to check it on.
                "suggested_amount_idr": row["suggested_amount_idr"] if row["has_file"] else None,
            }
        )
    return out


async def read_file(conn: Any, get_drive: Any, proof_id: int) -> tuple[bytes, str] | None:
    """The stored bytes and their type, re-checked against the sha256 the row was stored under.

    None when the proof is unknown, not stored yet or gone from the store; the row stays listed.
    A stored file that no longer matches its hash is refused, never served.
    """
    row = await conn.fetchrow(
        "SELECT drive_file_id, file_mime, source_sha256 FROM payment_proofs"
        " WHERE id = $1 AND capture_section IN ('proof', 'not_a_proof')",
        proof_id,
    )
    if row is None or not row["drive_file_id"] or row["file_mime"] not in INLINE_MIMES:
        return None
    try:
        data = await (await get_drive()).download_file_content(row["drive_file_id"])
    except Exception:
        logger.warning("payment_proof_read outcome=store_failed proof_id=%s", proof_id)
        return None
    if hashlib.sha256(data).hexdigest() != row["source_sha256"]:
        logger.error("payment_proof_read outcome=hash_mismatch proof_id=%s", proof_id)
        return None
    return data, row["file_mime"]


# --- Attaching by hand (U2b-2). Evidence only: the two link columns of the proof and its own append-only
# history are the ONLY things written here. Nothing below touches an invoice, a bank transaction, the
# reconciliation log, the cash-out log, a case or a payment state, and nothing reads the proof or acts on
# its suggested amount. ---


class ProofNotFound(Exception):
    """The proof, the invoice or the bank transaction does not exist (the code says which)."""


class ProofChanged(Exception):
    """The proof moved since the page read it (a stale version, or the place is already taken)."""


class AttachRefused(Exception):
    """The request names nothing to attach, or the transaction is not money received."""


def _like(term: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", term.strip()) + "%"


async def search_invoices(conn: Any, term: str) -> list[dict[str, Any]]:
    """Invoices by number or client name, open and already paid: a proof often follows the payment."""
    rows = await conn.fetch(
        """SELECT i.id, i.invoice_number, i.amount_idr, (i.paid_date IS NOT NULL) AS paid,
                  COALESCE(i.generated_at, i.created_at)::date AS day, c.full_name AS client_name
           FROM invoices i
           LEFT JOIN practices pr ON pr.id = i.practice_id
           LEFT JOIN clients c ON c.id = pr.client_id
           WHERE i.invoice_number ILIKE $1 OR c.full_name ILIKE $1
           ORDER BY i.id DESC LIMIT 20""",
        _like(term),
    )
    return [
        {
            "id": r["id"],
            "number": r["invoice_number"],
            "client": r["client_name"],
            "amount_idr": int(r["amount_idr"] or 0),
            "paid": r["paid"],
            "day": r["day"].isoformat() if r["day"] else None,
        }
        for r in rows
    ]


async def search_credits(
    conn: Any, day_from: date, day_to: date, amount_idr: int | None
) -> list[dict[str, Any]]:
    """Money received on any company's account in the days she types, reconciled ones included."""
    rows = await conn.fetch(
        """SELECT bt.id, bt.txn_date, bt.amount_idr, bs.account_number
           FROM bank_transactions bt
           JOIN bank_statements bs ON bs.id = bt.statement_id
           WHERE bt.direction = 'credit' AND bt.txn_date BETWEEN $1 AND $2
             AND ($3::bigint IS NULL OR bt.amount_idr = $3)
           ORDER BY bt.txn_date DESC, bt.id DESC LIMIT 50""",
        day_from,
        day_to,
        amount_idr,
    )
    out = []
    for r in rows:
        company = statement_company(r["account_number"])
        out.append(
            {
                "id": r["id"],
                "day": r["txn_date"].isoformat(),
                "amount_idr": int(r["amount_idr"]),
                "account": company["name"] if company else "Another account",
            }
        )
    return out


async def movement_span(conn: Any) -> list[dict[str, Any]]:
    """The day of the first and of the last bank movement in Kita, per account.

    A statement's two dates are the days of its own first and last movement, so nothing is claimed
    about the days between them. One row per issuing company, then one per account outside them.
    """
    rows = await conn.fetch(
        """SELECT account_number, MIN(period_start) AS first_day, MAX(period_end) AS last_day
           FROM bank_statements GROUP BY account_number"""
    )
    days: dict[str, tuple[list[date], list[date]]] = {key: ([], []) for key in ENTITIES}
    outside: dict[str, tuple[list[date], list[date]]] = {}
    for r in rows:
        number = r["account_number"]
        key = company_key_for_account(number)
        # One account written with dashes or a currency suffix is still that one account.
        firsts, lasts = (
            days[key] if key else outside.setdefault(_digits(number) or str(number), ([], []))
        )
        if r["first_day"]:
            firsts.append(r["first_day"])
        if r["last_day"]:
            lasts.append(r["last_day"])

    def span(account: str, firsts: list[date], lasts: list[date]) -> dict[str, Any]:
        return {
            "account": account,
            "first_day": min(firsts).isoformat() if firsts else None,
            "last_day": max(lasts).isoformat() if lasts else None,
        }

    return [span(entity.company_name, *days[key]) for key, entity in ENTITIES.items()] + [
        span("Unassigned bank account", *outside[number]) for number in sorted(outside)
    ]


async def proofs_for_transfer(conn: Any, txn_id: int) -> list[dict[str, Any]]:
    """Who sent each proof attached to this transfer and when (read-only, for the opened transfer)."""
    rows = await conn.fetch(_LIST_SQL.format(where="p.link_bank_txn_id = $1"), txn_id)
    team = await conn.fetch(
        "SELECT email, whatsapp, full_name, name FROM team_members WHERE COALESCE(active, true) = true"
    )
    return [
        {"id": r["id"], "sender": _sender(r, team), "posted_at": r["posted_at"].isoformat()}
        for r in rows
    ]


async def _locked(conn: Any, proof_id: int, version: int) -> Any:
    row = await conn.fetchrow(
        "SELECT link_invoice_id, link_bank_txn_id, link_version FROM payment_proofs"
        " WHERE id = $1 AND capture_section = 'proof' FOR UPDATE",
        proof_id,
    )
    if row is None:
        raise ProofNotFound("proof")
    if row["link_version"] != version:
        raise ProofChanged("proof_changed")
    return row


async def link_proof(
    conn: Any,
    proof_id: int,
    invoice_id: int | None,
    bank_txn_id: int | None,
    version: int,
    actor: str,
) -> dict[str, Any]:
    """Attach the proof to an invoice and/or a bank credit. Writes the proof's link columns and one history row."""
    if invoice_id is None and bank_txn_id is None:
        raise AttachRefused("nothing_to_attach")
    async with conn.transaction():
        row = await _locked(conn, proof_id, version)
        if (invoice_id is not None and row["link_invoice_id"] is not None) or (
            bank_txn_id is not None and row["link_bank_txn_id"] is not None
        ):
            raise ProofChanged("already_attached")
        if invoice_id is not None and not await conn.fetchval(
            "SELECT 1 FROM invoices WHERE id = $1", invoice_id
        ):
            raise ProofNotFound("invoice")
        if bank_txn_id is not None:
            direction = await conn.fetchval(
                "SELECT direction FROM bank_transactions WHERE id = $1 FOR KEY SHARE", bank_txn_id
            )
            if direction is None:
                raise ProofNotFound("bank_txn")
            if direction != "credit":
                raise AttachRefused("not_a_credit")
        await conn.execute(
            """UPDATE payment_proofs SET link_invoice_id = COALESCE($2::bigint, link_invoice_id),
                   link_bank_txn_id = COALESCE($3::bigint, link_bank_txn_id),
                   linked_by = $4, linked_at = now(), link_version = link_version + 1
               WHERE id = $1""",
            proof_id, invoice_id, bank_txn_id, actor,
        )  # fmt: skip
        await conn.execute(
            "INSERT INTO payment_proof_link_events (proof_id, action, invoice_id, bank_txn_id, actor)"
            " VALUES ($1, 'link', $2, $3, $4)",
            proof_id, invoice_id, bank_txn_id, actor,
        )  # fmt: skip
    logger.info("payment_proof_link outcome=linked proof_id=%s", proof_id)
    return (await _cards(conn, "p.id = $1", proof_id))[0]


async def unlink_proof(
    conn: Any, proof_id: int, what: Literal["invoice", "bank_txn"], version: int, actor: str
) -> dict[str, Any]:
    """Take one attachment back; with none left the proof is under "to link" again."""
    column = "link_invoice_id" if what == "invoice" else "link_bank_txn_id"
    async with conn.transaction():
        row = await _locked(conn, proof_id, version)
        removed = row[column]
        if removed is None:
            raise ProofChanged("nothing_to_undo")
        other = row["link_bank_txn_id" if what == "invoice" else "link_invoice_id"]
        await conn.execute(
            f"""UPDATE payment_proofs SET {column} = NULL,
                    linked_by = CASE WHEN $2::bigint IS NULL THEN NULL ELSE linked_by END,
                    linked_at = CASE WHEN $2::bigint IS NULL THEN NULL ELSE linked_at END,
                    link_version = link_version + 1
                WHERE id = $1""",
            proof_id, other,
        )  # fmt: skip
        await conn.execute(
            "INSERT INTO payment_proof_link_events (proof_id, action, invoice_id, bank_txn_id, actor)"
            " VALUES ($1, 'unlink', $2, $3, $4)",
            proof_id,
            removed if what == "invoice" else None,
            removed if what == "bank_txn" else None,
            actor,
        )
    logger.info("payment_proof_link outcome=unlinked proof_id=%s", proof_id)
    return (await _cards(conn, "p.id = $1", proof_id))[0]

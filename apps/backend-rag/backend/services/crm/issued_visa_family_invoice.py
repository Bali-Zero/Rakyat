"""Validate a registered dependent's named service invoice for dossier-only filing."""

import asyncio
import hashlib
import re
from datetime import date, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from googleapiclient.errors import HttpError
from pydantic import BaseModel, ConfigDict, Field

from backend.services.crm.issued_visa_fields import normalized as normalize
from backend.services.crm.related_registry_read import identified_household_passport

if TYPE_CHECKING:
    from pypdf import PageObject


class FamilyInvoice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    invoice_id: int = Field(gt=0)
    subject_id: int = Field(gt=0)
    invoice_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    page_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def _invoice_lines(page: "PageObject") -> list[str]:
    """Keep the description of a single, physically separate four-cell price row."""
    cells: list[tuple[str, float, float]] = []

    def record(text: str, cm: list[float], tm: list[float], _font: object, _size: float) -> None:
        if text.strip():
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            cells.append((normalize(text), x, y))

    def visible(xs: tuple[float, ...], ys: tuple[float, ...]) -> bool:
        # Text origins and both boxes share page coordinates, even on offset pages.
        try:
            boxes = (page.mediabox, page.cropbox)
        except TypeError:  # Missing or malformed page bounds.
            return False
        return all(
            box.left <= x < box.right and box.bottom <= y < box.top
            for box in boxes
            for x, y in zip(xs, ys, strict=True)
        )

    text = page.extract_text(visitor_text=record) or ""
    lines = [normalize(line) for line in text.splitlines() if line.strip()]
    # Only the printed columns can authorize removing numbers. A suffix in
    # free text, even one that looks like a price, remains part of the name.
    header = None
    priced = None
    for i in range(len(cells) - 3):
        first = cells[i][0]
        if first != "DESCRIPTION" and not first.startswith(("APPLICATION ", "- ")):
            continue
        values, xs, ys = zip(*cells[i : i + 4], strict=True)
        if max(ys) - min(ys) > 1 or not xs[0] < xs[1] < xs[2] < xs[3]:
            continue
        if values == ("DESCRIPTION", "QTY", "UNIT PRICE", "TOTAL"):
            if not visible(xs, ys):
                return []
            header = (xs, ys[0])
            continue
        if not header:
            continue
        # Right-aligned prices can start a little left of their labels.
        # Each value must still sit under its own column, below the header.
        # The last column ends half a header gap to the right of TOTAL.
        (left, quantity, price, amount), top = header
        _, qty, unit, total = values
        if (
            priced
            or not visible(xs, ys)
            or ys[0] >= top
            or abs(xs[0] - left) > 1
            or not quantity <= xs[1] < (quantity + price) / 2 < xs[2] < (price + amount) / 2 < xs[3]
            or xs[3] >= amount + (amount - price) / 2
            or qty != "1"
            or unit != total
            or not re.fullmatch(r"IDR [0-9]{1,3}(?:,[0-9]{3})*", unit)
        ):
            return []
        priced = values
    if priced:
        # pypdf may split all four cells or join them on the same line.
        # Match the entire row uniquely before retaining its leftmost cell.
        row = " ".join(priced)
        matches = [
            (i, end)
            for i, line in enumerate(lines)
            if line.startswith(priced[0])
            for end in range(i + 1, min(i + 4, len(lines)) + 1)
            if " ".join(lines[i:end]) == row
        ]
        if len(matches) != 1:
            return []
        start, end = matches[0]
        lines[start:end] = [priced[0]]
    return lines


def names_on_invoice(data: bytes, number: str, principal: str, member: str, visa_type: str) -> bool:
    """Both complete names must be separate beneficiaries of the same typed service."""
    from io import BytesIO

    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        pdf = PdfReader(BytesIO(data))
        if pdf.is_encrypted or len(pdf.pages) != 1:
            return False
        lines = _invoice_lines(pdf.pages[0])
    except (ValueError, PdfReadError):
        return False
    # pypdf 7.2+ may print adjacent cells on the same line. Accept only the
    # complete known header and number field. Never search for a substring
    # or let an unrelated payment reference override a different number.
    expected = normalize(number)
    labels = [i for i, line in enumerate(lines) if re.match(r"^INVOICE (?:NO\b|NUMBER\b|#)", line)]
    if len(labels) > 1 or not expected:
        return False
    if labels:
        i = labels[0]
        if lines[i] == f"INVOICE NO. {expected}":
            lines[i] = expected
        elif lines[i] != "INVOICE NO." or lines[i + 1 : i + 2] != [expected]:
            return False
    elif lines[1:3] != [expected, "BILL TO"]:
        # A legacy bare number is valid only between the title and billing block.
        return False
    lines = ["DESCRIPTION" if s == "DESCRIPTION QTY UNIT PRICE TOTAL" else s for s in lines]
    if (
        not lines
        or lines[0] != "INVOICE"
        or lines.count("INVOICE") != 1
        or lines.count(expected) != 1
        or lines.count("BILL TO") != 1
        or lines.count("DESCRIPTION") != 1
        or lines.index("BILL TO") >= lines.index("DESCRIPTION")
        or lines.index(expected) >= lines.index("DESCRIPTION")
        or not principal
        or not member
        or principal == member
    ):
        return False
    bill_to = lines.index("BILL TO") + 1
    if lines[bill_to : bill_to + 1] != [principal]:
        return False
    sections = [
        i
        for i, s in enumerate(lines)
        if re.fullmatch(r"APPLICATION " + re.escape(visa_type) + r" [A-Z ]*VISA(?: - [A-Z ]+)?", s)
    ]
    if len(sections) != 1 or sections[0] <= lines.index("DESCRIPTION"):
        return False
    names = []
    for s in lines[sections[0] + 1 :]:
        if not s.startswith("- "):
            break
        names.append(s[2:])
    return len(names) == 2 and set(names) == {principal, member}


async def original_revision(drive, fid, meta, data, issued):
    revision_id = meta.get("headRevisionId") or ""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,256}", revision_id):
        return False
    try:
        revision = await drive.get_file_revision(fid, revision_id)
    except HttpError as exc:
        from backend.services.crm.issued_visa_delivery import drive_rate_limited

        if exc.resp.status == 404 or (exc.resp.status == 403 and not drive_rate_limited(exc)):
            return False
        raise
    try:
        when = datetime.fromisoformat(revision["modifiedTime"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False
    return (
        revision.get("id") == revision_id
        and when.tzinfo is not None
        and when.astimezone(ZoneInfo("Asia/Makassar")).date() < issued
        and revision.get("md5Checksum") == hashlib.md5(data, usedforsecurity=False).hexdigest()
    )


async def verified_family_invoice(conn, drive, req, grant, target, people, possible) -> bool:
    from backend.services.crm.issued_visa_delivery import calendar, compatible, evidence_metadata

    claim = req.family_invoice
    owner = (req.client_id, req.family_member_id)
    if (
        not owner[1]
        or possible != {owner}
        or req.action != "archive_only"
        or req.practice_id is not None
        or target["passport"]
        or target["scan"]
        or normalize(target["name"]) != grant["name"]
        or any(
            calendar(target[k]) != date.fromisoformat(grant["birth_date"])
            for k in ("dob", "dob2")
            if target[k]
        )
        or (
            target["passport_expiry"]
            and str(target["passport_expiry"]) != grant.get("passport_expiry")
        )
    ):
        return False
    principal = next((p for p in people if (p["cid"], p["fid"]) == (owner[0], None)), None)
    if not principal:
        return False
    subs = await identified_household_passport(
        conn, req.client_id, grant["passport"], claim.page_sha256
    )
    if (
        len(subs) != 1
        or subs[0]["id"] != claim.subject_id
        or not subs[0]["matches_original"]
        or subs[0]["disputed"]
        or subs[0]["another_household"]
        or normalize(subs[0]["display_name"]) != grant["name"]
        or calendar(subs[0]["date_of_birth"]) != date.fromisoformat(grant["birth_date"])
    ):
        return False
    records = await conn.fetch(
        """SELECT i.id, i.invoice_number, i.drive_file_id, i.practice_id, pt.code, c.google_drive_folder_id AS root_id
              FROM invoices i JOIN practices p ON p.id=i.practice_id AND p.client_id=i.client_id
              JOIN practice_types pt ON pt.id=p.practice_type_id JOIN clients c ON c.id=p.client_id AND c.deleted_at IS NULL
              JOIN client_family_members f ON f.id=$2 AND f.client_id=p.client_id
              WHERE p.client_id=$1 AND p.family_member_id IS NULL AND p.status<>'cancelled'
              AND p.documents->'invoice'->>'invoice_drive_id'=i.drive_file_id
              AND p.documents->'invoice'->>'invoice_number'=i.invoice_number
              AND (f.created_at AT TIME ZONE 'Asia/Makassar')::date <= $3::date
              AND (i.generated_at AT TIME ZONE 'Asia/Makassar')::date <= $3::date
              AND (p.created_at AT TIME ZONE 'Asia/Makassar')::date <= $3::date ORDER BY i.id LIMIT 17""",
        *owner,
        date.fromisoformat(grant["issue_date"]),
    )
    if len(records) > 16:
        return False
    matches = []
    for row in records:
        if not compatible(row["code"], grant["visa_type"]):
            continue
        fid = row["drive_file_id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{12,160}", fid or ""):
            return False
        meta = await evidence_metadata(drive, fid)
        if (
            meta.get("trashed") is not False
            or meta.get("mimeType") != "application/pdf"
            or not 0 < int(meta.get("size") or 0) <= 16 * 1024 * 1024
        ):
            return False
        root = row["root_id"]
        parents = meta.get("parents") or []
        if (
            not re.fullmatch(r"[a-zA-Z0-9_-]{12,160}", root or "")
            or len(parents) != 1
            or not re.fullmatch(r"[a-zA-Z0-9_-]{12,160}", parents[0] or "")
            or not any(
                owner.get("emailAddress", "").lower().endswith("@balizero.com")
                for owner in meta.get("owners", [])
            )
        ):
            return False
        if parents != [root]:
            folder = await evidence_metadata(drive, parents[0])
            if (
                folder.get("trashed") is not False
                or folder.get("parents") != [root]
                or folder.get("mimeType") != "application/vnd.google-apps.folder"
            ):
                return False
        data = await drive.download_file_content(fid)
        if len(data) != int(meta["size"]) or not await original_revision(
            drive, fid, meta, data, date.fromisoformat(grant["issue_date"])
        ):
            return False
        principal_name = normalize(principal["name"])
        if await asyncio.to_thread(
            names_on_invoice,
            data,
            row["invoice_number"],
            principal_name,
            grant["name"],
            grant["visa_type"],
        ):
            matches.append((row["id"], hashlib.sha256(data).hexdigest()))
    return matches == [(claim.invoice_id, claim.invoice_sha256)]

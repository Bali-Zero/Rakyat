"""Read a KITAS holder's labeled identity without joining evidence across pages."""

from __future__ import annotations

import io
import re

_NAME = re.compile(r"^(?:full name|name|nama lengkap|nama)(?=$|[\s:\-])[ \t:\-]*(.*)$", re.I)
_PASSPORT = re.compile(
    r"^(?:passport (?:no\.?|number)|(?:nomor|no\.?) paspor|paspor (?:no\.?|number))(?=$|[\s:\-])[ \t:\-]*(.*)$",
    re.I,
)
_NUMBER = re.compile(r"(?=[A-Z0-9]*[0-9])[A-Z0-9]{6,9}", re.ASCII)
_DATE = r"(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{4}|\d{4}-\d{2}-\d{2})"


def portal_page(text: str) -> bool:
    lower = text.casefold()
    return (
        "informasi izin tinggal" in lower
        and "personal information" in lower
        and "passport (or other travel document) information" in lower
    )


def labeled_holder(pages: list[str]) -> tuple[tuple[str, int] | None, tuple[str, int] | None]:
    names: dict[str, tuple[str, int]] = {}
    numbers: set[str] = set()
    pairs: list[tuple[str, int]] = []
    ambiguous = False
    for page_no, text in enumerate(pages, 1):
        lines = [line.strip() for line in text.splitlines()]
        portal = portal_page(text)
        page_names: set[str] = set()
        page_numbers: set[str] = set()
        for i, line in enumerate(lines):
            name_label = _NAME.fullmatch(line)
            number_label = _PASSPORT.fullmatch(line)
            if not (name_label or number_label):
                continue
            label = name_label or number_label
            assert label is not None
            following = lines[i + 1] if i + 1 < len(lines) else ""
            value = label[1].strip() or following
            if name_label:
                if portal and re.fullmatch(r"date of issue(?:\s+.*)?", value, re.I):
                    value = re.split(r"\s+" + _DATE + r"\b", following, maxsplit=1)[0]
                # A missing holder or another column header is not a name.
                if (
                    not value
                    or not any(c.isalpha() for c in value)
                    or not all(c.isalpha() or c in " .,'’‐-" for c in value)
                    or re.search(
                        r"\b(?:passport|paspor|nationality|kewarganegaraan|date|expiry|sponsor|address|full name|permit|of birth)\b",
                        value,
                        re.I,
                    )
                ):
                    ambiguous = True
                    continue
                key = " ".join(value.casefold().split())
                page_names.add(key)
                names.setdefault(key, (value, page_no))
            else:
                if portal and value.casefold() == "address":
                    value = following.split(maxsplit=1)[0] if following else ""
                number = value.upper()
                if not value.isascii() or not _NUMBER.fullmatch(number):
                    ambiguous = True
                    continue
                page_numbers.add(number)
                numbers.add(number)
        if len(page_names) == len(page_numbers) == 1:
            pairs.append((next(iter(page_numbers)), page_no))
    name = next(iter(names.values())) if len(names) == 1 else None
    number = pairs[0] if name and pairs and len(numbers) == 1 and not ambiguous else None
    if name and number:
        name = name[0], number[1]
    return name, number


def passport_expiry(text: str) -> str | None:
    dates = re.findall(
        r"(?im)^(?:passport (?:expiry(?: date)?|valid until)|(?:masa berlaku|berlaku sampai) pas+por[t]?)"
        r"[ \t:\-]*(?:\n[ \t]*)?(" + _DATE + r")\b",
        text,
    )
    if portal_page(text):
        block = re.split(
            r"passport \(or other travel document\) information", text, maxsplit=1, flags=re.I
        )[1]
        dates += re.findall(
            r"(?im)^date of expiry[ \t:\-]*(?:\n(?:MALE|FEMALE)?[ \t]*)?(" + _DATE + r")\b", block
        )
    return dates[0] if len(set(dates)) == 1 else None


async def recheck_portal_passport(png, observations, recognize):
    """Re-read only the value box beneath a single portal passport label.

    Accept an independently legible identifier only if it exactly agrees with
    the original ASCII run. A changed digit, another label or an OCR failure
    keeps the original ambiguous text for review.
    """
    if not portal_page(" ".join(o["text"] for o in observations)):
        return observations
    labels = [o for o in observations if o["text"].strip().casefold() == "passport no."]
    if len(labels) != 1:
        return observations
    label = labels[0]
    below = [
        o
        for o in observations
        if abs(o["x"] - label["x"]) <= 0.02 and label["y"] < o["y"] <= label["y"] + 2 * label["h"]
    ]
    if len(below) != 1:
        return observations
    box = below[0]
    noisy = re.fullmatch(r"([A-Z0-9]{6,9})[^\x00-\x7f]{1,4}", box["text"].strip())
    if not noisy or not _NUMBER.fullmatch(noisy[1]):
        return observations
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(png)) as image:
            w, h = image.size
            bounds = (
                int(box["x"] * w) - 3,
                int(box["y"] * h) - 2,
                int((box["x"] + box["w"]) * w) + 4,
                int((box["y"] + box["h"]) * h) + 3,
            )
            if not (0 < bounds[2] - bounds[0] <= 768 and 0 < bounds[3] - bounds[1] <= 192):
                return observations
            crop = image.crop(bounds).convert("RGB")
            scaled = crop.resize((3 * crop.width, 3 * crop.height), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            ImageOps.expand(scaled, border=20, fill="white").save(buf, format="PNG")
        secondary = (await recognize(buf.getvalue()))["observations"]
    except (OSError, RuntimeError, ValueError, TimeoutError):
        return observations
    if len(secondary) != 1 or secondary[0]["text"].strip() != noisy[1]:
        return observations
    return [{**o, "text": noisy[1]} if o is box else o for o in observations]


def name_key(value: str) -> str:
    return " ".join(value.casefold().split())


async def canonical_match(conn, name: str, passport: str) -> dict:
    """Look up one verified holder in Kita. Never create or update a record."""
    if not _NUMBER.fullmatch(passport) or not 1 <= len(name.strip()) <= 200:
        return {"state": "invalid"}
    rows = await conn.fetch(
        r"""SELECT id, uuid, full_name,
            custom_fields #>> '{identity_backfill,passport_number,verified}' AS verified
            FROM clients WHERE deleted_at IS NULL
              AND upper(regexp_replace(passport_number, '[\s./-]', '', 'g')) = $1 LIMIT 2""",
        passport,
    )
    if not rows:
        return {"state": "not_found"}
    if len(rows) != 1:
        return {"state": "ambiguous"}
    row = rows[0]
    if name_key(name) != name_key(row["full_name"] or ""):
        return {"state": "name_conflict"}
    if row["verified"] not in (None, "true") or not row["uuid"]:
        return {"state": "unverified"}
    return {"state": "exact", "id": row["id"], "uuid": str(row["uuid"])}

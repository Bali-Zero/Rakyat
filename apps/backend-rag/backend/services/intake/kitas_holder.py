"""Read a stay permit holder's stated identity without joining evidence across pages."""

from __future__ import annotations

import hashlib
import hmac
import io
import re
import secrets

# The permits whose holder is confirmed in Kita, by every name the pipeline gives them.
PERMIT_DOC_TYPES = frozenset({"kitas", "itas", "kitas_card", "itap", "itk"})

_NAME = re.compile(r"^(?:full name|name|nama lengkap|nama)(?=$|[\s:\-])[ \t:\-]*(.*)$", re.I)
_PASSPORT = re.compile(
    r"^(?:passport (?:no\.?|number)|(?:nomor|no\.?) paspor|paspor (?:no\.?|number))(?=$|[\s:\-])[ \t:\-]*(.*)$",
    re.I,
)
_NUMBER = re.compile(r"(?=[A-Z0-9]*[0-9])[A-Z0-9]{6,9}", re.ASCII)
# The official electronic permit prints each label in English and then, mostly, in Indonesian;
# the value follows either of them. The holder's name can be a title with no label.
_PERMIT_NUMBER = re.compile(r"^permit number\s*:\s*\S.*$", re.I)
_PERMIT_EXPIRY = re.compile(r"^stay(?:/multiple entries)? permit expiry\b.*$", re.I)
_PERMIT_NAME = (r"full name", r"nama lengkap")
_PERMIT_PASSPORT = (r"passport number", r"nomor paspor")
_NOT_A_HOLDER = re.compile(
    r"\b(?:p\.?t|cv|permit|stay|residence|izin|tinggal|terbatas|tetap|kunjungan|ele[ck]troni[ck]"
    r"|immigration|imigrasi|republic|republik|indonesia|kementerian|ministry|direktorat|jenderal"
    r"|directorate|general|kantor|office|sponsor|penjamin|passport|paspor|nationality|name|nama)\b",
    re.I,
)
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


def _permit_value(lines: list[str], labels: tuple[str, str]) -> tuple[str | None, set[int]]:
    """The value of a label the page prints once per language, and the lines that label took."""
    found = [
        [(i, m[1] or "") for i, line in enumerate(lines) if (m := re.fullmatch(form, line, re.I))]
        for form in (rf"{label}(?:\s*:\s*(.*))?" for label in labels)
    ]
    english, indonesian = found
    if len(english) != 1 or len(indonesian) > 1:
        return None, set()
    at = english[0][0]
    if indonesian and indonesian[0][0] != at + 1:
        return None, set()
    taken = {i for i, _ in english + indonesian}
    values = {value for _, value in english + indonesian if value}
    after = max(taken) + 1
    if not values and after < len(lines) and lines[after].startswith(":"):
        values = {lines[after][1:].strip()}
    return (values.pop() if len(values) == 1 else None), taken


def _permit_page(text: str) -> tuple[str, str] | None:
    lines = [line for raw in text.splitlines() if (line := raw.strip())]
    permits = [i for i, line in enumerate(lines) if _PERMIT_NUMBER.fullmatch(line)]
    number, number_at = _permit_value(lines, _PERMIT_PASSPORT)
    name, name_at = _permit_value(lines, _PERMIT_NAME)
    if len(permits) != 1 or portal_page(text) or not number:
        return None
    # Any other name or passport label is somebody else, or a page this rule does not know.
    labels = {
        i for i, line in enumerate(lines) if _NAME.fullmatch(line) or _PASSPORT.fullmatch(line)
    }
    if labels - number_at - name_at:
        return None
    at = permits[0]
    if not name_at and 0 < at < len(lines) - 1 and _PERMIT_EXPIRY.fullmatch(lines[at + 1]):
        name = lines[at - 1]
    if (
        not name
        or len(name.split()) < 2
        or not all(c.isalpha() or c in " .,'’‐-" for c in name)
        or _NOT_A_HOLDER.search(name)
        or not _NUMBER.fullmatch(number.upper())
    ):
        return None
    return name, number.upper()


def permit_holder(pages: list[str]) -> tuple[str, str, int] | None:
    """Name, passport number and page of the one holder of an official electronic permit.

    Every page that carries a permit number or a holder label has to state the same holder:
    a file with two people, or with a page that cannot be read whole, states nobody.
    """
    stated: dict[tuple[str, str], tuple[str, str, int]] = {}
    for page_no, text in enumerate(pages, 1):
        lines = [line.strip() for line in text.splitlines()]
        if not any(p.fullmatch(x) for p in (_PERMIT_NUMBER, _NAME, _PASSPORT) for x in lines):
            continue
        holder = _permit_page(text)
        if holder is None:
            return None
        stated.setdefault((name_key(holder[0]), holder[1]), (*holder, page_no))
    return next(iter(stated.values())) if len(stated) == 1 else None


def permit_expiry(text: str) -> str | None:
    block = re.split(
        r"personal information|passport \(or other travel document\) information",
        text,
        maxsplit=1,
        flags=re.I,
    )[0]
    # Read both values together on grouped headers; the first is the start date.
    grouped = r"(?im)^[ \t]*valid from[ \t:]+valid until[ \t:\-]*(?:\n[ \t]*)?"
    dates = re.findall(grouped + _DATE + r"[ \t]+(" + _DATE + r")[ \t]*$", block)
    standalone = re.sub(grouped + r"[^\n]*", "", block)
    dates += re.findall(
        r"(?im)(?:^|[ \t])valid until[ \t:\-]*(?:\n[ \t]*)?(" + _DATE + r")\b", standalone
    )
    return dates[0] if len(set(dates)) == 1 else None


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
        # A separate residence section ends a sequential passport column.
        # Grouped headings on the same OCR line introduce all columns together.
        block = re.split(r"(?im)\n[ \t]*residence information[ \t]*$", block, maxsplit=1)[0]
        if re.match(r"[ \t]+residence information\b", block, re.I):
            # In a three-column row, the sex value in the personal column
            # anchors the following date in the passport column.
            pattern = r"(?im)^date of expiry[ \t:\-]*\n[ \t]*(?:MALE|FEMALE)[ \t]+"
        else:
            pattern = r"(?im)^date of expiry[ \t:\-]*(?:\n[ \t]*)?"
        dates += re.findall(pattern + "(" + _DATE + r")\b", block)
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


def letters(value: str) -> str:
    """A name without spaces and punctuation: OCR often joins two words."""
    return "".join(c for c in value.casefold() if c.isalpha())


def name_key(value: str) -> str:
    return " ".join(value.casefold().split())


def _challenge_key(service_key: str, nonce: str) -> bytes:
    return hmac.digest(
        service_key.encode(), b"kita-kitas-holder-v1:" + nonce.encode("ascii"), "sha256"
    )


def _name_tag(key: bytes, passport: str, name: str) -> str:
    return hmac.digest(
        key, passport.encode("ascii") + b"\0" + name_key(name).encode(), "sha256"
    ).hex()


def holder_proofs(service_key: str, name: str, passport: str) -> dict[str, str] | None:
    """Only per-request keyed proofs cross Pro -> Kita at routing time."""
    if not passport.isascii():
        return None
    passport = re.sub(r"[\s./-]", "", passport.upper())
    if not _NUMBER.fullmatch(passport) or not 1 <= len(name.strip()) <= 200:
        return None
    nonce = secrets.token_hex(16)
    key = _challenge_key(service_key, nonce)
    return {
        "nonce": nonce,
        "passport_tag": hashlib.sha256(passport.encode("ascii") + key).hexdigest(),
        "holder_tag": _name_tag(key, passport, name),
    }


async def canonical_match(
    conn, service_key: str, nonce: str, passport_tag: str, holder_tag: str
) -> dict:
    """Compare on Kita; the database receives only a one-request salt and digest."""
    key = _challenge_key(service_key, nonce)
    rows = await conn.fetch(
        r"""SELECT id, uuid, full_name,
            upper(regexp_replace(passport_number, '[\s./-]', '', 'g')) AS normalized_passport,
            custom_fields #>> '{identity_backfill,passport_number,verified}' AS verified
            FROM clients WHERE deleted_at IS NULL AND passport_number IS NOT NULL
              AND encode(sha256(convert_to(upper(regexp_replace(passport_number, '[\s./-]', '', 'g')), 'UTF8')
                           || $1::bytea), 'hex') = $2 LIMIT 2""",
        key,
        passport_tag,
    )
    if not rows:
        return {"state": "not_found"}
    if len(rows) != 1:
        return {"state": "ambiguous"}
    row = rows[0]
    if not hmac.compare_digest(
        _name_tag(key, row["normalized_passport"], row["full_name"] or ""), holder_tag
    ):
        return {"state": "name_conflict"}
    if row["verified"] not in (None, "true") or not row["uuid"]:
        return {"state": "unverified"}
    return {"state": "exact", "id": row["id"], "uuid": str(row["uuid"])}

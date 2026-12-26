"""
Knowledge Base - Visa Types Router
Professional visa cards for Bali Zero

Provides endpoints for:
- Listing all visa types
- Getting individual visa details
- Filtering by category
"""

import json
import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from backend.app.dependencies import get_database_pool as get_db_pool
from backend.app.routers.team_activity import get_admin_user
from backend.app.utils.json_utils import to_jsonb
from backend.core.cache import invalidate_cache

router = APIRouter(prefix="/api/knowledge/visa", tags=["knowledge-visa"])


# =============================================================================
# Pydantic Models
# =============================================================================


class VisaTypeBase(BaseModel):
    """Base visa type model"""

    code: str
    name: str
    category: str
    duration: str | None = None
    extensions: str | None = None
    total_stay: str | None = None
    renewable: bool = False
    processing_time_normal: str | None = None
    processing_time_express: str | None = None
    processing_timeline: dict | None = None
    cost_visa: str | None = None
    cost_extension: str | None = None
    cost_details: dict | None = None
    requirements: list[str] = []
    restrictions: list[str] = []
    allowed_activities: list[str] = []
    benefits: list[str] = []
    process_steps: list[str] = []
    tips: list[str] = []
    foreign_eligible: bool = True
    metadata: dict | None = None


class VisaTypeResponse(VisaTypeBase):
    """Response model with ID and timestamps"""

    id: int
    last_updated: datetime | None = None
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class VisaTypeListResponse(BaseModel):
    """List response with pagination info"""

    items: list[VisaTypeResponse]
    total: int
    categories: list[str]


class VisaTypeCreate(VisaTypeBase):
    """Create model"""

    pass


# =============================================================================
# Endpoints
# =============================================================================


def _is_retired(metadata: object) -> bool:
    """True iff the row's metadata carries `retired: true` (dict, or a JSON string)."""
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except ValueError:
            return False
    return isinstance(metadata, dict) and metadata.get("retired") is True


# =============================================================================
# Official-sheet projection
# =============================================================================
#
# Rows imported from a verified official sheet (law/<family>/<code>.json, written by
# visa_engine/families/importer.py into the Law columns of visa_types) carry the sheet in
# `law_card`. The importer never rewrites the legacy text columns, so those can contradict the
# sheet. The read routes serve two kinds of fact from the Law columns:
#   * the stay (duration, total_stay, extensions, renewable, metadata stay keys) and the sponsor,
#     for every single-entry verified row, because the columns state them uniformly;
#   * the list fields (requirements, restrictions, process_steps), ONLY for the code and field
#     pairs in _SHEET_LIST_FIELDS: each was checked against its sheet and its served text. The
#     lists of the other cards are not uniform (sections, alternative channels, conditions mixed
#     with prohibitions), so they are served as stored until a pair is reviewed and added.
# cost_visa, processing_time_*, allowed_activities, benefits and tips are never projected.
# Nothing in the database changes. Rows without a verified card, retired rows and multiple-entry
# stays are served as stored.

_ALL_LISTS = frozenset({"requirements", "restrictions", "process_steps"})
_REQ_RESTR = frozenset({"requirements", "restrictions"})
# Code -> the list fields served from the sheet. process_steps only where the stored steps were
# read against the sheet (the others store none). C7C stays out: its sheet carries the music-crew
# text of C7B under a talent-and-arts visa. Requirements only (restrictions stay stored) for C8A
# and C8B (the sheet gives no prohibition), C18 (its stored restrictions are the only list that
# says a sponsor is needed), C6 (stored "non-profit only"), E30A and E30B (stored "Dilarang
# bekerja", true per rule pack 037), and E31F, E31G and E31J: the stored text is the only served
# field saying a family permit does not allow work (E31J: the under-18 age limit too).
_SHEET_LIST_FIELDS: dict[str, frozenset[str]] = {
    **dict.fromkeys(("C1", "C22A", "D12"), _ALL_LISTS),
    **dict.fromkeys(
        (
            "C2",
            "C7A",
            "C7B",
            "C10",
            "C12",
            "C22B",
            "D1",
            "D2",
            "D3",
            "D7",
            "D14",
            "D17",
            "E31A",
        ),
        _REQ_RESTR,
    ),
    **dict.fromkeys(
        ("C6", "C8A", "C8B", "C18", "E30A", "E30B", "E31F", "E31G", "E31J"),
        frozenset({"requirements"}),
    ),
    # K2: the requirements of the E23 and E33 family (the stored list is the same three generic
    # lines), the prohibitions of A1 and B1 (their stored restrictions say nothing the sheet and the
    # stay fields do not).
    **dict.fromkeys(("E23", "E33", "E33E", "E33F", "E33G"), frozenset({"requirements"})),
    **dict.fromkeys(("B1",), frozenset({"restrictions"})),
}
# ADD mode: the stored restrictions stay (each says a true limit no other served field says:
# sponsor, eligibility, age, stay, "does not allow work") and the sheet's prohibitions follow them,
# once. A sheet sentence that carries its own exception ("terkecuali") is never appended: next to a
# plain stored ban it can be read as if the ban had that exception. So E31F, E31G and E31J get
# nothing, and E31E only the golden visa sentence. E30A and E30B are out for the same reason (their
# stored "except part-time"); A36 is out because its stored "Transit purposes" has no source.
_SHEET_RESTRICTIONS_ADD = frozenset({"A1", "A4", "A37", "B4", "C6", "C18", "E31E"})
_SHEET_LIST_CODES = frozenset(_SHEET_LIST_FIELDS)
# Prohibitions that the decree sets for a code and its official sheet leaves out. They follow the
# sheet's own, in the order of the decree: Keputusan Menteri Imigrasi dan Pemasyarakatan
# M.IP-08.GR.01.01 of 2 May 2025, annex, row of each code, "dilarang". The stored restrictions of
# these codes are not served while the sheet is usable, so migration 494 could not say them.
# The bans that the decree repeats for every code (stay beyond the permit) are not here.
_DECREE_RESTRICTIONS: dict[str, tuple[str, ...]] = {
    "C2": (
        "Dilarang melakukan pengawasan kegiatan produksi terhadap produsen/penjual (rapat, "
        "presentasi, paparan, melihat, atau sejenisnya) secara terus menerus",
        "Dilarang mengoperasikan, memperbaiki, atau memasang mesin",
    ),
    "C7A": ("Dilarang menjual barang atau jasa",),
    "C7B": (
        "Dilarang menjual barang atau jasa",
        "Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia",
    ),
    "C10": ("Dilarang menjual barang atau jasa secara langsung",),
    "D7": (
        "Dilarang mempertunjukkan seni, budaya, atau perilaku yang tidak sesuai dengan peraturan "
        "perundang-undangan atau norma yang berlaku",
        "Dilarang menjual barang atau jasa",
    ),
}
_VERIFIED_CARD = "VERIFIED_FROM_SOURCE"

# The two bans the decree repeats on most codes (same decree, same annex, column "Larangan"), said
# once at the END of the restrictions of any row but a retired one, whatever its sheet, STAY first,
# then OTHER. The codes are listed, never guessed from the text. A code that already says the ban in its own
# words is in the *_SAID sets and gets nothing; a sentence already in the list is not added again.
# E32E-E32H have no STAY ban in the decree. Only E codes have OTHER, all with its exception (the one
# of E35A is on page 80, a scan without text). Codes that the decree does not list (KITAP-*, D7A,
# D7B, D8A, D8B, BRIDGING) are in neither set, nor is E28G, which it lists and we retired. The
# exception may stand next to "No work permitted": it is the decree's own and speaks of a request to
# the immigration office, not of work allowed.
_DECREE_STAY_CODES = frozenset(
    "A1 A36 A37 A4 B1 B4 C1 C10 C10A C11 C11A C12 C13 C14 C15 C16 C17 C18 C19 C2 C20 C21 C22 "
    "C22A C22B C3 C4 C5 C5A C6 C7 C7A C7B C7C C8 C8A C8B C9 C9A C9B D1 D12 D14 D17 D2 D3 D4 "
    "D7 D8 E23 E23A E23U E23V E23X E23Y E25 E25A E25B E25C E25D E25E E25F E26 E27 E28 E28A "
    "E28B E28C E28D E28E E28F E29 E30 E30A E30B E30E E30F E31 E31A E31B E31C E31D E31E E31F "
    "E31G E31H E31J E32 E32A E32B E32C E32D E33 E33A E33B E33C E33D E33E E33F E33G E34 E35 "
    "E35A F1 F4".split()
)
_DECREE_OTHER_CODES = frozenset(
    "E23 E23A E23U E23V E23X E23Y E25 E25A E25B E25C E25D E25E E25F E26 E27 E28 E28A E28B "
    "E28C E28D E28E E28F E29 E30 E30A E30B E30E E30F E31 E31A E31B E31C E31D E31E E31F E31G "
    "E31H E31J E32 E32A E32B E32C E32D E32E E32F E32G E32H E33 E33A E33B E33C E33D E33E E33F "
    "E33G E34 E35 E35A".split()
)
_STAY_SAID = frozenset(
    "E28A E28B E28C E28D E28F E30A E30B E31A E31C E31D E33A E33B E33C E33E E33G".split()
)
_OTHER_SAID = frozenset("E28B E28C E28D E28F".split())
# Codes whose served restrictions are in English; every other code of the table is Indonesian.
_COMMON_SENTENCE_EN = frozenset(
    "A1 A36 A37 C11 C11A C13 C14 C15 C16 C17 C18 C19 C20 C21 C22 C5 C6 C7 C8 C8A C8B D4 D8 "
    "E23X E28 E28A E31 E31B E31C E31D E31E E31F E31G E31H E31J E33E E33F E33G".split()
)
_STAY_SENTENCE = {
    "en": "Must not stay in Indonesia beyond the period of the stay permit",
    "id": "Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggalnya",
}
_OTHER_SENTENCE = {
    "en": (
        "Must not carry out other activities than those of this visa, unless a request to "
        "combine or change the type of activity has been made"
    ),
    "id": (
        "Dilarang melakukan kegiatan lain selain jenis kegiatannya sesuai dengan uraian "
        "kegiatan dan haknya, kecuali telah melakukan pengajuan rangkap jenis kegiatan atau "
        "perubahan jenis kegiatan"
    ),
}


def _common_sentences(code: str, present: list[str]) -> list[str]:
    """The decree's STAY and OTHER bans this code still lacks, in that order."""
    lang = "en" if code in _COMMON_SENTENCE_EN else "id"
    seen = {_norm(t) for t in present}
    wanted = []
    if code in _DECREE_STAY_CODES and code not in _STAY_SAID:
        wanted.append(_STAY_SENTENCE[lang])
    if code in _DECREE_OTHER_CODES and code not in _OTHER_SAID:
        wanted.append(_OTHER_SENTENCE[lang])
    return [t for t in wanted if _norm(t) not in seen]


def _as_dict(value: object) -> dict | None:
    """A jsonb column arrives as a dict or, on a pool without the codec, as a JSON string."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    return value if isinstance(value, dict) else None


def _row_get(row, key: str):
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


def _law_card(row) -> dict | None:
    """The verified official sheet of this row, or None when the row has no usable one."""
    card = _as_dict(_row_get(row, "law_card"))
    if card is None or card.get("status") != _VERIFIED_CARD:
        return None
    # A retired row (E28G) is "not a current visa": its stored text says so, so it is never
    # rewritten with the sheet's requirements.
    if _is_retired(_row_get(row, "metadata")):
        return None
    return card


def _str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [v.strip() for v in value if isinstance(v, str) and v.strip()]


def _days_text(days: int) -> str:
    return f"{days} day" if days == 1 else f"{days} days"


def _is_multiple_entry(row, card: dict) -> bool:
    entry = str(_row_get(row, "entry_type") or card.get("entry") or "")
    return entry.upper() == "MULTIPLE"


def _stay_fields(row, card: dict) -> dict:
    """duration / extensions / total_stay / renewable, said only as far as the Law columns say it.

    A multiple-entry visa carries no validity and no per-entry wording in these columns, so none
    of its stay fields is projected: they are served as stored."""
    out: dict = {}
    if _is_multiple_entry(row, card):
        return out
    initial = _row_get(row, "initial_stay_days")
    extendable = _row_get(row, "extendable")
    total_days = _row_get(row, "max_total_days")
    total_months = _row_get(row, "max_total_months")
    total = (
        _days_text(total_days)
        if total_days
        else (f"{total_months} months" if total_months else None)
    )
    if initial:
        duration = _days_text(initial)
        if extendable is True:
            duration += f", extendable up to {total} in total" if total else ", extendable"
        elif extendable is False:
            duration += ", not extendable"
        out["duration"] = duration
    if extendable is not None:
        out["extensions"] = "Extendable" if extendable else "Not extendable"
        out["renewable"] = bool(extendable)
    if total:
        out["total_stay"] = total
    return out


_GENERIC_SECTION = "pengajuan visa (berkas elektronik)"


def _requirement_texts(card: dict) -> list[str]:
    """requirements_verbatim texts, prefixed "section: text" when the section is not the generic
    one (C22A's "Persyaratan Khusus" item)."""
    texts = []
    for item in card.get("requirements_verbatim") or []:
        text = item.get("text") if isinstance(item, dict) else item
        if not isinstance(text, str) or not text.strip():
            continue
        section = item.get("section") if isinstance(item, dict) else None
        if isinstance(section, str) and section.strip() and _norm(section) != _GENERIC_SECTION:
            text = f"{section.strip()}: {text.strip()}"
        texts.append(text.strip())
    return texts


def _law_metadata(row, card: dict, metadata: object) -> dict | None:
    """Legacy metadata with the keys the sheet governs overridden by the Law columns."""
    merged = dict(_as_dict(metadata) or {})
    initial = _row_get(row, "initial_stay_days")
    total_days = _row_get(row, "max_total_days")
    total_months = _row_get(row, "max_total_months")
    extendable = _row_get(row, "extendable")
    sponsor = _row_get(row, "sponsor")
    if not _is_multiple_entry(row, card):
        if initial:
            merged["initial_stay"] = _days_text(initial)
        if total_days:
            merged["max_stay"] = _days_text(total_days)
        elif total_months:
            merged["max_stay"] = f"{total_months} months"
        if extendable is not None:
            merged["extendable"] = bool(extendable)
    # `sponsor_required` is a boolean in the public contract: the sheet's own stated boolean, or
    # the legacy value when the card lacks one. The law column goes in the additive `sponsor` key
    # so the exceptions (CONDITIONAL) are not lost.
    stated = (card.get("sponsor_required") or {}) if isinstance(card, dict) else {}
    stated = stated.get("as_stated_boolean") if isinstance(stated, dict) else None
    if isinstance(stated, bool):
        merged["sponsor_required"] = stated
    if sponsor:
        merged["sponsor"] = sponsor
    return merged


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


_PROHIBITION = (
    "dilarang",
    "tidak diperkenankan",
    "tidak diizinkan",
    "tidak diperbolehkan",
    "tidak boleh",
    "tidak dapat digunakan",
    "harus dipertahankan",
)


def _restriction_texts(card: dict) -> list[str]:
    """The sheet items that state a prohibition. Some cards list what the visa allows, or a
    condition on a particular kind of traveller, under the prohibited heading; an item that
    carries no prohibition marker, or that copies allowed_activities/definition, is dropped."""
    allowed = [card.get("allowed_activities"), card.get("definition_verbatim")]
    allowed_norm = {_norm(a) for a in allowed if isinstance(a, str)}
    kept = []
    for item in _str_list(card.get("prohibited_or_conditions_verbatim")):
        low = _norm(item)
        if low in allowed_norm:
            continue
        if not any(w in low for w in _PROHIBITION):
            continue
        kept.append(item)
    return kept


_RP_AMOUNT = re.compile(r"\bRp\.?\s*\d", re.IGNORECASE)


def _states_a_fee(step: str) -> bool:
    return ("pnbp" in step.casefold() and any(c.isdigit() for c in step)) or bool(
        _RP_AMOUNT.search(step)
    )


def _process_steps(legacy: object) -> list[str] | None:
    """The stored steps minus the ones that state a fee amount (the sheet's PNBP governs the fee).
    None means: serve as stored."""
    if not isinstance(legacy, list):
        return None
    return [t for t in legacy if isinstance(t, str) and not _states_a_fee(t)]


# Sheet sentences that grant more than the decree: each is served, in its place, as the decree's
# own ban. D7: the official sheet lets the holder receive pay or facilities; the rights of D7 in the
# decree (Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025, annex,
# pages 32-33) give none, and its ban 4 (page 33) is "Bekerja dalam hubungan kerja dengan
# perorangan atau korporasi di Indonesia". The row stops granting the pay and keeps the ban; it
# never says the pay is banned, because the decree does not. Keyed on the code and the whole
# sentence: a new sheet text is served as written until someone reads it against the decree.
_SHEET_WIDER_THAN_DECREE: dict[str, dict[str, str]] = {
    "D7": {
        _norm(
            "Orang Asing dengan izin tinggal dari Visa D7 diperkenankan menerima imbalan atau "
            "fasilitas atas atas aktivitasnya. Namun dilarang bekerja dalam hubungan kerja dengan "
            "perorangan atau korporasi di Indonesia"
        ): "Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia",
    },
}


def _law_overrides(row) -> dict:
    """Response fields taken from the official sheet instead of the stored columns."""
    card = _law_card(row)
    if card is None:
        return {}
    out = _stay_fields(row, card)
    code = str(_row_get(row, "code") or "").upper()
    fields = _SHEET_LIST_FIELDS.get(code, frozenset())
    if "requirements" in fields:
        out["requirements"] = _requirement_texts(card)
    # When the sheet yields no prohibition, the stored restrictions stay.
    if "restrictions" in fields and (restrictions := _restriction_texts(card)):
        wider = _SHEET_WIDER_THAN_DECREE.get(code, {})
        restrictions = [wider.get(_norm(t), t) for t in restrictions]
        out["restrictions"] = [*restrictions, *_DECREE_RESTRICTIONS.get(code, ())]
    if code in _SHEET_RESTRICTIONS_ADD:
        stored = _row_get(row, "restrictions")
        if isinstance(stored, list):
            seen = {_norm(t) for t in stored if isinstance(t, str)}
            added = []
            for t in _restriction_texts(card):
                if _norm(t) not in seen and "terkecuali" not in _norm(t):
                    seen.add(_norm(t))
                    added.append(t)
            if added:
                out["restrictions"] = [*stored, *added]
    if "process_steps" in fields:
        steps = _process_steps(_row_get(row, "process_steps"))
        if steps is not None:
            out["process_steps"] = steps
    out["metadata"] = _law_metadata(row, card, _row_get(row, "metadata"))
    return out


# A second copy of our prices, left in `metadata` by the first seeds. Nothing reads it and nothing keeps it equal to the
# price list, so the public answer leaves it out: `cost_visa` is the price of the card.
_STORED_PRICE_KEYS = frozenset({"bali_zero_prices", "bali_zero_price"})


def _to_response(row, project_law: bool = False) -> VisaTypeResponse:
    """The one place a visa_types row becomes a response. Read routes pass project_law=True; PUT and
    POST return what was stored, so an admin sees what was written."""
    fields = {
        "id": row["id"],
        "code": row["code"],
        "name": row["name"],
        "category": row["category"] or "Other",
        "duration": row["duration"],
        "extensions": row["extensions"],
        "total_stay": row["total_stay"],
        "renewable": row["renewable"] or False,
        "processing_time_normal": row["processing_time_normal"],
        "processing_time_express": row["processing_time_express"],
        "processing_timeline": row["processing_timeline"],
        "cost_visa": row["cost_visa"],
        "cost_extension": row["cost_extension"],
        "cost_details": row["cost_details"],
        "requirements": row["requirements"] or [],
        "restrictions": row["restrictions"] or [],
        "allowed_activities": row["allowed_activities"] or [],
        "benefits": row["benefits"] or [],
        "process_steps": row["process_steps"] or [],
        "tips": row["tips"] or [],
        "foreign_eligible": row["foreign_eligible"]
        if row["foreign_eligible"] is not None
        else True,
        "metadata": row["metadata"],
        "last_updated": row["last_updated"],
        "created_at": row["created_at"],
    }
    if project_law:
        fields.update(_law_overrides(row))
        if metadata := _as_dict(fields["metadata"]):
            fields["metadata"] = {k: v for k, v in metadata.items() if k not in _STORED_PRICE_KEYS}
        # The decree's common bans do not depend on the sheet: any row but a retired one.
        if not _is_retired(row["metadata"]):
            code = str(row["code"] or "").upper()
            present = [t for t in fields["restrictions"] if isinstance(t, str)]
            if tail := _common_sentences(code, present):
                fields["restrictions"] = [*fields["restrictions"], *tail]
    return VisaTypeResponse(**fields)


@router.get("/", response_model=VisaTypeListResponse)
async def list_visa_types(
    category: str | None = None,
    pool=Depends(get_db_pool),
) -> VisaTypeListResponse:
    """
    List all visa types, optionally filtered by category.

    Categories: KITAS, KITAP, Tourist, Business, Social
    """
    async with pool.acquire() as conn:
        # Build query
        if category:
            query = """
                SELECT * FROM visa_types
                WHERE LOWER(category) = LOWER($1)
                ORDER BY
                    CASE category
                        WHEN 'KITAS' THEN 1
                        WHEN 'KITAP' THEN 2
                        WHEN 'Tourist' THEN 3
                        WHEN 'Business' THEN 4
                        ELSE 5
                    END,
                    name
            """
            rows = await conn.fetch(query, category)
        else:
            query = """
                SELECT * FROM visa_types
                ORDER BY
                    CASE category
                        WHEN 'KITAS' THEN 1
                        WHEN 'KITAP' THEN 2
                        WHEN 'Tourist' THEN 3
                        WHEN 'Business' THEN 4
                        ELSE 5
                    END,
                    name
            """
            rows = await conn.fetch(query)

        # Retired rows (metadata.retired = true, e.g. E28G: not a current visa) stay readable by
        # code but are not listed as products.
        rows = [row for row in rows if not _is_retired(row["metadata"])]

        # Get unique categories
        categories_query = "SELECT DISTINCT category FROM visa_types ORDER BY category"
        cat_rows = await conn.fetch(categories_query)
        categories = [r["category"] for r in cat_rows if r["category"]]

        items = [_to_response(row, project_law=True) for row in rows]

        return VisaTypeListResponse(items=items, total=len(items), categories=categories)


@router.get("/{visa_id}", response_model=VisaTypeResponse)
async def get_visa_type(visa_id: int, pool=Depends(get_db_pool)) -> VisaTypeResponse:
    """Get a specific visa type by ID"""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM visa_types WHERE id = $1", visa_id)

        if not row:
            raise HTTPException(status_code=404, detail="Visa type not found")

        return _to_response(row, project_law=True)


@router.get("/code/{code}", response_model=VisaTypeResponse)
async def get_visa_by_code(code: str, pool=Depends(get_db_pool)) -> VisaTypeResponse:
    """Get a specific visa type by code (e.g., 'C316', 'KITAS-INVESTOR')"""
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM visa_types WHERE UPPER(code) = UPPER($1)", code)

        if not row:
            raise HTTPException(status_code=404, detail=f"Visa type with code '{code}' not found")

        return _to_response(row, project_law=True)


class VisaTypeUpdate(BaseModel):
    """Update model - all fields optional"""

    name: str | None = None
    category: str | None = None
    duration: str | None = None
    extensions: str | None = None
    total_stay: str | None = None
    renewable: bool | None = None
    processing_time_normal: str | None = None
    processing_time_express: str | None = None
    processing_timeline: dict | None = None
    cost_visa: str | None = None
    cost_extension: str | None = None
    cost_details: dict | None = None
    requirements: list[str] | None = None
    restrictions: list[str] | None = None
    allowed_activities: list[str] | None = None
    benefits: list[str] | None = None
    process_steps: list[str] | None = None
    tips: list[str] | None = None
    foreign_eligible: bool | None = None
    metadata: dict | None = None


@router.put("/{visa_id}", response_model=VisaTypeResponse)
async def update_visa_type(
    visa_id: int,
    visa: VisaTypeUpdate,
    pool=Depends(get_db_pool),
    admin_user: dict = Depends(get_admin_user),
) -> VisaTypeResponse:
    """Update a visa type by ID (ADMIN ONLY)"""
    async with pool.acquire() as conn:
        # Check if exists
        existing = await conn.fetchrow("SELECT * FROM visa_types WHERE id = $1", visa_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Visa type not found")

        # Build dynamic update
        updates = []
        values = []
        param_idx = 1

        # Fields that are genuine JSONB (dict) columns and need to_jsonb()
        # serialization. requirements/restrictions/allowed_activities/
        # benefits/process_steps/tips are native Postgres `text[]` columns
        # (verified via information_schema, 2026-07-20) — NOT jsonb. Casting
        # them ::text::jsonb here was a hard Postgres type error ("column X
        # is of type text[] but expression is of type jsonb") that broke
        # every PUT touching those fields; they must be bound as plain
        # Python lists via the "else" branch below, same as migration_043's
        # proven-working direct UPDATE pattern.
        jsonb_fields = {
            "cost_details",
            "metadata",
        }

        for field, value in visa.model_dump(exclude_unset=True).items():
            if value is not None:
                # ::text::jsonb on JSONB fields — the app pools register a
                # jsonb codec (encoder=json.dumps); a bare param inferred as
                # jsonb from the column double-encodes to_jsonb()'s already-
                # serialized string into a jsonb string scalar.
                if field in jsonb_fields:
                    updates.append(f"{field} = ${param_idx}::text::jsonb")
                else:
                    updates.append(f"{field} = ${param_idx}")
                # Use to_jsonb for JSONB fields to handle Decimal/datetime
                if field in jsonb_fields:
                    values.append(to_jsonb(value))
                else:
                    values.append(value)
                param_idx += 1

        if not updates:
            raise HTTPException(status_code=400, detail="No fields to update")

        updates.append("last_updated = NOW()")
        values.append(visa_id)

        query = f"""
            UPDATE visa_types
            SET {", ".join(updates)}
            WHERE id = ${param_idx}
            RETURNING *
        """

        row = await conn.fetchrow(query, *values)

        await invalidate_cache("zantara:knowledge_visa:*")

        return _to_response(row)


@router.post("/", response_model=VisaTypeResponse)
async def create_visa_type(
    visa: VisaTypeCreate,
    pool=Depends(get_db_pool),
    admin_user: dict = Depends(get_admin_user),
) -> VisaTypeResponse:
    """Create a new visa type (ADMIN ONLY — requires auth)"""
    async with pool.acquire() as conn:
        # Check if code already exists
        existing = await conn.fetchval(
            "SELECT id FROM visa_types WHERE UPPER(code) = UPPER($1)",
            visa.code,
        )
        if existing:
            raise HTTPException(
                status_code=400,
                detail=f"Visa type with code '{visa.code}' already exists",
            )

        row = await conn.fetchrow(
            """
            INSERT INTO visa_types (
                code, name, category, duration, extensions, total_stay, renewable,
                processing_time_normal, processing_time_express, processing_timeline,
                cost_visa, cost_extension, cost_details,
                requirements, restrictions, allowed_activities, benefits, process_steps, tips,
                foreign_eligible, metadata, created_at, last_updated
            ) VALUES (
                $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12,
                $13::text::jsonb, $14, $15,
                $16, $17, $18,
                $19, $20, $21::text::jsonb, NOW(), NOW()
            )
            RETURNING *
            """,
            visa.code,
            visa.name,
            visa.category,
            visa.duration,
            visa.extensions,
            visa.total_stay,
            visa.renewable,
            visa.processing_time_normal,
            visa.processing_time_express,
            visa.processing_timeline,
            visa.cost_visa,
            visa.cost_extension,
            # ::text::jsonb only for genuine JSONB columns (cost_details,
            # metadata) — the app pools register a jsonb codec
            # (encoder=json.dumps); a bare param inferred as jsonb double-
            # encodes to_jsonb()'s already-serialized string into a jsonb
            # string scalar, so those two go through to_jsonb()+cast.
            # requirements/restrictions/allowed_activities/benefits/
            # process_steps/tips are native Postgres text[] columns (verified
            # via information_schema, 2026-07-20) — bind the Python list
            # directly, no cast, no to_jsonb(): a ::text::jsonb cast against
            # text[] is a hard Postgres type error, same root cause as the
            # broken PUT (migration_043 uses this same direct-list pattern).
            to_jsonb(visa.cost_details),
            visa.requirements,
            visa.restrictions,
            visa.allowed_activities,
            visa.benefits,
            visa.process_steps,
            visa.tips,
            visa.foreign_eligible,
            to_jsonb(visa.metadata),
        )

        await invalidate_cache("zantara:knowledge_visa:*")

        return _to_response(row)

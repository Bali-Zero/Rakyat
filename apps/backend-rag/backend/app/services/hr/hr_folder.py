"""C15: the caller's whole HR person folder, listed and opened inside kita (STAFF_CARD.md C15).

The person folder is the ONE folder tagged `nz_hr_member` = the member, its four subfolders are found
by exact name, and every request re-derives all of that: nothing the client sends names a folder.
Shortcuts and every non-PDF/JPEG/PNG file are listed but never opened (a shortcut can point at a
payroll file that names colleagues). Logs carry the class or a code only."""

from __future__ import annotations

import logging
import re
from typing import Any, Literal

from pydantic import BaseModel

from backend.app.services.hr.hr_documents import (
    CONTRACT_FOLDER,
    FOLDER_MIME,
    MAX_BYTES,
    MEMBER_PROP,
    PERSONAL_FOLDER,
    HRDocCode,
    HRDocError,
    _clean,
    _drive_gone,
    read_checked_file,
    viewable_size,
)

logger = logging.getLogger(__name__)

# Format characters that reorder or hide text on screen (bidi embeddings, overrides and isolates,
# the directional marks, C1 controls): with them a listed name can fake its own extension. They
# are dropped from what C15 lists; the door's _clean (folder names it matches) is unchanged.
_DISPLAY_UNSAFE = re.compile(r"[\u0080-\u009f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]+")

SHORTCUT_MIME = "application/vnd.google-apps.shortcut"
SECTIONS: tuple[tuple[str, str], ...] = (
    ("personal", PERSONAL_FOLDER),
    ("contract", CONTRACT_FOLDER),
    ("payslips", "03 Slip Gaji"),
    ("other", "04 Lainnya"),
)
MAX_ITEMS = 500
NAME_CAP = 200
_SHEETS = (
    "application/vnd.google-apps.spreadsheet",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/csv",
)
_DOCS = (
    "application/vnd.google-apps.document",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/html",
    "text/plain",
)


class HrFolderItem(BaseModel):
    id: str | None  # the item's own Drive id, present ONLY when openable
    name: str
    kind: Literal["pdf", "image", "spreadsheet", "document", "folder", "other"]
    openable: bool


class HrFolderSection(BaseModel):
    key: Literal["personal", "contract", "payslips", "other"]
    title: str
    present: bool
    truncated: bool
    items: list[HrFolderItem]


class HrFolder(BaseModel):
    team_member_id: str
    sections: list[HrFolderSection]


def _kind(mime: Any) -> str:
    if mime == "application/pdf":
        return "pdf"
    if mime == FOLDER_MIME:
        return "folder"
    if isinstance(mime, str) and mime.startswith("image/"):
        return "image"
    if mime in _SHEETS:
        return "spreadsheet"
    return "document" if mime in _DOCS else "other"


def _item(raw: dict[str, Any]) -> HrFolderItem | None:
    item_id, mime = raw.get("id"), raw.get("mimeType")
    if not isinstance(item_id, str):
        return None
    if mime == SHORTCUT_MIME:  # list-only, whatever it points at; its target id never leaves
        details = raw.get("shortcutDetails")
        target = details.get("targetMimeType") if isinstance(details, dict) else None
        openable = False
    else:
        target = mime
        size = viewable_size(mime, raw.get("size"))
        openable = size is not None and size <= MAX_BYTES
    name = (
        _DISPLAY_UNSAFE.sub("", _clean(raw["name"])).strip()[:NAME_CAP]
        if isinstance(raw.get("name"), str)
        else ""
    )
    return HrFolderItem(
        id=item_id if openable else None, name=name, kind=_kind(target), openable=openable
    )  # type: ignore[arg-type]


async def own_subfolders(drive: Any, member_id: str) -> dict[str, str | None]:
    """key -> id of the member's four subfolders (None: that one is missing). Raises HRDocError:
    NO_FOLDER when the member has no tagged person folder, DRIVE_UNAVAILABLE for any Drive
    failure, a second tagged folder or an ambiguous subfolder name (never a guess)."""
    try:
        found = await drive.find_folders_by_app_property(MEMBER_PROP, member_id, strict=True)
    except Exception as exc:
        logger.error("hr own folder lookup failed (%s)", type(exc).__name__)
        raise HRDocError(HRDocCode.DRIVE_UNAVAILABLE) from None
    if len(found) > 1:
        logger.error("hr own folder refused (ambiguous_person_folder)")
        raise HRDocError(HRDocCode.DRIVE_UNAVAILABLE)
    if not found:
        raise HRDocError(HRDocCode.NO_FOLDER)
    person = str(found[0]["id"])
    out: dict[str, str | None] = {}
    for key, name in SECTIONS:
        try:
            sub = await drive.find_folder(name, person)
        except Exception as exc:
            logger.error("hr own folder subfolder failed (%s)", type(exc).__name__)
            raise HRDocError(HRDocCode.DRIVE_UNAVAILABLE) from None
        out[key] = str(sub["id"]) if sub else None
    return out


async def list_own_folder(drive: Any, member_id: str) -> list[HrFolderSection]:
    """The four sections of the member's own folder, always in 01..04 order."""
    subs = await own_subfolders(drive, member_id)
    sections: list[HrFolderSection] = []
    for key, title in SECTIONS:
        items: list[HrFolderItem] = []
        truncated = False
        if subs[key]:
            try:
                raw, truncated = await drive.list_folder_items(subs[key], limit=MAX_ITEMS)
            except Exception as exc:
                logger.error("hr own folder listing failed (%s)", type(exc).__name__)
                raise HRDocError(HRDocCode.DRIVE_UNAVAILABLE) from None
            items = [i for r in raw if isinstance(r, dict) and (i := _item(r))]
            # payslip names are date-prefixed: newest first; the rest A to Z
            items.sort(key=lambda i: i.name.casefold(), reverse=key == "payslips")
        sections.append(
            HrFolderSection(
                key=key,  # type: ignore[arg-type]
                title=title,
                present=bool(subs[key]),
                truncated=bool(truncated),
                items=items,
            )
        )
    return sections


async def read_own_folder_item(drive: Any, member_id: str, item_id: str) -> tuple[bytes, str, str]:
    """(bytes, mime, extension) of ONE direct PDF/JPEG/PNG file of the member's own four
    subfolders, or an HRDocError. The item's parent must be one of those four, re-derived here."""
    try:
        subs = await own_subfolders(drive, member_id)
    except HRDocError as exc:
        raise HRDocError(
            HRDocCode.NOT_ON_FILE if exc.code is HRDocCode.NO_FOLDER else exc.code
        ) from None
    try:
        meta = await drive.get_file_metadata(item_id)
    except Exception as exc:
        if _drive_gone(exc):
            raise HRDocError(HRDocCode.NOT_ON_FILE) from None
        logger.error("hr own folder item metadata failed (%s)", type(exc).__name__)
        raise HRDocError(HRDocCode.DRIVE_UNAVAILABLE) from None
    if not isinstance(meta, dict) or meta.get("trashed") is not False:
        raise HRDocError(HRDocCode.NOT_ON_FILE)
    parents = meta.get("parents")
    ours = {i for i in subs.values() if i}
    if not isinstance(parents, list) or not ours.intersection(
        p for p in parents if isinstance(p, str)
    ):
        logger.warning("hr own folder item refused (not_in_own_folder)")
        raise HRDocError(HRDocCode.NOT_ON_FILE)
    if meta.get("mimeType") in (SHORTCUT_MIME, FOLDER_MIME):
        raise HRDocError(HRDocCode.NOT_VIEWABLE)
    return await read_checked_file(drive, item_id, meta)

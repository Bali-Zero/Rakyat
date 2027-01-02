"""The fields of an original stay permit PDF, as the CRM's strict readers find them.

Two independent readers must agree on every field, and a row they do not know means no reading:
no model and no guess. A photo, a scan or a portal page goes on to the usual extraction.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import asyncpg

from backend.services.crm.visa_reading import read_pdf
from backend.services.intake.extract import DOC_TYPE_FIELDS

logger = logging.getLogger("zantara.intake.permit_pdf")

MODEL = "permit_pdf"
# The printed title decides the type: the classifier takes one stay permit for another.
_TYPES = {"itk": "itk", "itas": "kitas", "itap": "itap", "imk": "merp"}


async def extract(pool: asyncpg.Pool, queue_id: int) -> dict[str, Any] | None:
    """The ``extract`` payload of a stay permit, or None when the file is not one they can read."""
    path = await pool.fetchval("SELECT blob_path FROM intake_queue WHERE id = $1", queue_id)
    if not path:
        return None
    try:
        page = await asyncio.to_thread(lambda: read_pdf(Path(path).read_bytes()))
        doc_type = _TYPES.get(page["permit_kind"])
        if doc_type is None:
            return None
        read = {
            doc_type + "_no": page["visa_number"],
            "name": page["holder_name"],
            "expiry": page["expiry_date"],
            "sponsor": page.get("sponsor"),
            "passport_no": page["passport_number"],
            "passport_expiry": page.get("passport_expiry"),
            "dob": page["birth_date"],
        }
    except Exception as exc:
        # Whatever a broken file does to them, the usual extraction has its turn.
        logger.info("permit_pdf: not read job=%s (%s)", queue_id, type(exc).__name__)
        return None
    return {
        "doc_type": doc_type,
        "fields": {
            name: {"value": value, "confidence": 1.0, "source_page": 1}
            if value
            else {"value": None, "confidence": 0.0, "source_page": None}
            for name, value in read.items()
        },
        "extraction_model": MODEL,
        "any_low_confidence": any(not read[name] for name, _, _ in DOC_TYPE_FIELDS[doc_type]),
        "_metric": {"model": MODEL, "confidence": 1.0},
    }

"""Cached read-only accessor for the bundled KBLI 2025 canonical dataset.

Provides Usaha Besar risk, official BPS ``uraian``, flat Bali L4 fields, and
``pma_verified_at`` from ``source_documents/KBLI_2025_FINAL_CLEAN.json`` so
backend endpoints and chat fallbacks stay aligned with the website and macOS
app even when a Qdrant point or KG node lags behind.

Never fabricates missing data: unknown codes, detached/non-OSS-native risk rows,
and missing fields return ``None`` / empty dicts.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any

from backend.services.kbli_native_scopes import _dataset_path

logger = logging.getLogger(__name__)

_RISK_RANK: dict[str, int] = {
    "rendah": 1,
    "menengah rendah": 2,
    "menengah tinggi": 3,
    "tinggi": 4,
}
_OSS_NATIVE_L2_SOURCE = "OSS_RBA_resiko_2025"


@lru_cache(maxsize=1)
def _load_canonical_index() -> dict[str, dict[str, Any]]:
    path = _dataset_path()
    try:
        with path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
    except OSError as exc:
        logger.warning("KBLI canonical dataset unreadable at %s: %s", path, exc)
        return {}
    except json.JSONDecodeError as exc:
        logger.warning("KBLI canonical dataset invalid JSON at %s: %s", path, exc)
        return {}

    records = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        logger.warning("KBLI canonical dataset missing 'data' list at %s", path)
        return {}

    index: dict[str, dict[str, Any]] = {}
    for row in records:
        if not isinstance(row, dict):
            continue
        code = row.get("kode_kbli_2025")
        if isinstance(code, str) and code.strip():
            index[code.strip()] = row
    return index


def get_canonical_record(code: str) -> dict[str, Any] | None:
    """Return the raw canonical record dict for ``code``, or ``None``."""
    return _load_canonical_index().get(str(code).strip())


def get_canonical_uraian(code: str) -> str | None:
    """Return the official BPS ``uraian`` description for ``code`` if non-empty."""
    rec = get_canonical_record(code)
    if not rec:
        return None
    uraian = rec.get("uraian")
    if isinstance(uraian, str) and uraian.strip():
        return uraian.strip()
    return None


def _rank_risk(label: str) -> int:
    return _RISK_RANK.get(label.strip().lower(), 0)


def get_canonical_besar_risk(code: str, *, require_oss_native: bool = True) -> str | None:
    """Return the highest Usaha Besar risk tier for ``code``.

    When ``require_oss_native`` is True (default), returns ``None`` unless the
    canonical record carries ``_l2_source == "OSS_RBA_resiko_2025"`` AND
    ``_l2_status is None`` (matching ``kbli_native_scopes._code_coverage``) so
    detached or pending-corroboration rows never fabricate a risk tier.
    Returns ``None`` when the record has no Usaha Besar rows.
    """
    rec = get_canonical_record(code)
    if not rec:
        return None
    if require_oss_native and (
        rec.get("_l2_source") != _OSS_NATIVE_L2_SOURCE or rec.get("_l2_status") is not None
    ):
        return None

    rows = rec.get("per_skala")
    if not isinstance(rows, list) or not rows:
        return None

    besar_risks: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        risk = row.get("kategori_risiko")
        if not isinstance(risk, str) or not risk.strip():
            continue
        scales = row.get("skala_usaha")
        if isinstance(scales, list) and any(
            isinstance(s, str) and "besar" in s.strip().lower() for s in scales
        ):
            besar_risks.append(risk.strip())

    if not besar_risks:
        return None
    return max(besar_risks, key=lambda r: (_rank_risk(r), r))


def get_canonical_bali_fields(code: str) -> dict[str, Any]:
    """Return flat Bali L4 fields suitable for ``disclose_bali`` / response models.

    Returns an empty dict when the record or its ``l4_bali`` block is absent.
    """
    rec = get_canonical_record(code)
    if not rec:
        return {}
    l4 = rec.get("l4_bali")
    if not isinstance(l4, dict):
        return {}
    closure = l4.get("closure") if isinstance(l4.get("closure"), dict) else {}
    return {
        "bali_status": l4.get("status"),
        "bali_blocked": l4.get("blocked"),
        "bali_needs_review": l4.get("needs_review"),
        "bali_reason": l4.get("reason") if isinstance(l4.get("reason"), str) else "",
        "bali_closure_url": closure.get("url"),
        "bali_closure_scope": closure.get("scope_qualifier"),
        "bali_confidence": l4.get("confidence"),
    }


def get_canonical_pma_verified_at(code: str) -> str | None:
    """Return ``pma_verified_at`` (YYYY-MM-DD) for ``code`` if present."""
    rec = get_canonical_record(code)
    if not rec:
        return None
    val = rec.get("pma_verified_at")
    if isinstance(val, str) and val.strip():
        return val.strip()
    return None

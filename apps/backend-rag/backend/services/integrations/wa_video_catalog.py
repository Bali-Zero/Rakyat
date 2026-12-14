"""Public WhatsApp & CRM quick-reply video catalog service (fail-closed R2 public URLs)."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

_CATALOG_PATH = Path(__file__).resolve().parents[2] / "data" / "wa_video_catalog.json"
_WA_VIDEO_PREFIX = "https://media.balizero.com/wa/"
_POSTER_PREFIX = "https://media.balizero.com/posters/"
_MAX_WA_VIDEO_BYTES = 16_000_000
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_FORBIDDEN_SUBSTRINGS = ("..", "?", "#", "/portal/", "r2.cloudflarestorage.com")


def validate_wa_clip_url(url: str) -> str:
    """Validate that a WhatsApp clip URL points strictly to public R2 wa/* MP4 assets."""
    normalized = (url or "").strip()
    if not normalized.startswith(_WA_VIDEO_PREFIX) or not normalized.endswith(".mp4"):
        raise ValueError(f"Invalid WhatsApp clip URL: {url!r}")
    if any(bad in normalized for bad in _FORBIDDEN_SUBSTRINGS):
        raise ValueError(f"Forbidden path segment in WhatsApp clip URL: {url!r}")
    return normalized


def validate_wa_poster_url(url: str) -> str:
    """Validate that a poster URL points strictly to public R2 posters/* JPG assets."""
    normalized = (url or "").strip()
    if not normalized.startswith(_POSTER_PREFIX) or not normalized.endswith(".jpg"):
        raise ValueError(f"Invalid WhatsApp poster URL: {url!r}")
    if any(bad in normalized for bad in _FORBIDDEN_SUBSTRINGS):
        raise ValueError(f"Forbidden path segment in WhatsApp poster URL: {url!r}")
    return normalized


@lru_cache(maxsize=1)
def _load_catalog() -> tuple[dict[str, Any], ...]:
    raw = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    clips = raw.get("clips")
    if not isinstance(clips, list) or not clips:
        raise ValueError("wa_video_catalog.json missing clips list")

    validated: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in clips:
        vid = str(item["video_id"]).strip()
        if not vid or vid in seen_ids:
            raise ValueError(f"Duplicate or empty video_id: {vid!r}")
        seen_ids.add(vid)

        vurl = validate_wa_clip_url(str(item["video_url"]))
        purl = validate_wa_poster_url(str(item["poster_url"]))
        size_bytes = int(item["size_bytes"])
        if size_bytes <= 0 or size_bytes > _MAX_WA_VIDEO_BYTES:
            raise ValueError(f"Clip {vid} exceeds Meta 16MB media cap: {size_bytes}")

        lang = str(item["language"]).strip().lower()
        if lang not in {"en", "id"}:
            raise ValueError(f"Unsupported language {lang!r} on {vid}")

        validated.append(
            {
                "video_id": vid,
                "series": str(item["series"]).strip(),
                "language": lang,
                "title": str(item["title"]).strip(),
                "caption": str(item["caption"]).strip(),
                "duration_sec": float(item["duration_sec"]),
                "size_bytes": size_bytes,
                "video_url": vurl,
                "poster_url": purl,
                "keywords": tuple(str(k).lower() for k in item.get("keywords", ())),
            }
        )
    return tuple(validated)


def _public_clip_dict(clip: dict[str, Any]) -> dict[str, Any]:
    return {
        "video_id": clip["video_id"],
        "series": clip["series"],
        "language": clip["language"],
        "title": clip["title"],
        "caption": clip["caption"],
        "duration_sec": clip["duration_sec"],
        "size_bytes": clip["size_bytes"],
        "video_url": clip["video_url"],
        "poster_url": clip["poster_url"],
    }


def list_wa_video_series() -> list[dict[str, Any]]:
    """Return available catalog series and clip counts."""
    counts: dict[str, int] = {}
    for clip in _load_catalog():
        counts[clip["series"]] = counts.get(clip["series"], 0) + 1
    return [{"series": s, "count": counts[s]} for s in sorted(counts)]


def get_wa_video_clip(video_id: str) -> dict[str, Any] | None:
    """Return a single validated clip by ID, or None if not found."""
    target = (video_id or "").strip().upper()
    if not target:
        return None
    for clip in _load_catalog():
        if clip["video_id"].upper() == target:
            return _public_clip_dict(clip)
    return None


def _score_clip(clip: dict[str, Any], query_norm: str, query_tokens: set[str]) -> int:
    if not query_norm:
        return 1
    score = 0
    vid_lower = clip["video_id"].lower()
    title_lower = clip["title"].lower()
    series_lower = clip["series"].lower()

    if query_norm == vid_lower:
        score += 100
    elif vid_lower.startswith(query_norm):
        score += 60
    if query_norm in title_lower:
        score += 30

    kw_set = set(clip["keywords"]) | set(_TOKEN_RE.findall(title_lower)) | set(_TOKEN_RE.findall(series_lower))
    overlap = len(query_tokens & kw_set)
    score += overlap * 10
    if query_tokens and query_tokens.issubset(kw_set):
        score += 20
    return score


def search_wa_video_clips(
    q: str = "",
    language: str | None = None,
    series: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Deterministically rank and return WhatsApp-ready quick-reply clips."""
    catalog = _load_catalog()
    clamped_limit = max(1, min(50, int(limit)))
    lang_filter = language.strip().lower() if language else None
    series_filter = series.strip().lower() if series else None
    query_norm = (q or "").strip().lower()
    query_tokens = {tok for tok in _TOKEN_RE.findall(query_norm) if len(tok) >= 2}

    scored: list[tuple[int, str, dict[str, Any]]] = []
    for clip in catalog:
        if lang_filter and clip["language"] != lang_filter:
            continue
        if series_filter and clip["series"].lower() != series_filter:
            continue
        score = _score_clip(clip, query_norm, query_tokens)
        if query_norm and score == 0:
            continue
        scored.append((score, clip["video_id"], clip))

    scored.sort(key=lambda row: (-row[0], row[1]))
    items = [_public_clip_dict(row[2]) for row in scored[:clamped_limit]]
    return {
        "items": items,
        "total": len(scored),
        "catalog_size": len(catalog),
        "series": list_wa_video_series(),
    }

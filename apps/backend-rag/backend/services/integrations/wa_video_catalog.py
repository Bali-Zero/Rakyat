"""Public WhatsApp & CRM quick-reply video catalog service (fail-closed R2 public URLs)."""

from __future__ import annotations

import json
import posixpath
import re
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit, urlunsplit

_CATALOG_PATH = Path(__file__).resolve().parents[2] / "data" / "wa_video_catalog.json"
_MEDIA_HOST = "media.balizero.com"
_WA_PATH_PREFIX = "/wa/"
_POSTER_PATH_PREFIX = "/posters/"
_RAW_URL_RE = re.compile(r"^https://media\.balizero\.com/[A-Za-z0-9/_.-]+$")
_SAFE_PATH_RE = re.compile(r"^/[A-Za-z0-9/_.-]+$")
_MAX_WA_VIDEO_BYTES = 16_000_000
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_BOT_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "apa",
        "are",
        "atau",
        "bagaimana",
        "bisa",
        "can",
        "costs",
        "could",
        "dan",
        "dari",
        "dengan",
        "do",
        "does",
        "for",
        "from",
        "halo",
        "hello",
        "help",
        "hi",
        "how",
        "in",
        "info",
        "ini",
        "is",
        "it",
        "itu",
        "jika",
        "kalau",
        "ke",
        "kita",
        "me",
        "much",
        "need",
        "of",
        "on",
        "or",
        "please",
        "saya",
        "selamat",
        "the",
        "this",
        "to",
        "tolong",
        "untuk",
        "want",
        "what",
        "when",
        "where",
        "which",
        "with",
        "yang",
        "you",
        "your",
    }
)


def _validate_media_url(url: str, *, required_prefix: str, required_ext: str, label: str) -> str:
    normalized = (url or "").strip()
    if not normalized or "%" in normalized or "\\" in normalized or not _RAW_URL_RE.fullmatch(normalized):
        raise ValueError(f"Invalid {label}: {url!r}")
    parsed = urlsplit(normalized)
    if (
        parsed.scheme != "https"
        or parsed.netloc != _MEDIA_HOST
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or urlunsplit(parsed) != normalized
    ):
        raise ValueError(f"Invalid {label}: {url!r}")

    decoded_path = unquote(parsed.path)
    if (
        not _SAFE_PATH_RE.fullmatch(parsed.path)
        or not _SAFE_PATH_RE.fullmatch(decoded_path)
        or "//" in decoded_path
        or ".." in decoded_path
    ):
        raise ValueError(f"Unsafe path in {label}: {url!r}")

    canonical_path = posixpath.normpath(decoded_path)
    if (
        canonical_path != parsed.path
        or "/portal/" in canonical_path.lower()
        or not canonical_path.startswith(required_prefix)
        or not canonical_path.endswith(required_ext)
    ):
        raise ValueError(f"Out-of-scope path in {label}: {url!r}")
    return normalized


def validate_wa_clip_url(url: str) -> str:
    """Validate that a WhatsApp clip URL points strictly to public R2 wa/* MP4 assets."""
    return _validate_media_url(
        url,
        required_prefix=_WA_PATH_PREFIX,
        required_ext=".mp4",
        label="WhatsApp clip URL",
    )


def validate_wa_poster_url(url: str) -> str:
    """Validate that a poster URL points strictly to public R2 posters/* JPG assets."""
    return _validate_media_url(
        url,
        required_prefix=_POSTER_PATH_PREFIX,
        required_ext=".jpg",
        label="WhatsApp poster URL",
    )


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


def match_wa_video_for_turn(
    question: str,
    language: str | None = None,
    *,
    min_score: int = 30,
    min_keyword_hits: int = 2,
) -> dict[str, Any] | None:
    """Return a single validated WA clip matching a grounded customer turn, or None.

    Only serves ``en`` and ``id`` catalogs; ignores common filler tokens and
    requires at least ``min_keyword_hits`` domain token matches and ``min_score``
    points so irrelevant turns never receive unsolicited clips.
    """
    lang = (language or "").strip().lower()
    if lang not in {"en", "id"}:
        return None
    query_norm = (question or "").strip().lower()
    if not query_norm:
        return None

    domain_tokens = {
        tok
        for tok in _TOKEN_RE.findall(query_norm)
        if len(tok) >= 2 and tok not in _BOT_STOPWORDS
    }
    if len(domain_tokens) < min_keyword_hits:
        return None

    best: tuple[int, str, dict[str, Any]] | None = None
    for clip in _load_catalog():
        if clip["language"] != lang:
            continue
        kw_set = (
            set(clip["keywords"])
            | set(_TOKEN_RE.findall(clip["title"].lower()))
            | set(_TOKEN_RE.findall(clip["series"].lower()))
        )
        overlap = len(domain_tokens & kw_set)
        if overlap < min_keyword_hits:
            continue
        score = _score_clip(clip, query_norm, domain_tokens)
        if score < min_score:
            continue
        candidate = (score, clip["video_id"], clip)
        if best is None or (-candidate[0], candidate[1]) < (-best[0], best[1]):
            best = candidate

    return _public_clip_dict(best[2]) if best is not None else None

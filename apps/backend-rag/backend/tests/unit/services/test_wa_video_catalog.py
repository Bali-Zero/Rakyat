"""Tests for the static WhatsApp quick-reply video catalog (147 wa/* clips)."""

from __future__ import annotations

import re

import pytest

from backend.services.integrations import wa_video_catalog as wvc

_EXCLUDED_RE = re.compile(r"\b(veronika|adit|angel)\b", re.IGNORECASE)
_PRICE_RE = re.compile(r"(?:\b(?:rp|idr|usd)\s*\d|\$\s*\d)", re.IGNORECASE)


def test_catalog_loads_147_validated_wa_clips() -> None:
    wvc._load_catalog.cache_clear()
    catalog = wvc._load_catalog()
    assert len(catalog) == 147

    en_count = sum(1 for c in catalog if c["language"] == "en")
    id_count = sum(1 for c in catalog if c["language"] == "id")
    assert en_count == 128
    assert id_count == 19

    for clip in catalog:
        assert clip["video_url"].startswith("https://media.balizero.com/wa/")
        assert clip["video_url"].endswith(".mp4")
        assert clip["poster_url"].startswith("https://media.balizero.com/posters/")
        assert clip["poster_url"].endswith(".jpg")
        assert "/portal/" not in clip["video_url"]
        assert "r2.cloudflarestorage.com" not in clip["video_url"]
        assert clip["size_bytes"] <= 16_000_000
        assert not _EXCLUDED_RE.search(clip["title"]), clip["video_id"]
        assert not _PRICE_RE.search(clip["caption"]), clip["video_id"]


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://media.balizero.com/portal/ptl-01/x.mp4",
        "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/wa/x.mp4",
        "http://media.balizero.com/wa/x.mp4",
        "https://media.balizero.com/wa/../portal/x.mp4",
        "https://media.balizero.com/wa/x.mp4?token=123",
        "https://media.balizero.com/wa/x.mov",
    ],
)
def test_validate_wa_clip_url_fails_closed(bad_url: str) -> None:
    with pytest.raises(ValueError):
        wvc.validate_wa_clip_url(bad_url)


def test_search_and_lookup_behavior() -> None:
    kitas_res = wvc.search_wa_video_clips(q="kitas", language="en", limit=5)
    assert kitas_res["catalog_size"] == 147
    assert kitas_res["total"] >= 1
    assert len(kitas_res["items"]) <= 5

    id_res = wvc.search_wa_video_clips(language="id", limit=50)
    assert id_res["total"] == 19
    assert all(item["language"] == "id" for item in id_res["items"])

    exact = wvc.get_wa_video_clip("b2b-03")
    assert exact is not None
    assert exact["video_id"] == "B2B-03"
    assert wvc.get_wa_video_clip("NON-EXISTENT-999") is None

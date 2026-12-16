"""Tests for the static WhatsApp quick-reply video catalog (147 wa/* clips)."""

from __future__ import annotations

import json
import re

import pytest

from backend.services.integrations import wa_video_catalog as wvc

# Excluded departed staff / held team-intro trailers that must NEVER enter Rakyat WA catalog
_EXCLUDED_SERIALIZED_RE = re.compile(
    r"(veronika|trl-adit-01|trl-angel-01|/team/trailers/|/portal/|r2\.cloudflarestorage\.com)",
    re.IGNORECASE,
)
_STAFF_KEYWORD_TOKENS = frozenset({"angel", "asya", "ayu", "candra", "dewa", "dewayu", "kadek", "subhi"})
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
        assert clip["size_bytes"] <= 16_000_000
        serialized = json.dumps(clip).lower()
        assert not _EXCLUDED_SERIALIZED_RE.search(serialized), clip["video_id"]
        assert not (_STAFF_KEYWORD_TOKENS & set(clip["keywords"])), clip["video_id"]
        assert not _PRICE_RE.search(clip["caption"]), clip["video_id"]


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://media.balizero.com/portal/ptl-01/x.mp4",
        "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/wa/x.mp4",
        "http://media.balizero.com/wa/x.mp4",
        "https://media.balizero.com/wa/../portal/x.mp4",
        "https://media.balizero.com/wa/%2e%2e/private/x.mp4",
        "https://media.balizero.com/wa/%2e%2e/%70ortal/x.mp4",
        "https://media.balizero.com/wa//x.mp4",
        "https://media.balizero.com/wa/./x.mp4",
        "https://media.balizero.com/wa/sub\\x.mp4",
        "https://media.balizero.com/wa/%2fx.mp4",
        "https://media.balizero.com/wa/x.mp4?token=123",
        "https://media.balizero.com/wa/x.mp4#frag",
        "https://media.balizero.com/wa/x.mov",
        "https://media.balizero.com/wa/x\n.mp4",
        "https://media.balizero.com/wa/x\t.mp4",
        "HTTPS://media.balizero.com/wa/x.mp4",
        "https://media.balizero.com/wa/x.mp4?",
        "https://media.balizero.com/wa/x.mp4#",
    ],
)
def test_validate_wa_clip_url_fails_closed(bad_url: str) -> None:
    with pytest.raises(ValueError):
        wvc.validate_wa_clip_url(bad_url)


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://media.balizero.com/portal/ptl-01/x.jpg",
        "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/posters/x.jpg",
        "http://media.balizero.com/posters/x.jpg",
        "https://media.balizero.com/posters/../private/x.jpg",
        "https://media.balizero.com/posters/%2e%2e/private/x.jpg",
        "https://media.balizero.com/posters/%2e%2e/%70ortal/x.jpg",
        "https://media.balizero.com/posters//x.jpg",
        "https://media.balizero.com/posters/./x.jpg",
        "https://media.balizero.com/posters/x.jpg?token=123",
        "https://media.balizero.com/posters/x.png",
        "https://media.balizero.com/posters/x\r.jpg",
        "HTTPS://media.balizero.com/posters/x.jpg",
        "https://media.balizero.com/posters/x.jpg?",
        "https://media.balizero.com/posters/x.jpg#",
        "https://media.balizero.com/posters/sub\\x.jpg",
    ],
)
def test_validate_wa_poster_url_fails_closed(bad_url: str) -> None:
    with pytest.raises(ValueError):
        wvc.validate_wa_poster_url(bad_url)


def test_search_and_lookup_behavior() -> None:
    kitas_res = wvc.search_wa_video_clips(q="kitas", language="en", limit=5)
    assert kitas_res["catalog_size"] == 147
    assert kitas_res["total"] >= 1
    assert len(kitas_res["items"]) <= 5

    # Searching by staff presenter name must NOT surface clips via keyword match
    assert wvc.search_wa_video_clips(q="angel", limit=10)["total"] == 0

    id_res = wvc.search_wa_video_clips(language="id", limit=50)
    assert id_res["total"] == 19
    assert all(item["language"] == "id" for item in id_res["items"])

    exact = wvc.get_wa_video_clip("b2b-03")
    assert exact is not None
    assert exact["video_id"] == "B2B-03"
    assert wvc.get_wa_video_clip("NON-EXISTENT-999") is None


def test_match_wa_video_for_turn_requires_language_and_domain_hits() -> None:
    en_match = wvc.match_wa_video_for_turn("Can I get investor KITAS E28A for my company in Bali?", language="en")
    assert en_match is not None
    assert en_match["language"] == "en"
    assert en_match["video_url"].startswith("https://media.balizero.com/wa/")

    id_match = wvc.match_wa_video_for_turn("Bagaimana cara mengurus PBG dan SLF untuk vila di Bali?", language="id")
    assert id_match is not None
    assert id_match["language"] == "id"

    assert wvc.match_wa_video_for_turn("hello thanks", language="en") is None
    assert wvc.match_wa_video_for_turn("investor KITAS E28A", language="it") is None
    assert wvc.match_wa_video_for_turn("investor KITAS E28A", language="auto") is None

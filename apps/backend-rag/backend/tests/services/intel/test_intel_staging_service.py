import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from backend.services.intel.intel_staging_service import IntelStagingService


def _service(tmp_path: Path) -> IntelStagingService:
    service = IntelStagingService.__new__(IntelStagingService)
    service.base_staging_dir = tmp_path
    service.visa_staging_dir = tmp_path / "visa"
    service.news_staging_dir = tmp_path / "news"
    service.visa_staging_dir.mkdir()
    service.news_staging_dir.mkdir()
    return service


def test_get_staging_dir_returns_type_specific_directory(tmp_path: Path) -> None:
    service = _service(tmp_path)

    assert service.get_staging_dir("visa") == tmp_path / "visa"
    assert service.get_staging_dir("news") == tmp_path / "news"


def test_generate_item_id_includes_type_timestamp_and_hash(tmp_path: Path) -> None:
    service = _service(tmp_path)

    item_id = service.generate_item_id(
        intel_type="visa",
        title="New KITAS rule",
        source_url="https://example.com/kitas",
    )

    assert re.fullmatch(r"visa_\d{8}_\d{6}_[0-9a-f]{8}", item_id)


def test_save_and_load_staging_item_round_trip_json(tmp_path: Path) -> None:
    service = _service(tmp_path)
    data = {
        "title": "Immigration update",
        "source_url": "https://example.com/news",
        "detected_at": datetime.now(timezone.utc).isoformat(),
    }

    path = service.save_staging_item("news", "news-1", data)

    assert path == tmp_path / "news" / "news-1.json"
    assert not (tmp_path / "news" / "news-1.json.tmp").exists()
    assert service.load_staging_item("news", "news-1") == data
    assert service.load_staging_item("news", "missing") is None


def test_check_duplicate_respects_recent_source_url(tmp_path: Path) -> None:
    service = _service(tmp_path)
    recent = datetime.now(timezone.utc) - timedelta(days=1)
    old = datetime.now(timezone.utc) - timedelta(days=30)

    service.save_staging_item(
        "visa",
        "old",
        {
            "source_url": "https://example.com/old",
            "detected_at": old.isoformat(),
        },
    )
    expected = {
        "source_url": "https://example.com/current",
        "detected_at": recent.isoformat(),
        "title": "Current",
    }
    service.save_staging_item("visa", "current", expected)

    assert service.check_duplicate("visa", "https://example.com/current", days=7) == expected
    assert service.check_duplicate("visa", "https://example.com/old", days=7) is None


def test_list_pending_items_includes_archived_published_and_searches(tmp_path: Path) -> None:
    service = _service(tmp_path)
    now = datetime.now(timezone.utc).isoformat()
    service.save_staging_item(
        "visa",
        "visa-1",
        {
            "title": "Visa update",
            "source_url": "https://example.com/visa",
            "detected_at": now,
            "content": "KITAS",
        },
    )

    approved_dir = tmp_path / "news" / "archived" / "approved"
    approved_dir.mkdir(parents=True)
    (approved_dir / "published-1.json").write_text(
        json.dumps(
            {
                "title": "Published update",
                "source_url": "https://example.com/published",
                "detected_at": now,
                "content": "News",
            },
        ),
    )

    result = service.list_pending_items(
        intel_type="all",
        filter_type="pending",
        sort_type="date",
        search="visa",
    )

    assert result["count"] == 2
    statuses = {item["id"]: item["status"] for item in result["items"]}
    assert statuses["visa-1"] == "pending"
    assert statuses["published-1"] == "published"


def test_list_pending_items_projects_tier_and_live_news_fields(tmp_path: Path) -> None:
    """GUILT (WR2 liveness rewire, break #3; red-team FIX1 2026-07-18):
    tier/published_at/relevance_score/category/live_news_score/liveness_tier/
    live_news_reasons must be projected in BOTH the staging-root branch AND
    the archived/approved branch — previously only
    id/type/title/status/detected_at/source/detection_type/content/cover_image
    were served, so live_news_score never reached the WR2 topic selector even
    when it WAS persisted in the staging JSON. live_news_reasons is
    load-bearing too: wr2_topic_selector.py reads it straight off the
    pending item (`top_item.get("live_news_reasons")`), not from a separate
    preview call — its earlier omission was a silent drop, not a deliberate
    payload-weight trim."""
    service = _service(tmp_path)
    now = datetime.now(timezone.utc).isoformat()
    service.save_staging_item(
        "visa",
        "visa-live",
        {
            "title": "Live update",
            "source_url": "https://example.com/live",
            "detected_at": now,
            "content": "content",
            "tier": "T1",
            "published_at": "2026-07-17T08:00:00Z",
            "relevance_score": 92,
            "category": "immigration",
            "live_news_score": 85,
            "liveness_tier": "breaking",
            "live_news_reasons": ["official announcement", "effective today"],
        },
    )

    archived_dir = tmp_path / "news" / "archived" / "approved"
    archived_dir.mkdir(parents=True)
    (archived_dir / "news-live.json").write_text(
        json.dumps(
            {
                "title": "Archived live update",
                "source_url": "https://example.com/archived-live",
                "detected_at": now,
                "content": "content",
                "tier": "T2",
                "published_at": "2026-07-16T08:00:00Z",
                "relevance_score": 77,
                "category": "tax",
                "live_news_score": 60,
                "liveness_tier": "developing",
                "live_news_reasons": ["price hike confirmed"],
            },
        ),
    )

    result = service.list_pending_items()

    items_by_id = {item["id"]: item for item in result["items"]}
    live = items_by_id["visa-live"]
    assert live["tier"] == "T1"
    assert live["published_at"] == "2026-07-17T08:00:00Z"
    assert live["relevance_score"] == 92
    assert live["category"] == "immigration"
    assert live["live_news_score"] == 85
    assert live["liveness_tier"] == "breaking"
    assert live["live_news_reasons"] == ["official announcement", "effective today"]

    archived = items_by_id["news-live"]
    assert archived["tier"] == "T2"
    assert archived["published_at"] == "2026-07-16T08:00:00Z"
    assert archived["relevance_score"] == 77
    assert archived["category"] == "tax"
    assert archived["live_news_score"] == 60
    assert archived["liveness_tier"] == "developing"
    assert archived["live_news_reasons"] == ["price hike confirmed"]


def test_list_pending_items_omits_enrichment_by_default(tmp_path: Path) -> None:
    """GUILT (round-2 red-team MUST-FIX #1, payload fan-out regression): the
    default call (include_enrichment=False, the route's default) must NOT
    emit the "enrichment" key at all — the route has no pagination and
    almost every consumer (News Room UI, Visa Oracle UI, MCP tool) never
    reads it. Only opt-in callers (wr2_topic_selector.py) should pay the
    ~1400-2000 word payload cost."""
    service = _service(tmp_path)
    now = datetime.now(timezone.utc).isoformat()
    enrichment_obj = {"the_facts": "Facts here.", "bali_zero_take": "Our take."}
    service.save_staging_item(
        "visa",
        "visa-enriched",
        {
            "title": "Enriched update",
            "source_url": "https://example.com/enriched",
            "detected_at": now,
            "content": "content",
            "enrichment": enrichment_obj,
        },
    )

    result = service.list_pending_items()  # include_enrichment defaults False

    item = next(i for i in result["items"] if i["id"] == "visa-enriched")
    assert "enrichment" not in item


def test_list_pending_items_projects_enrichment_object_when_opted_in(tmp_path: Path) -> None:
    """GUILT (WR2 enrichment passthrough, scar family #9; round-2 red-team
    MUST-FIX #1): with include_enrichment=True, a non-empty `enrichment`
    persisted in staging JSON must be projected verbatim in the
    staging-root branch — wr2_topic_selector.py reads
    `top_item.get("enrichment")` straight off the pending item served by
    this method (via GET /api/intel/staging/pending?include_enrichment=true),
    not from the raw JSON file directly, so omitting it here would silently
    drop it even after a correct write-side fix. The archived/approved
    branch must NEVER carry it, regardless of the flag — the topic selector
    never ranks published items and detail-view consumers use /preview."""
    service = _service(tmp_path)
    now = datetime.now(timezone.utc).isoformat()
    enrichment_obj = {
        "the_facts": "Facts here.",
        "bali_zero_take": "Our take.",
        "thirty_second_brief": "Brief.",
        "faq": [{"q": "Q1", "a": "A1"}],
        "metadata": {"suggested_slug": "slug", "tags": ["tag1"]},
    }
    service.save_staging_item(
        "visa",
        "visa-enriched",
        {
            "title": "Enriched update",
            "source_url": "https://example.com/enriched",
            "detected_at": now,
            "content": "content",
            "enrichment": enrichment_obj,
        },
    )

    archived_dir = tmp_path / "news" / "archived" / "approved"
    archived_dir.mkdir(parents=True)
    (archived_dir / "news-enriched.json").write_text(
        json.dumps(
            {
                "title": "Archived enriched update",
                "source_url": "https://example.com/archived-enriched",
                "detected_at": now,
                "content": "content",
                "enrichment": enrichment_obj,
            },
        ),
    )

    result = service.list_pending_items(include_enrichment=True)

    items_by_id = {item["id"]: item for item in result["items"]}
    assert items_by_id["visa-enriched"]["enrichment"] == enrichment_obj
    assert "enrichment" not in items_by_id["news-enriched"]


def test_list_pending_items_defaults_enrichment_to_empty_dict_for_legacy_items(
    tmp_path: Path,
) -> None:
    """INNOCENCE: legacy staging JSON written before the enrichment
    passthrough fix has no `enrichment` key at all — with include_enrichment
    =True, projection must default to {} uniformly, never KeyError or bare
    None (mirrors the live_news_* trio's legacy-default contract)."""
    service = _service(tmp_path)
    now = datetime.now(timezone.utc).isoformat()
    service.save_staging_item(
        "news",
        "news-legacy-enrichment",
        {
            "title": "Legacy item",
            "source_url": "https://example.com/legacy",
            "detected_at": now,
            "content": "content",
        },
    )

    result = service.list_pending_items(include_enrichment=True)

    legacy = next(
        item for item in result["items"] if item["id"] == "news-legacy-enrichment"
    )
    assert legacy["enrichment"] == {}


def test_list_pending_items_coerces_non_dict_enrichment_to_empty_dict(
    tmp_path: Path,
) -> None:
    """GUILT (round-2 red-team MUST-FIX #2): a hand-edited/legacy staging
    JSON can carry a truthy non-dict `enrichment` (e.g. a list) — `or {}`
    alone only normalizes falsy values, so a non-dict would otherwise pass
    through the projection and crash wr2_draft_generator.py's unguarded
    `.get("thirty_second_brief")` downstream. Must project to {}."""
    service = _service(tmp_path)
    now = datetime.now(timezone.utc).isoformat()
    service.save_staging_item(
        "news",
        "news-dirty-enrichment",
        {
            "title": "Dirty item",
            "source_url": "https://example.com/dirty",
            "detected_at": now,
            "content": "content",
            "enrichment": ["bad"],
        },
    )

    result = service.list_pending_items(include_enrichment=True)

    dirty = next(
        item for item in result["items"] if item["id"] == "news-dirty-enrichment"
    )
    assert dirty["enrichment"] == {}


def test_list_pending_items_defaults_legacy_items_without_live_news_fields(
    tmp_path: Path,
) -> None:
    """INNOCENCE: legacy staging JSON written before the liveness rewire has
    no live_news_score/liveness_tier/live_news_reasons key at all —
    projection must default to 0/"evergreen"/[] uniformly, never KeyError or
    bare None."""
    service = _service(tmp_path)
    now = datetime.now(timezone.utc).isoformat()
    service.save_staging_item(
        "news",
        "news-legacy",
        {
            "title": "Legacy item",
            "source_url": "https://example.com/legacy",
            "detected_at": now,
            "content": "content",
        },
    )

    result = service.list_pending_items()

    legacy = next(item for item in result["items"] if item["id"] == "news-legacy")
    assert legacy["live_news_score"] == 0
    assert legacy["liveness_tier"] == "evergreen"
    assert legacy["live_news_reasons"] == []
    assert legacy["tier"] is None
    assert legacy["published_at"] is None
    assert legacy["relevance_score"] is None
    assert legacy["category"] is None


def test_list_pending_items_normalizes_garbage_and_null_live_news_fields(
    tmp_path: Path,
) -> None:
    """GUILT (red-team FIX2, 2026-07-18): a raw staging file with a
    non-numeric score, an unknown tier string, and a non-list reasons value
    — OR with EXPLICIT JSON null for all three (bypasses `dict.get(key,
    default)` because the key IS present; the default only applies when the
    key is missing) — must project cleanly to 0/"evergreen"/[] rather than
    raising or leaking garbage into wr2_topic_selector's
    `int(i.get("live_news_score") or 0)` hard filter (unguarded by
    try/except there)."""
    service = _service(tmp_path)
    now = datetime.now(timezone.utc).isoformat()

    service.save_staging_item(
        "news",
        "news-garbage",
        {
            "title": "Garbage fields",
            "source_url": "https://example.com/garbage",
            "detected_at": now,
            "content": "content",
            "live_news_score": "abc",
            "liveness_tier": "hot",
            "live_news_reasons": "not-a-list",
        },
    )
    service.save_staging_item(
        "news",
        "news-null",
        {
            "title": "Explicit nulls",
            "source_url": "https://example.com/null",
            "detected_at": now,
            "content": "content",
            "live_news_score": None,
            "liveness_tier": None,
            "live_news_reasons": None,
        },
    )

    result = service.list_pending_items()  # must not raise

    items_by_id = {item["id"]: item for item in result["items"]}
    for item_id in ("news-garbage", "news-null"):
        item = items_by_id[item_id]
        assert item["live_news_score"] == 0
        assert item["liveness_tier"] == "evergreen"
        assert item["live_news_reasons"] == []


def test_archive_item_moves_file_to_archive_bucket(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.save_staging_item("news", "news-1", {"title": "To approve"})

    archive_path = service.archive_item("news", "news-1", "approved")

    assert archive_path == tmp_path / "news" / "archived" / "approved" / "news-1.json"
    assert archive_path.exists()
    assert not (tmp_path / "news" / "news-1.json").exists()


def test_archive_item_raises_for_missing_item(tmp_path: Path) -> None:
    service = _service(tmp_path)

    with pytest.raises(FileNotFoundError):
        service.archive_item("visa", "missing", "rejected")


def test_archive_item_stamps_approved_at(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.save_staging_item("news", "news-1", {"title": "To approve"})

    archive_path = service.archive_item("news", "news-1", "approved")

    data = json.loads(archive_path.read_text())
    stamped = datetime.fromisoformat(data["approved_at"].replace("Z", "+00:00"))
    assert datetime.now(timezone.utc) - stamped < timedelta(minutes=1)
    assert "rejected_at" not in data


def test_archive_item_stamps_rejected_at(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.save_staging_item("visa", "visa-1", {"title": "To reject"})

    archive_path = service.archive_item("visa", "visa-1", "rejected")

    data = json.loads(archive_path.read_text())
    stamped = datetime.fromisoformat(data["rejected_at"].replace("Z", "+00:00"))
    assert datetime.now(timezone.utc) - stamped < timedelta(minutes=1)
    assert "approved_at" not in data


def test_archive_item_keeps_existing_decision_stamp(tmp_path: Path) -> None:
    service = _service(tmp_path)
    original = "2026-01-01T00:00:00+00:00"
    service.save_staging_item("news", "news-1", {"title": "To approve", "approved_at": original})

    archive_path = service.archive_item("news", "news-1", "approved")

    assert json.loads(archive_path.read_text())["approved_at"] == original


def test_archive_item_failed_stamp_write_leaves_item_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path)
    service.save_staging_item("news", "news-1", {"title": "To approve"})
    original = (tmp_path / "news" / "news-1.json").read_text()
    real_write_text = Path.write_text

    def failing_write_text(self: Path, data: str, *args: Any, **kwargs: Any) -> int:
        if self.suffix == ".tmp":
            real_write_text(self, data[:10], *args, **kwargs)
            raise OSError(28, "No space left on device")
        return real_write_text(self, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", failing_write_text)

    archive_path = service.archive_item("news", "news-1", "approved")

    assert archive_path.read_text() == original
    assert json.loads(original) == {"title": "To approve"}
    assert not list((tmp_path / "news").glob("*.tmp"))


def test_archive_item_with_corrupt_json_is_still_archived(tmp_path: Path) -> None:
    service = _service(tmp_path)
    corrupt = '{"title": "cut off'
    (tmp_path / "visa").mkdir(parents=True, exist_ok=True)
    (tmp_path / "visa" / "visa-1.json").write_text(corrupt)

    archive_path = service.archive_item("visa", "visa-1", "rejected")

    assert archive_path.read_text() == corrupt
    assert not (tmp_path / "visa" / "visa-1.json").exists()


def test_backfill_enrichment_if_absent_writes_when_empty(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.save_staging_item("news", "news-1", {"source_url": "https://x", "enrichment": {}})

    backfilled = service.backfill_enrichment_if_absent("news", "news-1", {"a": 1})

    assert backfilled is True
    assert service.load_staging_item("news", "news-1")["enrichment"] == {"a": 1}


def test_backfill_enrichment_if_absent_noops_when_already_populated(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.save_staging_item(
        "news", "news-1", {"source_url": "https://x", "enrichment": {"already": True}},
    )

    backfilled = service.backfill_enrichment_if_absent("news", "news-1", {"a": 1})

    assert backfilled is False
    assert service.load_staging_item("news", "news-1")["enrichment"] == {"already": True}


def test_backfill_enrichment_if_absent_returns_false_for_missing_item(tmp_path: Path) -> None:
    service = _service(tmp_path)

    assert service.backfill_enrichment_if_absent("news", "missing", {"a": 1}) is False


def test_backfill_enrichment_if_absent_serializes_concurrent_racers(tmp_path: Path) -> None:
    """W-L610: two same-URL submissions racing the dedup-heal read-modify-write
    must not both observe "empty" and both write — that loses one payload
    under last-write-wins while both callers are told they succeeded.

    Forces the interleaving deterministically: the first racer's `load_staging_item`
    is made to pause (post-read, pre-write) until the second racer has started and
    tried to enter the same critical section. Without the per-item `fcntl` lock this
    reliably reproduces the bug (both calls return True, second payload is lost);
    with the lock the second racer blocks until the first finishes, observes the
    already-populated item, and no-ops.
    """
    service = _service(tmp_path)
    service.save_staging_item("news", "news-1", {"source_url": "https://x", "enrichment": {}})

    entered_read = threading.Event()
    release_first = threading.Event()
    real_load = service.load_staging_item

    def delayed_load(intel_type: str, item_id: str):
        result = real_load(intel_type, item_id)
        if item_id == "news-1" and not entered_read.is_set():
            entered_read.set()
            release_first.wait(timeout=2)
        return result

    results: dict[str, bool] = {}

    def call_first() -> None:
        with patch.object(service, "load_staging_item", side_effect=delayed_load):
            results["first"] = service.backfill_enrichment_if_absent(
                "news", "news-1", {"who": "first"},
            )

    thread1 = threading.Thread(target=call_first)
    thread1.start()
    assert entered_read.wait(timeout=2), "first racer never reached its read"

    def call_second() -> None:
        results["second"] = service.backfill_enrichment_if_absent(
            "news", "news-1", {"who": "second"},
        )

    thread2 = threading.Thread(target=call_second)
    thread2.start()
    # Give thread2 a chance to reach (and block on) the lock before releasing thread1.
    time.sleep(0.1)
    release_first.set()
    thread1.join(timeout=2)
    thread2.join(timeout=2)

    assert results["first"] is True
    assert results["second"] is False, (
        "second racer wrote despite the first already populating enrichment — "
        "the advisory lock did not serialize the racers"
    )
    final = service.load_staging_item("news", "news-1")
    assert final["enrichment"] == {"who": "first"}


def test_update_staging_queue_metrics_does_not_require_real_services(tmp_path: Path) -> None:
    from backend.app.metrics import intel_staging_queue_size

    service = _service(tmp_path)
    service.save_staging_item("visa", "visa-1", {"title": "Visa"})
    service.save_staging_item("news", "news-1", {"title": "News"})

    service.update_staging_queue_metrics()

    assert intel_staging_queue_size.labels(intel_type="visa")._value.get() == 1
    assert intel_staging_queue_size.labels(intel_type="news")._value.get() == 1

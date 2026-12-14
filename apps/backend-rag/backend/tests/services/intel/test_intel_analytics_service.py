import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.services.intel.intel_analytics_service import IntelAnalyticsService


class FakeStagingService:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir

    def get_staging_dir(self, intel_type: str) -> Path:
        return self.base_dir / intel_type


def _write_json(path: Path, data: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def test_get_intelligence_analytics_counts_recent_archived_items(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    old = now - timedelta(days=30)
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    _write_json(
        tmp_path / "visa" / "archived" / "approved" / "visa-approved.json",
        {"ingested_at": now.isoformat()},
    )
    _write_json(
        tmp_path / "visa" / "archived" / "rejected" / "visa-rejected.json",
        {"rejected_at": now.isoformat()},
    )
    _write_json(
        tmp_path / "news" / "archived" / "approved" / "news-approved-old.json",
        {"ingested_at": old.isoformat()},
    )
    _write_json(
        tmp_path / "news" / "archived" / "published" / "news-published.json",
        {"published_at": now.isoformat()},
    )

    analytics = service.get_intelligence_analytics(days=7)

    assert analytics["period_days"] == 7
    assert analytics["summary"]["total_processed"] == 2
    assert analytics["summary"]["total_approved"] == 1
    assert analytics["summary"]["total_rejected"] == 1
    assert analytics["summary"]["total_published"] == 1
    assert analytics["summary"]["approval_rate"] == 50.0
    assert analytics["summary"]["rejection_rate"] == 50.0
    assert analytics["type_breakdown"]["visa"] == {
        "processed": 2,
        "approved": 1,
        "rejected": 1,
    }
    assert len(analytics["daily_trends"]) == 7
    assert analytics["daily_trends"][-1]["processed"] == 2
    assert analytics["daily_trends"][-1]["published"] == 1


def test_get_intelligence_analytics_handles_empty_archive(tmp_path: Path) -> None:
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    analytics = service.get_intelligence_analytics(days=3)

    assert analytics["summary"]["total_processed"] == 0
    assert analytics["summary"]["approval_rate"] == 0.0
    assert analytics["daily_trends"] == [
        {
            "date": analytics["daily_trends"][0]["date"],
            "processed": 0,
            "approved": 0,
            "rejected": 0,
            "published": 0,
        },
        {
            "date": analytics["daily_trends"][1]["date"],
            "processed": 0,
            "approved": 0,
            "rejected": 0,
            "published": 0,
        },
        {
            "date": analytics["daily_trends"][2]["date"],
            "processed": 0,
            "approved": 0,
            "rejected": 0,
            "published": 0,
        },
    ]


def test_get_intelligence_analytics_counts_approved_at_stamp(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    _write_json(
        tmp_path / "visa" / "archived" / "approved" / "visa-approved.json",
        {"approved_at": now.isoformat()},
    )

    analytics = service.get_intelligence_analytics(days=7)

    assert analytics["summary"]["total_approved"] == 1
    assert analytics["summary"]["total_processed"] == 1
    assert analytics["daily_trends"][-1]["approved"] == 1


def test_get_intelligence_analytics_counts_published_from_staging_root(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    _write_json(
        tmp_path / "news" / "news-live.json",
        {"status": "published", "published_at": now.isoformat()},
    )

    analytics = service.get_intelligence_analytics(days=7)

    assert analytics["summary"]["total_published"] == 1
    assert analytics["type_breakdown"]["news"]["published"] == 1
    assert analytics["daily_trends"][-1]["published"] == 1


def test_get_intelligence_analytics_ignores_publication_pending(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    _write_json(
        tmp_path / "news" / "news-pending.json",
        {"status": "publication_pending", "published_at": now.isoformat()},
    )

    analytics = service.get_intelligence_analytics(days=7)

    assert analytics["summary"]["total_published"] == 0
    assert all(day["published"] == 0 for day in analytics["daily_trends"])


def test_get_intelligence_analytics_skips_unparseable_published_at(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    _write_json(
        tmp_path / "news" / "news-unknown-date.json",
        {"status": "published", "published_at": "unknown"},
    )
    _write_json(
        tmp_path / "news" / "news-live.json",
        {"status": "published", "published_at": now.isoformat()},
    )
    _write_json(
        tmp_path / "news" / "archived" / "published" / "news-legacy.json",
        {"published_at": "unknown"},
    )

    analytics = service.get_intelligence_analytics(days=7)

    assert analytics["summary"]["total_published"] == 1
    assert len(analytics["daily_trends"]) == 7
    assert analytics["daily_trends"][-1]["published"] == 1


def test_get_intelligence_analytics_detection_type_breakdown(tmp_path: Path) -> None:
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    _write_json(
        tmp_path / "visa" / "visa-new.json",
        {"status": "pending", "detection_type": "scraper_auto"},
    )
    _write_json(
        tmp_path / "news" / "news-updated.json",
        {"status": "pending", "detection_type": "UPDATED"},
    )
    _write_json(
        tmp_path / "news" / "news-missing.json",
        {"status": "pending"},
    )

    analytics = service.get_intelligence_analytics(days=7)

    assert analytics["detection_type_breakdown"] == {"NEW": 2, "UPDATED": 1}


@pytest.fixture
def non_utc_machine_zone(monkeypatch: pytest.MonkeyPatch):
    """Run the test as if the machine were in UTC+8, whatever the host zone is."""
    monkeypatch.setenv("TZ", "Asia/Makassar")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_get_intelligence_analytics_reads_naive_stamps_as_utc(
    tmp_path: Path, non_utc_machine_zone: None
) -> None:
    from backend.services.intel.intel_analytics_service import _parse_iso_datetime

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    naive = f"{today}T00:00:00"
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    _write_json(
        tmp_path / "visa" / "archived" / "approved" / "visa-approved.json",
        {"approved_at": naive},
    )
    _write_json(
        tmp_path / "visa" / "archived" / "rejected" / "visa-rejected.json",
        {"rejected_at": naive},
    )
    _write_json(
        tmp_path / "news" / "news-live.json",
        {"status": "published", "published_at": naive},
    )
    _write_json(
        tmp_path / "news" / "archived" / "published" / "news-legacy.json",
        {"published_at": naive},
    )

    analytics = service.get_intelligence_analytics(days=7)

    assert analytics["summary"]["total_approved"] == 1
    assert analytics["summary"]["total_rejected"] == 1
    assert analytics["summary"]["total_published"] == 2
    assert analytics["daily_trends"][-1]["processed"] == 2
    assert analytics["daily_trends"][-1]["published"] == 2
    assert _parse_iso_datetime(naive) == datetime.fromisoformat(f"{naive}+00:00")


def test_get_intelligence_analytics_skips_files_that_are_not_objects(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    for folder in (
        tmp_path / "news",
        tmp_path / "news" / "archived" / "approved",
        tmp_path / "news" / "archived" / "rejected",
        tmp_path / "news" / "archived" / "published",
    ):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "not-an-object.json").write_text("[1, 2]", encoding="utf-8")
    _write_json(
        tmp_path / "news" / "news-live.json",
        {"status": "published", "published_at": now.isoformat()},
    )

    analytics = service.get_intelligence_analytics(days=7)

    assert analytics["summary"]["total_published"] == 1
    assert analytics["summary"]["total_processed"] == 0
    assert analytics["daily_trends"][-1]["published"] == 1
    assert analytics["detection_type_breakdown"] == {"NEW": 0, "UPDATED": 0}


def test_get_intelligence_analytics_breakdown_leaves_out_published(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    _write_json(
        tmp_path / "news" / "news-live.json",
        {"status": "published", "detection_type": "UPDATED", "published_at": now.isoformat()},
    )
    _write_json(tmp_path / "news" / "news-queued.json", {"status": "pending"})

    analytics = service.get_intelligence_analytics(days=7)

    assert analytics["detection_type_breakdown"] == {"NEW": 1, "UPDATED": 0}


def test_get_intelligence_analytics_leaves_out_of_window_decisions_and_publications(
    tmp_path: Path,
) -> None:
    now = datetime.now(timezone.utc)
    old = (now - timedelta(days=30)).isoformat()
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    _write_json(tmp_path / "visa" / "archived" / "rejected" / "v-old.json", {"rejected_at": old})
    _write_json(tmp_path / "news" / "archived" / "published" / "n-old.json", {"published_at": old})
    _write_json(tmp_path / "news" / "n-old-live.json", {"status": "published", "published_at": old})

    analytics = service.get_intelligence_analytics(days=7)

    assert analytics["summary"]["total_rejected"] == 0
    assert analytics["summary"]["total_published"] == 0
    assert analytics["summary"]["total_processed"] == 0


def test_get_intelligence_analytics_trend_uses_the_stamp_of_the_folder(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    stale = (now - timedelta(days=3)).isoformat()
    service = IntelAnalyticsService(FakeStagingService(tmp_path))  # type: ignore[arg-type]

    _write_json(
        tmp_path / "visa" / "archived" / "rejected" / "v-1.json",
        {"approved_at": stale, "rejected_at": now.isoformat()},
    )

    trend = service.get_intelligence_analytics(days=7)["daily_trends"]

    assert trend[-1]["rejected"] == 1
    assert sum(day["rejected"] for day in trend) == 1

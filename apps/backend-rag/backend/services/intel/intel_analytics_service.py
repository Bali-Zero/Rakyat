"""
Intel Analytics Service

Handles analytics and metrics calculation for Intel articles.
"""

import json
import logging
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend.app.core.constants import IntelConstants
from backend.app.metrics import intel_analytics_queries_total
from backend.services.intel.intel_staging_service import IntelStagingService

logger = logging.getLogger(__name__)


def _parse_iso_datetime(value: Any) -> datetime | None:
    """Parse an ISO 8601 timestamp; return None for missing/unparseable values.

    A bad value (e.g. the scraper's literal "unknown" published_at) skips the
    item instead of aborting the count. A timestamp without a timezone is UTC.
    """
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


class IntelAnalyticsService:
    """
    Service for calculating Intel analytics and metrics.

    Provides historical analytics, trends, and statistics.
    """

    def __init__(self, staging_service: IntelStagingService) -> None:
        """
        Initialize the analytics service.

        Args:
            staging_service: IntelStagingService instance for accessing staging data
        """
        self.staging_service = staging_service

    def get_intelligence_analytics(
        self,
        days: int = IntelConstants.TRENDS_ANALYSIS_DAYS,
    ) -> dict[str, Any]:
        """
        Get historical analytics and trends for Intelligence Center.

        Args:
            days: Number of days to analyze (default: from constants)

        Returns:
            Dictionary with analytics data including summary, daily trends, and breakdowns
        """
        logger.info("Analytics requested", extra={"days": days})

        # Track analytics query
        intel_analytics_queries_total.labels(period_days=str(days)).inc()

        cutoff_date = datetime.now(tz=timezone.utc) - timedelta(days=days)
        analytics = {
            "period_days": days,
            "summary": {
                "total_processed": 0,
                "total_approved": 0,
                "total_rejected": 0,
                "total_published": 0,
                "approval_rate": 0.0,
                "rejection_rate": 0.0,
            },
            "daily_trends": [],
            "type_breakdown": {
                "visa": {"processed": 0, "approved": 0, "rejected": 0},
                "news": {"processed": 0, "approved": 0, "rejected": 0, "published": 0},
            },
            "detection_type_breakdown": {
                "NEW": 0,
                "UPDATED": 0,
            },
        }

        # Count items from archived directories
        for archive_type in ["visa", "news"]:
            staging_dir = self.staging_service.get_staging_dir(archive_type)

            # Count approved
            approved_dir = staging_dir / "archived" / "approved"
            if approved_dir.exists():
                for file_path in approved_dir.glob("*.json"):
                    try:
                        with open(file_path) as f:
                            data = json.load(f)
                            approved_dt = _parse_iso_datetime(
                                data.get("approved_at") or data.get("ingested_at"),
                            )
                            if approved_dt and approved_dt >= cutoff_date:
                                analytics["summary"]["total_approved"] += 1
                                analytics["type_breakdown"][archive_type]["approved"] += 1
                                analytics["type_breakdown"][archive_type]["processed"] += 1
                    except Exception as e:
                        logger.warning("Failed to process approved file %s: %s", file_path, e)
                        continue

            # Count rejected
            rejected_dir = staging_dir / "archived" / "rejected"
            if rejected_dir.exists():
                for file_path in rejected_dir.glob("*.json"):
                    try:
                        with open(file_path) as f:
                            data = json.load(f)
                            rejected_dt = _parse_iso_datetime(
                                data.get("rejected_at") or data.get("ingested_at"),
                            )
                            if rejected_dt and rejected_dt >= cutoff_date:
                                analytics["summary"]["total_rejected"] += 1
                                analytics["type_breakdown"][archive_type]["rejected"] += 1
                                analytics["type_breakdown"][archive_type]["processed"] += 1
                    except Exception as e:
                        logger.warning("Failed to process rejected file %s: %s", file_path, e)
                        continue

            # Pending queue composition (same rule as the frontend
            # detection-kind helper: only an exact "UPDATED" is an update).
            for file_path in staging_dir.glob("*.json"):
                try:
                    with open(file_path) as f:
                        data = json.load(f)
                        if data.get("status") == "published":
                            continue
                        kind = "UPDATED" if data.get("detection_type") == "UPDATED" else "NEW"
                        analytics["detection_type_breakdown"][kind] += 1
                except Exception as e:
                    logger.warning("Failed to process staging file %s: %s", file_path, e)
                    continue

            # Count published (news only)
            if archive_type == "news":
                for _file_path, data in self._iter_published_items(staging_dir):
                    published_dt = _parse_iso_datetime(data.get("published_at"))
                    if published_dt and published_dt >= cutoff_date:
                        analytics["summary"]["total_published"] += 1
                        analytics["type_breakdown"]["news"]["published"] += 1

        analytics["summary"]["total_processed"] = (
            analytics["summary"]["total_approved"] + analytics["summary"]["total_rejected"]
        )

        if analytics["summary"]["total_processed"] > 0:
            analytics["summary"]["approval_rate"] = round(
                (analytics["summary"]["total_approved"] / analytics["summary"]["total_processed"])
                * 100,
                2,
            )
            analytics["summary"]["rejection_rate"] = round(
                (analytics["summary"]["total_rejected"] / analytics["summary"]["total_processed"])
                * 100,
                2,
            )

        # Generate daily trends
        analytics["daily_trends"] = self._generate_daily_trends(days)

        logger.info(
            "Analytics calculated",
            extra={
                "total_processed": analytics["summary"]["total_processed"],
                "approval_rate": analytics["summary"]["approval_rate"],
            },
        )

        return analytics

    def _iter_published_items(
        self,
        staging_dir: Path,
    ) -> Iterator[tuple[Path, dict[str, Any]]]:
        """Yield (path, data) for published news items.

        Covers both legacy archived/published files and current items, which
        stay in the staging root with status "published" after the publish
        confirmation. Items still publication_pending are not published.
        """
        candidates = []
        published_dir = staging_dir / "archived" / "published"
        if published_dir.exists():
            candidates.extend(published_dir.glob("*.json"))
        candidates.extend(staging_dir.glob("*.json"))
        for file_path in candidates:
            try:
                with open(file_path) as f:
                    data = json.load(f)
            except Exception as e:
                logger.warning("Failed to process published file %s: %s", file_path, e)
                continue
            if not isinstance(data, dict):
                logger.warning("Skipping published file %s: not a JSON object", file_path)
                continue
            if published_dir not in file_path.parents and data.get("status") != "published":
                continue
            yield file_path, data

    def _generate_daily_trends(self, days: int) -> list[dict[str, Any]]:
        """
        Generate daily trends for the specified period.

        Args:
            days: Number of days to analyze
            staging_dir: Staging directory path

        Returns:
            List of daily trend dictionaries
        """
        daily_trends = []

        for i in range(days):
            date = datetime.now(tz=timezone.utc) - timedelta(days=i)
            date_str = date.strftime("%Y-%m-%d")
            daily = {
                "date": date_str,
                "processed": 0,
                "approved": 0,
                "rejected": 0,
                "published": 0,
            }

            # Count items for this day
            for archive_type in ["visa", "news"]:
                staging_dir = self.staging_service.get_staging_dir(archive_type)

                for status in ["approved", "rejected"]:
                    status_dir = staging_dir / "archived" / status
                    if status_dir.exists():
                        for file_path in status_dir.glob("*.json"):
                            try:
                                with open(file_path) as f:
                                    data = json.load(f)
                                    item_dt = _parse_iso_datetime(
                                        data.get("approved_at")
                                        or data.get("rejected_at")
                                        or data.get("ingested_at"),
                                    )
                                    if item_dt and item_dt.strftime("%Y-%m-%d") == date_str:
                                        daily["processed"] += 1
                                        if status == "approved":
                                            daily["approved"] += 1
                                        else:
                                            daily["rejected"] += 1
                            except Exception as e:
                                logger.warning(
                                    "Failed to process daily trend file %s: %s",
                                    file_path,
                                    e,
                                )
                                continue

                # Published (news only)
                if archive_type == "news":
                    for _file_path, data in self._iter_published_items(staging_dir):
                        published_dt = _parse_iso_datetime(data.get("published_at"))
                        if published_dt and published_dt.strftime("%Y-%m-%d") == date_str:
                            daily["published"] += 1

            daily_trends.append(daily)

        daily_trends.reverse()  # Oldest to newest
        return daily_trends

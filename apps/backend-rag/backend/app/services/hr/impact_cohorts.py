"""Private assignments. Only explicitly agreed cohorts can supply individual measurements."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from backend.app.services.hr.impact_rules import RULES

Tag = Annotated[str, Field(min_length=1, max_length=72, pattern=r"^[a-zA-Z0-9_./:-]+$")]
REFERENCE = r"^[A-Za-z0-9]{10,32}$"
BASELINE = {
    "speed",
    "time",
    "usage",
    "completion",
    "invitations",
    "passports",
    "leads",
    "paid",
    "contacts",
    "replies",
    "duplicates",
    "overwrites",
    "integrity",
}
SERVICE = {"usage", "leads", "paid", "stalls"}
# Sign-ups may name one service. Without one they cover every active client and service.
OPTIONAL_SERVICE = {"completion"}
# Measures whose first reading may be confirmed by the owner on the second day of a partial launch.
OPENING = {"usage", "completion", "workflows", "contacts", "replies", "invitations", "passports"}
NATIVE = {"usage", "completion", "invitations", "passports", "speed", "paid", "stalls"}


class Cohort(BaseModel):
    """No free-form query, personal selector, amount, numerator or denominator."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    benefit: str = Field(pattern=REFERENCE)
    approved: str
    max_age_hours: int = Field(ge=1, le=168)
    minimum: int = Field(ge=1, le=5000)
    baseline: str | None = None
    service: Tag | None = None
    article: str | None = Field(
        default=None, min_length=1, max_length=255, pattern=r"^[a-zA-Z0-9_./:-]+$"
    )
    journey: Tag | None = None
    annual_end: str | None = None
    workflow: Tag | None = None
    engine: Tag | None = None
    steps: int | None = Field(default=None, ge=1, le=1000)


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def parse(
    raw: str,
    launch: date,
    *,
    confirm_usage: Callable[[Cohort], bool] | None = None,
    confirm_completion: Callable[[Cohort], bool] | None = None,
    confirm_workflows: Callable[[Cohort], bool] | None = None,
    confirm_contacts: Callable[[Cohort], bool] | None = None,
    confirm_replies: Callable[[Cohort], bool] | None = None,
    confirm_invitations: Callable[[Cohort], bool] | None = None,
    confirm_passports: Callable[[Cohort], bool] | None = None,
) -> dict[str, dict[str, Cohort]]:
    """Require prior agreement except for an explicitly confirmed opening observation."""
    confirms = {
        "usage": confirm_usage,
        "completion": confirm_completion,
        "workflows": confirm_workflows,
        "contacts": confirm_contacts,
        "replies": confirm_replies,
        "invitations": confirm_invitations,
        "passports": confirm_passports,
    }
    if len(raw) > 32_768:
        raise ValueError
    config = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(config, dict) or len(config) > 4:
        raise ValueError
    result: dict[str, dict[str, Cohort]] = {}
    reserved: set[str] = set()
    for key, studies in config.items():
        first = date.fromisoformat(key + "-01")
        start = max(first, launch)
        stop = min((first + timedelta(days=32)).replace(day=1), launch + timedelta(days=90))
        if (
            first.strftime("%Y-%m") != key
            or start >= stop
            or not isinstance(studies, dict)
            or not studies
            or set(studies) - RULES.keys()
        ):
            raise ValueError
        result[key] = {}
        for metric, payload in studies.items():
            c = Cohort.model_validate(payload)
            if (
                c.benefit.upper() in reserved
                or (metric in SERVICE and not c.service)
                or (c.service is not None and metric not in SERVICE | OPTIONAL_SERVICE)
                or (bool(c.article), bool(c.journey)) != (metric in {"leads", "paid"},) * 2
                or (bool(c.workflow), bool(c.engine), bool(c.steps)) != (metric == "speed",) * 3
                or (c.baseline is not None) != (metric in BASELINE)
            ):
                raise ValueError
            if (c.annual_end is not None) != (metric == "innovation"):
                raise ValueError
            if c.annual_end is not None:
                close = date.fromisoformat(c.annual_end)
                if not start < close <= stop:
                    raise ValueError
                close.replace(year=close.year - 1)
            if c.baseline is not None:
                base = date.fromisoformat(c.baseline)
                if base + (stop - start) > start or base < start - timedelta(days=366):
                    raise ValueError
            approved = date.fromisoformat(c.approved)
            if approved > start:
                confirm = confirms.get(metric)
                if (
                    metric not in OPENING
                    or start != launch
                    or launch.day == 1
                    or c.approved != approved.isoformat()
                    or approved != launch + timedelta(days=1)
                    or approved >= stop
                    or confirm is None
                    or not confirm(c)
                ):
                    raise ValueError
                confirms[metric] = None
            reserved.add(c.benefit.upper())
            result[key][metric] = c
    # Never silently drop a confirmed measurement or fall back to self-reporting.
    if any(confirm is not None for confirm in confirms.values()):
        raise ValueError
    return result


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    now: datetime
    baseline: datetime | None

    @property
    def until(self) -> datetime:
        return min(self.now + timedelta(microseconds=1), self.end)

    @property
    def before_end(self) -> datetime | None:
        return self.baseline + (self.end - self.start) if self.baseline else None

    @classmethod
    def of(cls, start: date, end: date, now: datetime, c: Cohort) -> Window:
        def midnight(day: date) -> datetime:
            return datetime.combine(day, time.min, tzinfo=now.tzinfo)

        if c.annual_end:
            end = date.fromisoformat(c.annual_end)
            start = end.replace(year=end.year - 1)
        base = midnight(date.fromisoformat(c.baseline)) if c.baseline else None
        return cls(midnight(start), midnight(end), now, base)

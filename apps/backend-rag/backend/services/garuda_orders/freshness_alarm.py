"""Decides WHEN a GARUDA truth stamp is close enough to its cliff to deserve a page.

`freshness.check_freshness` makes `intake.build_verdict` DECLINE every request
(and `pricing.price_for_case` quote nothing) once a truth stamp is older than its
window. That is the designed fail-closed — and it is silent: nobody is told the
funnel is about to stop selling until it has. This alarm tells the owner
`PRE_CLIFF_DAYS` days ahead, on the same internal channel as `OutboxAlarm` and
`QuarantineAlarm`, so the re-verification happens BEFORE the cliff.

It mirrors `QuarantineAlarm`'s shape on purpose: `decide` is a pure function of
(reports, clock) and returns text or None; `confirm_sent` commits the
suppression window and is called ONLY after the page was delivered, so a page
that never landed re-fires on the next tick instead of buying a day of silence.
Time is an argument, never read here.

THE EDGE. A source with `max_age_days` M is FRESH while age <= M (its last fresh
day has 0 days left) and STALE from age M + 1. "14 days before the cliff" is
therefore `days_left <= 14`, i.e. `age >= M - 14` — the first page lands on the
day that still has 14 days of runway, not one day later.

FAIL-CLOSED, like `check_freshness`: a source that is already STALE, or whose
stamp is missing or unparseable (`age_days is None`), pages. The text carries
only source names, stamps, ages and days left: no applicant data can reach it.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.services.garuda_flow.freshness import FreshnessReport

#: A source pages once it has this many days (or fewer) before it goes STALE.
PRE_CLIFF_DAYS = 14

#: A delivered page suppresses the next one for a day. A named constant and not
#: `outbox_alarm.REALERT_SECONDS` (an hour): a standing "re-verify this stamp"
#: condition that nobody can fix faster than a day must not become a 24-a-day
#: stream, and a day is still short against a 14-day runway.
FRESHNESS_REALERT_SECONDS = 86_400.0


def days_left(report: FreshnessReport) -> int | None:
    """Days until `report` turns STALE (0 = last fresh day, negative = already stale).

    None when the age is unknown (missing/unparseable stamp).
    """
    if report.age_days is None:
        return None
    return report.max_age_days - report.age_days


def needs_page(report: FreshnessReport) -> bool:
    left = days_left(report)
    return report.stale or left is None or left <= PRE_CLIFF_DAYS


def _describe(report: FreshnessReport) -> str:
    stamp = report.stamp if report.stamp is not None else "(missing)"
    left = days_left(report)
    if left is None:
        return f"{report.source}: stamp {stamp}, age unknown, max {report.max_age_days}d -> STALE"
    if report.stale:
        return (
            f"{report.source}: stamp {stamp}, age {report.age_days}d, "
            f"max {report.max_age_days}d -> STALE since {-left}d"
        )
    return (
        f"{report.source}: stamp {stamp}, age {report.age_days}d, "
        f"max {report.max_age_days}d -> {left}d left"
    )


def summary(reports: list[FreshnessReport]) -> str:
    """One compact line with every source's age, for the once-a-day INFO log."""
    return "; ".join(
        f"{r.source}={'unknown' if r.age_days is None else f'{r.age_days}d'}/{r.max_age_days}d"
        for r in reports
    )


@dataclass
class FreshnessAlarm:
    """At most one page per `FRESHNESS_REALERT_SECONDS` while any source is near its cliff.

    `decide` NEVER sends, NEVER logs and NEVER raises on ordinary input.
    """

    _last_sent_at: float | None = None
    _pending: bool = False

    def decide(self, reports: list[FreshnessReport], *, now: float) -> str | None:
        """The page to send, or None."""
        due = [r for r in reports if needs_page(r)]
        if not due:
            self._pending = False
            return None
        if (
            self._last_sent_at is not None
            and (now - self._last_sent_at) < FRESHNESS_REALERT_SECONDS
        ):
            self._pending = False
            return None
        self._pending = True
        lines = [
            f"GARUDA truth sources need a re-check: {len(due)} within {PRE_CLIFF_DAYS} days "
            "of going STALE (or already past it). When the rules, the nationality list "
            "or a sold price row is STALE the funnel fails closed and declines or stops "
            "quoting; the catalogue-wide price stamp governs only rows without their own "
            "attestation.",
            *(f"  {_describe(r)}" for r in due),
        ]
        return "\n".join(lines)

    def confirm_sent(self, now: float) -> None:
        """Commit the last `decide` result — call ONLY after the page landed."""
        if not self._pending:
            return
        self._last_sent_at = now
        self._pending = False


__all__ = [
    "FRESHNESS_REALERT_SECONDS",
    "PRE_CLIFF_DAYS",
    "FreshnessAlarm",
    "days_left",
    "needs_page",
    "summary",
]

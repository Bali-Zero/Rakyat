"""ALERT-ONLY decision for the two GARUDA operational alarms (Q7, be-garuda-finance-27).

Two conditions, one page, nothing else:

1. NO PAID ORDER. `invariants.paid_orders_24h` (BI-01) says "a paid order must
   land in every rolling 24h once the funnel is selling". This mirrors it over
   the one fact the journal can give cheaply, the newest `payment.paid`
   (`last_paid_at`): the lull is `now - last_paid_at >= NO_PAID_WINDOW`.
   DISARMED until a `payment.paid` has ever existed (`last_paid_at is None`):
   a funnel that has never sold has no lull to report.
2. STALLED PRACTICE. `sla_timer.time_in_state` verdict OVERDUE only (WARNING
   never pages) over practices in a non-terminal state. NOT the filing-deadline
   clock: `garuda_practices` has no deadline column.

Same shape as `freshness_alarm.FreshnessAlarm`: `decide` is a pure function of
(snapshot, clock), NEVER sends and NEVER raises on ordinary input, and returns
the text to send or None; `confirm_sent` commits only after a real delivery, so
an undelivered page pages again on the next tick.

ONE PAGE PER INCIDENT. A lull pages once and stays quiet while it lasts; it can
page again only after it cleared (a new paid order) and came back. Each stalled
practice id pages once; an id that leaves the set (state change) is forgotten, so
it pages again if it stalls again. A clear sends NOTHING: `cleared_notes` carries
one line per clear for the caller to log at INFO.

ALERT ONLY. This module returns `str | None` and nothing that could carry a
shutdown. It never imports `deadman`, never names the disable flag and never
writes `GARUDA_PUBLIC_ENABLED`; `test_ops_alarm.py` pins that with an AST scan.

State is in-process, like its three siblings: a restart re-pages ONCE while an
incident persists.

NO PII. The text carries state names, hours, counts and practice ids only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from backend.services.garuda_ops.invariants import _BI01_WINDOW
from backend.services.garuda_ops.ports import PracticeSnapshot
from backend.services.garuda_ops.sla_timer import SlaState, time_in_state

#: How long without a paid order counts as a lull. BI-01's own 24h window (one
#: definition, `invariants._BI01_WINDOW`); a test pins that they stay equal.
#: At low volume this pages after every 24h without a sale: that is the SLO's
#: meaning, not a bug.
NO_PAID_WINDOW = _BI01_WINDOW

#: Practice ids listed in one page; the rest are summarised as a count.
MAX_IDS_IN_PAGE = 20


@dataclass(frozen=True, slots=True)
class OpsSnapshot:
    """What the read side hands to `decide`."""

    #: Newest `payment.paid` order event, or None when none has ever existed.
    last_paid_at: datetime | None
    #: Practices in a non-terminal state (the reader may pre-filter by age).
    practices: tuple[PracticeSnapshot, ...] = ()


def summary(snapshot: OpsSnapshot, *, now: datetime) -> str:
    """One compact line for the bounded-cadence INFO log."""
    if snapshot.last_paid_at is None:
        paid = "disarmed (no paid order ever)"
    else:
        hours = (now - snapshot.last_paid_at).total_seconds() / 3600.0
        paid = f"last paid order {hours:.1f}h ago (window {NO_PAID_WINDOW.total_seconds() / 3600:.0f}h)"
    return f"{paid}; practices read={len(snapshot.practices)}"


@dataclass
class OpsAlarm:
    """At most one page per incident. `decide` never sends and never logs."""

    _no_paid_open: bool = False
    _reported_ids: frozenset[str] = frozenset()
    _pending_no_paid: bool = False
    _pending_ids: frozenset[str] = frozenset()
    #: One line per incident that cleared in the last `decide` (INFO log only).
    cleared_notes: list[str] = field(default_factory=list)

    @property
    def has_pending_page(self) -> bool:
        """True while a page was produced and not yet confirmed delivered."""
        return self._pending_no_paid or bool(self._pending_ids)

    def decide(self, snapshot: OpsSnapshot, *, now: datetime) -> str | None:
        """The page to send, or None."""
        self.cleared_notes = []
        self._pending_no_paid = False
        self._pending_ids = frozenset()
        sections: list[str] = []

        # ---- condition 1: no paid order for too long (armed by a first sale)
        last = snapshot.last_paid_at
        lull = last is not None and (now - last) >= NO_PAID_WINDOW
        if lull and last is not None:
            if not self._no_paid_open:
                self._pending_no_paid = True
                hours = (now - last).total_seconds() / 3600.0
                sections.append(
                    f"No paid order for {hours:.1f}h (the window is "
                    f"{NO_PAID_WINDOW.total_seconds() / 3600:.0f}h). The funnel has sold "
                    "before; check that checkout and payment are working."
                )
        elif self._no_paid_open:
            self._no_paid_open = False
            self.cleared_notes.append("no-paid-order lull cleared (a paid order landed)")

        # ---- condition 2: practices OVERDUE in their current state
        overdue: dict[str, tuple[str, float, float]] = {}
        for practice in snapshot.practices:
            if practice.state_entered_at > now:
                continue  # clock skew: unprovable, never a page
            verdict = time_in_state(practice, now=now)
            if verdict.state is SlaState.OVERDUE and verdict.threshold is not None:
                overdue[practice.practice_aggregate_id] = (
                    practice.state,
                    verdict.time_in_state.total_seconds() / 3600.0,
                    verdict.threshold.total_seconds() / 3600.0,
                )
        gone = self._reported_ids - overdue.keys()
        if gone:
            self._reported_ids = self._reported_ids - gone
            self.cleared_notes.append(f"{len(gone)} stalled practice(s) left the overdue set")
        new_ids = frozenset(overdue) - self._reported_ids
        if new_ids:
            self._pending_ids = new_ids
            ordered = sorted(new_ids)
            lines = [
                f"  {pid}: {overdue[pid][0]} for {overdue[pid][1]:.1f}h "
                f"(limit {overdue[pid][2]:.0f}h)"
                for pid in ordered[:MAX_IDS_IN_PAGE]
            ]
            if len(ordered) > MAX_IDS_IN_PAGE:
                lines.append(f"  ... and {len(ordered) - MAX_IDS_IN_PAGE} more")
            sections.append(
                f"{len(new_ids)} practice(s) newly past their time-in-state limit "
                f"({len(overdue)} overdue in total):\n" + "\n".join(lines)
            )

        if not sections:
            return None
        return "GARUDA operational alarm (alert only, nothing was changed).\n" + "\n".join(sections)

    def confirm_sent(self) -> None:
        """Commit the last `decide` result: call ONLY after the page landed."""
        if self._pending_no_paid:
            self._no_paid_open = True
        self._reported_ids = self._reported_ids | self._pending_ids
        self._pending_no_paid = False
        self._pending_ids = frozenset()


__all__ = [
    "MAX_IDS_IN_PAGE",
    "NO_PAID_WINDOW",
    "OpsAlarm",
    "OpsSnapshot",
    "summary",
]

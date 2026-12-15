"""Decision tests for `OpsAlarm` (alert only) plus the kill-switch AST guard."""

from __future__ import annotations

import ast
import inspect
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.app import main_api
from backend.services.garuda_ops import invariants, ops_alarm, ops_watch
from backend.services.garuda_ops.ops_alarm import NO_PAID_WINDOW, OpsAlarm, OpsSnapshot
from backend.services.garuda_ops.ports import PracticeSnapshot

_NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
_PID_A = "prac_aaaaaaaaaaaaaaaa"
_PID_B = "prac_bbbbbbbbbbbbbbbb"


def _practice(pid: str, state: str, age: timedelta) -> PracticeSnapshot:
    return PracticeSnapshot(
        practice_aggregate_id=pid,
        state=state,
        state_entered_at=_NOW - age,
        filing_deadline=None,
    )


def _snap(last_paid_ago: timedelta | None = None, practices=()) -> OpsSnapshot:
    return OpsSnapshot(
        last_paid_at=None if last_paid_ago is None else _NOW - last_paid_ago,
        practices=tuple(practices),
    )


def test_the_window_is_the_bi01_window() -> None:
    assert NO_PAID_WINDOW == invariants._BI01_WINDOW == timedelta(hours=24)


# ------------------------------------------------------------------ no paid order


def test_disarmed_with_no_paid_order_ever() -> None:
    alarm = OpsAlarm()
    for days in (0, 1, 30, 400):
        assert alarm.decide(_snap(None), now=_NOW + timedelta(days=days)) is None
    assert not alarm.has_pending_page


def test_armed_and_quiet_inside_the_window() -> None:
    alarm = OpsAlarm()
    assert alarm.decide(_snap(timedelta(hours=23, minutes=59)), now=_NOW) is None


def test_one_page_when_the_window_is_exceeded_then_none_while_it_lasts() -> None:
    alarm = OpsAlarm()
    page = alarm.decide(_snap(timedelta(hours=24)), now=_NOW)
    assert page is not None
    assert "No paid order for 24.0h" in page
    alarm.confirm_sent()
    for extra in (1, 5, 48):
        later = _NOW + timedelta(hours=extra)
        snap = OpsSnapshot(last_paid_at=_NOW - timedelta(hours=24))
        assert alarm.decide(snap, now=later) is None


def test_pages_again_after_a_new_paid_order_and_a_new_lull_and_a_clear_sends_nothing() -> None:
    alarm = OpsAlarm()
    old = _NOW - timedelta(hours=30)
    assert alarm.decide(OpsSnapshot(last_paid_at=old), now=_NOW) is not None
    alarm.confirm_sent()
    # a new paid order lands: nothing to send, one INFO note
    fresh = OpsSnapshot(last_paid_at=_NOW + timedelta(hours=1))
    assert alarm.decide(fresh, now=_NOW + timedelta(hours=2)) is None
    assert len(alarm.cleared_notes) == 1
    # the next lull pages again
    later = _NOW + timedelta(hours=1 + 25)
    assert alarm.decide(fresh, now=later) is not None


def test_an_undelivered_page_pages_again_next_tick() -> None:
    alarm = OpsAlarm()
    snap = _snap(timedelta(hours=30))
    assert alarm.decide(snap, now=_NOW) is not None
    assert alarm.has_pending_page
    assert alarm.decide(snap, now=_NOW + timedelta(minutes=5)) is not None
    alarm.confirm_sent()
    assert not alarm.has_pending_page
    assert alarm.decide(snap, now=_NOW + timedelta(minutes=10)) is None


def test_confirm_without_a_pending_page_commits_nothing() -> None:
    alarm = OpsAlarm()
    alarm.confirm_sent()
    assert alarm.decide(_snap(timedelta(hours=30)), now=_NOW) is not None


# ------------------------------------------------------------------ stalled practice


def test_received_for_under_its_limit_is_silent_and_warning_never_pages() -> None:
    alarm = OpsAlarm()
    # Received limit 4h: 3h30m is WARNING (>= 75%), 3h is OK; neither pages
    snap = _snap(
        practices=[
            _practice(_PID_A, "Received", timedelta(hours=3, minutes=30)),
            _practice(_PID_B, "Received", timedelta(hours=3)),
        ]
    )
    assert alarm.decide(snap, now=_NOW) is None


def test_a_stalled_practice_pages_once_by_id_then_a_second_pages_alone() -> None:
    alarm = OpsAlarm()
    first = _snap(practices=[_practice(_PID_A, "Received", timedelta(hours=5))])
    page = alarm.decide(first, now=_NOW)
    assert page is not None and _PID_A in page and "Received" in page
    alarm.confirm_sent()
    assert alarm.decide(first, now=_NOW + timedelta(minutes=30)) is None
    both = _snap(
        practices=[
            _practice(_PID_A, "Received", timedelta(hours=5)),
            _practice(_PID_B, "In_review", timedelta(hours=30)),
        ]
    )
    page2 = alarm.decide(both, now=_NOW + timedelta(minutes=30))
    assert page2 is not None
    assert f"  {_PID_B}:" in page2
    assert _PID_A not in page2
    alarm.confirm_sent()
    assert alarm.decide(both, now=_NOW + timedelta(hours=1)) is None


def test_a_closed_practice_leaves_the_set_and_pages_again_if_it_stalls_again() -> None:
    alarm = OpsAlarm()
    stalled = _snap(practices=[_practice(_PID_A, "Blocked", timedelta(hours=60))])
    assert alarm.decide(stalled, now=_NOW) is not None
    alarm.confirm_sent()
    assert alarm.decide(_snap(), now=_NOW + timedelta(hours=1)) is None
    assert len(alarm.cleared_notes) == 1
    assert alarm.decide(stalled, now=_NOW + timedelta(hours=2)) is not None


def test_terminal_states_and_future_timestamps_never_page() -> None:
    alarm = OpsAlarm()
    snap = _snap(
        practices=[
            _practice(_PID_A, "Delivered", timedelta(days=90)),
            _practice(_PID_B, "Rejected", timedelta(days=90)),
            PracticeSnapshot(
                practice_aggregate_id="prac_cccccccccccccccc",
                state="Received",
                state_entered_at=_NOW + timedelta(hours=2),
                filing_deadline=None,
            ),
        ]
    )
    assert alarm.decide(snap, now=_NOW) is None


def test_the_filing_deadline_clock_is_not_used() -> None:
    alarm = OpsAlarm()
    snap = _snap(practices=[_practice(_PID_A, "Received", timedelta(hours=1))])
    assert alarm.decide(snap, now=_NOW) is None


def test_the_page_lists_a_bounded_number_of_ids() -> None:
    alarm = OpsAlarm()
    many = [_practice(f"prac_{i:016d}", "Received", timedelta(hours=9)) for i in range(50)]
    page = alarm.decide(_snap(practices=many), now=_NOW)
    assert page is not None
    assert "... and 30 more" in page
    assert page.count("prac_") == ops_alarm.MAX_IDS_IN_PAGE


def test_the_text_carries_no_personal_data() -> None:
    alarm = OpsAlarm()
    snap = _snap(
        timedelta(hours=30),
        [_practice(_PID_A, "In_review", timedelta(hours=30))],
    )
    page = alarm.decide(snap, now=_NOW)
    assert page is not None
    assert "@" not in page and "http" not in page


# ------------------------------------------------------------------ kill-switch guard


_FORBIDDEN = {"deadman", "should_disable_flag", "evaluate_deadman"}


def _module_tree(module) -> ast.AST:
    return ast.parse(Path(inspect.getsourcefile(module)).read_text())


def _names_and_strings(tree: ast.AST) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[-1] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.update([(node.module or "").split(".")[-1], *(a.name for a in node.names)])
        elif isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
    return found


def _writes_public_flag(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value == "GARUDA_PUBLIC_ENABLED":
            return True
    return False


def test_the_alert_path_cannot_reach_the_kill_switch() -> None:
    for module in (ops_alarm, ops_watch):
        tree = _module_tree(module)
        assert not (_names_and_strings(tree) & _FORBIDDEN), module.__name__
        assert not _writes_public_flag(tree), module.__name__


def test_the_scheduler_ops_block_cannot_reach_the_kill_switch() -> None:
    source = inspect.getsource(main_api._run_garuda_outbox_scheduler)
    source += inspect.getsource(main_api._read_ops_alarm_snapshot)
    source += inspect.getsource(main_api._send_ops_alarm)
    source += inspect.getsource(main_api._send_internal_alarm)
    for forbidden in _FORBIDDEN:
        assert forbidden not in source
    assert "GARUDA_PUBLIC_ENABLED" not in source
    assert "putenv" not in source and "os.environ[" not in source

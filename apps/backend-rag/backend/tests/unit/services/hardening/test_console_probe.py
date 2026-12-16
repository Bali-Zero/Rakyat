"""The hourly Console probe: when it calls, when it stays silent, and what it never writes."""

from __future__ import annotations

import asyncio
import logging

import pytest

from backend.llm import claude_oauth_client as client
from backend.services.hardening import console_probe as cp
from backend.services.hardening import llm_credit_sentinel as sentinel
from backend.services.misc import autonomous_scheduler as scheduler

PRIVATE_TEXT = "cannot reach host=db user=u with s3cr3t-value"


class Pool:
    def __init__(self, answered=False, tried=False, spent=0.0, error=None):
        self.row, self.error, self.asked = (
            {"answered": answered, "tried": tried, "spent": spent},
            error,
            [],
        )

    async def fetchrow(self, sql, *args):
        self.asked.append((sql, args))
        if self.error:
            raise self.error
        return self.row


@pytest.fixture
def calls(monkeypatch):
    made: list[dict] = []

    async def complete(prompt, **kwargs):
        made.append(kwargs)
        return client.ClaudeOAuthResponse(
            text="PONG", token_label="console_1", elapsed_s=0.1, attempts=1
        )

    monkeypatch.setattr(client, "complete_async", complete)
    return made


async def test_a_silent_hour_makes_one_small_call_in_the_listed_lane(calls):
    pool = Pool()
    assert await cp.run_once(pool) == "answered"
    assert [(c["endpoint"], c["max_output_tokens"]) for c in calls] == [
        ("hardening.credit_sentinel", 16)
    ]
    assert pool.asked[0][1] == ("hardening.credit_sentinel",)


@pytest.mark.parametrize(
    ("pool", "reason"),
    [
        (Pool(answered=True), "answered_this_hour"),
        (Pool(tried=True), "tried_this_hour"),
        (Pool(spent=0.14), "monthly_limit"),
        (Pool(error=OSError(PRIVATE_TEXT)), "table_unreadable"),
        (None, "no_table"),
    ],
)
async def test_it_spends_nothing_when_there_is_no_need_or_no_count(calls, caplog, pool, reason):
    with caplog.at_level(logging.DEBUG):
        assert await cp.run_once(pool) == reason
    assert calls == [] and "s3cr3t" not in caplog.text


async def test_just_under_the_limit_it_still_calls(calls):
    assert await cp.run_once(Pool(spent=0.1399)) == "answered"


def test_a_probe_an_hour_for_a_month_stays_under_the_approved_limit():
    measured = 0.000178  # the dearest of the 29 probes of the thirty days before 2026-12-16
    shortest_gap = min(cp.LOCK_SECONDS, 50 * 60)
    assert cp.STOP_AT_USD + measured < 0.15
    assert 31 * 86400 / shortest_gap * measured < 0.16 and cp.TICK_SECONDS < shortest_gap


async def test_a_failure_is_named_by_its_type_and_never_by_its_text(monkeypatch, caplog):
    async def broken(*_a, **_k):
        raise RuntimeError(PRIVATE_TEXT)

    monkeypatch.setattr(client, "complete_async", broken)
    with caplog.at_level(logging.DEBUG):
        assert await cp.run_once(Pool()) == "RuntimeError"
    assert "RuntimeError" in caplog.text and "s3cr3t" not in caplog.text


@pytest.mark.parametrize("value", ["false", "0", "no", "off", " False "])
async def test_the_switch_turns_it_off(monkeypatch, value):
    monkeypatch.setenv("CONSOLE_PROBE_ENABLED", value)
    assert cp.start_console_probe_task(Pool()) is None


async def _turns(monkeypatch, pool, lock, turns):
    """Run the loop for some turns: every sleep returns at once, the last one stops it."""
    slept: list[float] = []

    async def sleep(seconds):
        slept.append(seconds)
        if len(slept) > turns:
            raise asyncio.CancelledError

    monkeypatch.setattr(scheduler, "_acquire_task_lock", lock)
    monkeypatch.setattr(cp.asyncio, "sleep", sleep)
    monkeypatch.delenv("CONSOLE_PROBE_ENABLED", raising=False)
    task = cp.start_console_probe_task(pool)
    with pytest.raises(asyncio.CancelledError):
        await task
    return slept


async def test_the_loop_calls_when_it_holds_the_lock_and_looks_every_ten_minutes(
    monkeypatch, calls
):
    asked = []

    async def lock(name, ttl):
        asked.append((name, ttl))
        return len(asked) == 1

    assert await _turns(monkeypatch, Pool(), lock, 3) == [60, 600, 600, 600]
    assert len(calls) == 1 and asked == [("console_probe", 3300)] * 3


async def test_an_answered_hour_does_not_take_the_lock(monkeypatch, calls):
    """Taken for nothing, the lock would silence the probe that the next hour needs."""
    taken = []

    async def lock(*args):
        taken.append(args)
        return True

    await _turns(monkeypatch, Pool(answered=True), lock, 2)
    assert calls == [] and taken == []


async def test_the_loop_survives_a_broken_turn(monkeypatch, calls, caplog):
    async def lock(*_a):
        raise OSError(PRIVATE_TEXT)

    with caplog.at_level(logging.DEBUG):
        assert len(await _turns(monkeypatch, Pool(), lock, 3)) == 4
    assert calls == [] and "OSError" in caplog.text and "s3cr3t" not in caplog.text


def test_the_always_on_process_starts_it_and_the_command_uses_the_same_probe():
    import inspect

    from backend.app.setup import service_initializer as setup
    from backend.services.hardening import llm_credit_sentinel_cli as cli

    light = inspect.getsource(setup.initialize_services_light)
    assert "start_console_probe_task(db_pool)" in light
    assert light.index('"DISABLE_BACKGROUND_WORKERS"') < light.index("start_console_probe_task")
    assert "console_probe" not in inspect.getsource(setup.initialize_services)
    assert cli._probe is cp.probe


# --- what the sentinel and the client write of a failure


async def test_the_sentinel_writes_the_class_and_never_the_text(caplog):
    async def broken():
        raise RuntimeError(f"cannot connect to {PRIVATE_TEXT}")

    async def dead_channel(_text):
        raise RuntimeError(PRIVATE_TEXT)

    async def depleted():
        raise client.ClaudeOAuthError(
            "Claude Console seats failed after 3 attempt(s). Last error class: console_3: quota"
        )

    with caplog.at_level(logging.DEBUG):
        unknown = await sentinel.LLMCreditSentinel(broken, {}).check()
        known = await sentinel.LLMCreditSentinel(depleted, {"x": dead_channel}).check()
    assert (unknown.state, unknown.detail) == (sentinel.CreditState.UNKNOWN, "RuntimeError")
    assert (known.state, known.detail) == (
        sentinel.CreditState.DEPLETED,
        "ClaudeOAuthError: quota",
    )
    assert "s3cr3t" not in caplog.text and "fallito: RuntimeError" in caplog.text


@pytest.mark.parametrize(
    ("tail", "seen"),
    [
        ("console_3: cli_exit_1", "ClaudeOAuthError: cli_exit_1"),
        ("console_1: rate limited", "ClaudeOAuthError: rate limited"),
        ("global_deadline", "ClaudeOAuthError: global_deadline"),
        (f"console_1: {PRIVATE_TEXT}", "ClaudeOAuthError"),
    ],
)
def test_only_a_class_is_taken_from_the_sentence_of_the_client(tail, seen):
    error = client.ClaudeOAuthError(f"failed after 1 attempt(s). Last error class: {tail}")
    assert sentinel.safe_detail(error) == seen
    assert sentinel.safe_detail(RuntimeError(str(error))) == "RuntimeError"


@pytest.mark.parametrize(
    ("last_error", "recorded"),
    [
        ("console_3: cli_exit_1", "cli_exit_1"),
        ("console_3: cli_exit_-9", "cli_exit_-9"),
        ("console_1: rate limited", "rate_limited"),
        ("console_2: authentication", "authentication"),
        ("global_deadline", "global_deadline"),
        ("", "unknown"),
        (f"console_1: {PRIVATE_TEXT}", "unknown"),
    ],
)
def test_the_ledger_keeps_a_class_from_a_closed_list(last_error, recorded):
    assert client._recorded_class(last_error) == recorded


def test_every_class_that_the_client_writes_is_in_the_closed_list():
    """A new way to fail must be added to the list, or the ledger calls it unknown."""
    import inspect
    import re

    source = inspect.getsource(client._complete_on_seats)
    written = set(re.findall(r'last_error = f?"(?:\{label\}: )?([a-z_ ]+)"', source))
    classes = {name for _pattern, name in client._CONSOLE_DIAGNOSTICS} | {"quota", "rate_limit"}
    assert len(written) >= 4
    assert {w.replace(" ", "_") for w in written} | classes == client._RECORDED_CLASSES


def test_the_shape_of_an_unknown_exit_holds_sizes_kind_and_status_only():
    shape = client._failure_shape
    assert shape(PRIVATE_TEXT, "", None) == f"stdout={len(PRIVATE_TEXT)} stderr=0 json=no"
    envelope = {"subtype": "success", "is_error": True, "result": f"API Error: 400 {PRIVATE_TEXT}"}
    assert shape("x" * 900, PRIVATE_TEXT, envelope) == (
        f"stdout=900 stderr={len(PRIVATE_TEXT)} json=yes subtype=success is_error=True api_status=400"
    )
    odd = {"subtype": PRIVATE_TEXT, "is_error": PRIVATE_TEXT, "result": [PRIVATE_TEXT]}
    assert shape("", "API Error 529", odd) == (
        "stdout=0 stderr=13 json=yes subtype=other is_error=False api_status=529"
    )

"""The hourly Console probe: one turn, the loop around it, and what is never written.

Whether a turn is due is decided by SQL: that is proved on a real Postgres, in tests/db/test_console_probe_turns_pg.py.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

import pytest

from backend.llm import claude_oauth_client as client
from backend.services.hardening import console_probe as cp
from backend.services.hardening import llm_credit_sentinel as sentinel
from backend.services.llm_clients.pricing import calculate_cost

PRIVATE_TEXT = "cannot reach host=db user=u with s3cr3t-value"


class Pool:
    """A database that gives the next turn of the list, or fails as the list says."""

    def __init__(self, *turns, write_error=None):
        self.turns, self.write_error = list(turns), write_error
        self.asked, self.written = [], []

    async def fetchval(self, sql, *args):
        self.asked.append((sql, args))
        turn = self.turns.pop(0) if self.turns else None
        if isinstance(turn, Exception):
            raise turn
        return turn

    async def execute(self, sql, *args):
        if self.write_error:
            raise self.write_error
        self.written.append((sql, args))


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


def _fails(monkeypatch, error):
    async def broken(*_a, **_k):
        raise error

    monkeypatch.setattr(client, "complete_async", broken)


async def test_a_turn_makes_one_small_call_in_the_listed_lane_and_writes_it(calls):
    pool = Pool(497612)
    assert await cp.run_turn(pool) == "answered"
    assert calls == [
        {
            "model": "claude-haiku-4-5",
            "endpoint": "hardening.credit_sentinel",
            "max_output_tokens": 16,
            "timeout_s": 15.0,
            "total_timeout_s": 30.0,
        }
    ]
    assert pool.asked == [(cp.CLAIM_SQL, ("hardening.credit_sentinel", 0.14))]
    assert pool.written == [(cp.OUTCOME_SQL, (497612, "answered"))]


@pytest.mark.parametrize("turn", [None, OSError(PRIVATE_TEXT)])
async def test_without_a_turn_there_is_no_call(calls, caplog, turn):
    pool = Pool(turn)
    with caplog.at_level(logging.DEBUG):
        assert await cp.run_turn(pool) is None
    assert calls == [] and pool.written == [] and "s3cr3t" not in caplog.text


async def test_a_database_that_never_answers_costs_one_turn_and_no_call(monkeypatch, calls):
    class Stuck(Pool):
        async def fetchval(self, *_a):
            await asyncio.Event().wait()

    monkeypatch.setattr(cp, "DB_WAIT_SECONDS", 0.01)
    assert await asyncio.wait_for(cp.run_turn(Stuck()), 30) is None
    assert calls == []


@pytest.mark.parametrize(
    ("error", "outcome"),
    [
        (
            client.ClaudeOAuthError("failed. Last error class: console_3: cli_exit_1"),
            "cli_exit_1",
        ),
        (client.ClaudeOAuthError(f"failed. Last error class: {PRIVATE_TEXT}"), "unknown"),
        (client.ClaudeOAuthNotAvailable(f"no Console seat {PRIVATE_TEXT}"), "not_available"),
        (RuntimeError(PRIVATE_TEXT), "unknown"),
    ],
)
async def test_a_failure_is_written_as_a_class_and_never_as_a_text(
    monkeypatch, caplog, error, outcome
):
    """Also the failure before any seat, which leaves no row in the ledger of costs."""
    _fails(monkeypatch, error)
    pool = Pool(7)
    with caplog.at_level(logging.DEBUG):
        assert await cp.run_turn(pool) == outcome
    assert pool.written == [(cp.OUTCOME_SQL, (7, outcome))]
    assert f"no seat answered ({outcome})" in caplog.text and "s3cr3t" not in caplog.text


async def test_an_outcome_that_cannot_be_written_is_said_without_its_text(calls, caplog):
    with caplog.at_level(logging.DEBUG):
        assert await cp.run_turn(Pool(7, write_error=OSError(PRIVATE_TEXT))) == "answered"
    assert "outcome not written (OSError)" in caplog.text and "s3cr3t" not in caplog.text


def test_an_answer_every_hour_stays_under_the_approved_limit():
    """At the list price of the fixed model, with the longest answer allowed; the same prompt took 64 tokens in."""
    dearest = calculate_cost(100, cp.MAX_ANSWER_TOKENS, cp.MODEL)
    assert 0 < (31 * 24 + 1) * dearest < cp.STOP_AT_USD < 0.15 - dearest
    assert cp.TICK_SECONDS < 3600


async def test_the_configured_model_does_not_change_the_price_of_the_probe(monkeypatch, calls):
    monkeypatch.setenv(client.DEFAULT_MODEL_ENV, "claude-opus-5")
    await cp.probe()
    assert calls[0]["model"] == "claude-haiku-4-5"


@pytest.mark.parametrize("value", ["false", "0", "no", "off", " False "])
async def test_the_switch_turns_it_off(monkeypatch, value):
    monkeypatch.setenv("CONSOLE_PROBE_ENABLED", value)
    assert cp.start_console_probe_task(Pool()) is None


async def test_without_a_database_it_does_not_start(monkeypatch):
    monkeypatch.delenv("CONSOLE_PROBE_ENABLED", raising=False)
    assert cp.start_console_probe_task(None) is None


async def test_the_loop_looks_every_ten_minutes_and_outlives_a_broken_turn(
    monkeypatch, calls, caplog
):
    slept: list[float] = []

    async def sleep(seconds):
        slept.append(seconds)
        if len(slept) > 4:
            raise asyncio.CancelledError

    real_turn, seen = cp.run_turn, []

    async def turn(pool):
        seen.append(pool)
        if len(seen) == 2:
            raise ImportError(PRIVATE_TEXT)
        return await real_turn(pool)

    monkeypatch.setattr(cp.asyncio, "sleep", sleep)
    monkeypatch.setattr(cp, "run_turn", turn)
    monkeypatch.delenv("CONSOLE_PROBE_ENABLED", raising=False)
    with caplog.at_level(logging.DEBUG):
        task = cp.start_console_probe_task(Pool(1, OSError("x"), None))
        with pytest.raises(asyncio.CancelledError):
            await task
    assert slept == [60, 600, 600, 600, 600] and len(seen) == 4 and len(calls) == 1
    assert "turn failed (ImportError)" in caplog.text and "s3cr3t" not in caplog.text


async def test_the_stop_ends_a_turn_in_flight(monkeypatch):
    reached = asyncio.Event()

    async def hangs(*_a, **_k):
        reached.set()
        await asyncio.Event().wait()

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(client, "complete_async", hangs)
    monkeypatch.setattr(cp.asyncio, "sleep", no_sleep)
    monkeypatch.delenv("CONSOLE_PROBE_ENABLED", raising=False)
    task = cp.start_console_probe_task(Pool(1))
    await asyncio.wait_for(reached.wait(), 30)
    # asyncio.wait, not wait_for: a timeout of wait_for would cancel the loop and hide a stop that does not stop
    _, still_waiting = await asyncio.wait(
        [asyncio.create_task(cp.stop_console_probe_task(task))], timeout=10
    )
    assert not still_waiting and task.cancelled()
    await cp.stop_console_probe_task(None)


async def test_the_stop_ends_a_loop_whose_call_swallows_the_first_cancellation(monkeypatch):
    """As the cost recorder does: it takes the cancellation and answers its caller with what it knows."""
    reached = asyncio.Event()

    async def swallows(*_a, **_k):
        reached.set()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.Event().wait()

    slept = []

    async def sleep(_seconds):
        slept.append(1)
        if len(slept) > 1:  # the sleep after the turn, which nothing ends but a second cancellation
            await asyncio.Event().wait()

    pool = Pool(1)
    monkeypatch.setattr(client, "complete_async", swallows)
    monkeypatch.setattr(cp.asyncio, "sleep", sleep)
    monkeypatch.setattr(cp, "STOP_TRY_SECONDS", 0.05)
    monkeypatch.delenv("CONSOLE_PROBE_ENABLED", raising=False)
    task = cp.start_console_probe_task(pool)
    await asyncio.wait_for(reached.wait(), 30)
    _, still_waiting = await asyncio.wait(
        [asyncio.create_task(cp.stop_console_probe_task(task))], timeout=10
    )
    assert not still_waiting and task.cancelled() and len(pool.written) == 1 and len(slept) == 2


async def test_the_stop_gives_up_on_a_loop_that_never_ends(monkeypatch, caplog):
    let_go = asyncio.Event()

    async def stubborn():
        while not let_go.is_set():
            with contextlib.suppress(asyncio.CancelledError):
                await let_go.wait()

    monkeypatch.setattr(cp, "STOP_TRY_SECONDS", 0.01)
    task = asyncio.create_task(stubborn())
    await asyncio.wait({task}, timeout=0.01)
    _, still_waiting = await asyncio.wait(
        [asyncio.create_task(cp.stop_console_probe_task(task))], timeout=10
    )
    assert not still_waiting and not task.done() and "still running after 5" in caplog.text
    let_go.set()
    await asyncio.wait({task}, timeout=10)


def test_the_stop_costs_a_shutdown_a_few_seconds_at_most():
    assert cp.STOP_TRIES >= 2 and cp.STOP_TRIES * cp.STOP_TRY_SECONDS <= 5


def test_the_always_on_process_starts_it_and_stops_it_before_the_pool():
    import inspect

    from backend.app import main_api
    from backend.app.setup import service_initializer as setup
    from backend.services.hardening import llm_credit_sentinel_cli as cli

    light = inspect.getsource(setup.initialize_services_light)
    assert "app.state.console_probe_task = start_console_probe_task(db_pool)" in light
    assert light.index('"DISABLE_BACKGROUND_WORKERS"') < light.index("start_console_probe_task")
    assert "console_probe" not in inspect.getsource(setup.initialize_services)
    end = inspect.getsource(main_api)
    stop = 'await stop_console_probe_task(getattr(app.state, "console_probe_task", None))'
    assert end.index(stop) < end.index("await db_pool.close()")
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
        ("console_1: rate limited", "ClaudeOAuthError: rate_limited"),
        ("global_deadline", "ClaudeOAuthError: global_deadline"),
        (f"console_1: {PRIVATE_TEXT}", "ClaudeOAuthError: unknown"),
        ("john smith", "ClaudeOAuthError: unknown"),
        ("console_1: sk_live_secret", "ClaudeOAuthError: unknown"),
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

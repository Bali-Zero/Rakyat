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
from backend.services.llm_clients.pricing import calculate_cost

PRIVATE_TEXT = "cannot reach host=db user=u with s3cr3t-value"


class Connection:
    """Asks in a transaction or not at all, as the lock of the claim needs."""

    def __init__(self, pool):
        self.pool, self.open = pool, False

    @contextlib.asynccontextmanager
    async def transaction(self):
        self.open = True
        yield
        self.open = False

    async def execute(self, sql, *args):
        assert self.open
        self.pool.asked.append((sql, args))

    async def fetchval(self, sql, *args):
        assert self.open
        return await self.pool.next_turn(sql, *args)


class Pool:
    """A database that gives the next turn of the list, or fails as the list says."""

    def __init__(self, *turns, write_error=None):
        self.turns, self.write_error = list(turns), write_error
        self.asked, self.written = [], []

    @contextlib.asynccontextmanager
    async def acquire(self):
        yield Connection(self)

    async def next_turn(self, sql, *args):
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
        made.append({"prompt": prompt, **kwargs})
        return client.ClaudeOAuthResponse(
            text="PONG", token_label="console_1", elapsed_s=0.1, attempts=1, prompt_tokens=64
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
            "prompt": "Reply with exactly: PONG",
            "model": "claude-sonnet-5-6",
            "endpoint": "hardening.credit_sentinel",
            "max_output_tokens": 16,
            "timeout_s": 15.0,
            "total_timeout_s": 30.0,
            "only_seat": 497612,
        }
    ]
    assert pool.asked == [
        (cp.LOCK_SQL, ()),
        (cp.CLAIM_SQL, ("hardening.credit_sentinel", 0.14, 5)),
    ]
    assert pool.written == [(cp.OUTCOME_SQL, (497612, "answered", 64))]


@pytest.mark.parametrize(
    ("tokens", "outcome"),
    [(None, "answered"), (100, "answered"), (101, "too_dear"), (9000, "too_dear")],
)
async def test_an_answer_that_took_too_many_tokens_is_written_as_such(
    monkeypatch, caplog, tokens, outcome
):
    async def complete(*_a, **_k):
        return client.ClaudeOAuthResponse("PONG", "console_1", 0.1, 1, prompt_tokens=tokens)

    monkeypatch.setattr(client, "complete_async", complete)
    pool = Pool(7)
    with caplog.at_level(logging.DEBUG):
        assert await cp.run_turn(pool) == outcome
    assert pool.written == [(cp.OUTCOME_SQL, (7, outcome, tokens))]
    assert ("over the limit of 100" in caplog.text) is (outcome == "too_dear")
    assert f"outcome = '{cp.TOO_DEAR}'" in cp.CLAIM_SQL


async def test_the_credit_sentinel_still_asks_every_seat(calls):
    assert await cp.probe() == "PONG"
    assert calls[0]["only_seat"] is None


@pytest.mark.parametrize("turn", [None, OSError(PRIVATE_TEXT)])
async def test_without_a_turn_there_is_no_call(calls, caplog, turn):
    pool = Pool(turn)
    with caplog.at_level(logging.DEBUG):
        assert await cp.run_turn(pool) is None
    assert calls == [] and pool.written == [] and "s3cr3t" not in caplog.text


async def test_a_database_that_never_answers_costs_one_turn_and_no_call(monkeypatch, calls):
    class Stuck(Pool):
        async def next_turn(self, *_a):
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
    assert pool.written == [(cp.OUTCOME_SQL, (7, outcome, None))]
    assert f"did not answer ({outcome})" in caplog.text and "s3cr3t" not in caplog.text


async def test_an_outcome_that_cannot_be_written_is_said_without_its_text(calls, caplog):
    with caplog.at_level(logging.DEBUG):
        assert await cp.run_turn(Pool(7, write_error=OSError(PRIVATE_TEXT))) == "answered"
    assert "outcome not written (OSError)" in caplog.text and "s3cr3t" not in caplog.text


async def test_a_write_that_never_ends_does_not_hold_the_loop(monkeypatch, calls, caplog):
    class Stuck(Pool):
        async def execute(self, *_a):
            await asyncio.Event().wait()

    monkeypatch.setattr(cp, "DB_WAIT_SECONDS", 0.01)
    assert await asyncio.wait_for(cp.run_turn(Stuck(7)), 30) == "answered"
    assert "outcome not written (TimeoutError)" in caplog.text


def test_an_answer_every_hour_stays_under_the_approved_limit():
    """At the list price of the fixed model. This call took 64 tokens in and 5 out, 29 times out of 29, on these seats.
    Longer answers reach the threshold of the ledger sooner, and one more call after it stays under the limit too."""
    measured = calculate_cost(64, 5, cp.MODEL)
    longest = calculate_cost(cp.MAX_PROMPT_TOKENS, cp.MAX_ANSWER_TOKENS, cp.MODEL)
    assert measured == pytest.approx(0.000178)
    assert (31 * 24 + 1) * measured < cp.STOP_AT_USD < 0.15 - longest
    assert cp.TICK_SECONDS < 3600


async def test_the_configured_model_does_not_change_the_price_of_the_probe(monkeypatch, calls):
    monkeypatch.setenv(client.DEFAULT_MODEL_ENV, "claude-opus-5")
    await cp.probe()
    assert calls[0]["model"] == "claude-sonnet-5-6"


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
    assert end.index(stop) < end.index("await _close_db_pool(db_pool)")
    assert end.count(".close(), wait_s)") == 1 and "await db_pool.close()" not in end
    assert cli._probe is cp.probe


class ClosingPool:
    """A pool whose close ends, never ends, or fails."""

    def __init__(self, how):
        self.how, self.cut = how, 0

    async def close(self):
        if self.how == "never":
            await asyncio.Event().wait()
        if self.how == "fails":
            raise OSError("broken")

    def terminate(self):
        self.cut += 1


async def test_a_pool_that_closes_is_not_cut_and_one_that_does_not_is(caplog):
    from backend.app.main_api import _close_db_pool

    good, stuck = ClosingPool("ends"), ClosingPool("never")
    with caplog.at_level(logging.DEBUG):
        await _close_db_pool(good)
        ended, _ = await asyncio.wait(
            [asyncio.create_task(_close_db_pool(stuck, wait_s=0.01))], timeout=10
        )
    assert (good.cut, stuck.cut, len(ended)) == (0, 1, 1)
    assert next(iter(ended)).exception() is None and "connections cut" in caplog.text
    with pytest.raises(OSError):
        await _close_db_pool(ClosingPool("fails"))


def test_a_shutdown_waits_ten_seconds_for_the_pool():
    import inspect

    from backend.app.main_api import _close_db_pool

    assert inspect.signature(_close_db_pool).parameters["wait_s"].default == 10.0

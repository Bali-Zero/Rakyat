"""CPU time of a piece of work, for the tests that keep a parser from stalling."""

import time
from collections.abc import Callable


def least_cpu_seconds(work: Callable[[], object], readings: int = 3) -> float:
    """The cheapest of several readings of ``work``, in CPU seconds of this process.

    CPU time leaves out the moments a busy runner suspends the process. It still counts a garbage
    collection or another thread that falls inside a reading, which can add a whole second to work
    of a few milliseconds; that only ever adds, so the cheapest reading is the one to judge. Work
    that really stalls is slow in every reading."""
    cheapest = float("inf")
    for _ in range(readings):
        started = time.process_time()
        work()
        cheapest = min(cheapest, time.process_time() - started)
    return cheapest

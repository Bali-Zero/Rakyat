"""CPU time of a piece of work, and how it grows, for the tests that keep a parser from stalling."""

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


def assert_linear(
    read: Callable[[str], object], text_of: Callable[[int], str], *sizes: int
) -> None:
    """Eight times the text costs about eight times the work; a quadratic reading costs sixty-four.

    Never a number of seconds: that measures the runner, not the reader (2026-12-16: 7.6 seconds there for 1.4
    here, and main was red). Processor time, so that other tests do not count, and three turns before a verdict.

    Two sizes where one is not enough: a fast copy of the text at every step (``text[i:]``) shows only on a big
    text, and there a slow one would take minutes. The small text comes first and stops the slow one.
    """

    def cpu(text: str) -> float:
        started = time.process_time()
        read(text)
        return time.process_time() - started

    for size in sizes:
        small, large = text_of(size), text_of(8 * size)
        cpu(small)  # the first reading also pays for the caches
        turns = []
        for _ in range(3):
            # the big one first: a reader that remembers its last text must not find the small one there
            grown, base = cpu(large), cpu(small)
            turns.append((base, grown))
            if grown < 24 * base:
                break
        else:
            raise AssertionError(f"eight times {size} costs more than 24 times the work: {turns}")

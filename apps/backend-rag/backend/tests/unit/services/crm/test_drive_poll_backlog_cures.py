"""F3 of part 1's signer: a walk told to stop makes no second request while it retries."""

from __future__ import annotations

import threading
from typing import Any

import pytest

from backend.services.crm import drive_poll_backlog as bl


class Client:
    """The first request fails and sets the stop flag, like a stop that arrives while failing."""

    def __init__(self, stop: threading.Event | None) -> None:
        self.calls, self.stop = 0, stop
        self.service = self

    def changes(self) -> Client:
        return self

    def list(self, **kw: Any) -> Client:
        return self

    def execute(self) -> dict[str, Any]:
        self.calls += 1
        if self.stop is not None:
            self.stop.set()
        raise OSError("down")


def test_a_stop_during_the_retry_wait_makes_no_second_request():
    stop = threading.Event()
    client = Client(stop)
    with pytest.raises(bl.WalkStopped):
        bl.count_waiting(client, "start", stop=stop)
    assert client.calls == 1


def test_without_a_stop_flag_the_retry_still_happens_once():
    client, slept = Client(None), []
    with pytest.raises(OSError):
        bl.count_waiting(client, "start", sleep=slept.append)
    assert client.calls == 2 and slept == [1]

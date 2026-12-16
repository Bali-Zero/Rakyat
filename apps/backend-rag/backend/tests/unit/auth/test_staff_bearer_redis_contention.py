"""Real-pool contention coverage for the GARUDA staff Bearer revocation check.

The check runs on the shared sync Redis pool, which raises instead of waiting. This
file builds its OWN pool of 5 on purpose (POOL_SIZE, not the production size
SYNC_POOL_MAX_CONNECTIONS): a small pool makes a caller that holds more than one
connection at a time visible. The production size is covered by
test_sync_redis_pool_fits_the_threadpool.py. These tests drive the REAL `is_session_revoked_sync` and a REAL
redis-py `ConnectionPool` against an in-process RESP stub, with many concurrent
`_resolve_bearer_actor` calls, so a valid token refused under contention shows up.

Determinism: the stub holds the first EXISTS answers until FIVE distinct connections
have each sent one (bounded by HOLD_TIMEOUT). A caller that runs six or more checks
at once therefore has five connections open and parked, and the sixth cannot get one:
the pool raises, the check fails closed and a valid token is refused. A caller that
serializes its checks only ever opens one connection and just waits out the bounded
hold once.
"""

from __future__ import annotations

import asyncio
import secrets
import socket
import socketserver
import threading
import time
from types import SimpleNamespace

import jwt
import pytest
import redis

from backend.app.core.config import settings
from backend.core.redis_manager import RedisManager
from backend.services.garuda_portal import staff_auth

POOL_SIZE = 5
CALLS = 24
HOLD_TIMEOUT = 0.4
DELAY = 0.02


class _Stub:
    def __init__(self, *, revoked: bool = False) -> None:
        self.revoked = revoked
        self.lock = threading.Lock()
        self.exists_conns: set[int] = set()
        self.released = threading.Event()
        self.threads: set[str] = set()
        stub = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                stub.serve(self)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @staticmethod
    def _read_command(rfile) -> list[bytes] | None:
        line = rfile.readline()
        if not line:
            return None
        count = int(line[1:])
        parts = []
        for _ in range(count):
            size = int(rfile.readline()[1:])
            parts.append(rfile.read(size + 2)[:-2])
        return parts

    def serve(self, handler) -> None:
        conn_id = id(handler)
        while True:
            try:
                cmd = self._read_command(handler.rfile)
            except (OSError, ValueError):
                return
            if cmd is None:
                return
            name = cmd[0].upper()
            if name == b"EXISTS":
                with self.lock:
                    self.exists_conns.add(conn_id)
                    if len(self.exists_conns) >= POOL_SIZE:
                        self.released.set()
                self.released.wait(HOLD_TIMEOUT)
                self.released.set()
            time.sleep(DELAY)
            if name == b"EXISTS":
                reply = b":1\r\n" if self.revoked else b":0\r\n"
            elif name == b"GET":
                reply = b"$-1\r\n"
            else:
                reply = b"+OK\r\n"
            try:
                handler.wfile.write(reply)
                handler.wfile.flush()
            except OSError:
                return

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


@pytest.fixture
def wired(monkeypatch: pytest.MonkeyPatch):
    """Real pool-backed client behind RedisManager, revocation enabled."""
    secret = secrets.token_urlsafe(48)
    monkeypatch.setattr(settings, "jwt_secret_key", secret)
    monkeypatch.setattr(settings, "enable_token_revocation", True)
    created: list[tuple[_Stub | None, redis.Redis]] = []

    def wire(stub: _Stub | None = None, port: int | None = None) -> redis.Redis:
        client = redis.from_url(
            f"redis://127.0.0.1:{port or stub.port}/0",
            protocol=2,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=5,
            max_connections=POOL_SIZE,
        )
        manager = SimpleNamespace(get_sync_client=lambda: client)
        monkeypatch.setattr(RedisManager, "get_instance", classmethod(lambda cls: manager))
        created.append((stub, client))
        return client

    yield secret, wire
    for stub, client in created:
        client.close()
        if stub is not None:
            stub.close()


def _bearer(secret: str, n: int) -> str:
    now = int(time.time())
    claims = {
        "sub": f"synthetic-{n}",
        "email": f"synthetic-{n}@example.com",
        "role": "admin",
        "type": "access",
        "iat": now,
        "exp": now + 3600,
        "jti": f"synthetic-jti-{n}",
    }
    return "Bearer " + jwt.encode(claims, secret, algorithm="HS256")


@pytest.mark.asyncio
async def test_concurrent_valid_staff_tokens_are_all_accepted_on_the_real_pool(wired) -> None:
    secret, wire = wired
    stub = _Stub()
    wire(stub)
    ticks = 0
    stop = asyncio.Event()

    async def ticker() -> None:
        nonlocal ticks
        while not stop.is_set():
            ticks += 1
            await asyncio.sleep(0.01)

    tick_task = asyncio.create_task(ticker())
    try:
        results = await asyncio.wait_for(
            asyncio.gather(
                *(staff_auth._resolve_bearer_actor(_bearer(secret, i)) for i in range(CALLS))
            ),
            timeout=60,
        )
    finally:
        stop.set()
        await tick_task

    refused = [i for i, r in enumerate(results) if r is None]
    assert refused == []
    assert [r["email"] for r in results] == [f"synthetic-{i}@example.com" for i in range(CALLS)]
    # the loop kept running while the blocking checks were in flight: they take over a
    # second, about a hundred ticks; a loop that ran them itself would tick a few times
    assert ticks >= 10
    # this caller never held more than one connection of the pool
    assert len(stub.exists_conns) == 1


@pytest.mark.asyncio
async def test_revoked_jti_is_refused_through_the_real_pool(wired) -> None:
    secret, wire = wired
    wire(_Stub(revoked=True))
    assert await staff_auth._resolve_bearer_actor(_bearer(secret, 1)) is None
    assert await staff_auth.verify_staff_session(_bearer(secret, 1)) is None


@pytest.mark.asyncio
async def test_store_down_fails_closed_through_the_real_pool(wired) -> None:
    secret, wire = wired
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]
    wire(None, port=closed_port)
    assert await staff_auth._resolve_bearer_actor(_bearer(secret, 1)) is None

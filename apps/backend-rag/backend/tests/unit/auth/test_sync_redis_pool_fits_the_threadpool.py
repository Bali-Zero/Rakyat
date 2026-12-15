"""The shared SYNC Redis pool must fit every thread that can hold a connection.

redis-py's ConnectionPool RAISES when exhausted instead of waiting. `get_current_user`
is a plain `def` dependency, so Starlette runs it in anyio's threadpool (40 threads at
once by default) and each one does a blocking revocation check on the shared sync
client. A pool smaller than that answers a VALID token with 503 under load.

These tests use the REAL `RedisManager.initialize`, a REAL pool and a REAL FastAPI app
driven through httpx's ASGITransport, against an in-process RESP stub (no real Redis).
No clock decides the outcome: each thread that takes a connection keeps it until all
40 threads have asked the pool for one, whether they got it or were refused.
"""

from __future__ import annotations

import asyncio
import secrets
import socketserver
import threading
import time

import anyio.to_thread
import httpx
import jwt
import pytest
from fastapi import Depends, FastAPI

from backend.app.core.config import settings
from backend.app.deps.auth import get_current_user
from backend.core import redis_manager
from backend.core.redis_manager import SYNC_POOL_MAX_CONNECTIONS, RedisManager

REQUESTS = 40
# holders other than the threadpool: the event loop and the staff-auth executor
OTHER_HOLDERS = 2


class _Stub:
    def __init__(self) -> None:
        stub = self

        class Handler(socketserver.StreamRequestHandler):
            timeout = 10  # a connection left open cannot hang close()

            def handle(self) -> None:
                stub.serve(self)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = False  # server_close() joins the handler threads
            allow_reuse_address = True
            request_queue_size = 128  # 40 connections arrive at once

        self.server = Server(("127.0.0.1", 0), Handler)
        self.url = f"redis://127.0.0.1:{self.server.server_address[1]}/0"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @staticmethod
    def _read_command(rfile) -> list[bytes] | None:
        line = rfile.readline()
        if not line:
            return None
        parts = []
        for _ in range(int(line[1:])):
            size = int(rfile.readline()[1:])
            parts.append(rfile.read(size + 2)[:-2])
        return parts

    def serve(self, handler) -> None:
        while True:
            try:
                cmd = self._read_command(handler.rfile)
            except (OSError, ValueError):
                return
            if cmd is None:
                return
            name = cmd[0].upper()
            if name == b"EXISTS":
                reply = b":0\r\n"
            elif name == b"HELLO":
                # redis-py defaults to RESP3: answer the handshake with a RESP3 map
                reply = b"%1\r\n$5\r\nproto\r\n:3\r\n"
            elif name == b"PING":
                reply = b"+PONG\r\n"
            elif name == b"GET":
                reply = b"_\r\n"  # RESP3 null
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
def stub():
    server = _Stub()
    yield server
    server.close()


@pytest.fixture
def secret(monkeypatch: pytest.MonkeyPatch) -> str:
    value = secrets.token_urlsafe(48)
    monkeypatch.setattr(settings, "jwt_secret_key", value)
    monkeypatch.setattr(settings, "enable_token_revocation", True)
    return value


@pytest.fixture
async def fresh_manager(stub):
    """A clean singleton, with both clients closed before the stub goes away."""
    RedisManager.reset()
    yield
    await RedisManager.get_instance().close()
    RedisManager.reset()


class _HeldPool:
    """Wraps the real pool's get_connection: nobody gives back before all have asked."""

    def __init__(self, pool, monkeypatch: pytest.MonkeyPatch) -> None:
        self.take = pool.get_connection
        self.lock = threading.Lock()
        self.all_asked = threading.Event()
        self.asked = 0
        self.held = 0
        monkeypatch.setattr(pool, "get_connection", self.get_connection)

    def get_connection(self, *args, **kwargs):
        if self.all_asked.is_set():
            return self.take(*args, **kwargs)
        try:
            connection = self.take(*args, **kwargs)
        except Exception:
            self._count(held=0)
            raise
        self._count(held=1)
        assert self.all_asked.wait(timeout=60), "fewer than 40 threads asked for a connection"
        return connection

    def _count(self, *, held: int) -> None:
        with self.lock:
            self.asked += 1
            self.held += held
            if self.asked == REQUESTS:
                self.all_asked.set()


def _bearer(secret: str, n: int) -> dict[str, str]:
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
    return {"Authorization": "Bearer " + jwt.encode(claims, secret, algorithm="HS256")}


@pytest.mark.asyncio
async def test_forty_concurrent_valid_bearers_are_all_accepted(
    stub, secret, fresh_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    RedisManager.get_instance().initialize(redis_url=stub.url)
    client = RedisManager.get_instance().get_sync_client()
    assert client is not None
    pool = _HeldPool(client.connection_pool, monkeypatch)

    app = FastAPI()

    @app.get("/whoami")
    async def whoami(user: dict = Depends(get_current_user)) -> dict:
        return {"email": user["email"]}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        responses = await asyncio.wait_for(
            asyncio.gather(
                *(client.get("/whoami", headers=_bearer(secret, i)) for i in range(REQUESTS))
            ),
            timeout=90,
        )

    assert [r.status_code for r in responses] == [200] * REQUESTS
    assert pool.held == REQUESTS  # all 40 held a connection at the same moment


@pytest.mark.asyncio
async def test_reconnect_path_builds_the_sync_client_with_the_same_pool_size(
    stub, fresh_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager = RedisManager.get_instance()
    manager._redis_url = stub.url
    manager._available = False

    async def no_wait(_delay: float) -> None:
        return None

    monkeypatch.setattr(redis_manager.asyncio, "sleep", no_wait)
    await asyncio.wait_for(manager._reconnect_loop(), timeout=10)

    sync_client = manager.get_sync_client()
    assert sync_client is not None
    assert sync_client.connection_pool.max_connections == SYNC_POOL_MAX_CONNECTIONS


@pytest.mark.asyncio
async def test_pool_size_covers_the_threadpool_and_the_other_callers() -> None:
    threadpool = anyio.to_thread.current_default_thread_limiter().total_tokens
    assert SYNC_POOL_MAX_CONNECTIONS >= threadpool + OTHER_HOLDERS

"""The shared SYNC Redis pool must fit every thread that can hold a connection.

redis-py's ConnectionPool RAISES when exhausted instead of waiting. `get_current_user`
is a plain `def` dependency, so Starlette runs it in anyio's threadpool (40 threads at
once by default) and each one does a blocking revocation check on the shared sync
client. A pool smaller than that answers a VALID token with 503 under load.

These tests use the REAL `RedisManager.initialize`, a REAL pool and a REAL FastAPI app
driven through httpx's ASGITransport, against an in-process RESP stub (no real Redis).
The stub parks the first EXISTS of every connection until PARKED_CONNECTIONS distinct
connections have arrived (bounded by HOLD_TIMEOUT), so all 40 threadpool threads really
hold a connection at the same moment.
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
PARKED_CONNECTIONS = 40
HOLD_TIMEOUT = 4.0  # under the client's 5 s socket timeout
# holders other than the threadpool: the event loop and the staff-auth executor
OTHER_HOLDERS = 2


class _Stub:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.exists_conns: set[int] = set()
        self.released = threading.Event()
        stub = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                stub.serve(self)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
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
                    if len(self.exists_conns) >= PARKED_CONNECTIONS:
                        self.released.set()
                self.released.wait(HOLD_TIMEOUT)
                self.released.set()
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
def fresh_manager():
    RedisManager.reset()
    yield
    RedisManager.reset()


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
async def test_forty_concurrent_valid_bearers_are_all_accepted(stub, secret, fresh_manager) -> None:
    RedisManager.get_instance().initialize(redis_url=stub.url)
    assert RedisManager.get_instance().get_sync_client() is not None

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
            timeout=30,
        )

    assert [r.status_code for r in responses] == [200] * REQUESTS
    assert len(stub.exists_conns) == REQUESTS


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

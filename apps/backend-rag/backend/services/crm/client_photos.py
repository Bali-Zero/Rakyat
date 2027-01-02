"""Photos of clients in our object storage, read for a colleague who may see the client.

They have threads and limits of their own: a page of clients asks for many photos at once, and
a slow storage must keep waiting only the photos, never the rest of the API.
"""

from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Any

from botocore.config import Config
from botocore.exceptions import ClientError

from backend.services.canva_renderer_v2 import _tigris

CONTENT_TYPES = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
_THREADS = 8
_POOL = ThreadPoolExecutor(max_workers=_THREADS, thread_name_prefix="client-photo")
_LIMIT_S = 20.0  # Waiting for a thread included: what is asked after a stall does not pile up.
_STORE_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _new_store() -> Any:
    return _tigris.get_s3_client(
        Config(
            connect_timeout=2,
            read_timeout=5,
            retries={"total_max_attempts": 2, "mode": "standard"},
            max_pool_connections=_THREADS,
        )
    )


def _store() -> Any:
    with _STORE_LOCK:  # Building a client is not thread-safe; using one is.
        return _new_store()


def own_key(avatar_url: str) -> str | None:
    """The object's key when the photo is in our storage, else None."""
    key = avatar_url.removeprefix(f"https://{_tigris.PUBLIC_HOST}/")
    return key if key != avatar_url and key.startswith("client-avatar/") else None


def _read(key: str) -> tuple[bytes, str] | None:
    try:
        found = _store().get_object(Bucket=_tigris.BUCKET, Key=key)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in {"NoSuchKey", "404"}:
            return None
        raise
    media_type = found.get("ContentType")
    with found["Body"] as body:
        # Only an image type goes out, whatever was written next to the object.
        return body.read(), media_type if media_type in CONTENT_TYPES else "image/jpeg"


async def read(key: str) -> tuple[bytes, str] | None:
    """The photo and its type, or None when the storage has no such object."""
    reading = asyncio.get_running_loop().run_in_executor(_POOL, _read, key)
    return await asyncio.wait_for(reading, _LIMIT_S)

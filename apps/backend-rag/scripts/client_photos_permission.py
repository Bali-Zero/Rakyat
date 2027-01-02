#!/usr/bin/env python3
"""Who can read the photos of clients that are already in our object storage.

Photos used to be written with a public permission: whoever had the address saw the photo.
Kita now reads them through `GET /api/crm/clients/{id}/avatar`, with our key, so the
permission can go. This looks at every object under `client-avatar/`, not only at the ones
the database names, and prints counts, never an address.

    python -m scripts.client_photos_permission                     # only look
    python -m scripts.client_photos_permission --apply --limit 1   # change one, then look at it
    python -m scripts.client_photos_permission --apply             # change all
    python -m scripts.client_photos_permission --apply --acl public-read   # the way back
"""

from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from typing import Any

from backend.services.canva_renderer_v2 import _tigris

PREFIX = "client-avatar/"


def _photos(s3: Any) -> Iterator[str]:
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=_tigris.BUCKET, Prefix=PREFIX)
    for page in pages:
        for found in page.get("Contents", []):
            yield found["Key"]


def _seen_without_a_key(key: str) -> bool:
    """Ask for the photo as a stranger would."""
    asked = urllib.request.Request(f"https://{_tigris.PUBLIC_HOST}/{key}", method="HEAD")
    try:
        with urllib.request.urlopen(asked, timeout=10):
            return True
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403, 404}:
            return False
        raise


def _one(s3: Any, key: str, acl: str | None) -> str:
    try:
        if acl:
            s3.put_object_acl(Bucket=_tigris.BUCKET, Key=key, ACL=acl)
        return "public" if _seen_without_a_key(key) else "private"
    except Exception as exc:
        return f"failed: {type(exc).__name__}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="change the permission")
    parser.add_argument("--acl", choices=["private", "public-read"], default="private")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args(argv)

    s3 = _tigris.get_s3_client()
    acl = args.acl if args.apply else None
    with ThreadPoolExecutor(max_workers=8) as pool:
        seen = Counter(pool.map(lambda key: _one(s3, key, acl), islice(_photos(s3), args.limit)))

    print(f"set to {acl}, then looked:" if acl else "only looked:", dict(seen))
    wanted = {"private": "private", "public-read": "public"}.get(acl or "")
    wrong = [state for state in seen if state.startswith("failed") or wanted not in {None, state}]
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())

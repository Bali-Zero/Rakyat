"""One isolated, offline optical read at a time on each permit consumer."""

from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import sys
from pathlib import Path

from backend.services.crm.issued_visa_fields import normalized
from backend.services.crm.visa_reading import read_scan_page

_SLOT = asyncio.Semaphore(1)
_CHILD = Path(__file__).with_name("visa_optical_child.py")


def agreement(observations: object) -> dict[str, str]:
    """Never combine answers. Require complete readings and the same captions, text and facts."""
    if not isinstance(observations, list) or len(observations) != 2:
        raise ValueError("invalid_visa_observations")
    pages = []
    fields = []
    for text in observations:
        if (
            not isinstance(text, str)
            or not 0 < len(text) <= 12000
            or any(not ch.isprintable() and ch != "\n" for ch in text)
        ):
            raise ValueError("invalid_visa_observation")
        page = "\n".join(
            re.sub(r" *: *", ": ", normalized(row)).rstrip() for row in text.splitlines()
        )
        fields.append(read_scan_page(page))
        pages.append(page)
    if pages[0] != pages[1] or fields[0] != fields[1]:
        raise ValueError("visa_observations_disagree")
    return fields[0]


def _libraries() -> str:
    # The runtime image installs the libraries in a private prefix. Resolve
    # only the installed packages, never the application or working directory.
    import PIL
    import pypdf

    return os.pathsep.join(
        sorted({str(Path(package.__file__).resolve().parent.parent) for package in (PIL, pypdf)})
    )


async def read_scan(data: bytes, mime: str) -> dict[str, str]:
    if mime not in {"image/jpeg", "image/png", "application/pdf"}:
        raise ValueError("unsupported_raster")
    async with _SLOT:
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            "-P",
            "-s",
            "-B",
            str(_CHILD),
            mime,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env={
                "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
                "PYTHONPATH": _libraries(),
                "OMP_THREAD_LIMIT": "1",
                "LANG": "C",
            },
            start_new_session=True,
        )
        try:
            output, _ = await asyncio.wait_for(child.communicate(data), timeout=45)
        finally:
            if child.returncode is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await child.wait()
    if child.returncode == 2 or len(output) > 65536:
        raise ValueError("unsupported_visa_scan")
    if child.returncode != 0:
        raise RuntimeError("visa_optical_unavailable")
    return agreement(json.loads(output))

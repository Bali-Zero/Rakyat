"""After `preload_openai_embeddings` the first embedding call imports no further openai module."""

import os
import subprocess
import sys
from pathlib import Path

BACKEND_RAG = Path(__file__).resolve().parents[4]
PROBE = """
import asyncio, sys
from backend.core.embeddings import preload_openai_embeddings
from openai import AsyncOpenAI

def loaded():
    return {m for m in sys.modules if m.split(".")[0] == "openai"}

client = AsyncOpenAI(api_key="x", base_url="http://127.0.0.1:1", max_retries=0, timeout=2)
before = loaded()
if sys.argv[1] == "preload":
    preload_openai_embeddings()
ready = loaded()

async def first_call():
    try:
        await client.embeddings.create(model="text-embedding-3-small", input=["x"])
    except Exception:
        pass

asyncio.run(first_call())
print(len(ready - before), len(loaded() - ready))
"""


def _probe(mode: str) -> tuple[int, int]:
    result = subprocess.run(
        [sys.executable, "-c", PROBE, mode],
        cwd=BACKEND_RAG,
        env={**os.environ, "PYTHONPATH": str(BACKEND_RAG)},
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    preloaded, first_call = result.stdout.split()[-2:]
    return int(preloaded), int(first_call)


def test_the_first_call_is_the_one_that_imports_without_the_preload():
    preloaded, first_call = _probe("bare")
    assert preloaded == 0 and first_call > 100


def test_the_preload_takes_every_openai_import_off_the_first_call():
    preloaded, first_call = _probe("preload")
    assert preloaded > 100 and first_call == 0

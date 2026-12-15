"""Building the OpenAI generator imports the SDK modules the first embedding call needs."""

import os
import subprocess
import sys
from pathlib import Path

BACKEND_RAG = Path(__file__).resolve().parents[4]
# The call goes through the SDK, not through the generator: `_embed_batch` records its cost, and a
# child process has none of the parent's patches, so it would write to the real ledger.
PROBE = """
import asyncio, sys
import httpx
from openai import AsyncOpenAI

def loaded():
    return sum(m.split(".")[0] == "openai" for m in sys.modules)

def answer(request):
    row = {"object": "embedding", "index": 0, "embedding": [0.5] * 1536}
    usage = {"prompt_tokens": 1, "total_tokens": 1}
    return httpx.Response(200, json={"object": "list", "data": [row], "model": "m", "usage": usage})

async def first_call():
    http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    sdk = AsyncOpenAI(api_key="x", max_retries=0, http_client=http)
    before = loaded()
    result = await sdk.embeddings.create(model="text-embedding-3-small", input=["x"])
    return len(result.data[0].embedding), loaded() - before

if sys.argv[1] == "generator":
    from backend.core.embeddings import EmbeddingsGenerator

    assert EmbeddingsGenerator(api_key="x", provider="openai").provider == "openai"

print(*asyncio.run(first_call()))
"""


def _first_call_after(setup: str) -> tuple[int, int]:
    result = subprocess.run(
        [sys.executable, "-c", PROBE, setup],
        cwd=BACKEND_RAG,
        env={**os.environ, "PYTHONPATH": str(BACKEND_RAG)},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    dimensions, imported = result.stdout.split()[-2:]
    return int(dimensions), int(imported)


def test_the_sdk_alone_imports_its_resources_inside_the_first_call():
    dimensions, imported = _first_call_after("nothing")
    assert dimensions == 1536 and imported > 100


def test_a_built_generator_leaves_no_sdk_import_to_the_first_call():
    assert _first_call_after("generator") == (1536, 0)

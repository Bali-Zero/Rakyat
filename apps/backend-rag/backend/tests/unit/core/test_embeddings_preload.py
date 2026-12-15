"""Building the OpenAI generator imports the SDK modules the first embedding call needs."""

import os
import subprocess
import sys
from pathlib import Path

BACKEND_RAG = Path(__file__).resolve().parents[4]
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

def client():
    http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return AsyncOpenAI(api_key="x", max_retries=0, http_client=http)

async def sdk_only():
    sdk = client()
    before = loaded()
    result = await sdk.embeddings.create(model="text-embedding-3-small", input=["x"])
    return len(result.data[0].embedding), loaded() - before

async def generator():
    from backend.core.embeddings import EmbeddingsGenerator

    built = EmbeddingsGenerator(api_key="x", provider="openai")
    built.client = client()
    before = loaded()
    (vector,) = await built._embed_batch(["x"])
    return len(vector), loaded() - before

print(*asyncio.run({"sdk_only": sdk_only, "generator": generator}[sys.argv[1]]()))
"""


def _probe(which: str) -> tuple[int, int]:
    result = subprocess.run(
        [sys.executable, "-c", PROBE, which],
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
    dimensions, imported = _probe("sdk_only")
    assert dimensions == 1536 and imported > 100


def test_a_built_generator_leaves_no_sdk_import_to_the_first_call():
    assert _probe("generator") == (1536, 0)

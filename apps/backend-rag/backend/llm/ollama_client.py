"""
Ollama Local LLM Client

Async client for local Ollama models with persistent HTTP connection.
  - MODEL_FAST  = qwen3.5:9b       (<0.5s, classification/titles)
  - MODEL_HEAVY = deepseek-r1:32b  (~30s, reasoning tasks — war-room, CELL)
  - MODEL_KG    = gemma4:26b       (~5-8s, KG extraction — MoE, agentic)
  - MODEL_JSON  = gemma4:26b       (reliable JSON output, scoring)

NOTE: DeepSeek-R1:32b NOT suitable for KG batch (106s/chunk = 0.6 chunks/min).
      gemma4:26b MoE = efficient KG extraction.
Used for cost-free tasks. Graceful fallback: if Ollama is unavailable, caller handles API fallback.

S04 Solidification: persistent httpx.AsyncClient (was transient per-call).
"""

import logging
import time
from typing import Any

import httpx

from backend.app.core.config import settings
from backend.llm.metrics_emitter import emit_llm_metric

logger = logging.getLogger(__name__)

# Default models by task complexity
MODEL_FAST = "qwen3.5:9b"  # <0.5s, classification/titles/short tasks
MODEL_HEAVY = "deepseek-r1:32b"  # ~30s, reasoning tasks (war-room preprocessor, CELL reasoner)
MODEL_KG = "gemma4:26b"  # KG extraction — MoE (26B, ~4B active), replaces qwen3.5:27b
MODEL_JSON = "gemma4:26b"  # Reliable JSON output, scoring — replaces gemma3:12b

OLLAMA_BASE_URL = settings.ollama_url  # default: http://localhost:11434

# ── Persistent HTTP client (S04) ─────────────────────────────
# Long timeout for heavy models (deepseek-r1:32b can take 30s+),
# short connect timeout since it's always localhost.
_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    """Get or create persistent async client for Ollama (localhost)."""
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=5.0),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )
    return _client


async def close_ollama_client() -> None:
    """Close the persistent Ollama HTTP client. Called from FastAPI lifespan."""
    global _client
    if _client and not _client.is_closed:
        await _client.aclose()
        _client = None
    logger.info("Ollama HTTP client closed.")


# ── API Functions ─────────────────────────────────────────────


async def _request(
    endpoint: str, payload: dict[str, Any], timeout: float, *, label: str
) -> str | None:
    """Send one native request and report one set of metrics for the response."""
    model = payload["model"]
    started = time.perf_counter()
    try:
        response = await _get_client().post(
            f"{OLLAMA_BASE_URL}/api/{endpoint}", json=payload, timeout=timeout
        )
        response.raise_for_status()
        data = response.json()
        if endpoint == "generate":
            text = data.get("response", "").strip()
        else:
            text = data.get("message", {}).get("content", "").strip()

        metric: dict[str, Any] = {
            "provider": "ollama",
            "model": model,
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "prompt_tokens": data.get("prompt_eval_count", 0),
            "completion_tokens": data.get("eval_count", 0),
        }
        logger.info("LLM call", extra=metric.copy())
        await emit_llm_metric(**metric)
        return text
    except httpx.ConnectError:
        logger.debug("Ollama not running at %s", OLLAMA_BASE_URL)
    except httpx.TimeoutException:
        logger.warning(f"{label} timeout (%ss) for model %s", timeout, model)
    except Exception as e:
        logger.warning(f"{label} error (%s): %s", model, e)
    return None


async def ollama_generate(
    prompt: str,
    model: str = MODEL_FAST,
    temperature: float = 0.3,
    max_tokens: int = 256,
    timeout: float = 30.0,
    system: str | None = None,
) -> str | None:
    """
    Generate text from local Ollama model.

    Returns None if Ollama is unavailable (caller handles fallback).
    """
    payload: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "think": False,  # Disable thinking for Qwen3.5 (returns content directly)
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
        },
    }
    if system:
        payload["system"] = system

    return await _request("generate", payload, timeout, label="Ollama")


async def ollama_chat(
    messages: list[dict[str, str]],
    model: str = MODEL_FAST,
    temperature: float = 0.3,
    max_tokens: int = 256,
    timeout: float = 30.0,
) -> str | None:
    """
    Chat completion from local Ollama model (OpenAI-compatible format).

    Returns None if Ollama is unavailable.
    """
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "think": False,  # Disable thinking for Qwen3.5 (returns content directly)
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
        },
    }

    return await _request("chat", payload, timeout, label="Ollama chat")


async def ollama_chat_kg(
    prompt: str,
    json_schema: dict[str, Any],
    model: str = MODEL_KG,
    timeout: float = 30.0,
) -> str | None:
    """
    KG extraction via gemma4:26b using native Ollama API.

    NOTE: think:false works ONLY on native Ollama /api/chat endpoint (not OpenAI-compat).
    This function uses the native endpoint directly, bypassing the vLLM issue #37414.

    Returns raw JSON string, or None if unavailable/failed.
    """
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "think": False,
        "format": json_schema,
        "options": {"temperature": 0},
    }
    return await _request("chat", payload, timeout, label="Ollama KG") or None


async def is_ollama_available(model: str | None = None) -> bool:
    """Check if Ollama is running and optionally if a specific model is loaded."""
    try:
        client = _get_client()
        response = await client.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=3.0)
        if response.status_code != 200:
            return False
        if model:
            models = [m["name"] for m in response.json().get("models", [])]
            return any(model in m for m in models)
        return True
    except Exception as e:
        logger.debug("Ollama availability check failed: %s", e)
        return False

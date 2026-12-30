#!/usr/bin/env python3
"""
KBLI Silver Tier — Parallel 3-Worker Generator
================================================
Splits 830 silver codes into 3 slices, runs Gemini 3.1 Pro Preview CLI
in parallel (3 subprocesses), merges results into kbli-gold-all.json.

Fallback chain per batch: Gemini CLI → Ollama gemma4:26b

Usage:
  python scripts/kbli_silver_parallel.py                    # full run
  python scripts/kbli_silver_parallel.py --dry-run          # show plan only
  python scripts/kbli_silver_parallel.py --workers 2        # 2 workers
  python scripts/kbli_silver_parallel.py --resume           # skip already enriched

Zero API cost — uses CLI subscriptions only.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

if __package__:
    from .kbli_fields import build_what_changed, build_youll_also_need, format_requirements
    from .kbli_response import parse_llm_json
else:
    from kbli_fields import build_what_changed, build_youll_also_need, format_requirements
    from kbli_response import parse_llm_json

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).parent
REPO_ROOT = SCRIPT_DIR.parent.parent.parent
BACKEND_RAG = SCRIPT_DIR.parent

DATA_JSON = REPO_ROOT / "apps" / "kbli-navigator" / "data" / "kbli-2025.json"
GOLD_JSON = REPO_ROOT / "apps" / "mouth" / "data" / "kbli-gold-all.json"
CHECKPOINT_FILE = SCRIPT_DIR / "output" / "kbli_enrichment_state.json"
SILVER_OUTPUT_DIR = SCRIPT_DIR / "output" / "silver_workers"
OUTPUT_DIR = SCRIPT_DIR / "output"

OLLAMA_URL = "http://localhost:11434"
MODEL_FALLBACK = "gemma4:26b"

GEMINI_CLI = "gemini"
GEMINI_MODEL = "gemini-3.1-pro-preview"

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [W%(process)d] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompts (same as main pipeline — high quality for silver)
# ---------------------------------------------------------------------------
SYSTEM_PROMPT_SILVER = """You are an expert on Indonesian business law writing precise, useful content for foreign investors in Bali.

For each KBLI 2025 business code provided, generate THREE fields:

1. whatItMeans: Plain English explanation, 3-4 sentences, ~250-400 chars.
   - Lead with the core activity using a dash
   - Name SPECIFIC examples from the uraian — translate them
   - Include scope clarifications when the uraian mentions them
   - Translate ALL Indonesian terms. No bureaucratic language.

2. baliContext: Bali-specific practical intelligence, 3-5 sentences, ~350-550 chars.
   - Include at least ONE of: price range (IDR), Bali location, enforcement reality, named permit
   - Include ONE insider tip or common mistake specific to THIS code
   - Write in English
   - ONLY mention HGU/Subak/LP2B if this code is directly about farming on Bali land
   - For hospitality: mention TDUP, SLHS, KKPR, zoning
   - For finance: mention OJK license, modal disetor
   - For tech: mention PP 71/2019 data localization

3. zantaraOpener: One conversational chatbot sentence, ~100-160 chars.
   - Start with Bali context (e.g. "Setting up a X in Bali?")
   - Be specific to the business activity

Respond ONLY with valid JSON:
{"results": [{"code": "XXXXX", "whatItMeans": "...", "baliContext": "...", "zantaraOpener": "..."}]}
No extra text, no markdown fences."""


def build_what_you_need(code: dict) -> str:
    return format_requirements(code, range_dash="-")


def build_full_entry(code: dict, narrative: dict) -> dict:
    return {
        "whatItMeans": narrative.get("whatItMeans", ""),
        "whatYouNeed": build_what_you_need(code),
        "whatChanged": build_what_changed(code),
        "baliContext": narrative.get("baliContext", ""),
        "youllAlsoNeed": build_youll_also_need(code),
        "zantaraOpener": narrative.get("zantaraOpener", ""),
    }


# ---------------------------------------------------------------------------
# LLM callers
# ---------------------------------------------------------------------------

def call_gemini_cli(system: str, user_prompt: str, timeout: int = 120) -> str:
    full_prompt = f"{system}\n\n---\n\n{user_prompt}"
    result = subprocess.run(
        [GEMINI_CLI, "--model", GEMINI_MODEL, "--prompt", full_prompt],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Gemini CLI error (rc={result.returncode}): {result.stderr[:300]}")
    lines = result.stdout.splitlines()
    clean = "\n".join(
        line for line in lines
        if not line.startswith("Keychain") and not line.startswith("Using") and
           not line.startswith("Loaded") and not line.startswith("Server") and
           not line.startswith("Scheduling") and not line.startswith("Executing") and
           not line.startswith("MCP")
    ).strip()
    return clean


def call_ollama(model: str, system: str, user_prompt: str, timeout: int = 300) -> str:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "options": {"temperature": 0.2, "num_predict": 8192},
    }
    if "qwen3.5" in model or "qwen" in model.lower():
        payload["options"]["think"] = False

    encoded = json.dumps(payload).encode()
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=encoded,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        result = json.loads(resp.read())
        return result["message"]["content"].strip()


# ---------------------------------------------------------------------------
# Worker function (runs in subprocess)
# ---------------------------------------------------------------------------

def worker_generate(
    worker_id: int,
    codes_slice: list[dict],
    batch_size: int = 5,
) -> dict[str, dict]:
    """
    Generate silver content for a slice of codes.
    Gemini CLI primary → Ollama gemma4:26b fallback.
    Returns {code: {whatItMeans, baliContext, zantaraOpener, ...full entry}}.
    """
    results: dict[str, dict] = {}
    total = len(codes_slice)
    n_batches = (total + batch_size - 1) // batch_size

    # Per-worker output file for crash recovery
    worker_file = SILVER_OUTPUT_DIR / f"worker_{worker_id}.json"
    if worker_file.exists():
        with open(worker_file) as f:
            results = json.load(f)
        logger.info(f"Worker {worker_id}: resumed {len(results)} from checkpoint")

    for i in range(0, total, batch_size):
        batch = codes_slice[i : i + batch_size]

        # Skip already done
        batch_codes = [c["kode_kbli_2025"] for c in batch]
        if all(c in results for c in batch_codes):
            logger.info(f"W{worker_id} batch {i // batch_size + 1}/{n_batches}: skip (all done)")
            continue

        user_prompt = "\n\n".join(
            f"code: {c['kode_kbli_2025']}\n"
            f"judul: {c['judul']}\n"
            f"uraian: {c.get('uraian', '')[:500]}\n"
            f"pma_status: {c.get('pma_status', 'TERBUKA')} ({c.get('pma_max_asing', 100)}%)\n"
            f"sektor_id: {c.get('sektor_id', 'N/A')}"
            for c in batch
        )

        logger.info(f"W{worker_id} batch {i // batch_size + 1}/{n_batches}: {batch_codes}")

        # Try Gemini CLI
        parsed = []
        provider = "none"
        try:
            raw = call_gemini_cli(SYSTEM_PROMPT_SILVER, user_prompt, timeout=120)
            parsed = parse_llm_json(raw)
            provider = "gemini"
            logger.info(f"  W{worker_id} -> Gemini OK ({len(parsed)} results)")
        except Exception as e:
            logger.warning(f"  W{worker_id} -> Gemini failed: {e}")
            # Fallback: Ollama
            try:
                raw = call_ollama(MODEL_FALLBACK, SYSTEM_PROMPT_SILVER, user_prompt, timeout=360)
                parsed = parse_llm_json(raw)
                provider = "ollama"
                logger.info(f"  W{worker_id} -> Ollama OK ({len(parsed)} results)")
            except Exception as e2:
                logger.error(f"  W{worker_id} -> BOTH FAILED: {e2}")

        # Build full entries
        for item in parsed:
            kode = item.get("code", "")
            if not kode:
                continue
            code_obj = next((c for c in batch if c["kode_kbli_2025"] == kode), None)
            if not code_obj:
                continue
            narrative = {
                "whatItMeans": item.get("whatItMeans", ""),
                "baliContext": item.get("baliContext", ""),
                "zantaraOpener": item.get("zantaraOpener", ""),
            }
            results[kode] = build_full_entry(code_obj, narrative)
            results[kode]["_provider"] = provider

        # Save worker checkpoint after each batch
        SILVER_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        with open(worker_file, "w") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)

        # Gentle delay between batches to avoid rate limits
        time.sleep(2)

    logger.info(f"Worker {worker_id}: DONE — {len(results)}/{total} codes")
    return results


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="KBLI Silver Tier — Parallel Generator")
    parser.add_argument("--workers", type=int, default=3, help="Number of parallel workers (default: 3)")
    parser.add_argument("--batch-size", type=int, default=5, help="Codes per LLM call (default: 5)")
    parser.add_argument("--dry-run", action="store_true", help="Show plan only, no generation")
    parser.add_argument("--resume", action="store_true", help="Skip codes already in kbli-gold-all.json")
    parser.add_argument("--limit", type=int, default=0, help="Max codes to process (0 = all)")
    args = parser.parse_args()

    logger.info("KBLI Silver Tier — Parallel Generator")
    logger.info(f"  workers: {args.workers} | batch: {args.batch_size} | dry-run: {args.dry_run}")

    # Load source data
    with open(DATA_JSON) as f:
        data = json.load(f)
    all_codes = data["data"]
    source_lookup = {c["kode_kbli_2025"]: c for c in all_codes}
    logger.info(f"  Source: {len(all_codes)} KBLI codes")

    # Load checkpoint to get silver tier codes
    if not CHECKPOINT_FILE.exists():
        logger.error(f"No checkpoint at {CHECKPOINT_FILE} — run main pipeline --tier silver first to classify")
        sys.exit(1)

    with open(CHECKPOINT_FILE) as f:
        state = json.load(f)

    silver_codes_list = [
        kode for kode, info in state.get("processed", {}).items()
        if isinstance(info, dict) and info.get("tier") == "silver"
    ]
    logger.info(f"  Silver codes in checkpoint: {len(silver_codes_list)}")

    # Filter out already enriched if --resume
    if args.resume:
        existing: dict = {}
        if GOLD_JSON.exists():
            with open(GOLD_JSON) as f:
                existing = json.load(f)
        before = len(silver_codes_list)
        silver_codes_list = [
            k for k in silver_codes_list
            if k not in existing or len(existing.get(k, {}).get("whatItMeans", "")) < 50
        ]
        logger.info(f"  Resume: {before} -> {len(silver_codes_list)} (skipped {before - len(silver_codes_list)} already enriched)")

    # Also check worker checkpoints for already-done codes
    SILVER_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    already_done: set[str] = set()
    for wf in SILVER_OUTPUT_DIR.glob("worker_*.json"):
        with open(wf) as f:
            done = json.load(f)
        already_done.update(done.keys())
    if already_done:
        before = len(silver_codes_list)
        silver_codes_list = [k for k in silver_codes_list if k not in already_done]
        logger.info(f"  Worker checkpoints: skipped {before - len(silver_codes_list)} already done")

    # Resolve to full code objects
    silver_codes = [source_lookup[k] for k in silver_codes_list if k in source_lookup]

    if args.limit > 0:
        silver_codes = silver_codes[:args.limit]

    logger.info(f"  Codes to generate: {len(silver_codes)}")

    if not silver_codes:
        logger.info("Nothing to do!")
        # Merge existing worker outputs
        _merge_and_upsert(args.dry_run)
        return

    if args.dry_run:
        logger.info("DRY RUN — plan:")
        n_workers = min(args.workers, len(silver_codes))
        slice_size = (len(silver_codes) + n_workers - 1) // n_workers
        for w in range(n_workers):
            start = w * slice_size
            end = min(start + slice_size, len(silver_codes))
            codes_in_slice = silver_codes[start:end]
            n_batches = (len(codes_in_slice) + args.batch_size - 1) // args.batch_size
            est_time = n_batches * 50  # ~50s per batch including overhead
            logger.info(f"  Worker {w}: {len(codes_in_slice)} codes, ~{n_batches} batches, ~{est_time // 60}min")
        logger.info(f"  Estimated total: ~{(slice_size // args.batch_size * 50) // 60}min parallel")
        return

    # Split into slices
    n_workers = min(args.workers, len(silver_codes))
    slice_size = (len(silver_codes) + n_workers - 1) // n_workers
    slices = []
    for w in range(n_workers):
        start = w * slice_size
        end = min(start + slice_size, len(silver_codes))
        slices.append(silver_codes[start:end])

    logger.info(f"  Launching {n_workers} workers: {[len(s) for s in slices]} codes each")
    logger.info("=" * 60)

    t0 = time.time()

    # Launch parallel workers
    all_results: dict[str, dict] = {}
    with ProcessPoolExecutor(max_workers=n_workers) as executor:
        futures = {
            executor.submit(worker_generate, w, slices[w], args.batch_size): w
            for w in range(n_workers)
        }
        for future in as_completed(futures):
            worker_id = futures[future]
            try:
                worker_results = future.result()
                all_results.update(worker_results)
                logger.info(f"Worker {worker_id} returned {len(worker_results)} entries")
            except Exception as e:
                logger.error(f"Worker {worker_id} CRASHED: {e}")

    elapsed = time.time() - t0
    logger.info("=" * 60)
    logger.info(f"Generation complete: {len(all_results)} entries in {elapsed:.0f}s ({elapsed / 60:.1f}min)")

    # Merge and write
    _merge_and_upsert(dry_run=False)


def _merge_and_upsert(dry_run: bool = False) -> None:
    """Merge all worker outputs into kbli-gold-all.json."""
    SILVER_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    all_results: dict[str, dict] = {}
    for wf in sorted(SILVER_OUTPUT_DIR.glob("worker_*.json")):
        with open(wf) as f:
            data = json.load(f)
        all_results.update(data)
        logger.info(f"  Loaded {len(data)} entries from {wf.name}")

    if not all_results:
        logger.info("  No worker outputs to merge.")
        return

    # Strip internal metadata
    for kode in all_results:
        all_results[kode].pop("_provider", None)

    # Count providers
    logger.info(f"  Total silver entries to merge: {len(all_results)}")

    if dry_run:
        logger.info("  DRY RUN — would merge into kbli-gold-all.json")
        return

    # Load existing
    existing: dict = {}
    if GOLD_JSON.exists():
        with open(GOLD_JSON) as f:
            existing = json.load(f)

    before = len(existing)
    for kode, content in all_results.items():
        tka_info = existing.get(kode, {}).get("tkaInfo")
        if kode in existing:
            existing[kode].update(content)
        else:
            existing[kode] = content
        if tka_info:
            existing[kode]["tkaInfo"] = tka_info

    with open(GOLD_JSON, "w") as f:
        json.dump(existing, f, indent=2, ensure_ascii=False, sort_keys=True)

    logger.info(f"  Merged: {before} -> {len(existing)} entries in kbli-gold-all.json (+{len(existing) - before} new)")


if __name__ == "__main__":
    main()

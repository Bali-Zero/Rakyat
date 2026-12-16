"""A synthetic read ledger for the sixteen moved pages of pack 38, built from saved public pages.

The pages are the visible text of the new immigration site as read on 2026-12-16 (fixtures under
``fixtures/pack38_pages``).  The ledger is a temporary folder: tests never write under research/.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.scripts.visa_engine import fold_pack_seq38 as fold
from backend.scripts.visa_engine.baseline_ledger import saved_fingerprint

PAGES = Path(__file__).parent / "fixtures" / "pack38_pages"
REAL_LEDGER = fold.DEFAULT_LEDGER
PARENT = json.loads((fold.PACKS / "rulepack-prod-037.source.json").read_bytes())
NOW = datetime(2026, 12, 16, 3, 0, tzinfo=UTC)
FIRST_READ = datetime(2026, 12, 16, 1, 0, 0, tzinfo=UTC)
READER = "test-reader"


def fixture_name(source_key: str) -> str:
    if source_key == fold.ITK_SOURCE_KEY:
        return "saat-berada-di-indonesia.txt"
    return source_key.split(".")[3].upper() + ".txt"


def _stamp(seconds: int) -> str:
    return datetime.fromtimestamp(FIRST_READ.timestamp() + seconds, UTC).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def _sentence(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if len(line) >= 60:
            return line
    raise AssertionError("fixture page has no usable line")


def make_ledger(
    root: Path,
    *,
    address: str = "new",
    skip_key: str | None = None,
    unjudged_key: str | None = None,
    judged: bool = True,
    text_override: dict[str, str] | None = None,
    final_url_override: dict[str, str] | None = None,
    reader: str = READER,
) -> Path:
    """Write receipts, judgements and texts for the sixteen records; ``address='old'`` reads the old URLs."""
    ledger = root / "ledger"
    (ledger / "text").mkdir(parents=True)
    shutil.copy(REAL_LEDGER / "decrees.json", ledger / "decrees.json")
    by_key = {r["source_key"]: r for r in PARENT["source_records"]}
    receipts: list[dict[str, Any]] = []
    judgements: list[dict[str, Any]] = []
    for index, (key, (old_url, new_url)) in enumerate(sorted(fold.moved_addresses().items())):
        if key == skip_key:
            continue
        record = by_key[key]
        url = new_url if address == "new" else old_url
        text = (text_override or {}).get(key) or (PAGES / fixture_name(key)).read_text(
            encoding="utf-8"
        )
        body = text[:-1] if text.endswith("\n") else text
        short = record["source_record_id"][:8]
        (ledger / "text" / f"{short}.txt").write_text(body + "\n", encoding="utf-8")
        fetched = _stamp(index)
        fingerprint = saved_fingerprint(body + "\n")
        receipts.append(
            {
                "source_record_id": record["source_record_id"],
                "source_key": key,
                "canonical_url": url,
                "final_url": (final_url_override or {}).get(key, url),
                "reader": reader,
                "fetched_at": fetched,
                "http_status": 200,
                "key_phrase_found": True,
                "visible_text_sha256": fingerprint,
                "text_file": f"text/{short}.txt",
            }
        )
        if judged and key != unjudged_key:
            judgements.append(
                {
                    "source_record_id": record["source_record_id"],
                    "reader": reader,
                    "judge": "test-judge",
                    "judged_at": _stamp(600 + index),
                    "receipt_fetched_at": fetched,
                    "text_sha256": fingerprint,
                    "checked_sentence": _sentence(body),
                    "semantic_change": "none",
                }
            )
    (ledger / f"{reader}-receipts.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in receipts), encoding="utf-8"
    )
    (ledger / f"{reader}-judgements.jsonl").write_text(
        "".join(json.dumps(j) + "\n" for j in judgements) or "\n", encoding="utf-8"
    )
    return ledger

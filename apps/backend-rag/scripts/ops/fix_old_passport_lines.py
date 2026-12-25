#!/usr/bin/env python3
"""Correct the 30 lines that ask for a passport valid 18 months, and mark the superseded article 103 as history.

Government Regulation 40/2023 (4 August 2023) asks 6 months for a KITAS (article 103) and for a visit visa (article 90).
Fifteen example conversations of December 2025 still ask 18, and the archive still holds the article of 2013. For a KITAP
and for the opening of a company no source gives a number, so the number goes away.

    python scripts/ops/fix_old_passport_lines.py                 dry run: reads, prints what would change, writes nothing
    python scripts/ops/fix_old_passport_lines.py --apply         writes: the search first (the assistant reads it), then the table
    python scripts/ops/fix_old_passport_lines.py --undo          dry run of the way back
    python scripts/ops/fix_old_passport_lines.py --undo --apply  the way back

No backup file is needed: in its document every new line stands for one old line, and a mark says what it replaced.
A line that is not found word by word is not touched, and it is named. A second run finds nothing to do. It embeds
nothing and calls no model: only the stored text changes, the vectors stay.

Environment: QDRANT_URL, QDRANT_API_KEY, DATABASE_URL (never printed).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from collections.abc import Iterator
from typing import Any

import httpx

EXAMPLES = "training_conversations_hybrid"
LAW = "legal_unified_hybrid"

# parent_documents.document_id -> (line of today, right line). The official page of each code was read on 2026-12-25.
LINES: dict[str, list[tuple[str, str]]] = {
    "training_d2_business_visa_conversation_20251210": [
        ("- Scan Paspor (min. 18 bulan)", "- Paspor kebangsaan berlaku minimal 6 bulan"),
        (
            "- Passport scan (valid min. 18 months)",
            "- National passport valid for at least 6 months",
        ),
    ],
    "training_e26_spouse_kitas_conversation_20251210": [
        ("- Paspor valid min 18 bulan", "- Paspor kebangsaan berlaku minimal 6 bulan"),
        ("- Valid passport min 18 months", "- National passport valid for at least 6 months"),
    ],
    "training_e31a_spouse_mixed_marriage_conversation": [
        ("- Paspor (valid 18+ bulan)", "- Paspor kebangsaan berlaku minimal 6 bulan"),
        ("- Passport (18+ months validity)", "- National passport valid for at least 6 months"),
    ],
    "training_e33g_digital_nomad_conversation": [
        ("- Paspor valid min 18 bulan", "- Paspor kebangsaan berlaku minimal 6 bulan"),
        (
            "- Valid passport (18+ months remaining)",
            "- National passport valid for at least 6 months",
        ),
    ],
    "training_kbli_it_consulting_conversation_20251210": [
        ("1. Scan paspor (min 18 bulan)", "1. Scan paspor (halaman foto)"),
        ("1. Passport scan (min 18 months)", "1. Passport scan (photo page)"),
    ],
    "training_kbli_restaurant_conversation_20251210": [
        ("1. Scan paspor (min 18 bulan valid)", "1. Scan paspor (halaman foto)"),
        ("1. Passport scan (min 18 months valid)", "1. Passport scan (photo page)"),
    ],
    "training_kbli_villa_conversation_20251210": [
        ("1. Scan paspor (min 18 bulan)", "1. Scan paspor (halaman foto)"),
        ("1. Passport scan (min 18 months)", "1. Passport scan (photo page)"),
    ],
    "training_percakapan-dependent-kitas-3bahasa 2": [
        (
            "– paspor istri dan anak (minimal masa berlaku 18 bulan)",
            "– paspor istri dan anak (berlaku minimal 6 bulan)",
        ),
        (
            "– their passports (at least 18 months validity)",
            "– their passports (valid for at least 6 months)",
        ),
    ],
    "training_percakapan-investor-kitap-3bahasa 2": [
        ("– Paspor (min. 18 bulan)", "– Paspor yang masih berlaku"),
    ],
    "training_pt_pma_company_setup_conversation_20251210": [
        ("- Paspor valid minimal 18 bulan", "- Scan paspor (halaman foto)"),
        ("- Valid passport (minimum 18 months)", "- Passport scan (photo page)"),
    ],
    "training_spouse_mixed_marriage_conversation": [
        ("- Paspor valid min 18 bulan", "- Paspor kebangsaan berlaku minimal 6 bulan"),
        ("- Valid passport min 18 months", "- National passport valid for at least 6 months"),
    ],
    "training_visa_001_e33g_digital_nomad_basic": [
        ("- Paspor valid min 18 bulan", "- Paspor kebangsaan berlaku minimal 6 bulan"),
        ("- Valid passport (min 18 months)", "- National passport valid for at least 6 months"),
    ],
    "training_visa_003_e28a_investor_kitas": [
        ("- Paspor valid min 18 bulan", "- Paspor kebangsaan berlaku minimal 6 bulan"),
        ("- Valid passport (min 18 months)", "- National passport valid for at least 6 months"),
    ],
    "training_visa_004_d1_tourism_multiple_entry": [
        ("- Paspor valid min 18 bulan", "- Paspor kebangsaan berlaku minimal 6 bulan"),
        ("- Passport valid min 18 months", "- National passport valid for at least 6 months"),
    ],
    "training_visa_005_d12_business_investigation": [
        (
            "- Passaporto valido min 18 mesi",
            "- Passaporto nazionale valido almeno 6 mesi (altro documento di viaggio: 12 mesi)",
        ),
        (
            "- Valid passport (min 18 months validity)",
            "- National passport valid for at least 6 months (any other travel document: 12 months)",
        ),
        (
            "- Paspor valid min 18 bulan",
            "- Paspor kebangsaan berlaku minimal 6 bulan (dokumen perjalanan lain: 12 bulan)",
        ),
    ],
}

OLD_ARTICLE = re.compile(
    r"paling\s+singkat\s+(?:18\s*\(delapan\s+belas\)|30\s*\(tiga\s+puluh\))\s+bulan\s+bagi\s+yang\s+akan\s+"
    r"(?:melakukan\s+pekerjaan|tinggal)",
    re.IGNORECASE,
)
ARTICLE_HEADING = re.compile(r"^\W*Pasal\s+(\d+\w?)\b", re.IGNORECASE | re.MULTILINE)
STILL_ASKS = re.compile(
    r"(?:paspor|passport|passaporto)[^\n]{0,80}?\b(?:18|30)\+?\s*(?:bulan|months?|mesi)\b",
    re.IGNORECASE,
)
MARK = {
    "retrieval_scope": "historical_only",
    "retrieval_scope_note": "article 103 replaced by PP 40/2023",
}


def swap(document: str, text: str, undo: bool) -> tuple[str, int]:
    """The text with the known lines of ``document`` changed, and how many. A line counts only when it is whole."""
    changed = 0
    lines = text.split("\n")
    table = {new: old for old, new in LINES[document]} if undo else dict(LINES[document])
    for index, line in enumerate(lines):
        body = line.strip()
        if body in table:
            lines[index] = line.replace(body, table[body])
            changed += 1
    return "\n".join(lines), changed


def document_of(payload: dict[str, Any]) -> str | None:
    """The example conversation a stored passage comes from, by its identity fields and never by its words."""
    fields = [payload, payload.get("metadata")]
    values = {
        str(value).rsplit("/", 1)[-1].removesuffix(".md").removeprefix("training_")
        for field in fields
        if isinstance(field, dict)
        for key, value in field.items()
        if key not in ("text", "content") and isinstance(value, str)
    }
    found = [document for document in LINES if document.removeprefix("training_") in values]
    return found[0] if len(found) == 1 else None


def plan_example(point: dict[str, Any], undo: bool) -> tuple[dict[str, Any] | None, str | None]:
    """(payload to set, remark) for one passage of the example conversations."""
    payload = point.get("payload") or {}
    text = payload.get("text")
    if not isinstance(text, str):
        return None, None
    document = document_of(payload)
    new, changed = swap(document, text, undo) if document else (text, 0)
    left = not undo and STILL_ASKS.search(new)
    remark = f"still asks for the old validity, not touched there: {left[0]!r}" if left else None
    return ({"text": new} if changed else None), remark


def plan_law(point: dict[str, Any], undo: bool) -> tuple[dict[str, Any] | None, str | None]:
    """(payload to set, remark) for one passage of law. An empty payload means: take the mark away."""
    payload = point.get("payload") or {}
    text = payload.get("text")
    if not isinstance(text, str) or not OLD_ARTICLE.search(text):
        return None, None
    if undo:
        return (
            {} if payload.get("retrieval_scope_note") == MARK["retrieval_scope_note"] else None
        ), None
    if payload.get("retrieval_scope") is not None:
        return None, f"already has a scope: {payload['retrieval_scope']!r}"
    others = sorted(set(ARTICLE_HEADING.findall(text)) - {"103"})
    if others:
        return None, f"not marked, it also holds articles {', '.join(others)}"
    return dict(MARK), None


def scroll(client: httpx.Client, collection: str) -> Iterator[dict[str, Any]]:
    offset: Any = None
    while True:
        body = {"limit": 256, "with_payload": True, "with_vector": False}
        answer = client.post(
            f"/collections/{collection}/points/scroll",
            json=body | ({"offset": offset} if offset is not None else {}),
        )
        answer.raise_for_status()
        result = answer.json()["result"]
        yield from result["points"]
        offset = result.get("next_page_offset")
        if offset is None:
            return


def write_point(
    client: httpx.Client, collection: str, point_id: Any, payload: dict[str, Any]
) -> None:
    path = f"/collections/{collection}/points/payload"
    if payload:
        answer = client.post(
            path, params={"wait": "true"}, json={"payload": payload, "points": [point_id]}
        )
    else:
        answer = client.post(
            f"{path}/delete",
            params={"wait": "true"},
            json={"keys": list(MARK), "points": [point_id]},
        )
    answer.raise_for_status()


def search(client: httpx.Client, *, undo: bool, apply: bool) -> int:
    total = 0
    for collection, plan in ((EXAMPLES, plan_example), (LAW, plan_law)):
        planned = []
        for point in scroll(client, collection):
            payload, remark = plan(point, undo)
            if remark:
                print(f"  {collection} {point['id']}: {remark}")
            if payload is not None:
                planned.append((point["id"], payload))
        for point_id, payload in planned:
            what = (
                "text"
                if "text" in payload
                else "mark as history"
                if payload
                else "take the mark away"
            )
            print(f"  {collection} {point_id}: {what}")
            if apply:
                write_point(client, collection, point_id, payload)
        print(f"{collection}: {len(planned)} passages {'changed' if apply else 'to change'}")
        total += len(planned)
    return total


async def table(connection: Any, *, undo: bool, apply: bool) -> int:
    """parent_documents, in one transaction: a text that changed since it was read stops everything."""
    total = 0
    async with connection.transaction():
        rows = await connection.fetch(
            "SELECT id, document_id, full_text FROM parent_documents WHERE document_id = ANY($1::text[]) ORDER BY 2",
            list(LINES),
        )
        for row in rows:
            new, changed = swap(row["document_id"], row["full_text"], undo)
            expected = len(LINES[row["document_id"]])
            print(f"  {row['document_id']}: {changed} of {expected} lines")
            total += changed
            if apply and changed:
                done = await connection.execute(
                    "UPDATE parent_documents SET full_text = $1, char_count = $2 WHERE id = $3 AND full_text = $4",
                    new,
                    len(new),
                    row["id"],
                    row["full_text"],
                )
                if done != "UPDATE 1":
                    raise RuntimeError(f"{row['document_id']}: the row changed while it was read")
        for missing in sorted(set(LINES) - {row["document_id"] for row in rows}):
            print(f"  {missing}: not in the table")
    print(f"parent_documents: {total} lines {'changed' if apply else 'to change'}")
    return total


async def run(undo: bool, apply: bool) -> int:
    import asyncpg

    print(f"{'UNDO' if undo else 'FIX'}, {'WRITES' if apply else 'dry run, nothing is written'}")
    try:
        with httpx.Client(
            base_url=os.environ["QDRANT_URL"].rstrip("/"),
            headers={"api-key": os.environ["QDRANT_API_KEY"]},
            timeout=60,
        ) as client:
            search(client, undo=undo, apply=apply)
        connection = await asyncpg.connect(os.environ["DATABASE_URL"])
        try:
            await table(connection, undo=undo, apply=apply)
        finally:
            await connection.close()
    except (
        Exception
    ) as error:  # the message of a driver can carry an address: only the kind of error is printed
        detail = (
            str(error)
            if isinstance(error, RuntimeError)
            else getattr(getattr(error, "response", None), "status_code", "")
        )
        print(f"STOPPED: {type(error).__name__} {detail}", file=sys.stderr)
        print(
            "Run it again: it goes on from where it stopped. The way back is --undo --apply.",
            file=sys.stderr,
        )
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--apply", action="store_true", help="write; without it nothing is written")
    parser.add_argument(
        "--undo", action="store_true", help="put the old lines back and take the marks away"
    )
    args = parser.parse_args(argv)
    return asyncio.run(run(args.undo, args.apply))


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Correct the 30 lines that ask for a passport valid 18 months, and mark the superseded article 103 as history.

Government Regulation 40/2023 (4 August 2023) asks 6 months for a KITAS (article 103) and for a visit visa (article 90).
Fifteen example conversations of December 2025 still ask 18, and the archive still holds the article of 2013. For a KITAP
and for the opening of a company no source gives a number, so the number goes away.

    python scripts/ops/fix_old_passport_lines.py                 dry run: reads, prints what would change, writes nothing
    python scripts/ops/fix_old_passport_lines.py --apply         writes: the search first (the assistant reads it), then the table
    python scripts/ops/fix_old_passport_lines.py --undo          dry run of the way back
    python scripts/ops/fix_old_passport_lines.py --undo --apply  the way back

Everything is read before the first write. A line is changed only when it stands whole and once, and its counterpart is
not there: so the way back needs no saved file. It changes the lines that are still as this script wrote them; a line
changed by hand in the meantime stays as it is, and it is named. Whatever still carries the old rule at the end is named
and counted under LEFT. It embeds nothing and calls no model: only the stored text changes, the vectors stay.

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

# The names in Qdrant, not the logical ones: this script does not go through the collection registry.
EXAMPLES = "training_conversations_hybrid"
LAW = "legal_unified_hybrid_hybrid"
# Copies of the law: the circulars are filled from LAW. A copy that is not there is named and skipped.
LAW_COPIES = ("immigration_circulars", "legal_unified_2026")

ID_6 = "- Paspor kebangsaan berlaku minimal 6 bulan"
EN_6 = "- National passport valid for at least 6 months"
ID_PHOTO, EN_PHOTO = "1. Scan paspor (halaman foto)", "1. Passport scan (photo page)"

# parent_documents.document_id -> (line of today, right line). 6 months: PP 40/2023 and the
# official page of each code, read on 2026-12-25 (D2: the copy saved on 2026-12-15).
LINES: dict[str, list[tuple[str, str]]] = {
    "training_d2_business_visa_conversation_20251210": [
        ("- Scan Paspor (min. 18 bulan)", ID_6),
        ("- Passport scan (valid min. 18 months)", EN_6),
    ],
    "training_e26_spouse_kitas_conversation_20251210": [
        ("- Paspor valid min 18 bulan", ID_6),
        ("- Valid passport min 18 months", EN_6),
    ],
    "training_e31a_spouse_mixed_marriage_conversation": [
        ("- Paspor (valid 18+ bulan)", ID_6),
        ("- Passport (18+ months validity)", EN_6),
    ],
    "training_e33g_digital_nomad_conversation": [
        ("- Paspor valid min 18 bulan", ID_6),
        ("- Valid passport (18+ months remaining)", EN_6),
    ],
    "training_kbli_it_consulting_conversation_20251210": [
        ("1. Scan paspor (min 18 bulan)", ID_PHOTO),
        ("1. Passport scan (min 18 months)", EN_PHOTO),
    ],
    "training_kbli_restaurant_conversation_20251210": [
        ("1. Scan paspor (min 18 bulan valid)", ID_PHOTO),
        ("1. Passport scan (min 18 months valid)", EN_PHOTO),
    ],
    "training_kbli_villa_conversation_20251210": [
        ("1. Scan paspor (min 18 bulan)", ID_PHOTO),
        ("1. Passport scan (min 18 months)", EN_PHOTO),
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
        ("- Paspor valid min 18 bulan", ID_6),
        ("- Valid passport min 18 months", EN_6),
    ],
    "training_visa_001_e33g_digital_nomad_basic": [
        ("- Paspor valid min 18 bulan", ID_6),
        ("- Valid passport (min 18 months)", EN_6),
    ],
    "training_visa_003_e28a_investor_kitas": [
        ("- Paspor valid min 18 bulan", ID_6),
        ("- Valid passport (min 18 months)", EN_6),
    ],
    "training_visa_004_d1_tourism_multiple_entry": [
        ("- Paspor valid min 18 bulan", ID_6),
        ("- Passport valid min 18 months", EN_6),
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
    r"paling\s+singkat\s+(?:12\s*\(dua\s+belas\)|18\s*\(delapan\s+belas\)|30\s*\(tiga\s+puluh\))\s+bulan\s+bagi\s+"
    r"yang\s+akan\s+(?:melakukan\s+pekerjaan|tinggal)",
    re.IGNORECASE,
)
ARTICLE_HEADING = re.compile(r"^\W*Pasal\s+(\d+\w?)\b", re.IGNORECASE | re.MULTILINE)
STILL_ASKS = re.compile(
    r"(?:paspor|passport|passaporto)[^\n]{0,80}?\b(?:18|30)\+?\s*(?:bulan|months?|mesi)\b",
    re.IGNORECASE,
)
HISTORY = "historical_only"
NOTE = "article 103 replaced by PP 40/2023"
# On a passage of law: why it is history, and the scope it had.
NOTE_KEY, BEFORE_KEY = "retrieval_scope_note", "retrieval_scope_before"
LINES_KEY = "passport_lines_fixed"  # on an example: the numbers of the lines that were changed


# One passage to write: collection, id, values to set, keys to take away.
Write = tuple[str, Any, dict[str, Any], list[str]]


class Report:
    """What one run found, printed as it is found."""

    def __init__(self) -> None:
        self.changes = 0
        self.left: set[str] = set()

    def change(self, where: str, today: str, right: str) -> None:
        self.changes += 1
        print(f"  {where}\n    today: {today}\n    right: {right}")

    def leave(self, where: str, why: str) -> None:
        self.left.add(where)
        print(f"  LEFT {where}: {why}")


def swap(
    document: str, text: str, undo: bool, where: str, report: Report, only: list[int] | None = None
) -> tuple[str, list[int], list[int]]:
    """(new text, numbers of the lines changed, numbers of the lines that are not there). ``only``: which to look at."""
    lines = text.split("\n")
    bodies = [line.strip() for line in lines]
    done, absent = [], []
    for number, (old, new) in enumerate(LINES[document]):
        today, right = (new, old) if undo else (old, new)
        if only is not None and number not in only:
            continue
        if bodies.count(today) == 1 and right not in bodies:
            at = bodies.index(today)
            lines[at] = lines[at].replace(today, right)
            done.append(number)
            report.change(where, today, right)
        elif today in bodies:
            report.leave(where, f"more than once, or beside its counterpart: {today!r}")
        elif right not in bodies:
            absent.append(number)
    return "\n".join(lines), done, absent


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


def still_asks(document: str, text: str) -> str | None:
    """What still asks for the old validity: a phrase, or one of our lines cut by the edge of the passage."""
    if match := STILL_ASKS.search(text):
        return match[0]
    bodies = [line.strip() for line in text.split("\n") if line.strip()]
    for edge in bodies[:1] + bodies[-1:]:
        if "18" in edge and any(
            old.startswith(edge) or old.endswith(edge) for old, _ in LINES[document]
        ):
            return edge
    return None


def plan_examples(points: Iterator[dict[str, Any]], undo: bool, report: Report) -> Iterator[Write]:
    never = {(document, number) for document in LINES for number in range(len(LINES[document]))}
    for point in points:
        payload = point.get("payload") or {}
        text, marked = payload.get("text"), payload.get(LINES_KEY)
        if not isinstance(text, str) or (undo and not marked):
            continue
        document = document_of(payload)
        where = f"{EXAMPLES} {point['id']} ({document or 'not one of the 15 conversations'})"
        if document is None:
            if match := STILL_ASKS.search(text):
                report.leave(where, f"it asks {match[0]!r}")
            continue
        new, done, absent = swap(document, text, undo, where, report, marked if undo else None)
        if undo:
            for number in absent:
                report.leave(where, f"changed by hand, it stays: {LINES[document][number][1]!r}")
            # a line of ours that could not go back keeps its number, for the next run
            now = {line.strip() for line in new.split("\n")}
            rest = [n for n in marked if LINES[document][n][1] in now]
            values = {**({"text": new} if done else {}), **({LINES_KEY: rest} if rest else {})}
            yield EXAMPLES, point["id"], values, [] if rest else [LINES_KEY]
            continue
        never -= {(document, n) for n in range(len(LINES[document])) if n not in absent}
        if asks := still_asks(document, new):
            report.leave(where, f"it still asks {asks!r}")
        if done:
            numbers = sorted({*(marked or []), *done})
            yield EXAMPLES, point["id"], {"text": new, LINES_KEY: numbers}, []
    for document, number in sorted(never) if not undo else []:
        print(f"  in no passage, old or right: {document}: {LINES[document][number][0]!r}")


def plan_law(
    collection: str, points: Iterator[dict[str, Any]], undo: bool, report: Report
) -> Iterator[Write]:
    recognised = undo or collection != LAW
    for point in points:
        payload = point.get("payload") or {}
        text, scope, before = (payload.get(k) for k in ("text", "retrieval_scope", BEFORE_KEY))
        fields = payload | (payload.get("metadata") or {})
        where = f"{collection} {point['id']} ({fields.get('document_id')})"
        if undo and payload.get(NOTE_KEY) == NOTE:
            if scope == HISTORY:
                report.change(where, f"scope {scope}", f"scope {before or 'none'}")
                values = {"retrieval_scope": before} if before else {}
                gone = [] if before else ["retrieval_scope"]
                yield collection, point["id"], values, [*gone, NOTE_KEY, BEFORE_KEY]
            elif scope == before:  # it stopped between the two calls of this passage
                yield collection, point["id"], {}, [NOTE_KEY, BEFORE_KEY]
            else:
                report.leave(where, f"its scope was changed by hand, it stays: {scope!r}")
        if undo or not isinstance(text, str) or not OLD_ARTICLE.search(text):
            continue
        recognised = True
        if scope == HISTORY:
            continue
        if others := sorted(set(ARTICLE_HEADING.findall(text)) - {"103"}):
            report.leave(where, f"it also holds articles {', '.join(others)}")
        elif scope not in (None, "current"):
            report.leave(where, f"its scope is {scope!r}")
        else:
            report.change(
                where, f"article 103 of 2013, scope {scope or 'none'}", f"scope {HISTORY}"
            )
            values = {"retrieval_scope": HISTORY, NOTE_KEY: NOTE}
            yield collection, point["id"], values | ({BEFORE_KEY: scope} if scope else {}), []
    if not recognised:
        report.leave(collection, "no passage holds the words of the old article: look before --apply")


def plan_table(rows: list[Any], undo: bool, report: Report) -> list[tuple[str, str, str]]:
    """(id, text of today, right text) for each row of parent_documents that changes."""
    planned = []
    found = {row["document_id"]: row for row in rows}
    for document, pairs in LINES.items():
        where = f"parent_documents {document}"
        if document not in found:
            report.leave(where, "not in the table")
            continue
        text = found[document]["full_text"]
        new, done, absent = swap(document, text, undo, where, report)
        for number in absent:
            report.leave(where, f"changed by hand, it stays: {pairs[number][undo]!r}")
        if not undo and (match := STILL_ASKS.search(new)):
            report.leave(where, f"it still asks {match[0]!r}")
        if done:
            planned.append((found[document]["id"], text, new))
    return planned


def scroll(client: httpx.Client, collection: str) -> Iterator[dict[str, Any]]:
    offset: Any = None
    while True:
        body = {"limit": 256, "with_payload": True, "with_vector": False}
        answer = client.post(
            f"/collections/{collection}/points/scroll",
            json=body | ({"offset": offset} if offset is not None else {}),
        )
        if answer.status_code == 404:
            if collection not in LAW_COPIES:
                raise RuntimeError(f"the collection {collection} is not there")
            print(f"  {collection}: not there, skipped")
            return
        answer.raise_for_status()
        result = answer.json()["result"]
        yield from result["points"]
        offset = result.get("next_page_offset")
        if offset is None:
            return


def write_point(client: httpx.Client, write: Write) -> None:
    collection, point_id, values, drop = write
    path = f"/collections/{collection}/points/payload"
    for url, body in ((path, {"payload": values}), (f"{path}/delete", {"keys": drop})):
        if any(body.values()):
            body["points"] = [point_id]
            client.post(url, params={"wait": "true"}, json=body).raise_for_status()


async def write_table(connection: Any, planned: list[tuple[str, str, str]]) -> None:
    """One transaction: a text that changed since it was read stops everything."""
    async with connection.transaction():
        for row_id, today, right in planned:
            done = await connection.execute(
                "UPDATE parent_documents SET full_text = $1, char_count = $2 WHERE id = $3 AND full_text = $4",
                right,
                len(right),
                row_id,
                today,
            )
            if done != "UPDATE 1":
                raise RuntimeError(
                    f"row {row_id} changed while it was read, the table is as before"
                )


async def run(undo: bool, apply: bool) -> int:
    import asyncpg

    names = ("QDRANT_URL", "QDRANT_API_KEY", "DATABASE_URL")
    if missing := [name for name in names if not os.environ.get(name)]:
        print(f"Not set: {', '.join(missing)}. Nothing was read or written.", file=sys.stderr)
        return 2
    print(f"{'UNDO' if undo else 'FIX'}, {'WRITES' if apply else 'dry run, nothing is written'}")
    report, started = Report(), False
    try:
        # no prepared statement by name: a pooler can give the next run the same connection, with the old names on it
        connection = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
        try:
            with httpx.Client(
                base_url=os.environ["QDRANT_URL"].rstrip("/"),
                headers={"api-key": os.environ["QDRANT_API_KEY"]},
                timeout=60,
            ) as client:
                writes = list(plan_examples(scroll(client, EXAMPLES), undo, report))
                for law in (LAW, *LAW_COPIES):
                    writes += plan_law(law, scroll(client, law), undo, report)
                rows = await connection.fetch(
                    "SELECT id, document_id, full_text FROM parent_documents WHERE document_id = ANY($1::text[])",
                    list(LINES),
                )
                planned = plan_table(rows, undo, report)
                if apply:
                    started = bool(writes or planned)
                    for write in writes:
                        write_point(client, write)
                    await write_table(connection, planned)
        finally:
            await connection.close()
    except Exception as error:
        # the message of a driver can carry an address: only the kind of error is printed
        status = getattr(getattr(error, "response", None), "status_code", "")
        detail = str(error) if isinstance(error, RuntimeError) else status
        print(f"STOPPED: {type(error).__name__} {detail}", file=sys.stderr)
        after = "Run it again: it goes on from where it stopped. The way back is --undo --apply."
        print(after if started else "Nothing was written.", file=sys.stderr)
        return 1
    print(f"{'CHANGED' if apply else 'TO CHANGE'}: {report.changes} lines and passages of law")
    print(f"LEFT: {len(report.left)} texts, each named above with its reason")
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

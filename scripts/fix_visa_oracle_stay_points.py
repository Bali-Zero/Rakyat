#!/usr/bin/env python3
"""Payload-only cure of the stay-rule points in the Qdrant ``visa_oracle`` collection.

Why: the rows E33, E33A, E33B, E33C, E33E, E33F, E33G, E29, E30A, E30B, E35, E32D, D12 and C22 of
``scripts/enrich_visa_oracle_stay_rules.py`` (and the KITAP-conversion concept note) were corrected to follow
the official Imigrasi pages, and the family and repatriation rows (E31A to E31H, E31J, E32A to E32D) to follow
Permenkumham 22/2023 Pasal 179 (no 3-year wait for a KITAP). The corrected values only reach clients
through the points the v1 Visa Oracle reads. Every new value is derived from THAT module (RULES via
``replace_stay_block`` and ``build_metadata``), so source and fixer cannot diverge.

It never embeds anything, never calls an LLM/embedding API (the old enrich script re-embeds with a
paid per-token API: do NOT use it), never changes a vector and never deletes a point.

Points are not hard-coded: each code is found by a read-only scroll on ``metadata.code`` (the field
the enrich script uses). A code with 0 or more than 1 point, or a payload whose code differs: refuse.

Scope of the refusals. For a visa row the fixer overwrites the stay block (from its heading to the next
``## `` heading, ``---`` footer or "Alternative names" line, which it keeps) and rewrites its metadata. It refuses
when the heading line or a line of the OLD block is neither a line of the new block nor a label line
(``- **Label**:``) that ``build_stay_section`` writes, so an operator's line or a ``###`` part inside the block is
never lost silently; when the "Alternative names" line stands INSIDE the stay block and ANY line follows it before the
next heading or ``---``, a label line too, because nothing rewrites it (after ``---`` the names line is kept and what
follows it is not looked at); and when an old claim (``OLD_CAPS``,
``OLD_CLAIMS``) is left outside the block. Two whole lines OUTSIDE the block are taken off (``WRONG_LINES``): on
E32A the line of the spouse visa names, on E32B the line of the company of US$2,500,000. The rest of the text is kept
as it is, and a foreign line outside the block is not refused. The KITAP-conversion concept note is stricter: it must carry its deterministic uuid5,
only its ``text`` is written, and only when the live text is the new text or its sha256 is one of the pinned
``OLD_CONCEPT_SHA256`` hashes of the known old texts; any other text is refused as drift.

Modes
  default       dry-run: print per code the before/after of every changed field, change nothing.
  --concept-only  plan and write the KITAP-conversion concept point alone (no visa row is read or
                touched; the backup holds the concept point only). Refused together with --restore.
  --backup P    write the full current points (payload + vector) to P (0600, refuses to overwrite)
                BEFORE any write.
  --apply       perform the writes. Refuses to run without --backup.
  --restore P   put every payload back from the backup P EXACTLY (overwrite_payload); dry-run
                unless --apply is given.

Idempotent: a second run plans 0 changes. Stops at the FIRST write error and prints the exact
restore command; a refusal during the post-apply verify prints it too.

Keys: QDRANT_URL and QDRANT_API_KEY, from the environment or from apps/backend-rag/.env, through
``scripts/visa_oracle_keys.py``; no other name is read and no value is printed. Both from one place: an address left in
a shell would receive the key of the file. A checkout with no .env takes ``--env-file PATH``, read the same way, and
refuses to start when the shell holds one of the two names as well (never link the file into a checkout: its tests
would load every key in it). It runs with the Python of apps/backend-rag/.venv (it needs httpx).

    python3 scripts/fix_visa_oracle_stay_points.py                      # dry-run
    python3 scripts/fix_visa_oracle_stay_points.py --backup ~/visa_oracle_stay_backup.json --apply
    python3 scripts/fix_visa_oracle_stay_points.py --restore ~/visa_oracle_stay_backup.json --apply   # undo
    python3 scripts/fix_visa_oracle_stay_points.py --concept-only --backup ~/kitap_concept_backup.json --apply
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import importlib.util
import json
import logging
import os
import re
import shlex
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

COLLECTION = "visa_oracle"
CODES = (
    "E31A",
    "E31B",
    "E31C",
    "E31D",
    "E31E",
    "E31F",
    "E31G",
    "E31H",
    "E31J",
    "E32A",
    "E32B",
    "E32C",
    "E33",
    "E33A",
    "E33B",
    "E33C",
    "E33E",
    "E33F",
    "E33G",
    "E29",
    "E30A",
    "E30B",
    "E35",
    "E32D",
    "D12",
    "C22",
)
CONCEPT_ID = "nb2-kitap-conversion"
CONCEPT_CODE = CONCEPT_ID.upper()
CONCEPT_POINT_ID = "b50440ec-a48a-54b5-95b4-2ffe9695dbf5"
SCRIPT = "scripts/fix_visa_oracle_stay_points.py"


def _load_sibling(stem: str, name: str) -> Any:
    path = Path(__file__).resolve().parent / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses needs the module registered
    spec.loader.exec_module(mod)
    return mod


def _load_source() -> Any:
    return _load_sibling("enrich_visa_oracle_stay_rules", "_enrich_visa_oracle_stay_rules_src")


_KEYS = _load_sibling("visa_oracle_keys", "_visa_oracle_keys")  # opens no file until main() asks for the keys


class RefusedError(Exception):
    """A point does not look like what we expect: nothing is written."""


@dataclass
class Change:
    point_id: str
    label: str
    payload: dict[str, Any] = field(default_factory=dict)  # set_payload body
    before: dict[str, Any] = field(default_factory=dict)  # current payload


def _expect_code(point_id: str, payload: Any, code: str) -> None:
    if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
        raise RefusedError(f"point {point_id}: payload.text is missing or not a string")
    if not isinstance(payload.get("metadata"), dict):
        raise RefusedError(f"point {point_id}: payload.metadata is missing or not an object")
    got = payload["metadata"].get("code")
    if got != code:
        raise RefusedError(f"point {point_id}: metadata.code is {got!r}, expected {code!r}")


_NO_PERMANENT = r"cannot lead to permanent residence"
_NOT_ELIGIBLE = r"NOT eligible for KITAP"
_THREE_YEAR_WAIT = r"eligible after 3 consecutive years"
# Old claims that must not survive OUTSIDE the stay block this fixer replaces: writing would leave them served.
OLD_CAPS = {
    **dict.fromkeys(("E33", "E33A", "E33B", "E33C", "E33E", "E32D"), "Max total stay (cumulative)**: 1825 days"),
    "E33F": "Max total stay (cumulative)**: 1825 days",
    "E33G": "Max total stay (cumulative)**: 730 days",
    "E35": "Max total stay (cumulative)**: 365 days",
    **dict.fromkeys(("D12", "C22"), "Max total stay (cumulative)**: 365 days"),
}
# Every clause the enrich script dropped, per code, as a regex in its shortest unmistakable form. Matching is
# case-insensitive on the text with whitespace collapsed, so a wrapped line does not hide a claim.
OLD_CLAIMS = {
    # The 3-year wait of the old cards: Pasal 179(2) lets family and repatriation ask at once.
    **dict.fromkeys(
        (
            "E31A",
            "E31B",
            "E31C",
            "E31D",
            "E31E",
            "E31F",
            "E31G",
            "E31H",
            "E31J",
            "E32A",
            "E32B",
            "E32C",
            "E32D",
        ),
        (_THREE_YEAR_WAIT,),
    ),
    "E31A": (
        _THREE_YEAR_WAIT,
        r"KITAP requires 3y",
        r"3y KITAS",
        r"no penjamin",
    ),
    "E31D": (_THREE_YEAR_WAIT, r"(?:limited by|expires at) age 18"),
    "E32A": (_THREE_YEAR_WAIT, r"spouse KITAS", r"KITAS pasangan", r"dependent visa"),
    "E32B": (_THREE_YEAR_WAIT, r"US\$ ?2[.,]500[.,]000"),
    "E33F": (
        r"1 year renewable up to 5 years cumulative",
        r"up to 5 years total",
        r"Permenkumham 11/2024 Pasal 33(?![\d(])(?!\s+ayat)",  # not "Pasal 33 ayat", not "Pasal 331"
        r"Standard Retiree",
        r"sponsor agency REQUIRED",
        r"Monthly income/pension proof",
        r"~?USD 1,500(?:/| per )month",
        r"renewable up to 5 years",
        r"NO work allowed",
    ),
    "E29": (
        _NOT_ELIGIBLE,
        r"Pasal 173 does not include research",
        _NO_PERMANENT,
        r"max 1 year per cycle",
        r"renewable annually for project duration",
    ),
    "E30A": (
        _NOT_ELIGIBLE,
        _NO_PERMANENT,
        r"1, 2, or 4 years based on program",
        r"until graduation",
    ),
    "E30B": (_NOT_ELIGIBLE, _NO_PERMANENT, r"1, 2, or 4 years", r"until graduation"),
    "E33G": (
        _NO_PERMANENT,
        # The old line's wording: Pasal 173 lists no remote worker, but no source denies a conversion in words.
        r"no direct conversion: this activity is not in the list",
        # The same denial in the legal basis and in the notes of the old card.
        r"no direct ITAP",
        r"no direct KITAP",
    ),
    "E35": (
        _NOT_ELIGIBLE,
        _NO_PERMANENT,
        r"not renewable",
        r"Ages? 18(?:-| to )30",
        r"max 1 year",
        r"bilateral Working Holiday agreement",
        r"Australia E35A",
    ),
}


# Lines of the live cards outside the stay block that are false for that visa. The write takes each one out whole;
# the same claim in any other shape is in OLD_CLAIMS and stops the run.
WRONG_LINES = {
    # Names of the spouse visas (E31A, E31B) on the visa of a former Indonesian citizen.
    "E32A": ("Alternative names: spouse KITAS, KITAS pasangan, dependent visa",),
    # A company of US$2,500,000: the official page read on 2026-12-16 asks US$30,000 or US$60,000 and no company.
    "E32B": (
        "- Pernyataan komitmen bahwa Pemohon akan mendirikan perusahaan di Indonesia dengan modal ditempatkan (saham) "
        "atau nilai investasi paling sedikit US$2.500.000 (dua juta lima ratus ribu dolar Amerika) untuk jangka waktu "
        "tinggal sampai dengan 5 tahun yang harus dipenuhi dalam waktu 90 hari terhitung sejak tanggal masuk ke Indonesia.",
    ),
}


def drop_wrong_lines(code: str, text: str) -> str:
    """``text`` without the WRONG_LINES of ``code``; a removed line between two blank ones takes one with it."""
    kept: list[str] = []
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.strip() in WRONG_LINES.get(code, ()):
            if kept and not kept[-1].strip() and i + 1 < len(lines) and not lines[i + 1].strip():
                kept.pop()
            continue
        kept.append(line)
    return "\n".join(kept)


def _squash(text: str) -> str:
    """Collapse whitespace and drop markdown emphasis (``*`` and ``_``), so a reworded old claim is still seen."""
    return re.sub(r"\s+", " ", re.sub(r"[*_]", "", text))


def surviving_claims(code: str, text: str) -> list[str]:
    """The old caps and old claims of ``code`` still present in ``text`` (case and line breaks ignored)."""
    flat = _squash(text)
    found = []
    cap = OLD_CAPS.get(code)
    if cap and _squash(cap).lower() in flat.lower():
        found.append(cap)
    found += [c for c in OLD_CLAIMS.get(code, ()) if re.search(c, flat, re.I)]
    return found


# sha256 of the old concept texts a live point may still hold. One is known: the note PROD serves today
# (the note of Rakyat main before its first correction; the corrected ones were never written to PROD).
OLD_CONCEPT_SHA256 = (
    "aa4bc1600b68153e9367907f744d342787558daa0859ea47323b0f024a822ded",  # pragma: allowlist secret (digest of a public text)
)
# The headings src.replace_stay_block looks for; a rewritten text must hold at most one.
STAY_HEADINGS = (
    "## Stay Permit & Extensions",
    "## Stay Permit per Entry",
    "## KITAS Duration, Renewal",
    "## Stay Duration (Visa-Free",
)


def _labels(src: Any) -> set[str]:
    """The label of every ``**Label**:`` line any row's stay block can hold, read from build_stay_section."""
    out = set()
    for rule in src.RULES.values():
        for line in src.build_stay_section(rule).splitlines():
            m = re.match(r"^(- )?\*\*[^*]+\*\*:", line)
            if m:
                out.add(m.group(0))
    return out


def _headings(src: Any) -> set[str]:
    """The ``## `` heading line of every family, read from build_stay_section."""
    return {
        ln
        for rule in src.RULES.values()
        for ln in src.build_stay_section(rule).splitlines()
        if ln.startswith("## ")
    }


def foreign_block_lines(src: Any, text: str, rule: Any) -> list[str]:
    """Lines between the stay heading and the next heading or ``---`` that the script did not write.

    The "Alternative names" line is not ours and not an invention. replace_stay_block stops there, so a line after
    it would stay on the card as it is: each one is foreign, one that starts with a label of ours too.
    """
    heading = next((h for h in STAY_HEADINGS if h in text), None)
    if heading is None:
        return []
    rest = text.split(heading, 1)[1]
    ends = [i for i in (rest.find("\n## ", 1), rest.find("\n---", 1)) if i != -1]
    old = (heading + (rest[: min(ends)] if ends else rest)).splitlines()
    mine = set(src.build_stay_section(rule).splitlines())
    labels = _labels(src)
    foreign: list[str] = []
    after_footer = False
    for i, ln in enumerate(old):
        if not ln.strip():
            continue
        if ln.startswith(src.ALIAS_FOOTER_LABEL):
            after_footer = True
        elif after_footer:
            foreign.append(ln)
        elif not (
            ln in mine
            or any(ln.startswith(lab) for lab in labels)
            or (i == 0 and ln in _headings(src))
        ):
            foreign.append(ln)
    return foreign


def plan_changes(
    src: Any, found: dict[str, dict[str, Any]], only_concept: bool = False
) -> list[Change]:
    """Pure: code -> its point ({"id", "payload"}) -> the writes still needed."""
    changes: list[Change] = []
    for code in () if only_concept else CODES:
        point = found[code]
        pid, payload = str(point["id"]), point["payload"]
        _expect_code(pid, payload, code)
        rule = src.RULES[code]
        meta = payload["metadata"]
        foreign = foreign_block_lines(src, payload["text"], rule)
        if foreign:
            raise RefusedError(
                f"point {pid} ({code}): the old stay block holds a line the script did not write: {foreign[0]!r}"
            )
        new_text = src.replace_stay_block(drop_wrong_lines(code, payload["text"]), rule)
        for claim in surviving_claims(code, new_text):
            kind = "cap" if claim == OLD_CAPS.get(code) else "claim"
            raise RefusedError(
                f"point {pid} ({code}): the old {kind} {claim!r} survives outside the stay block"
            )
        if sum(new_text.count(h) for h in STAY_HEADINGS) > 1:
            raise RefusedError(f"point {pid} ({code}): more than one stay heading after the rewrite")
        new_meta = src.build_metadata(meta, rule)
        if new_text != payload["text"] or new_meta != meta:
            changes.append(Change(pid, code, {"text": new_text, "metadata": new_meta}, payload))
    changes.extend(plan_concept(src, found))
    return changes


def concept_text(src: Any) -> str:
    for doc in src.CONCEPT_DOCS:
        if doc["concept_id"] == CONCEPT_ID:
            return doc["text"].strip()
    raise RefusedError(f"concept {CONCEPT_ID} missing from the enrichment source")


def plan_concept(src: Any, found: dict[str, dict[str, Any]]) -> list[Change]:
    point = found.get(CONCEPT_CODE)
    if point is None:
        raise RefusedError(f"concept point {CONCEPT_CODE} not found")
    pid, payload = str(point["id"]), point["payload"]
    if (
        str(uuid.uuid5(uuid.NAMESPACE_URL, f"nb2-concept:{CONCEPT_ID}")) != CONCEPT_POINT_ID
        or pid != CONCEPT_POINT_ID
    ):
        raise RefusedError(f"concept point {pid}: id does not match its deterministic uuid5")
    _expect_code(pid, payload, CONCEPT_CODE)
    new_text = concept_text(src)
    if payload["text"] == new_text:
        return []
    if hashlib.sha256(payload["text"].encode()).hexdigest() not in OLD_CONCEPT_SHA256:
        raise RefusedError(
            f"concept point {pid}: unexpected drift, the text is neither the new note nor a known old one"
        )
    return [Change(pid, "concept", {"text": new_text}, payload)]


def describe(change: Change) -> str:
    out = [f"--- {change.label}  id={change.point_id}  action=set_payload"]
    for key, new in change.payload.items():
        old = change.before.get(key)
        if key == "metadata":
            old = old or {}
            for k in sorted(set(old) | set(new)):
                if old.get(k, "<absent>") != new.get(k, "<absent>"):
                    out.append(f"  metadata.{k}: {old.get(k, '<absent>')!r} -> {new.get(k, '<absent>')!r}")
        else:
            diff = difflib.unified_diff(
                (old or "").splitlines(), (new or "").splitlines(), "before", "after", lineterm="", n=0
            )
            out.append(f"  {key}:")
            out.extend("    " + d for d in diff)
    return "\n".join(out)


# ---- Qdrant I/O (httpx, injectable client) ---------------------------------------


def find_points(
    client: httpx.Client, with_vector: bool, only_concept: bool = False
) -> dict[str, dict[str, Any]]:
    """Read-only scroll per code on metadata.code; exactly one point per code or refuse."""
    found: dict[str, dict[str, Any]] = {}
    for code in (CONCEPT_CODE,) if only_concept else (*CODES, CONCEPT_CODE):
        r = client.post(
            f"/collections/{COLLECTION}/points/scroll",
            json={
                "limit": 3,
                "with_payload": True,
                "with_vector": with_vector,
                "filter": {"must": [{"key": "metadata.code", "match": {"value": code}}]},
            },
        )
        r.raise_for_status()
        pts = r.json()["result"]["points"]
        if len(pts) != 1:
            raise RefusedError(f"code {code}: {len(pts)} point(s) found, expected exactly 1")
        found[code] = pts[0]
    return found


def write_backup(path: str, found: dict[str, dict[str, Any]]) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"collection": COLLECTION, "points": list(found.values())}, fh)


def apply_change(client: httpx.Client, change: Change) -> None:
    r = client.post(
        f"/collections/{COLLECTION}/points/payload",
        params={"wait": "true"},
        json={"payload": change.payload, "points": [change.point_id]},
    )
    r.raise_for_status()


def restore_from_backup(client: httpx.Client, path: str, apply: bool) -> int:
    saved = json.loads(Path(path).read_text())["points"]
    for p in saved:
        pid = str(p["id"])
        print(f"restore {pid}: overwrite_payload")
        if apply:
            r = client.put(
                f"/collections/{COLLECTION}/points/payload",
                params={"wait": "true"},
                json={"payload": p["payload"], "points": [pid]},
            )
            r.raise_for_status()
    if not apply:
        print(f"{len(saved)} point(s) would be restored (dry-run; add --apply)")
        return 0
    r = client.post(
        f"/collections/{COLLECTION}/points",
        json={"ids": [str(p["id"]) for p in saved], "with_payload": True, "with_vector": False},
    )
    r.raise_for_status()
    after = {str(p["id"]): p["payload"] for p in r.json()["result"]}
    bad = [str(p["id"]) for p in saved if after.get(str(p["id"])) != p["payload"]]
    if bad:
        print(f"RESTORE VERIFY FAILED for {bad}", file=sys.stderr)
        return 4
    print(f"restored {len(saved)} point(s); re-read matches the backup exactly")
    return 0


def main(
    argv: list[str] | None = None,
    client_factory: Callable[[str, str], httpx.Client] | None = None,
    env: dict[str, str] | None = None,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="perform the writes (needs --backup, or --restore)")
    ap.add_argument(
        "--concept-only",
        action="store_true",
        help="plan and write the KITAP-conversion concept point alone",
    )
    ap.add_argument("--backup", metavar="PATH", help="write the full current points here (0600) first")
    ap.add_argument("--restore", metavar="PATH", help="put the payloads back from a backup")
    ap.add_argument(
        "--env-file",
        metavar="PATH",
        help="the file of the keys when this checkout has none (default: its apps/backend-rag/.env)",
    )
    args = ap.parse_args(argv)

    for flag, path in (("--restore", args.restore), ("--env-file", args.env_file)):
        if path == "":  # an empty variable in a shell: an undo would become a write, the file the default one
            print(f"REFUSED: {flag} needs a path", file=sys.stderr)
            return 2
    if args.apply and not args.backup and not args.restore:
        print("REFUSED: --apply requires --backup <path>", file=sys.stderr)
        return 2
    if args.concept_only and args.restore:
        # A restore puts back every point of its file: the flag could not keep its promise.
        print("REFUSED: --concept-only does not limit --restore; restore its own backup", file=sys.stderr)
        return 2
    keys = _KEYS.load_keys(("QDRANT_URL", "QDRANT_API_KEY"), environ=env, env_path=args.env_file)
    if args.env_file and (also := [s.name for s in keys.values() if s.origin == "environment"]):
        # the environment would win: the write would go to one service and an undo from a clean shell to another
        print(
            f"REFUSED: {' and '.join(also)} set in the environment too: unset them, or leave --env-file out",
            file=sys.stderr,
        )
        return 2
    if lacking := _KEYS.missing(keys):
        print(
            f"REFUSED: {' and '.join(lacking)} missing or not usable, in the environment and in "
            f"{args.env_file or 'apps/backend-rag/.env'}",
            file=sys.stderr,
        )
        return 2
    origins = ", ".join(f"{s.name} from the {s.origin}" for s in keys.values())
    if len({s.origin for s in keys.values()}) > 1:  # an address left in a shell would receive the key of the file
        print(
            f"REFUSED: {origins}: the address and its key must come from one place, set both or neither",
            file=sys.stderr,
        )
        return 2
    print(origins)
    url, key = (keys[n].reveal() for n in ("QDRANT_URL", "QDRANT_API_KEY"))

    def said(exc: Exception) -> str:
        return _KEYS.redact(f"{type(exc).__name__}: {exc}", keys.values())

    factory = client_factory or (
        lambda u, k: httpx.Client(base_url=u, headers={"api-key": k}, timeout=60.0)
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # never log request URLs
    undo = [sys.executable, SCRIPT, "--restore", args.backup or "", "--apply"]
    restore_cmd = shlex.join([*undo, "--env-file", args.env_file] if args.env_file else undo)
    if args.restore:
        try:
            with factory(url, key) as client:
                return restore_from_backup(client, args.restore, args.apply)
        except Exception as exc:  # stop at once, say what failed
            print(f"RESTORE STOPPED: {said(exc)}", file=sys.stderr)
            return 5
    src = _load_source()
    try:
        made = factory(url, key)
    except Exception as exc:  # an address the client cannot read
        print(f"READ STOPPED, nothing written: {said(exc)}", file=sys.stderr)
        return 3
    with made as client:
        try:
            found = find_points(client, with_vector=True, only_concept=args.concept_only)
            changes = plan_changes(src, found, only_concept=args.concept_only)
        except RefusedError as exc:
            print(f"REFUSED: {exc}", file=sys.stderr)
            return 3
        except Exception as exc:  # the network, a status, a body that is not the one expected
            print(f"READ STOPPED, nothing written: {said(exc)}", file=sys.stderr)
            return 3

        for change in changes:
            print(describe(change))
        print(f"{len(changes)} change(s) planned ({'APPLY' if args.apply else 'dry-run'})")

        if args.backup:
            write_backup(args.backup, found)
            print(f"backup written: {args.backup} ({len(found)} point(s), mode 0600)")
        if not args.apply or not changes:
            return 0

        for change in changes:
            try:
                apply_change(client, change)
            except Exception as exc:  # stop at the first error; the backup is complete
                print(
                    f"STOPPED at set_payload {change.label} {change.point_id}: {said(exc)}\n"
                    f"Restore with: {restore_cmd}",
                    file=sys.stderr,
                )
                return 5
            print(f"applied set_payload {change.label} {change.point_id}")

        try:
            verify = plan_changes(
                src,
                find_points(client, with_vector=False, only_concept=args.concept_only),
                only_concept=args.concept_only,
            )
        except Exception as exc:  # a refusal here must still hand the operator the undo command
            print(
                f"VERIFY STOPPED: {said(exc)}\nRestore with: {restore_cmd}",
                file=sys.stderr,
            )
            return 4
        if verify:
            print(
                f"VERIFY FAILED: {len(verify)} change(s) still pending after apply\nRestore with: {restore_cmd}",
                file=sys.stderr,
            )
            return 4
        print("verified: re-read shows 0 pending changes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

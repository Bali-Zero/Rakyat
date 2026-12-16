#!/usr/bin/env python3
"""Cure of the "Alternative names" footer of the Qdrant ``visa_oracle`` points.

Why: ``apps/backend-rag/scripts/add_visa_aliases.py`` appended a footer to the live points with a map that was
wrong (C1 carried "VOA, visa on arrival", which is B1; B1 carried "B211A, B211", the old single entry visa; C6
and C7 "B211A"; and generic names such as "work permit" or "multiple entry visa"). That script skips a point that
already has aliases, so correcting its map alone cures nothing live. The right map, with the file and the words that
prove each name, is ``apps/backend-rag/scripts/visa_alias_map.py``; this tool brings the live footers to it.

Why a new script and not a mode of add_visa_aliases.py: that script runs ``load_dotenv`` at import, imports the
OpenAI and Qdrant SDKs, and cannot read a collection without keys it loads from a .env; its dry run needs the
embedding key. This one reads only Qdrant, is testable without an SDK, and follows its twins.

What it changes, per point, and nothing else:
  * the ONE line of the text that starts with "Alternative names: " (what follows it, e.g. the stay rules card or
    "## Procedural Notes", is kept byte for byte);
  * the ``aliases`` payload field (set to the new names);
  * the dense and the sparse (bm25) vector, rebuilt from the new text, as add_visa_aliases.py does.
It REFUSES (nothing written) a point whose footer line is not exactly the one the old map writes for its code
(or already the new one), a point with two footer lines, and a point whose ``aliases`` field is neither. A point
with a footer on a code outside both maps (the spouse names of E32A, cured by fix_visa_oracle_stay_points.py) is
listed and left alone. A point without a footer is not touched.

Modes
  default       dry-run: print per point id, code, old footer, new footer, and the count. Needs QDRANT_URL and
                QDRANT_API_KEY only (no embedding key); writes nothing.
  --expect N    the number of points the run is to change; --apply refuses when the plan is not exactly N.
  --backup P    write the full current points (payload + vectors) of the points to change to P (0600, refuses to
                overwrite) BEFORE any write. The points read for it must be exactly the planned ones, id by id,
                payload and vectors (a missing or changed point stops the run, nothing written).
  --apply       perform the writes. Needs --backup, --expect and OPENAI_API_KEY (text-embedding-3-small, a paid
                per-token endpoint: run it only with the owner's authorization). Every vector is built before the
                first write; right before each write the point is read again and must equal its backup, else the
                run stops and says which points were already written; the first write error stops the run and
                prints the restore command; after the writes every point is re-read and compared WHOLE (payload,
                ``aliases`` and every vector) with what was meant to be written, and the plan must be empty.
  --restore P   put every point of the backup P back (payload and vectors); dry-run unless --apply is given, and
                --apply wants --expect N equal to the number of points of the backup. The backup carries a sha256 of
                its points: a damaged or edited file (text, vectors, ids, a point added, dropped or moved) is refused
                before any request, as is a file of another shape or collection. The sha256 is not a signature:
                whoever edits the file and recomputes it is not stopped. After --apply every restored point is
                re-read and compared whole with the backup.

Vectors: the points are read with all their vectors. A point to change that has a vector name other than ``dense``
and ``bm25`` is REFUSED (the run stops before any write and names the point): the tool rebuilds only those two and
would lose the other. Float vectors are compared with a tolerance (FLOAT_TOL), sparse ones as sorted pairs.
Any difference after --apply or --restore ends with exit code 4 and no "verified" / "matches" line.

Idempotent: a second run plans 0 changes.

Keys: QDRANT_URL, QDRANT_API_KEY (and OPENAI_API_KEY for --apply) come from the shared loader
scripts/visa_oracle_keys.py: the environment, or else apps/backend-rag/.env; no need to source anything. No value is
ever printed: every message is redacted before it leaves.

    PYTHONPATH=apps/backend-rag python3 scripts/fix_visa_oracle_alias_footers.py                    # dry-run
    PYTHONPATH=apps/backend-rag python3 scripts/fix_visa_oracle_alias_footers.py --expect N \\
        --backup ~/visa_oracle_alias_backup.json --apply
    python3 scripts/fix_visa_oracle_alias_footers.py --restore ~/visa_oracle_alias_backup.json \\
        --expect N --apply                                                                         # undo
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import logging
import os
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import visa_oracle_keys as keys  # noqa: E402  the shared loader of the three keys

COLLECTION = "visa_oracle"
SCRIPT = "scripts/fix_visa_oracle_alias_footers.py"
Say = Callable[
    [str], None
]  # out(...) / err(...): the printers main builds, both redacting the loaded keys
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMS = 1536  # FROZEN, as in add_visa_aliases.py
PAGE = 100
MAX_PAGES = 1000  # 100 000 points: a scroll that goes on longer is not a scroll
VECTOR_NAMES = ("dense", "bm25")  # the only vectors this tool rebuilds
# Qdrant stores float32 and may renormalise a cosine vector: two reads of the same vector agree far below this,
# a different vector differs far above it.
FLOAT_TOL = 1e-4


def _load_map() -> Any:
    path = (
        Path(__file__).resolve().parent.parent
        / "apps/backend-rag/scripts/visa_alias_map.py"
    )
    name = "_visa_alias_map_src"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


MAP = _load_map()

# The map add_visa_aliases.py wrote before this cure (git: apps/backend-rag/scripts/add_visa_aliases.py, lines
# 52-67 of the version that ran). Kept ONLY to recognise the footers it left on the live points.
OLD_VISA_ALIAS_MAP: dict[str, list[str]] = {
    "B1": ["B211A", "B211", "visit visa", "visa kunjungan", "wisata"],
    "C6": ["social visa", "visa sosial", "social budaya", "B211A social"],
    "C7": ["cultural visa", "visa budaya", "seni budaya", "B211A budaya"],
    "C2": ["business visa", "visa bisnis", "B211 business"],
    "C1": ["tourism visa", "visa wisata", "tourist visa", "VOA", "visa on arrival"],
    "C18": ["work trial visa", "visa uji coba kerja"],
    "E23": ["employee KITAS", "work permit", "KITAS kerja", "working KITAS"],
    "E25B": ["director KITAS", "KITAS direktur", "direksi KITAS"],
    "E28A": ["investor KITAS", "KITAS investor", "investor visa"],
    "E28B": ["investor company setup", "KITAS investor pendirian"],
    "E33": ["second home visa", "visa rumah kedua", "E33 second home"],
    "E33E": ["retirement visa", "visa pensiun", "retirement KITAS"],
    "E33F": ["retirement visa 55+", "visa lansia"],
    "E33G": ["digital nomad KITAS", "remote worker visa", "E33G digital nomad"],
    "D12": ["multiple entry visa", "visa kunjungan beberapa kali", "VKMK"],
}


class RefusedError(Exception):
    """A point does not look like what we expect: nothing is written."""


@dataclass
class Change:
    point_id: str
    code: str
    old_footer: str
    new_footer: str
    new_text: str
    new_aliases: str
    before: dict[str, Any]  # the payload as read
    vector: Any = None  # the vectors as read

    @property
    def planned(self) -> dict[str, Any]:
        """The point as the plan read it: what the backup read must equal."""
        return {"id": self.point_id, "payload": self.before, "vector": self.vector}


def vector_problem(vector: Any) -> str | None:
    """Why the vectors of a point cannot be rebuilt without losing one, or None."""
    if vector is None:
        return None
    if not isinstance(vector, dict):
        return "an unnamed vector"
    extra = sorted(set(vector) - set(VECTOR_NAMES))
    return (
        f"vector(s) {extra} besides dense and bm25, which this tool would lose"
        if extra
        else None
    )


def footer_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of every line of ``text`` that starts with the footer label; end is before the line break."""
    spans = []
    pos = 0
    for line in text.split("\n"):
        if line.startswith(MAP.FOOTER_LABEL):
            spans.append((pos, pos + len(line)))
        pos += len(line) + 1
    return spans


def _code_of(payload: dict[str, Any]) -> str | None:
    meta = payload.get("metadata")
    return meta.get("code") if isinstance(meta, dict) else payload.get("code")


# What the collection or a backup holds is printed only when it has the form of an id or of a visa code: a dry run
# does not load every key, so a value that is neither could be one that the redaction does not know.
ID_FORM = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9]{1,20}")
CODE_FORM = re.compile(r"[A-Z][0-9]{1,2}[A-Z]?")


def shown(value: Any, form: re.Pattern[str]) -> str:
    return value if isinstance(value, str) and form.fullmatch(value) else "(not shown)"


def plan_point(point: dict[str, Any]) -> Change | str | None:
    """None: no footer. "foreign": a footer of a code outside both maps. Change: to cure. Raises RefusedError."""
    pid, payload = str(point["id"]), point.get("payload") or {}
    text = payload.get("text")
    if not isinstance(text, str):
        return None
    spans = footer_spans(text)
    if not spans:
        return None
    code = _code_of(payload)
    where = f"point {shown(pid, ID_FORM)} ({shown(code, CODE_FORM)})"
    if len(spans) > 1:
        raise RefusedError(f"{where}: {len(spans)} footer lines, expected one")
    old_names, new_names = (
        OLD_VISA_ALIAS_MAP.get(code or ""),
        MAP.VISA_ALIAS_MAP.get(code or ""),
    )
    if old_names is None and new_names is None:
        return "foreign"
    if new_names is None:
        raise RefusedError(
            f"{where}: the old map names this code and the new map does not"
        )
    start, end = spans[0]
    line = text[start:end]
    new_line, new_joined = MAP.footer_line(new_names), ", ".join(new_names)
    old_line = MAP.footer_line(old_names) if old_names else None
    if line != new_line and line != old_line:
        raise RefusedError(
            f"{where}: the footer is not the one the old map writes (its text is not shown)"
        )
    field = payload.get("aliases")
    allowed = {new_joined, ", ".join(old_names) if old_names else new_joined}
    if "aliases" in payload and field not in allowed:
        raise RefusedError(
            f"{where}: the aliases field is neither the old names nor the new ones"
        )
    if line == new_line and (field is None or field == new_joined):
        return None  # nothing to do: a second run lands here
    problem = vector_problem(point.get("vector"))
    if problem:
        raise RefusedError(f"{where}: {problem}")
    return Change(
        pid,
        code or "",
        line,
        new_line,
        text[:start] + new_line + text[end:],
        new_joined,
        payload,
        point.get("vector"),
    )


def plan(
    points: list[dict[str, Any]],
) -> tuple[list[Change], list[tuple[str, str]], int]:
    """(changes, foreign footers left alone as (id, code), points that have a footer)."""
    changes: list[Change] = []
    foreign: list[tuple[str, str]] = []
    with_footer = 0
    for p in points:
        if not ID_FORM.fullmatch(str(p["id"])):
            raise RefusedError(
                "the collection holds an id that has not the form of one"
            )
        got = plan_point(p)
        text = (p.get("payload") or {}).get("text")
        if isinstance(text, str) and footer_spans(text):
            with_footer += 1
        if got == "foreign":
            foreign.append(
                (shown(str(p["id"]), ID_FORM), shown(_code_of(p["payload"]), CODE_FORM))
            )
        elif got is not None:
            changes.append(got)  # type: ignore[arg-type]
    return changes, foreign, with_footer


# ---- comparing points: what is the same, to the byte or to the tolerance ---------------------------------------


class _Malformed:
    """A vector that is not well formed: equal to nothing, itself included."""

    def __eq__(self, other: object) -> bool:
        return False

    __hash__ = None  # type: ignore[assignment]


def _canon(vec: Any) -> Any:
    """A sparse vector as sorted [index, value] pairs (Qdrant keeps them sorted by index).

    One value per index, whole-number indices, no index twice: anything else is malformed and equals nothing.
    """
    if not isinstance(vec, dict):
        return vec
    if set(vec) != {
        "indices",
        "values",
    }:  # exactly these two keys, nothing more, nothing less
        return _Malformed()
    idx, val = vec["indices"], vec["values"]
    if not (isinstance(idx, list) and isinstance(val, list)) or len(idx) != len(val):
        return _Malformed()
    if len(set(map(repr, idx))) != len(idx) or not all(
        isinstance(i, int) and not isinstance(i, bool) for i in idx
    ):
        return _Malformed()
    return [
        [i, v] for i, v in sorted(zip(idx, val, strict=True), key=lambda pair: pair[0])
    ]


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_close(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= FLOAT_TOL
    return a == b


def _json(value: Any) -> str:
    """Canonical JSON: 1, 1.0 and true are three different payload values, key order is not a difference."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def point_diff(want: dict[str, Any], got: dict[str, Any]) -> list[str]:
    """The parts that differ between two full points: "payload" (canonical JSON, ``aliases`` included), each vector."""
    out = [] if _json(want.get("payload")) == _json(got.get("payload")) else ["payload"]
    wv, gv = want.get("vector"), got.get("vector")
    if isinstance(wv, dict) and isinstance(gv, dict):
        out += [
            f"vector {n}"
            for n in sorted(set(wv) | set(gv))
            if not _close(_canon(wv.get(n)), _canon(gv.get(n)))
        ]
    elif wv != gv:
        out.append("vector")
    return out


def compare(expected: list[dict[str, Any]], fetched: list[dict[str, Any]]) -> list[str]:
    """Every difference between the points expected and the points read: ids and parts, never a value."""
    got: dict[str, dict[str, Any]] = {}
    out: list[str] = []
    for p in fetched:
        pid = str(p["id"])
        if pid in got:
            out.append(f"{shown(pid, ID_FORM)}: returned twice")
        got[pid] = p
    asked = {str(e["id"]) for e in expected}
    out += [f"{shown(pid, ID_FORM)}: not asked for" for pid in sorted(set(got) - asked)]
    for e in expected:
        pid = str(e["id"])
        name = shown(pid, ID_FORM)
        out += (
            [f"{name}: missing"]
            if pid not in got
            else [f"{name}: {d}" for d in point_diff(e, got[pid])]
        )
    return out


# ---- Qdrant I/O (httpx, injectable client) ---------------------------------------


def scroll_all(client: httpx.Client) -> list[dict[str, Any]]:
    """Read-only scroll of the whole collection: payload and ALL vectors."""
    out: list[dict[str, Any]] = []
    offset: Any = None
    seen_offsets: set[str] = set()
    seen_ids: set[str] = set()
    for _page in range(MAX_PAGES):
        body: dict[str, Any] = {
            "limit": PAGE,
            "with_payload": True,
            "with_vector": True,
        }
        if offset is not None:
            body["offset"] = offset
        r = client.post(f"/collections/{COLLECTION}/points/scroll", json=body)
        r.raise_for_status()
        res = r.json()["result"]
        for p in res["points"]:
            if (
                str(p["id"]) in seen_ids
            ):  # a point counted twice would be planned and written twice
                raise RefusedError("the scroll returned a point twice")
            seen_ids.add(str(p["id"]))
        out.extend(res["points"])
        offset = res.get("next_page_offset")
        if offset is None:
            return out
        if json.dumps(offset) in seen_offsets:
            raise RefusedError("the scroll came back to an offset it had seen")
        seen_offsets.add(json.dumps(offset))
    raise RefusedError(f"the scroll has more than {MAX_PAGES} pages")


def fetch_full(client: httpx.Client, ids: list[str]) -> list[dict[str, Any]]:
    r = client.post(
        f"/collections/{COLLECTION}/points",
        json={"ids": ids, "with_payload": True, "with_vector": True},
    )
    r.raise_for_status()
    return r.json()["result"]


def upsert(client: httpx.Client, point: dict[str, Any]) -> None:
    r = client.put(
        f"/collections/{COLLECTION}/points",
        params={"wait": "true"},
        json={"points": [point]},
    )
    r.raise_for_status()


BACKUP_KEYS = {"collection", "points", "sha256"}
POINT_KEYS = {"id", "payload", "vector"}


def seal(points: list[dict[str, Any]]) -> str:
    """The sha256 of the canonical JSON of the points: what a backup is signed with, so that no edit goes unseen."""
    return hashlib.sha256(_json(points).encode("utf-8")).hexdigest()


def backup_text(points: list[dict[str, Any]]) -> str:
    """The exact text of a backup file: the only format this tool writes and reads back."""
    return json.dumps(
        {"collection": COLLECTION, "points": points, "sha256": seal(points)},
        ensure_ascii=False,
    )


def write_backup(path: str, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)


def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _point_is_whole(p: Any) -> bool:
    """A point of the shape this tool reads: id, a payload with a text, dense of 1536 numbers, bm25 well formed."""
    if not (isinstance(p, dict) and set(p) == POINT_KEYS):
        return False
    vec = p["vector"]
    ok = (
        isinstance(p["id"], str)
        and ID_FORM.fullmatch(p["id"])
        and isinstance(p["payload"], dict)
        and isinstance(p["payload"].get("text"), str)
        and isinstance(vec, dict)
        and set(vec) <= set(VECTOR_NAMES)
        and isinstance(vec.get("dense"), list)
        and len(vec["dense"]) == EMBEDDING_DIMS
        and all(_is_number(x) for x in vec["dense"])
    )
    if ok and "bm25" in vec:
        sp = _canon(vec["bm25"])
        ok = isinstance(sp, list) and all(_is_number(v) for _, v in sp)
    return bool(ok)


def load_backup(path: str) -> list[dict[str, Any]]:
    """The points of an undamaged backup of this tool: another shape or a stale sha256 is refused, before any request."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError:
        raise RefusedError("the backup is not one this tool wrote") from None
    points = data.get("points") if isinstance(data, dict) else None
    ok = (
        isinstance(data, dict)
        and set(data) == BACKUP_KEYS
        and data["collection"] == COLLECTION
        and isinstance(points, list)
        and points
        and all(_point_is_whole(p) for p in points)
        and len({p["id"] for p in points}) == len(points)
        and data["sha256"] == seal(points)
    )
    if not ok:
        raise RefusedError("the backup is not one this tool wrote, or was edited")
    return points


def restore_from_backup(
    client: httpx.Client, saved: list[dict[str, Any]], apply: bool, out: Say, err: Say
) -> int:
    ids = [str(p["id"]) for p in saved]
    held = {str(p["id"]) for p in fetch_full(client, ids)}
    if gone := [
        i for i in ids if i not in held
    ]:  # an id edited by hand would create a point, not restore one
        err(f"REFUSED: the backup names points the collection does not hold: {gone}")
        return 3
    done: list[str] = []
    for p in saved:
        out(f"restore {p['id']}: upsert payload and vectors")
        if apply:
            try:
                upsert(
                    client,
                    {"id": p["id"], "vector": p["vector"], "payload": p["payload"]},
                )
            except (
                Exception
            ) as exc:  # the cards before this one are back; this one may or may not be
                err(
                    f"RESTORE STOPPED at {p['id']}: {why(exc)}; already restored: {done or 'none'}; "
                    f"in doubt: {p['id']}"
                )
                return 5
            done.append(p["id"])
    if not apply:
        out(f"{len(saved)} point(s) would be restored (dry-run; add --apply)")
        return 0
    try:
        bad = compare(saved, fetch_full(client, ids))
    except Exception as exc:
        err(f"RESTORE VERIFY STOPPED: {why(exc)}; restored, not checked: {done}")
        return 4
    if bad:
        err(f"RESTORE VERIFY FAILED: {bad}")
        return 4
    out(f"restored {len(saved)} point(s); re-read matches the backup exactly")
    return 0


def default_embed(key: str) -> Callable[[str], list[float]]:
    def embed(text: str) -> list[float]:
        r = httpx.post(
            "https://api.openai.com/v1/embeddings",
            json={"model": EMBEDDING_MODEL, "input": text},
            headers={"Authorization": f"Bearer {key}"},
            timeout=30.0,
        )
        r.raise_for_status()
        return r.json()["data"][0]["embedding"]

    return embed


def default_sparse() -> Callable[[str], dict[str, Any]]:
    from backend.core.bm25_vectorizer import (
        BM25Vectorizer,
    )  # needs PYTHONPATH=apps/backend-rag

    return BM25Vectorizer().generate_sparse_vector


def build_point(
    change: Change,
    embed: Callable[[str], list[float]],
    sparse: Callable[[str], dict[str, Any]],
) -> dict:
    dense = embed(change.new_text)
    if len(dense) != EMBEDDING_DIMS:
        raise RuntimeError(
            f"embedding of {change.point_id} has {len(dense)} dims, expected {EMBEDDING_DIMS}"
        )
    sp = sparse(change.new_text)
    payload = dict(change.before)
    payload["text"] = change.new_text
    payload["aliases"] = change.new_aliases
    vector = (
        dict(change.vector) if isinstance(change.vector, dict) else {}
    )  # every vector the point had stays
    vector["dense"] = dense
    vector["bm25"] = {"indices": sp["indices"], "values": sp["values"]}
    return {"id": change.point_id, "vector": vector, "payload": payload}


def describe(c: Change) -> str:
    return f"--- id={c.point_id}  code={c.code}\n  old: {c.old_footer}\n  new: {c.new_footer}"


# ---- the run ---------------------------------------------------------------------------------------------------


def why(exc: BaseException) -> str:
    """All that is ever said of an exception: its type, and the HTTP status number. Never its text."""
    status = (
        f" {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else ""
    )
    return f"{type(exc).__name__}{status}"


def apply_changes(client, changes, args, embed, sparse, secrets, out, err) -> int:
    """Embed everything, check and save the backup, write point by point, then compare the whole of every point."""
    restore_cmd = f"python3 {SCRIPT} --restore <the backup file> --expect {len(changes)} --apply"
    ids = [c.point_id for c in changes]
    try:
        sparse = sparse or default_sparse()
        built = [build_point(c, embed, sparse) for c in changes]  # every vector first
        backup = fetch_full(client, ids)
        bad = compare([c.planned for c in changes], backup)
        if bad:
            err(
                f"REFUSED before any write: the points read for the backup are not the planned ones: {bad}"
            )
            return 3
        text = backup_text(backup)
        leaked = keys.held_in(text, secrets.values())
        if leaked:  # a backup is a file: no key goes into it
            err(
                f"REFUSED before any write: the points hold the value of {', '.join(leaked)}; no backup written"
            )
            return 3
        write_backup(args.backup, text)
    except Exception as exc:
        err(f"STOPPED before any write: {why(exc)}")
        return 5
    out(f"backup written ({len(changes)} point(s), mode 0600)")
    saved = {str(p["id"]): p for p in backup}
    done: list[str] = []
    for point in built:
        pid = str(point["id"])
        sent = False
        try:
            changed = compare(
                [saved[pid]], fetch_full(client, [pid])
            )  # right before the write
            if changed:
                err(
                    f"STOPPED before writing {pid}: it changed since the backup {changed}; "
                    f"already written: {done or 'none'}\nRestore with: {restore_cmd}"
                )
                return 5
            sent = True
            upsert(client, point)
        except Exception as exc:  # stop at the first error; the backup is complete
            err(
                f"STOPPED at {pid}: {why(exc)}; already written: {done or 'none'}; in doubt: {pid if sent else 'none'}\n"
                f"Restore with: {restore_cmd}"
            )
            return 5
        done.append(pid)
        out(f"applied upsert {pid}")
    try:  # "written" is what the re-read shows, not what the calls claimed
        bad = compare(built, fetch_full(client, ids))
        left, _, _ = plan(scroll_all(client))
    except Exception as exc:
        err(f"VERIFY STOPPED: {why(exc)}; written, not checked: {done}\nRestore with: {restore_cmd}")
        return 4
    if bad or left:
        err(
            f"VERIFY FAILED: {len(built) - len({b.split(':')[0] for b in bad})} of {args.expect} point(s) hold exactly "
            f"what was written ({len(done)} calls made): {bad}; {len(left)} change(s) still pending\nRestore with: {restore_cmd}"
        )
        return 4
    out(
        f"verified: {len(built)} point(s) written, payload and vectors re-read whole, 0 pending changes"
    )
    return 0


def run(client, args, embed, sparse, secrets, out, err) -> int:
    if args.restore:
        try:
            saved = load_backup(args.restore)
            if args.apply and args.expect != len(saved):
                err(
                    f"REFUSED: the backup holds {len(saved)} point(s), --expect said {args.expect}"
                )
                return 3
            return restore_from_backup(client, saved, args.apply, out, err)
        except RefusedError as exc:
            err(f"REFUSED: {exc}")
            return 3
        except Exception as exc:
            err(f"RESTORE STOPPED: {why(exc)}")
            return 5
    try:
        changes, foreign, with_footer = plan(scroll_all(client))
    except RefusedError as exc:
        err(f"REFUSED: {exc}")
        return 3
    for c in changes:
        out(describe(c))
    for pid, code in foreign:
        out(f"left alone: id={pid} code={code} (footer of a code outside both maps)")
    out(
        f"{len(changes)} point(s) to change; {with_footer} point(s) with a footer; "
        f"{len(foreign)} left alone ({'APPLY' if args.apply else 'dry-run'})"
    )
    if not args.apply:
        return 0
    if len(changes) != args.expect:
        err(
            f"REFUSED: the plan is {len(changes)} point(s), --expect said {args.expect}"
        )
        return 3
    return (
        apply_changes(client, changes, args, embed, sparse, secrets, out, err)
        if changes
        else 0
    )


class _Parser(argparse.ArgumentParser):
    """An argument error says one fixed line: what was typed (a key pasted by mistake, say) is never echoed."""

    def error(self, message: str) -> NoReturn:
        emit("REFUSED: arguments not valid, see --help", error=True)
        raise SystemExit(2)


def emit(
    message: str, secrets: Iterable[keys.Secret] = (), error: bool = False
) -> None:
    """The ONE place the tool prints: the message goes out with every loaded key redacted."""
    print(keys.redact(message, secrets), file=sys.stderr if error else sys.stdout)


def main(
    argv: list[str] | None = None,
    client_factory: Callable[[str, str], httpx.Client] | None = None,
    env: Mapping[str, str] | None = None,
    embed: Callable[[str], list[float]] | None = None,
    sparse: Callable[[str], dict[str, Any]] | None = None,
    env_path: Path | None = None,
) -> int:
    """Exit codes: 0 done, 2 refused arguments or keys, 3 refused plan or backup, 4 verification failed, 5 stopped."""
    try:
        return _main(argv, client_factory, env, embed, sparse, env_path)
    except SystemExit:
        raise  # argparse: its own code
    except KeyboardInterrupt:
        emit("STOPPED: KeyboardInterrupt", error=True)
        return 130
    except BaseException as exc:  # no traceback ever leaves
        emit(f"STOPPED: {type(exc).__name__}", error=True)
        return 5


def _main(argv, client_factory, env, embed, sparse, env_path) -> int:
    ap = _Parser(description=__doc__.split("\n")[0], allow_abbrev=False)
    ap.add_argument(
        "--apply",
        action="store_true",
        help="perform the writes (needs --backup and --expect)",
    )
    ap.add_argument(
        "--expect",
        type=int,
        metavar="N",
        help="the number of points the run is to change",
    )
    ap.add_argument(
        "--backup",
        metavar="PATH",
        help="write the full points to change here (0600) first",
    )
    ap.add_argument(
        "--restore", metavar="PATH", help="put the points back from a backup"
    )
    args = ap.parse_args(argv)
    if args.apply and (args.expect is None or not (args.restore or args.backup)):
        emit(
            "REFUSED: --apply requires --expect <N>, and --backup <path> unless it restores",
            error=True,
        )
        return 2

    # The two Qdrant keys always; the embedding key only for a real --apply. env given = a test: no file unless env_path.
    wanted = ["QDRANT_URL", "QDRANT_API_KEY"]
    if args.apply and not args.restore:
        wanted.append("OPENAI_API_KEY")
    path = (
        env_path
        if env_path is not None
        else (None if env is not None else keys.DEFAULT_ENV_PATH)
    )
    secrets = keys.load_keys(wanted, environ=env, env_path=path)

    def out(message: str) -> None:
        emit(message, secrets.values())

    def err(message: str) -> None:
        emit(message, secrets.values(), error=True)

    # Nothing typed is echoed, but a backup path is also a file name on disk: it must not hold a loaded key.
    if keys.held_in(f"{args.backup}\n{args.restore}", secrets.values()):
        err("REFUSED: the path of the backup holds the value of a key")
        return 2
    lacking = keys.missing(secrets)
    if {"QDRANT_URL", "QDRANT_API_KEY"} & set(lacking):
        err(
            "REFUSED: QDRANT_URL and QDRANT_API_KEY must be set (environment or apps/backend-rag/.env)"
        )
        return 2
    if "OPENAI_API_KEY" in lacking and embed is None:
        err("REFUSED: --apply needs OPENAI_API_KEY (the dry run does not)")
        return 2

    url, key = secrets["QDRANT_URL"].reveal(), secrets["QDRANT_API_KEY"].reveal()
    factory = client_factory or (
        lambda u, k: httpx.Client(base_url=u, headers={"api-key": k}, timeout=60.0)
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # never log request URLs
    try:
        with factory(url, key) as client:
            if embed is None and "OPENAI_API_KEY" in secrets:
                embed = default_embed(secrets["OPENAI_API_KEY"].reveal())
            return run(client, args, embed, sparse, secrets, out, err)
    except Exception as exc:  # whatever else goes wrong: its type, never its text
        err(f"STOPPED: {why(exc)}")
        return 5


if __name__ == "__main__":
    sys.exit(main())

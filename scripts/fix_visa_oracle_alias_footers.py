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
  --restore P   put every point of the backup P back (payload and vectors); dry-run unless --apply is given. After
                --apply every restored point is re-read and compared whole with the backup.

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
    python3 scripts/fix_visa_oracle_alias_footers.py --restore ~/visa_oracle_alias_backup.json --apply   # undo
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import visa_oracle_keys as keys  # noqa: E402  the shared loader of the three keys

COLLECTION = "visa_oracle"
SCRIPT = "scripts/fix_visa_oracle_alias_footers.py"
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMS = 1536  # FROZEN, as in add_visa_aliases.py
PAGE = 100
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
    if len(spans) > 1:
        raise RefusedError(
            f"point {pid} ({code}): {len(spans)} footer lines, expected one"
        )
    old_names, new_names = (
        OLD_VISA_ALIAS_MAP.get(code or ""),
        MAP.VISA_ALIAS_MAP.get(code or ""),
    )
    if old_names is None and new_names is None:
        return "foreign"
    if new_names is None:
        raise RefusedError(
            f"point {pid} ({code}): the old map names this code and the new map does not"
        )
    start, end = spans[0]
    line = text[start:end]
    new_line, new_joined = MAP.footer_line(new_names), ", ".join(new_names)
    old_line = MAP.footer_line(old_names) if old_names else None
    if line != new_line and line != old_line:
        raise RefusedError(
            f"point {pid} ({code}): the footer is not the one the old map writes: {line!r}"
        )
    field = payload.get("aliases")
    allowed = {new_joined, ", ".join(old_names) if old_names else new_joined}
    if "aliases" in payload and field not in allowed:
        raise RefusedError(
            f"point {pid} ({code}): the aliases field is neither the old names nor the new ones"
        )
    if line == new_line and (field is None or field == new_joined):
        return None  # nothing to do: a second run lands here
    problem = vector_problem(point.get("vector"))
    if problem:
        raise RefusedError(f"point {pid} ({code}): {problem}")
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
        got = plan_point(p)
        text = (p.get("payload") or {}).get("text")
        if isinstance(text, str) and footer_spans(text):
            with_footer += 1
        if got == "foreign":
            foreign.append((str(p["id"]), str(_code_of(p["payload"]))))
        elif got is not None:
            changes.append(got)  # type: ignore[arg-type]
    return changes, foreign, with_footer


# ---- comparing points: what is the same, to the byte or to the tolerance ---------------------------------------


def _canon(vec: Any) -> Any:
    """A sparse vector as sorted [index, value] pairs (Qdrant keeps sparse vectors sorted by index)."""
    if (
        isinstance(vec, dict)
        and isinstance(vec.get("indices"), list)
        and isinstance(vec.get("values"), list)
    ):
        return [
            [i, v] for i, v in sorted(zip(vec["indices"], vec["values"], strict=False))
        ]
    return vec


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_close(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= FLOAT_TOL
    return a == b


def point_diff(want: dict[str, Any], got: dict[str, Any]) -> list[str]:
    """The parts that differ between two full points: "payload" (exact, ``aliases`` included) and each vector."""
    out = [] if want.get("payload") == got.get("payload") else ["payload"]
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
            out.append(f"{pid}: returned twice")
        got[pid] = p
    asked = {str(e["id"]) for e in expected}
    out += [f"{pid}: not asked for" for pid in sorted(set(got) - asked)]
    for e in expected:
        pid = str(e["id"])
        out += (
            [f"{pid}: missing"]
            if pid not in got
            else [f"{pid}: {d}" for d in point_diff(e, got[pid])]
        )
    return out


# ---- Qdrant I/O (httpx, injectable client) ---------------------------------------


def scroll_all(client: httpx.Client) -> list[dict[str, Any]]:
    """Read-only scroll of the whole collection: payload and ALL vectors."""
    out: list[dict[str, Any]] = []
    offset: Any = None
    while True:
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
        out.extend(res["points"])
        offset = res.get("next_page_offset")
        if offset is None:
            return out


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


def write_backup(path: str, points: list[dict[str, Any]]) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"collection": COLLECTION, "points": points}, fh)


def restore_from_backup(client: httpx.Client, path: str, apply: bool) -> int:
    saved = json.loads(Path(path).read_text())["points"]
    for p in saved:
        print(f"restore {p['id']}: upsert payload and vectors")
        if apply:
            upsert(
                client, {"id": p["id"], "vector": p["vector"], "payload": p["payload"]}
            )
    if not apply:
        print(f"{len(saved)} point(s) would be restored (dry-run; add --apply)")
        return 0
    bad = compare(saved, fetch_full(client, [str(p["id"]) for p in saved]))
    if bad:
        print(f"RESTORE VERIFY FAILED: {bad}", file=sys.stderr)
        return 4
    print(f"restored {len(saved)} point(s); re-read matches the backup exactly")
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


def apply_changes(client, changes, args, embed, sparse, err) -> int:
    """Embed everything, check and save the backup, write point by point, then compare the whole of every point."""
    restore_cmd = f"python3 {SCRIPT} --restore {args.backup} --apply"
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
        write_backup(args.backup, backup)
    except Exception as exc:
        err(f"STOPPED before any write: {type(exc).__name__}: {exc}")
        return 5
    print(f"backup written: {args.backup} ({len(changes)} point(s), mode 0600)")
    saved = {str(p["id"]): p for p in backup}
    done: list[str] = []
    for point in built:
        pid = str(point["id"])
        try:
            changed = compare(
                [saved[pid]], fetch_full(client, [pid])
            )  # right before the write
            if changed:
                err(
                    f"STOPPED before writing {pid}: it changed since the backup {changed}; already written: {done or 'none'}\nRestore with: {restore_cmd}"
                )
                return 5
            upsert(client, point)
        except Exception as exc:  # stop at the first error; the backup is complete
            err(
                f"STOPPED at {pid}: {type(exc).__name__}: {exc}; already written: {done or 'none'}\nRestore with: {restore_cmd}"
            )
            return 5
        done.append(pid)
        print(f"applied upsert {pid}")
    try:  # "written" is what the re-read shows, not what the calls claimed
        bad = compare(built, fetch_full(client, ids))
        left, _, _ = plan(scroll_all(client))
    except Exception as exc:
        err(f"VERIFY STOPPED: {type(exc).__name__}: {exc}\nRestore with: {restore_cmd}")
        return 4
    if bad or left:
        err(
            f"VERIFY FAILED: {len(built) - len({b.split(':')[0] for b in bad})} of {args.expect} point(s) hold exactly "
            f"what was written ({len(done)} calls made): {bad}; {len(left)} change(s) still pending\nRestore with: {restore_cmd}"
        )
        return 4
    print(
        f"verified: {len(built)} point(s) written, payload and vectors re-read whole, 0 pending changes"
    )
    return 0


def run(client, args, embed, sparse, err) -> int:
    if args.restore:
        try:
            return restore_from_backup(client, args.restore, args.apply)
        except Exception as exc:
            err(f"RESTORE STOPPED: {type(exc).__name__}: {exc}")
            return 5
    try:
        changes, foreign, with_footer = plan(scroll_all(client))
    except RefusedError as exc:
        err(f"REFUSED: {exc}")
        return 3
    for c in changes:
        print(describe(c))
    for pid, code in foreign:
        print(f"left alone: id={pid} code={code} (footer of a code outside both maps)")
    print(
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
    return apply_changes(client, changes, args, embed, sparse, err) if changes else 0


def main(
    argv: list[str] | None = None,
    client_factory: Callable[[str, str], httpx.Client] | None = None,
    env: Mapping[str, str] | None = None,
    embed: Callable[[str], list[float]] | None = None,
    sparse: Callable[[str], dict[str, Any]] | None = None,
    env_path: Path | None = None,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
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
    if args.apply and not args.restore and (not args.backup or args.expect is None):
        print(
            "REFUSED: --apply requires --backup <path> and --expect <N>",
            file=sys.stderr,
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

    def err(message: str) -> None:
        print(
            keys.redact(message, secrets.values()), file=sys.stderr
        )  # no value ever leaves

    if any(
        s.is_set() and s.reveal() in f"{args.backup}{args.restore}"
        for s in secrets.values()
    ):
        err(
            "REFUSED: the path of the backup holds the value of a key"
        )  # it would be printed and be a file name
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
            return run(client, args, embed, sparse, err)
    except Exception as exc:  # whatever else goes wrong: one redacted line, never a traceback with a URL in it
        err(f"STOPPED: {type(exc).__name__}: {exc}")
        return 5


if __name__ == "__main__":
    sys.exit(main())

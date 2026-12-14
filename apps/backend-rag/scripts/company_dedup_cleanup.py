"""One-off cleanup of duplicate KITA companies (check of 1 Dec 2026; rule: keep the oldest with a NIB).

A script and not a file in ``migrations_v2``: the deploy applies those on its own, and this must
run only after a person has read the dry-run.

Wave 1 (7 Dec 2026): only the duplicates nothing points to any more. The 26 companies that are
still referenced (client links, Drive subfolders, practice invoices, LKPM reports, KBLI not yet
copied) are out of ``delete_ids`` and wait for wave 2, listed in ``WAVE_2_IDS``.

    python scripts/company_dedup_cleanup.py                      # dry-run: the default
    python scripts/company_dedup_cleanup.py --apply --plan-sha256 <from the dry-run> \
        --backup /somewhere/outside/the/repo/company-dedup.json

The dry-run reads in a READ ONLY transaction (the database itself refuses a write) and prints
every change and every guard. ``--apply`` takes the locks, rebuilds the plan, refuses if it is
not the plan that was reviewed or if a guard fails, writes the backup, and does everything in
one transaction: relink clients, move documents, copy KBLI, delete. Run again after a successful
apply it finds nothing to do.

``companies`` is referenced by ON DELETE CASCADE and ON DELETE SET NULL keys, so a plain DELETE
would take rows with it in silence. The references are therefore read from the catalog of the
database the script runs on, not from a list written here, and any of them blocks the run. Ids
kept in columns with no foreign key are looked for too.

Output is ids, counts, roles and KBLI codes: never a name, NIB or NPWP. The backup holds full
rows: personal data, so it must stay outside the repository.

Env: ``DATABASE_URL``.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.company_names import company_name_key, nib_digits

LOCK_TIMEOUT = "5s"


@dataclass(frozen=True)
class Spec:
    """What to change. Tests run the same code on a small one."""

    relinks: dict[int, int]  # client -> kept company
    doc_moves: tuple[tuple[int, int, int], ...]  # (from, to, expected number of documents)
    kbli_copies: tuple[tuple[int, int], ...]  # (from, to)
    delete_ids: tuple[int, ...]
    keep_ids: frozenset[int]
    expected_deletes: int


# Wave 2: duplicates still referenced on 7 Dec 2026. Out of the wave-1 delete list, kept as they
# are; their relinks (12811 <- 4229, 12808 <- 4220, 12758 <- 4206, 5173 <- 4114), document
# moves (2483, 2384) and KBLI copy (4055) wait with them.
WAVE_2_IDS = frozenset(
    {17, 2384, 2483, 4053, 4054, 4055, 4061, 4080, 4085, 4086, 4089, 4090, 4093}
    | {4095, 4096, 4097, 4098, 4114, 4161, 4163, 4206, 4208, 4209, 4210, 4220, 4229}
)

SPEC = Spec(
    # 4 relinks (12769->1699, 10407/11398/11399->1584) dropped 11 Dec 2026: dry-run found 0 links
    # to deleted companies.
    relinks={12789: 2134},
    doc_moves=(),
    kbli_copies=((4052, 2641), (4162, 2372)),
    delete_ids=(
        *(4207, 4162, 4115, 4116, 4160, 4159, 4123, 4122, 4120, 4121, 4119, 4117, 4118, 4113),
        *(4112, 4109, 4108, 4103, 4106, 4050, 4105, 4104, 4094, 4083, 4082, 4079, 4078, 4052),
        3185,
    ),
    keep_ids=frozenset({1474, 4176, 1699, 2134, 4192, 2711, 1584, 4092, 2641, 2343, 2372}),
    expected_deletes=29,
)

# Rows of a history keep pointing at a company that no longer exists: reported, not blocking.
_HISTORY_TABLE = re.compile(r"audit|_log$|^log_|history|journal|snapshot|_moves$|^kg_|^crm_kg_")


@dataclass
class Plan:
    changes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # any of these aborts
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    links: list[tuple[int, int]] = field(default_factory=list)  # (link id, kept company)
    moves: list[tuple[int, int, int]] = field(default_factory=list)
    kbli: list[tuple[int, int, dict[str, Any]]] = field(default_factory=list)
    nothing_to_do: bool = False

    def sha256(self) -> str:
        return hashlib.sha256("\n".join(self.changes).encode()).hexdigest()


class Abort(Exception):
    """A guard failed: the transaction is rolled back and nothing is written."""


def check_spec(spec: Spec) -> list[str]:
    problems = []
    if len(spec.delete_ids) != spec.expected_deletes or len(set(spec.delete_ids)) != len(
        spec.delete_ids
    ):
        problems.append(
            f"the delete list has {len(spec.delete_ids)} ids, {len(set(spec.delete_ids))} unique, "
            f"expected {spec.expected_deletes} unique"
        )
    both = sorted(set(spec.delete_ids) & spec.keep_ids)
    if both:
        problems.append(f"keep-targets in the delete list: {both}")
    targets = set(spec.relinks.values()) | {t for _, t, _ in spec.doc_moves}
    targets |= {t for _, t in spec.kbli_copies}
    if targets - spec.keep_ids:
        problems.append(f"targets that are not keep-targets: {sorted(targets - spec.keep_ids)}")
    sources = {s for s, _, _ in spec.doc_moves} | {s for s, _ in spec.kbli_copies}
    if sources - set(spec.delete_ids):
        problems.append(f"sources that are not deleted: {sorted(sources - set(spec.delete_ids))}")
    return problems


def custom_fields(raw: Any) -> dict[str, Any] | None:
    """The jsonb as a dict ({} when absent), None when it is not an object."""
    for _ in range(2):  # legacy rows hold the object encoded as a JSON string
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                return None
    return {} if raw is None else raw if isinstance(raw, dict) else None


def company_kbli(row: dict[str, Any]) -> list[str] | None:
    """Every distinct KBLI code of a company, primary first; None when it cannot be read.

    KBLI has no table: it is ``kbli_code`` plus the list ``custom_fields.kbli_codes`` (a list, or
    a list encoded as a string), read the way ``client_recap.collect_kbli_codes`` reads it.
    """
    fields = custom_fields(row["custom_fields"])
    if fields is None:
        return None
    listed = fields.get("kbli_codes") or []
    if isinstance(listed, str):
        try:
            listed = json.loads(listed)
        except ValueError:
            return None
    if not isinstance(listed, list) or not all(isinstance(code, str) for code in listed):
        return None
    codes = [(row["kbli_code"] or "").strip(), *(code.strip() for code in listed)]
    return list(dict.fromkeys(code for code in codes if code))


def merged_kbli(source: dict[str, Any], target: dict[str, Any]) -> dict[str, Any] | None:
    """The target's KBLI columns after the copy; None when one side cannot be read."""
    src, dst = company_kbli(source), company_kbli(target)
    if src is None or dst is None:
        return None
    added = [code for code in src if code not in dst]
    primary = (target["kbli_code"] or "").strip()
    description = target["kbli_description"]
    if not primary and added and added[0] == (source["kbli_code"] or "").strip():
        primary, description = added[0], description or source["kbli_description"]
    fields = dict(custom_fields(target["custom_fields"]) or {})
    extra = [code for code in [*dst, *added] if code != primary]
    if extra:
        fields["kbli_codes"] = extra
    return {"added": added, "code": primary or None, "description": description, "fields": fields}


async def _companies(conn: Any) -> dict[int, dict[str, Any]]:
    rows = await conn.fetch(
        "SELECT id, company_name, nib, npwp_company, kbli_code, kbli_description,"
        " custom_fields, google_drive_folder_id FROM companies ORDER BY id"
    )
    return {row["id"]: dict(row) for row in rows}


async def foreign_keys(conn: Any) -> list[tuple[str, str, str]]:
    """(table, column, on-delete) of every foreign key to companies in this database."""
    rows = await conn.fetch(
        "SELECT c.conrelid::regclass::text AS tbl, a.attname AS col, c.confdeltype::text AS del"
        " FROM pg_constraint c"
        " JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)"
        " WHERE c.contype = 'f' AND c.confrelid = 'companies'::regclass ORDER BY 1, 2"
    )
    names = {"a": "NO ACTION", "r": "RESTRICT", "c": "CASCADE", "n": "SET NULL", "d": "SET DEFAULT"}
    return [(row["tbl"], row["col"], names.get(row["del"], row["del"])) for row in rows]


async def _soft_columns(conn: Any, keyed: set[tuple[str, str]]) -> list[tuple[str, str]]:
    """Columns named like a company id that no foreign key covers (theirs or another table's)."""
    rows = await conn.fetch(
        "SELECT c.oid::regclass::text AS tbl, a.attname AS col"
        " FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid"
        " JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE c.relkind IN ('r', 'p') AND a.attnum > 0 AND NOT a.attisdropped"
        " AND a.attname ~ 'company_id$' AND n.nspname = current_schema()"
        " AND format_type(a.atttypid, NULL) IN"
        " ('integer', 'bigint', 'smallint', 'text', 'character varying')"
        " AND c.oid <> 'companies'::regclass AND NOT EXISTS (SELECT 1 FROM pg_constraint k"
        " WHERE k.contype = 'f' AND k.conrelid = c.oid AND a.attnum = ANY (k.conkey))"
        " ORDER BY 1, 2"
    )
    return [(r["tbl"], r["col"]) for r in rows if (r["tbl"], r["col"]) not in keyed]


async def references(conn: Any, ids: list[int]) -> tuple[Counter, Counter]:
    """Rows naming one of the ids, keyed (company id, "table.column"): (blocking, history)."""
    blocking: Counter = Counter()
    history: Counter = Counter()
    keys = await foreign_keys(conn)
    for table, column, on_delete in keys:
        rows = await conn.fetch(
            f"SELECT {column} AS cid, count(*) AS n FROM {table}"
            f" WHERE {column} = ANY($1::int[]) GROUP BY 1",
            ids,
        )
        for row in rows:
            blocking[(row["cid"], f"{table}.{column} [FK {on_delete}]")] = row["n"]
    texts = [str(i) for i in ids]
    for table, column in await _soft_columns(conn, {(t, c) for t, c, _ in keys}):
        rows = await conn.fetch(
            f"SELECT {column}::text AS cid, count(*) AS n FROM {table}"
            f" WHERE {column}::text = ANY($1::text[]) GROUP BY 1",
            texts,
        )
        found = history if _HISTORY_TABLE.search(table) else blocking
        for row in rows:
            found[(int(row["cid"]), f"{table}.{column} [no FK]")] = row["n"]
    tables = await conn.fetch(
        "SELECT c.oid::regclass::text AS tbl FROM pg_class c"
        " JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE c.relkind IN ('r', 'p') AND n.nspname = current_schema()"
        " AND (SELECT count(*) FROM pg_attribute a WHERE a.attrelid = c.oid"
        " AND NOT a.attisdropped AND a.attname IN ('entity_type', 'entity_id')) = 2 ORDER BY 1"
    )
    for row in tables:
        rows = await conn.fetch(
            f"SELECT entity_id::text AS cid, count(*) AS n FROM {row['tbl']}"
            " WHERE lower(entity_type::text) = 'company' AND entity_id::text = ANY($1::text[])"
            " GROUP BY 1",
            texts,
        )
        found = history if _HISTORY_TABLE.search(row["tbl"]) else blocking
        for hit in rows:
            found[(int(hit["cid"]), f"{row['tbl']}.entity_id [no FK]")] = hit["n"]
    merged = await conn.fetch(
        "SELECT custom_fields->>'merged_into' AS cid, count(*) AS n FROM companies"
        " WHERE jsonb_typeof(custom_fields::jsonb) = 'object'"
        " AND custom_fields->>'merged_into' = ANY($1::text[]) AND id <> ALL($2::int[])"
        " GROUP BY 1",
        texts,
        ids,
    )
    for row in merged:
        blocking[(int(row["cid"]), "companies.custom_fields.merged_into [no FK]")] = row["n"]
    return blocking, history


async def build_plan(conn: Any, spec: Spec) -> Plan:
    """Everything the apply would do, and every reason it must not. Reads only."""
    plan = Plan(problems=check_spec(spec))
    if plan.problems:
        return plan
    companies = await _companies(conn)
    deletes = list(spec.delete_ids)
    doomed = set(deletes)
    missing = sorted(doomed - companies.keys())
    if len(missing) == len(doomed):
        plan.nothing_to_do = True
        return plan
    if missing:
        plan.problems.append(f"companies to delete that no longer exist: {missing}")
    gone = sorted(spec.keep_ids - companies.keys())
    if gone:
        plan.problems.append(f"keep-targets that do not exist: {gone}")
    if plan.problems:
        return plan

    plan.notes.append(f"companies before: {len(companies)}")
    for table, column, on_delete in await foreign_keys(conn):
        plan.notes.append(f"foreign key to companies: {table}.{column} ON DELETE {on_delete}")
    for keep in sorted(spec.keep_ids):
        if not nib_digits(companies[keep]["nib"]):
            plan.warnings.append(f"keep-target {keep} has no NIB (the rule keeps one that has)")

    def same_company(source: int, target: int) -> str:
        a, b = companies[source], companies[target]
        name = company_name_key(a["company_name"]) == company_name_key(b["company_name"])
        nib = nib_digits(a["nib"]) == nib_digits(b["nib"]) != ""
        if not name and not nib:
            plan.warnings.append(f"company {source} and {target} share neither name nor NIB")
        return f"same name: {'yes' if name else 'NO'}, same NIB: {'yes' if nib else 'no'}"

    # 1. Relink the clients.
    links = await conn.fetch(
        "SELECT * FROM client_company_links"
        " WHERE client_id = ANY($1::int[]) OR company_id = ANY($2::int[]) ORDER BY id",
        list(spec.relinks),
        deletes,
    )
    for client, target in spec.relinks.items():
        mine = [link for link in links if link["client_id"] == client]
        old = [link for link in mine if link["company_id"] in doomed]
        if len(old) != 1:
            plan.problems.append(
                f"client {client} has {len(old)} links to deleted companies, expected 1"
            )
        elif any(link["company_id"] == target for link in mine):
            plan.problems.append(f"client {client} is already linked to {target}: decide by hand")
        else:
            link = old[0]
            plan.links.append((link["id"], target))
            plan.changes.append(
                f"relink client {client}: {link['company_id']} -> {target}"
                f" (link {link['id']}, role {link['role']!r} kept;"
                f" {same_company(link['company_id'], target)})"
            )

    # 2. Move the documents.
    for source, target, expected in spec.doc_moves:
        found = await conn.fetchval(
            "SELECT count(*) FROM company_documents WHERE company_id = $1", source
        )
        if found != expected:
            plan.problems.append(f"company {source} has {found} documents, expected {expected}")
        else:
            plan.moves.append((source, target, expected))
            plan.changes.append(
                f"move {found} documents: {source} -> {target} ({same_company(source, target)})"
            )

    # 3. Copy the KBLI.
    for source, target in spec.kbli_copies:
        merged = merged_kbli(companies[source], companies[target])
        if merged is None:
            plan.problems.append(f"KBLI of company {source} or {target} cannot be read")
        else:
            plan.kbli.append((source, target, merged))
            plan.changes.append(
                f"copy KBLI {source} -> {target}: add {merged['added']}"
                f" to {company_kbli(companies[target])} ({same_company(source, target)})"
            )

    # 4. Delete: after 1-3 nothing may hang on any of them.
    survivors = {cid: row for cid, row in companies.items() if cid not in doomed}
    by_name: dict[str, list[int]] = {}
    for cid, row in survivors.items():
        by_name.setdefault(company_name_key(row["company_name"]), []).append(cid)
    kept = {
        column: {nib_digits(row[column]) for row in survivors.values()}
        for column in ("nib", "npwp_company")
    }
    copied = {source for source, _, _ in plan.kbli}
    for cid in deletes:
        row = companies[cid]
        twins = by_name.get(company_name_key(row["company_name"]), [])
        plan.changes.append(f"delete company {cid} (kept with the same name: {twins or 'NONE'})")
        if not twins:
            plan.warnings.append(f"company {cid}: no remaining company has the same name")
        for column in ("nib", "npwp_company"):
            value = nib_digits(row[column])
            if value and value not in kept[column]:
                plan.warnings.append(f"company {cid}: its {column} is on no remaining company")
        if row["google_drive_folder_id"]:
            plan.warnings.append(f"company {cid}: has a Drive folder id, lost with the row")
        codes = company_kbli(row)
        if cid not in copied and codes != []:
            what = "cannot be read" if codes is None else f"{codes} is not copied anywhere"
            plan.problems.append(f"company {cid}: KBLI {what}")

    blocking, history = await references(conn, deletes)
    for link_id, _ in plan.links:
        link = next(item for item in links if item["id"] == link_id)
        _take(blocking, link["company_id"], "client_company_links.company_id", 1)
    for source, _, count in plan.moves:
        _take(blocking, source, "company_documents.company_id", count)
    for (cid, where), n in sorted(blocking.items()):
        plan.problems.append(f"company {cid}: {n} row(s) left in {where}")
    for (cid, where), n in sorted(history.items()):
        plan.notes.append(f"company {cid}: {n} history row(s) in {where}, left as they are")

    plan.notes.append(f"companies after: {len(survivors)}")
    plan.notes.extend(nib_report(survivors))
    return plan


def _take(counter: Counter, cid: int, where: str, n: int) -> None:
    for key in [k for k in counter if k[0] == cid and k[1].startswith(where + " ")]:
        counter[key] -= n
        if not counter[key]:
            del counter[key]


def nib_report(companies: dict[int, dict[str, Any]]) -> list[str]:
    """Remaining groups with the same NIB: zero of them is what the unique index waits for."""
    groups: dict[str, list[int]] = {}
    for cid, row in companies.items():
        if nib_digits(row["nib"]):
            groups.setdefault(nib_digits(row["nib"]), []).append(cid)
    dups = [ids for ids in groups.values() if len(ids) > 1]
    return [
        f"NIB duplicates remaining after the cleanup: {len(dups)} group(s)",
        *(f"same NIB: {ids}" for ids in dups),
    ]


async def backup(conn: Any, spec: Spec, path: Path) -> Counter:
    """Every row the run can touch, whole, in a new 0600 file. Returns the rows per table."""
    if any((folder / ".git").exists() for folder in path.resolve().parents):
        raise Abort("the backup holds personal data: choose a path outside any repository")
    ids = [*spec.delete_ids, *sorted(spec.keep_ids)]
    tables = {
        "companies": "id = ANY($1::int[])",  # KBLI is on these rows
        "client_company_links": "company_id = ANY($1::int[])",
        "company_documents": "company_id = ANY($1::int[])",
    }
    rows = {
        table: [
            json.loads(row["r"])
            for row in await conn.fetch(
                f"SELECT to_jsonb(t)::text AS r FROM {table} t WHERE {where} ORDER BY id", ids
            )
        ]
        for table, where in tables.items()
    }
    content = {"taken_at": datetime.now(timezone.utc).isoformat(), "rows": rows}
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise Abort(f"the backup file exists already: {path}") from None
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(content, out, ensure_ascii=False, indent=1)
        out.flush()
        os.fsync(out.fileno())
    return Counter({table: len(found) for table, found in rows.items()})


def _expect(what: str, found: int, expected: int) -> None:
    if found != expected:
        raise Abort(f"{what}: {found} row(s), expected {expected}")


def _rows(status: str) -> int:
    return int(status.rsplit(" ", 1)[1])


async def execute(conn: Any, spec: Spec, plan: Plan) -> None:
    for link_id, target in plan.links:
        done = await conn.execute(
            "UPDATE client_company_links SET company_id = $1 WHERE id = $2", target, link_id
        )
        _expect(f"relink {link_id}", _rows(done), 1)
    for source, target, expected in plan.moves:
        done = await conn.execute(
            "UPDATE company_documents SET company_id = $1 WHERE company_id = $2", target, source
        )
        _expect(f"documents {source} -> {target}", _rows(done), expected)
    for source, target, merged in plan.kbli:
        if merged["added"]:
            done = await conn.execute(
                "UPDATE companies SET kbli_code = $1, kbli_description = $2,"
                " custom_fields = $3::text::jsonb, updated_at = now() WHERE id = $4",
                merged["code"],
                merged["description"],
                json.dumps(merged["fields"]),
                target,
            )
            _expect(f"KBLI of {target}", _rows(done), 1)
        # Copied, so the row about to be deleted holds none: the guard below reads it again.
        await conn.execute(
            "UPDATE companies SET kbli_code = NULL, kbli_description = NULL,"
            " custom_fields = (COALESCE(custom_fields::jsonb, '{}'::jsonb) - 'kbli_codes')"
            " WHERE id = $1 AND (custom_fields IS NULL"
            " OR jsonb_typeof(custom_fields::jsonb) = 'object')",
            source,
        )
    # The guards again, this time on what is really there.
    blocking, _ = await references(conn, list(spec.delete_ids))
    if blocking:
        raise Abort(f"rows still reference a company to delete: {sorted(blocking)}")
    companies = await _companies(conn)
    held = [cid for cid in spec.delete_ids if company_kbli(companies[cid]) != []]
    if held:
        raise Abort(f"companies to delete still hold KBLI: {held}")
    done = await conn.execute(
        "DELETE FROM companies WHERE id = ANY($1::int[])", list(spec.delete_ids)
    )
    _expect("delete", _rows(done), spec.expected_deletes)


async def dry_run(conn: Any, spec: Spec = SPEC) -> Plan:
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        return await build_plan(conn, spec)


async def apply(conn: Any, spec: Spec, plan_sha256: str, backup_path: Path) -> Plan:
    async with conn.transaction():
        await conn.execute(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'")
        # Nobody links, files a document or edits one of these companies while this runs.
        await conn.execute(
            "LOCK TABLE client_company_links, company_documents IN SHARE ROW EXCLUSIVE MODE"
        )
        await conn.execute(
            "SELECT 1 FROM companies WHERE id = ANY($1::int[]) ORDER BY id FOR UPDATE",
            [*spec.delete_ids, *sorted(spec.keep_ids)],
        )
        plan = await build_plan(conn, spec)
        if plan.nothing_to_do:
            return plan
        if plan.problems:
            raise Abort("; ".join(plan.problems))
        if plan.sha256() != plan_sha256:
            raise Abort("the plan is not the one that was reviewed: run the dry-run again")
        saved = await backup(conn, spec, backup_path)
        plan.notes.append(f"backup: {dict(saved)} rows in {backup_path}")
        await execute(conn, spec, plan)
        return plan


def report(plan: Plan) -> str:
    if plan.nothing_to_do:
        return "Nothing to do: none of the companies to delete exists any more."
    lines = [
        f"{title}:\n" + "\n".join(f"  {item}" for item in items)
        for title, items in (
            ("Changes", plan.changes),
            ("Notes", plan.notes),
            ("Warnings", plan.warnings),
            ("GUARDS FAILED, nothing can be applied", plan.problems),
        )
        if items
    ]
    return "\n".join([*lines, f"plan sha256: {plan.sha256()}"])


async def _main(args: argparse.Namespace) -> int:
    import asyncpg

    conn = await asyncpg.connect(os.environ["DATABASE_URL"])
    try:
        if not args.apply:
            plan = await dry_run(conn)
            print("DRY-RUN: nothing is written.\n" + report(plan))
            return 1 if plan.problems else 0
        try:
            plan = await apply(conn, SPEC, args.plan_sha256, args.backup)
        except Abort as reason:
            print(f"ABORTED, nothing was written: {reason}")
            return 1
        print(report(plan) + ("" if plan.nothing_to_do else "\nAPPLIED."))
        return 0
    finally:
        await conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="the default: write nothing")
    mode.add_argument("--apply", action="store_true", help="write (needs the two options below)")
    parser.add_argument("--plan-sha256", help="the hash printed by the dry-run that was reviewed")
    parser.add_argument("--backup", type=Path, help="new JSON file, outside the repository")
    args = parser.parse_args(argv)
    if args.apply and not (args.plan_sha256 and args.backup):
        parser.error("--apply needs --plan-sha256 and --backup")
    return asyncio.run(_main(args))


if __name__ == "__main__":
    raise SystemExit(main())

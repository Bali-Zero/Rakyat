"""scripts/company_dedup_cleanup.py on a REAL Postgres: the dry-run writes nothing, every guard
aborts the whole run, and the apply moves everything before it deletes.

A small spec with the same shape as the real one; the real one is checked as data. Skipped unless
``TEST_DATABASE_URL`` is set. Synthetic values only.
"""

from __future__ import annotations

import json
import os
import stat
import uuid
from dataclasses import replace
from pathlib import Path

try:
    import asyncpg
except ImportError:  # pragma: no cover
    asyncpg = None  # type: ignore[assignment]

import pytest

from scripts.company_dedup_cleanup import (
    SPEC,
    WAVE_2_IDS,
    Abort,
    Spec,
    apply,
    check_spec,
    company_kbli,
    dry_run,
    main,
    report,
)

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

needs_pg = pytest.mark.skipif(
    asyncpg is None or not TEST_DATABASE_URL,
    reason="TEST_DATABASE_URL not set or asyncpg missing",
)

# 11 -> 1 (client, documents), 12 -> 2 (KBLI), 13 is an empty duplicate of 2.
SMALL = Spec(
    relinks={501: 1},
    doc_moves=((11, 1, 2),),
    kbli_copies=((12, 2),),
    delete_ids=(11, 12, 13),
    keep_ids=frozenset({1, 2}),
    expected_deletes=3,
)

_SCHEMA = """
CREATE TABLE companies (
    id INTEGER PRIMARY KEY, company_name VARCHAR(255) NOT NULL, nib VARCHAR(50) UNIQUE,
    npwp_company VARCHAR(50) UNIQUE, kbli_code VARCHAR(20), kbli_description TEXT,
    custom_fields JSONB DEFAULT '{}'::jsonb, google_drive_folder_id VARCHAR(100),
    updated_at TIMESTAMPTZ
);
CREATE TABLE client_company_links (
    id SERIAL PRIMARY KEY, client_id INTEGER NOT NULL,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role VARCHAR(50), is_primary BOOLEAN DEFAULT FALSE, UNIQUE (client_id, company_id)
);
CREATE TABLE company_documents (
    id SERIAL PRIMARY KEY, company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    document_type VARCHAR(100) NOT NULL
);
CREATE TABLE practices (
    id SERIAL PRIMARY KEY,
    invoice_company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL
);
CREATE TABLE lkpm_reports (id SERIAL PRIMARY KEY, company_id INTEGER);
CREATE TABLE tax_records (id SERIAL PRIMARY KEY, entity_type VARCHAR(20), entity_id INTEGER);
CREATE TABLE crm_audit_log (id SERIAL PRIMARY KEY, entity_type VARCHAR(50), entity_id INTEGER);
CREATE TABLE company_profiles (id INTEGER PRIMARY KEY);
CREATE TABLE client_companies (
    id SERIAL PRIMARY KEY, company_id INTEGER REFERENCES company_profiles(id)
);
INSERT INTO companies (id, company_name, nib, kbli_code, kbli_description, custom_fields) VALUES
    (1, 'PT Synthetic Satu', '0000000000001', NULL, NULL, '{}'),
    (2, 'PT Synthetic Dua', '0000000000002', '62019', 'kept', '{"note": "kept"}'),
    (9, 'PT Synthetic Lain', NULL, NULL, NULL, '{}'),
    (11, 'PT. SYNTHETIC SATU', NULL, NULL, NULL, '{}'),
    (12, 'synthetic dua', NULL, '62019', 'source', '{"kbli_codes": ["62019", "70209"]}'),
    (13, 'P.T. Synthetic  Dua', NULL, NULL, NULL, NULL);
INSERT INTO client_company_links (client_id, company_id, role, is_primary) VALUES
    (501, 11, 'Commissioner', TRUE), (777, 1, 'Director', FALSE);
INSERT INTO company_documents (company_id, document_type) VALUES
    (11, 'nib'), (11, 'npwp'), (1, 'akta');
INSERT INTO crm_audit_log (entity_type, entity_id) VALUES ('company', 11);
INSERT INTO company_profiles VALUES (11);
INSERT INTO client_companies (company_id) VALUES (11);
"""

_TABLES = ("companies", "client_company_links", "company_documents", "practices", "lkpm_reports")


@pytest.fixture
async def conn():
    assert asyncpg is not None and TEST_DATABASE_URL is not None
    name = f"company_dedup_test_{uuid.uuid4().hex[:12]}"
    admin = await asyncpg.connect(TEST_DATABASE_URL)
    await admin.execute(f'CREATE DATABASE "{name}"')
    connection = None
    try:
        connection = await asyncpg.connect(f"{TEST_DATABASE_URL.rsplit('/', 1)[0]}/{name}")
        await connection.execute(_SCHEMA)
        yield connection
    finally:
        if connection is not None:
            await connection.close()
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await admin.close()


async def _dump(conn) -> dict[str, list[str]]:
    return {
        t: [r["r"] for r in await conn.fetch(f"SELECT to_jsonb(x)::text r FROM {t} x ORDER BY id")]
        for t in _TABLES
    }


def _backup(tmp_path: Path) -> Path:
    return tmp_path / "backup.json"


async def _apply(conn, tmp_path, spec=SMALL):
    plan = await dry_run(conn, spec)
    return await apply(conn, spec, plan.sha256(), _backup(tmp_path))


# ---- the real list, as data -------------------------------------------------------------------


def test_the_real_spec_passes_its_own_guards():
    assert check_spec(SPEC) == []
    assert len(set(SPEC.delete_ids)) == 29 and len(SPEC.delete_ids) == 29
    assert SPEC.expected_deletes == 29
    assert len(SPEC.keep_ids) == 11 and SPEC.relinks == {12789: 2134}
    assert SPEC.doc_moves == ()
    assert SPEC.kbli_copies == ((4052, 2641), (4162, 2372))


# Still referenced on 7 Dec 2026 (links, Drive subfolders, invoices, LKPM, KBLI): wave 2 only.
_STILL_REFERENCED = (
    *(17, 2384, 2483, 4053, 4054, 4055, 4061, 4080, 4085, 4086, 4089, 4090, 4093),
    *(4095, 4096, 4097, 4098, 4114, 4161, 4163, 4206, 4208, 4209, 4210, 4220, 4229),
)


def test_wave_1_deletes_none_of_the_companies_still_referenced():
    assert len(set(_STILL_REFERENCED)) == 26
    assert set(_STILL_REFERENCED) == WAVE_2_IDS
    assert not set(_STILL_REFERENCED) & set(SPEC.delete_ids)
    sources = {s for s, _, _ in SPEC.doc_moves} | {s for s, _ in SPEC.kbli_copies}
    assert not set(_STILL_REFERENCED) & sources


@pytest.mark.parametrize(
    "broken",
    [
        replace(SPEC, delete_ids=SPEC.delete_ids[:-1]),
        replace(SPEC, delete_ids=(*SPEC.delete_ids[:-1], SPEC.delete_ids[0])),
        replace(SPEC, delete_ids=(*SPEC.delete_ids[:-1], 1584)),
        replace(SPEC, relinks={**SPEC.relinks, 12811: 4207}),
        replace(SPEC, kbli_copies=((1, 2641),)),
    ],
    ids=["28 ids", "repeated id", "deletes a keep-target", "relinks to a deleted one", "source"],
)
def test_a_wrong_list_is_refused(broken):
    assert check_spec(broken)


@pytest.mark.parametrize("argv", [["--apply"], ["--apply", "--backup", "x.json"]])
def test_apply_needs_the_reviewed_plan_and_a_backup(argv, capsys):
    with pytest.raises(SystemExit):
        main(argv)


# ---- the dry-run ------------------------------------------------------------------------------


@needs_pg
async def test_the_dry_run_prints_every_change_and_writes_nothing(conn, tmp_path):
    before = await _dump(conn)
    plan = await dry_run(conn, SMALL)
    text = report(plan)

    assert plan.problems == []
    assert "relink client 501: 11 -> 1" in text and "'Commissioner' kept" in text
    assert "move 2 documents: 11 -> 1" in text
    assert "copy KBLI 12 -> 2: add ['70209'] to ['62019']" in text
    assert all(f"delete company {cid}" in text for cid in SMALL.delete_ids)
    assert await _dump(conn) == before
    assert list(tmp_path.iterdir()) == []
    for private in ("Synthetic", "0000000000001"):
        assert private not in text


@needs_pg
async def test_the_dry_run_cannot_write_even_if_it_tried(conn, monkeypatch):
    import scripts.company_dedup_cleanup as module

    async def writes(connection, _spec):
        await connection.execute("DELETE FROM companies WHERE id = 13")

    monkeypatch.setattr(module, "build_plan", writes)
    with pytest.raises(asyncpg.ReadOnlySQLTransactionError):
        await dry_run(conn, SMALL)
    assert await conn.fetchval("SELECT count(*) FROM companies") == 6


# ---- the apply --------------------------------------------------------------------------------


@needs_pg
async def test_the_apply_moves_everything_and_then_deletes(conn, tmp_path):
    before = await _dump(conn)
    await _apply(conn, tmp_path)

    ids = [r["id"] for r in await conn.fetch("SELECT id FROM companies ORDER BY id")]
    assert ids == [1, 2, 9]
    link = await conn.fetchrow("SELECT * FROM client_company_links WHERE client_id = 501")
    assert (link["company_id"], link["role"], link["is_primary"]) == (1, "Commissioner", True)
    assert await conn.fetchval("SELECT count(*) FROM company_documents WHERE company_id = 1") == 3
    kept = dict(await conn.fetchrow("SELECT * FROM companies WHERE id = 2"))
    assert company_kbli(kept) == ["62019", "70209"]
    assert kept["kbli_description"] == "kept"
    assert json.loads(kept["custom_fields"])["note"] == "kept"

    path = _backup(tmp_path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    saved = json.loads(path.read_text())["rows"]
    for table in ("companies", "client_company_links", "company_documents"):
        # Company 9 is not touched, so it is the only row the backup leaves out.
        original = [json.loads(r) for r in before[table]]
        assert saved[table] == [r for r in original if r["id"] != 9 or table != "companies"]


@needs_pg
async def test_a_second_run_finds_nothing_to_do(conn, tmp_path):
    await _apply(conn, tmp_path)
    after = await _dump(conn)
    plan = await dry_run(conn, SMALL)
    assert plan.nothing_to_do
    again = await apply(conn, SMALL, plan.sha256(), tmp_path / "second.json")
    assert again.nothing_to_do and not (tmp_path / "second.json").exists()
    assert await _dump(conn) == after


# ---- the guards -------------------------------------------------------------------------------

_BLOCKERS = {
    "another client on a deleted company": (
        "INSERT INTO client_company_links (client_id, company_id) VALUES (900, 13)",
        "client_company_links.company_id [FK CASCADE]",
    ),
    "a document on a deleted company": (
        "INSERT INTO company_documents (company_id, document_type) VALUES (13, 'nib')",
        "company_documents.company_id [FK CASCADE]",
    ),
    "a foreign key that would be set to null": (
        "INSERT INTO practices (invoice_company_id) VALUES (13)",
        "practices.invoice_company_id [FK SET NULL]",
    ),
    "an id with no foreign key": (
        "INSERT INTO lkpm_reports (company_id) VALUES (13)",
        "lkpm_reports.company_id [no FK]",
    ),
    "a tax record": (
        "INSERT INTO tax_records (entity_type, entity_id) VALUES ('company', 13)",
        "tax_records.entity_id [no FK]",
    ),
    "a company merged into a deleted one": (
        "UPDATE companies SET custom_fields = '{\"merged_into\": 13}' WHERE id = 9",
        "merged_into",
    ),
    "a foreign key nobody listed here": (
        "CREATE TABLE later (id int, owner int REFERENCES companies(id) ON DELETE CASCADE);"
        "INSERT INTO later VALUES (1, 13)",
        "later.owner [FK CASCADE]",
    ),
    "KBLI that is not copied": (
        "UPDATE companies SET kbli_code = '56101' WHERE id = 13",
        "KBLI ['56101'] is not copied anywhere",
    ),
    "one document more than expected": (
        "INSERT INTO company_documents (company_id, document_type) VALUES (11, 'sk')",
        "has 3 documents, expected 2",
    ),
    "one document less than expected": (
        "DELETE FROM company_documents WHERE document_type = 'npwp'",
        "has 1 documents, expected 2",
    ),
    "a client with no link to move": (
        "DELETE FROM client_company_links WHERE client_id = 501",
        "has 0 links to deleted companies",
    ),
    "a client already on the kept company": (
        "INSERT INTO client_company_links (client_id, company_id) VALUES (501, 1)",
        "already linked to 1",
    ),
    "a company already gone": ("DELETE FROM companies WHERE id = 13", "no longer exist: [13]"),
    "a missing keep-target": (
        "UPDATE companies SET id = 99 WHERE id = 2",
        "keep-targets that do not exist: [2]",
    ),
}


@needs_pg
@pytest.mark.parametrize("name", list(_BLOCKERS))
async def test_a_guard_that_fails_aborts_everything(conn, tmp_path, name):
    sql, expected = _BLOCKERS[name]
    await conn.execute(sql)
    before = await _dump(conn)

    plan = await dry_run(conn, SMALL)
    assert any(expected in problem for problem in plan.problems), plan.problems
    with pytest.raises(Abort):
        await apply(conn, SMALL, plan.sha256(), _backup(tmp_path))
    assert await _dump(conn) == before
    assert not _backup(tmp_path).exists()


@needs_pg
async def test_a_failure_half_way_rolls_back_what_was_done(conn, tmp_path):
    await conn.execute(
        "CREATE FUNCTION no() RETURNS trigger LANGUAGE plpgsql AS"
        " $$BEGIN RAISE EXCEPTION 'no'; END$$;"
        "CREATE TRIGGER no BEFORE DELETE ON companies FOR EACH ROW EXECUTE FUNCTION no()"
    )
    before = await _dump(conn)
    with pytest.raises(asyncpg.RaiseError):
        await _apply(conn, tmp_path)
    assert await _dump(conn) == before


@needs_pg
async def test_a_plan_that_changed_since_the_review_is_refused(conn, tmp_path):
    reviewed = (await dry_run(conn, SMALL)).sha256()
    await conn.execute("UPDATE client_company_links SET role = 'Director' WHERE client_id = 501")
    before = await _dump(conn)
    with pytest.raises(Abort, match="reviewed"):
        await apply(conn, SMALL, reviewed, _backup(tmp_path))
    assert await _dump(conn) == before


@needs_pg
async def test_the_backup_is_never_overwritten_or_put_in_a_repository(conn, tmp_path):
    before = await _dump(conn)
    _backup(tmp_path).write_text("earlier")
    with pytest.raises(Abort, match="exists"):
        await _apply(conn, tmp_path)
    assert _backup(tmp_path).read_text() == "earlier"
    inside = tmp_path / "clone"
    (inside / ".git").mkdir(parents=True)
    with pytest.raises(Abort, match="personal data"):
        await _apply(conn, inside)
    assert await _dump(conn) == before


@needs_pg
async def test_history_and_other_id_spaces_do_not_block(conn):
    plan = await dry_run(conn, SMALL)
    assert any("crm_audit_log" in note for note in plan.notes)
    assert not any("client_companies" in problem for problem in plan.problems)


@needs_pg
async def test_it_warns_about_what_a_reviewer_should_look_at(conn):
    await conn.execute(
        "UPDATE companies SET company_name = 'PT Unlike', nib = '0000000000013',"
        " google_drive_folder_id = 'folder' WHERE id = 13;"
        "UPDATE companies SET nib = NULL WHERE id = 1"
    )
    warnings = (await dry_run(conn, SMALL)).warnings
    assert "company 13: no remaining company has the same name" in warnings
    assert "company 13: its nib is on no remaining company" in warnings
    assert "company 13: has a Drive folder id, lost with the row" in warnings
    assert any(w.startswith("keep-target 1 has no NIB") for w in warnings)


@needs_pg
async def test_it_reports_the_nib_duplicates_that_remain(conn):
    notes = (await dry_run(conn, SMALL)).notes
    assert "NIB duplicates remaining after the cleanup: 0 group(s)" in notes
    await conn.execute("UPDATE companies SET nib = '0000 0000 00001' WHERE id = 9")
    notes = (await dry_run(conn, SMALL)).notes
    assert "NIB duplicates remaining after the cleanup: 1 group(s)" in notes
    assert "same NIB: [1, 9]" in notes


@needs_pg
async def test_kbli_becomes_the_primary_code_of_a_target_without_one(conn, tmp_path):
    await conn.execute("UPDATE companies SET kbli_code = NULL WHERE id = 2")
    await _apply(conn, tmp_path)
    row = dict(await conn.fetchrow("SELECT * FROM companies WHERE id = 2"))
    assert row["kbli_code"] == "62019"
    assert company_kbli(row) == ["62019", "70209"]


@needs_pg
async def test_kbli_that_cannot_be_read_aborts(conn):
    await conn.execute("UPDATE companies SET custom_fields = '{\"kbli_codes\": 5}' WHERE id = 12")
    assert any("cannot be read" in p for p in (await dry_run(conn, SMALL)).problems)

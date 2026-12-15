"""Migration 485: visa_ledger_owner gets SELECT, UPDATE, DELETE on garuda_voa_check_results.

purge_garuda_voa_check_results (286) is SECURITY DEFINER, owned by the ledger role since 300,
and runs SELECT ... FOR UPDATE SKIP LOCKED plus DELETE on a table the runtime role owns.
The sandbox rebuilds that split: table owned by a plain runtime role, function owned by the
ledger role, no membership. Roles are uuid-suffixed and the literal visa_ledger_owner in the
migration text is substituted, as in test_security_definer_owner_invariant.py.

    TEST_DATABASE_URL=postgresql://nuzantara@localhost:5432/nuzantara_test \\
    PYTHONPATH=. pytest backend/tests/scripts/visa_engine/test_garuda_check_results_purge_grants.py
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import uuid
from collections.abc import AsyncIterator
from datetime import date, timedelta
from typing import NamedTuple
from urllib.parse import quote, urlsplit, urlunsplit

import asyncpg
import pytest
import pytest_asyncio

from backend.db.migration_base import split_migration_sql
from backend.scripts.visa_engine import fullstack_smoke

pytestmark = pytest.mark.asyncio

_BASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test"
).rsplit("/", 1)[0]
_ADMIN_URL = _BASE_URL + "/postgres"
# The chain test_garuda_voa_retention.py applies standalone, plus 286. 300 is not applied: its
# effect (ledger-owned functions) is reproduced by the ALTER ... OWNER TO below.
_CHAIN = (250, 251, 252, 253, 254, 255, 256, 257, 261, 262, 263, 264, 265, 266, 267, 268)
_CHAIN += (276, 281, 286)
_PURGE = "public.purge_garuda_voa_check_results(integer, text)"
_TABLE = "public.garuda_voa_check_results"


def _sql(number: int, section: str, ledger_role: str = "visa_ledger_owner") -> str:
    directory = fullstack_smoke._backend_root() / "backend" / "db" / "migrations_v2"
    matches = sorted(directory.glob(f"{number}_*.sql"))
    assert len(matches) == 1, [p.name for p in matches]
    forward, rollback = split_migration_sql(matches[0].read_text(encoding="utf-8"))
    sql = forward if section == "forward" else rollback
    assert sql and sql.strip(), f"migration {number} has no {section} section"
    return sql.replace("visa_ledger_owner", ledger_role)


class _Sandbox(NamedTuple):
    owner_dsn: str
    runtime_dsn: str
    runtime_role: str
    ledger_role: str
    lowpriv_role: str


@pytest_asyncio.fixture
async def sandbox() -> AsyncIterator[_Sandbox]:
    suffix = uuid.uuid4().hex[:12]
    db_name = f"nuzantara_test_m485_{suffix}"
    ledger, runtime, lowpriv = (f"t_{n}_{suffix}" for n in ("ledger", "runtime", "lowpriv"))
    password = uuid.uuid4().hex
    admin = await asyncpg.connect(_ADMIN_URL)
    try:
        assert await admin.fetchval("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
        await admin.execute(f'CREATE DATABASE "{db_name}"')
        await admin.execute(f'CREATE ROLE "{ledger}" NOSUPERUSER NOLOGIN')
        await admin.execute(f"CREATE ROLE \"{runtime}\" NOSUPERUSER LOGIN PASSWORD '{password}'")
        await admin.execute(f'CREATE ROLE "{lowpriv}" NOSUPERUSER NOLOGIN')
        await admin.execute(f'GRANT CONNECT ON DATABASE "{db_name}" TO "{runtime}"')
    finally:
        await admin.close()
    owner_dsn = f"{_BASE_URL}/{db_name}"
    p = urlsplit(owner_dsn)
    netloc = f"{quote(runtime, safe='')}:{quote(password, safe='')}@{p.hostname}"
    netloc += f":{p.port}" if p.port else ""
    runtime_dsn = urlunsplit((p.scheme, netloc, p.path, p.query, p.fragment))
    try:
        yield _Sandbox(owner_dsn, runtime_dsn, runtime, ledger, lowpriv)
    finally:
        admin = await asyncpg.connect(_ADMIN_URL)
        try:
            await admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = $1 AND pid <> pg_backend_pid()",
                db_name,
            )
            await admin.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
            for role in (lowpriv, runtime, ledger):
                await admin.execute(f'DROP ROLE IF EXISTS "{role}"')
        finally:
            await admin.close()


async def _build_schema(sb: _Sandbox) -> None:
    """Apply the chain, then the production ownership split."""
    conn = await asyncpg.connect(sb.owner_dsn)
    try:
        for number in _CHAIN:
            async with conn.transaction():
                await conn.execute(_sql(number, "forward"))
        for table in ("garuda_voa_checks", "garuda_voa_check_results"):
            await conn.execute(f'ALTER TABLE public.{table} OWNER TO "{sb.runtime_role}"')
        for table in ("visa_decision_retention_policies", "visa_decision_retention_batches"):
            await conn.execute(f'ALTER TABLE public.{table} OWNER TO "{sb.ledger_role}"')
        for signature in (
            "public.bind_garuda_voa_check_retention_policy()",
            "public.bind_garuda_voa_check_result_retention_policy()",
            "public.set_garuda_voa_check_legal_hold("
            "varchar, boolean, text, text, text, text, timestamptz)",
            "public.purge_garuda_voa_checks(integer, text)",
            _PURGE,
        ):
            await conn.execute(f'ALTER FUNCTION {signature} OWNER TO "{sb.ledger_role}"')
        await conn.execute(
            f'GRANT USAGE ON SCHEMA public TO "{sb.runtime_role}", "{sb.lowpriv_role}"'
        )
        await conn.execute(f'GRANT EXECUTE ON FUNCTION {_PURGE} TO "{sb.runtime_role}"')
        # The split is real, or every test below passes for the wrong reason.
        assert not await conn.fetchval(
            "SELECT pg_has_role($1, $2, 'USAGE')", sb.runtime_role, sb.ledger_role
        )
        assert not await conn.fetchval(
            "SELECT rolsuper FROM pg_roles WHERE rolname = $1", sb.runtime_role
        )
    finally:
        await conn.close()


async def _run(dsn: str, sql: str, *, role: str | None = None) -> list[str]:
    """Run sql in one transaction (optionally under SET LOCAL ROLE); return its NOTICEs."""
    notices: list[str] = []
    conn = await asyncpg.connect(dsn)
    try:
        conn.add_log_listener(lambda _c, message: notices.append(str(message)))
        async with conn.transaction():
            if role:
                await conn.execute(f'SET LOCAL ROLE "{role}"')
            await conn.execute(sql)
    finally:
        await conn.close()
    return notices


async def _apply(sb: _Sandbox, section: str) -> None:
    await _run(sb.runtime_dsn, _sql(485, section, sb.ledger_role))


async def _seed(dsn: str) -> tuple[str, str]:
    """A TEST policy (1 second) and a STAGING one (90 days), one result row under each.

    Returns (expired_id, live_id) once the TEST row has expired."""
    ids = {"TEST": "m485x" + uuid.uuid4().hex[:26], "STAGING": "m485l" + uuid.uuid4().hex[:26]}
    conn = await asyncpg.connect(dsn)
    try:
        for environment, interval in (
            ("TEST", timedelta(seconds=1)),
            ("STAGING", timedelta(days=90)),
        ):
            await conn.execute(
                """
                INSERT INTO public.visa_decision_retention_policies (
                    environment, policy_scope, policy_version, retention_interval,
                    idempotency_retention_interval, legal_hold_review_interval,
                    retention_anchor, effective_period, approved_by, approval_reference
                ) VALUES ($1, 'GARUDA_CHECK', $2, $3::interval, INTERVAL '1 second',
                    INTERVAL '30 days', 'CREATED_AT', tstzrange(clock_timestamp(), NULL, '[)'),
                    'zero-test-approver', 'ZERO-M485-TEST-APPROVAL')
                """,
                environment,
                f"m485-{environment}-{uuid.uuid4().hex[:12]}",
                interval,
            )
        for environment, result_id in ids.items():
            await conn.execute(
                f"""
                INSERT INTO {_TABLE} (
                    result_id, session_secret_hash, environment, case_type, nationality,
                    entry_date, passport_expiry_date, purpose, travellers, self_pay,
                    decision, reason_codes, published_filing_deadline, price_idr,
                    price_source, retention_notice_acknowledged_at
                ) VALUES ($1, $2, $3, 'issuance', 'USA', $4, $5, 'tourism', 1, TRUE,
                    'ACCEPT', '[]'::jsonb, $6, 500000, 'm485-fixture', clock_timestamp())
                """,
                result_id,
                hashlib.sha256(b"m485-fixture").hexdigest(),
                environment,
                date(2026, 8, 1),
                date(2027, 8, 1),
                date(2026, 8, 31),
            )
    finally:
        await conn.close()
    await asyncio.sleep(1.2)
    return ids["TEST"], ids["STAGING"]


async def _privileges(sb: _Sandbox) -> dict[str, bool]:
    conn = await asyncpg.connect(sb.owner_dsn)
    try:
        return {
            privilege: await conn.fetchval(
                "SELECT has_table_privilege($1, $2, $3)", sb.ledger_role, _TABLE, privilege
            )
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
        }
    finally:
        await conn.close()


async def _purge(sb: _Sandbox) -> object:
    conn = await asyncpg.connect(sb.runtime_dsn)
    try:
        return await conn.fetchval("SELECT public.purge_garuda_voa_check_results(100, 'svc-op')")
    finally:
        await conn.close()


async def test_before_485_the_purge_fails_with_insufficient_privilege(sandbox: _Sandbox) -> None:
    await _build_schema(sandbox)
    expired_id, _ = await _seed(sandbox.owner_dsn)
    with pytest.raises(asyncpg.InsufficientPrivilegeError) as raised:
        await _purge(sandbox)
    assert raised.value.sqlstate == "42501"
    conn = await asyncpg.connect(sandbox.owner_dsn)
    try:
        count = await conn.fetchval(
            f"SELECT count(*) FROM {_TABLE} WHERE result_id = $1", expired_id
        )
        assert count == 1
    finally:
        await conn.close()


async def test_after_485_the_purge_deletes_the_expired_row_and_writes_evidence(
    sandbox: _Sandbox,
) -> None:
    await _build_schema(sandbox)
    await _apply(sandbox, "forward")
    _, live_id = await _seed(sandbox.owner_dsn)
    assert await _purge(sandbox) == 1
    conn = await asyncpg.connect(sandbox.owner_dsn)
    try:
        rows = await conn.fetch(f"SELECT result_id FROM {_TABLE}")
        assert {r["result_id"] for r in rows} == {live_id}
        batches = await conn.fetch(
            "SELECT affected_count, executor_label FROM public.visa_decision_retention_batches"
        )
        assert len(batches) == 1
        assert batches[0]["affected_count"] == 1
        assert batches[0]["executor_label"].endswith(":svc-op")
    finally:
        await conn.close()


async def test_forward_twice_grants_select_update_delete_and_no_insert_or_truncate(
    sandbox: _Sandbox,
) -> None:
    await _build_schema(sandbox)
    await _apply(sandbox, "forward")
    await _apply(sandbox, "forward")
    assert await _privileges(sandbox) == {
        "SELECT": True,
        "UPDATE": True,  # FOR UPDATE takes a row lock
        "DELETE": True,
        "INSERT": False,
        "TRUNCATE": False,
    }


async def test_rollback_revokes_the_grants_and_the_failure_returns(sandbox: _Sandbox) -> None:
    await _build_schema(sandbox)
    await _apply(sandbox, "forward")
    await _apply(sandbox, "rollback")
    assert not any((await _privileges(sandbox)).values())
    await _seed(sandbox.owner_dsn)
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await _purge(sandbox)


async def test_forward_raises_when_the_session_cannot_grant(sandbox: _Sandbox) -> None:
    await _build_schema(sandbox)
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await _run(
            sandbox.owner_dsn,
            _sql(485, "forward", sandbox.ledger_role),
            role=sandbox.lowpriv_role,
        )
    assert not any((await _privileges(sandbox)).values())


async def test_forward_raises_when_postgres_only_warns_about_the_grant(
    sandbox: _Sandbox,
) -> None:
    """A session that may read the table but not grant gets a WARNING, not an error: only the
    closing check of 485 keeps the migration from being recorded as applied."""
    await _build_schema(sandbox)
    await _run(sandbox.owner_dsn, f"GRANT SELECT ON TABLE {_TABLE} TO {sandbox.lowpriv_role}")
    with pytest.raises(asyncpg.RaiseError, match="Migration 485: .* still lacks"):
        await _run(
            sandbox.owner_dsn,
            _sql(485, "forward", sandbox.ledger_role),
            role=sandbox.lowpriv_role,
        )
    assert not any((await _privileges(sandbox)).values())


async def test_forward_skips_with_a_notice_when_the_ledger_role_is_absent() -> None:
    """The literal visa_ledger_owner is absent on this cluster, so the text runs unsubstituted."""
    admin = await asyncpg.connect(_ADMIN_URL)
    try:
        if await admin.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'visa_ledger_owner')"
        ):
            pytest.skip("this cluster really has a visa_ledger_owner role")
        db_name = f"nuzantara_test_m485_noledger_{uuid.uuid4().hex[:12]}"
        await admin.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        await admin.close()
    try:
        notices = await _run(f"{_BASE_URL}/{db_name}", _sql(485, "forward"))
        assert any("role visa_ledger_owner absent" in n for n in notices)
    finally:
        admin = await asyncpg.connect(_ADMIN_URL)
        try:
            await admin.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
        finally:
            await admin.close()


async def test_forward_and_rollback_skip_with_a_notice_when_the_table_is_absent(
    sandbox: _Sandbox,
) -> None:
    for section in ("forward", "rollback"):
        notices = await _run(sandbox.owner_dsn, _sql(485, section, sandbox.ledger_role))
        assert any("garuda_voa_check_results absent" in n for n in notices), (section, notices)

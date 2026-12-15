"""Migration 486: the retention-policy close guard must cover garuda_documents and
garuda_practice_artifacts.

Finding be-garuda-finance-53: `guard_visa_decision_retention_policy_mutation()`
(last redefined by 286) refuses to close a policy's `effective_period` earlier
than a row bound to it, but its strand check names only the five tables known
at 286. `garuda_documents` (304) and `garuda_practice_artifacts` (313) are bound
to a policy by `retention_policy_id` and were never added, so closing a
GARUDA_DOCUMENT policy before a bound row's `created_at` succeeds and strands
the row. 486 is the 286 body plus one EXISTS per missing table.

Behavioural proof runs against a real Postgres through the `db_tx` fixture
(rolled-back outer transaction): the migration's forward section is applied
INSIDE that transaction, so the scratch database is left byte-identical --
the function replacement, the seeded policy and every seeded row all roll
back. A strand case cannot be built inside one transaction without
backdating the policy's lower bound, because the binders pin every row's
`created_at` to `transaction_timestamp()` and the guard forbids closing
`upper <= lower`; the seeded policies below therefore open one day in the
past. They use `environment='STAGING'`, which no fixture in this repo ever
writes (verified by grep), so the backdated period can never overlap a
leftover row under the (environment, policy_scope, effective_period)
EXCLUDE constraint -- on a fresh CI clone the INSERT is a no-op question,
and a leftover open STAGING row would fail the INSERT loudly, never
silently skip it.

Run:

    TEST_DATABASE_URL=postgresql://nuzantara@localhost:54329/nuzantara_test \\
    PYTHONPATH=. pytest \\
      backend/tests/db/test_migration_486_retention_policy_close_guard_documents.py
"""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import asyncpg
import pytest

from backend.db.migration_base import split_migration_sql

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "486_retention_policy_close_guard_documents.sql"
)

_STRAND_MESSAGE = "retention policy close would strand an existing binding"

_SYNTHETIC_DIGEST = hashlib.sha256(b"%PDF-1.4 synthetic fixture, no real document").hexdigest()


def _split() -> tuple[str, str]:
    forward, rollback = split_migration_sql(MIGRATION.read_text(encoding="utf-8"))
    assert rollback is not None, "migration runner requires the ROLLBACK marker"
    return forward, rollback


# ---------------------------------------------------------------------------
# Structural guards (no database)
# ---------------------------------------------------------------------------


def test_the_migration_file_exists_and_declares_a_rollback() -> None:
    assert MIGRATION.is_file(), f"{MIGRATION} is missing"
    forward, rollback = _split()
    assert (
        "CREATE OR REPLACE FUNCTION public.guard_visa_decision_retention_policy_mutation()"
        in forward
    )
    assert "guard_visa_decision_retention_policy_mutation" in rollback


def test_the_forward_keeps_the_286_shape_and_adds_exactly_the_two_missing_tables() -> None:
    forward, _ = _split()
    for table in (
        "visa_decisions",
        "visa_evaluate_idempotency",
        "garuda_voa_checks",
        "garuda_magic_link_tokens",
        "garuda_voa_check_results",
        "garuda_documents",
        "garuda_practice_artifacts",
    ):
        assert f"FROM public.{table} AS" in forward, f"forward lost the {table} strand check"
    assert "SECURITY DEFINER" not in forward, "the guard must stay SECURITY INVOKER"
    assert "SET search_path = pg_catalog, pg_temp" in forward
    assert "visa_decision_retention_policies is append-only" in forward
    assert "retention policy update may only close one open effective_period" in forward
    assert _STRAND_MESSAGE in forward


def test_the_rollback_restores_the_286_body_and_nothing_else() -> None:
    _, rollback = _split()
    for table in (
        "visa_decisions",
        "visa_evaluate_idempotency",
        "garuda_voa_checks",
        "garuda_magic_link_tokens",
        "garuda_voa_check_results",
    ):
        assert f"FROM public.{table} AS" in rollback, f"rollback lost the {table} strand check"
    assert "garuda_documents" not in rollback
    assert "garuda_practice_artifacts" not in rollback


# ---------------------------------------------------------------------------
# Behavioural proof (real Postgres, rolled-back transaction)
# ---------------------------------------------------------------------------


async def _apply_forward(conn: asyncpg.Connection, *, times: int = 1) -> None:
    forward, _ = _split()
    for _ in range(times):
        await conn.execute(forward)


async def _seed_policy(conn: asyncpg.Connection, *, policy_scope: str) -> uuid.UUID:
    """One open STAGING policy of the given scope, lower bound one day in the
    past so a row inserted now (created_at = transaction_timestamp()) sits
    strictly inside the period and a close between lower and created_at is a
    legal close that must strand. CREATED_AT anchor: what the GARUDA_*
    binders require."""
    return await conn.fetchval(
        """
        INSERT INTO public.visa_decision_retention_policies (
            environment, policy_scope, policy_version, retention_interval,
            idempotency_retention_interval, legal_hold_review_interval,
            retention_anchor, effective_period, approved_by, approval_reference
        ) VALUES (
            'STAGING', $1, $2, INTERVAL '30 days',
            INTERVAL '1 hour', INTERVAL '30 days',
            'CREATED_AT', tstzrange(transaction_timestamp() - INTERVAL '1 day', NULL, '[)'),
            'zero-test-approver', 'ZERO-486-CLOSE-GUARD-TEST-APPROVAL'
        )
        RETURNING id
        """,
        policy_scope,
        f"m486-fixture-{uuid.uuid4().hex[:16]}",
    )


async def _close_policy_at(conn: asyncpg.Connection, policy_id: uuid.UUID, *, at: str) -> None:
    await conn.execute(
        f"""
        UPDATE public.visa_decision_retention_policies
           SET effective_period = tstzrange(lower(effective_period), {at}, '[)')
         WHERE id = $1
        """,
        policy_id,
    )


async def _insert_document(conn: asyncpg.Connection) -> None:
    await conn.execute(
        """
        INSERT INTO public.garuda_documents (
            key_sha256, canonical_payload_sha256, document_id,
            environment, processing_state
        ) VALUES ($1, $2, $3, 'STAGING', 'PROCESSING')
        """,
        hashlib.sha256(uuid.uuid4().bytes).digest(),
        hashlib.sha256(uuid.uuid4().bytes).digest(),
        uuid.uuid4().hex,
    )


async def _insert_magic_link_token(conn: asyncpg.Connection) -> None:
    await conn.execute(
        """
        INSERT INTO public.garuda_magic_link_tokens (
            token_hash, result_id, email, environment, expires_at
        ) VALUES ($1, $2, $3, 'STAGING', transaction_timestamp() + INTERVAL '1 hour')
        """,
        uuid.uuid4().hex + uuid.uuid4().hex,
        f"r486{uuid.uuid4().hex}",
        "magic-486-fixture@example.test",
    )


async def _insert_practice_artifact(conn: asyncpg.Connection) -> None:
    """A real garuda_orders -> garuda_order_journal -> garuda_practices chain,
    same shape test_migration_313_garuda_practice_artifacts.py seeds, then one
    artifact row bound by the trigger."""
    suffix = uuid.uuid4().hex[:12]
    order_id = f"order_486fx_{suffix}"
    event_id = f"evt_486fx_{suffix}"
    practice_id = f"prc_486fx_{suffix}"
    await conn.execute(
        """
        INSERT INTO garuda_orders (
            order_id, result_id_ref, case_type, applicant_full_name,
            applicant_email, applicant_phone, applicant_passport_number,
            price_idr, price_catalogue_key, state
        ) VALUES ($1, $2, 'issuance', 'Test User', 't@example.test', '+10000010',
                  'P9900001', 790000, 'B1_VOA_ISSUANCE', 'paid')
        """,
        order_id,
        f"result_486fx_{suffix}",
    )
    await conn.execute(
        """
        INSERT INTO garuda_order_journal (event_id, event_name, aggregate_type, aggregate_id, transition_id, customer_visible)
        VALUES ($1, 'payment.paid', 'order', $2, 'OP-02', true)
        """,
        event_id,
        order_id,
    )
    await conn.execute(
        """
        INSERT INTO garuda_practices (practice_id, order_id, source_paid_journal_event_id)
        VALUES ($1, $2, $3)
        """,
        practice_id,
        order_id,
        event_id,
    )
    await conn.execute(
        """
        INSERT INTO garuda_practice_artifacts
            (artifact_id, practice_id, storage_key, artifact_digest, byte_length, content_type, produced_by, environment)
        VALUES ($1, $2, $3, $4, 42, 'application/pdf', 'staff-486-fixture@example.test', 'STAGING')
        """,
        f"art_486fx_{suffix}",
        practice_id,
        f"artifacts/STAGING/{practice_id}/art_486fx_{suffix}",
        _SYNTHETIC_DIGEST,
    )


async def _assert_strand_guard_holds(conn: asyncpg.Connection, *, policy_id: uuid.UUID) -> None:
    """Closing earlier than the bound row's created_at must raise the strand
    message; closing after it must succeed. The expected-failure close runs in
    a savepoint so the outer transaction survives the raised error."""
    with pytest.raises(asyncpg.RaiseError, match=_STRAND_MESSAGE):
        async with conn.transaction():
            await _close_policy_at(
                conn, policy_id, at="transaction_timestamp() - INTERVAL '1 hour'"
            )
    assert await conn.fetchval(
        "SELECT upper(effective_period) IS NULL FROM public.visa_decision_retention_policies WHERE id = $1",
        policy_id,
    ), "the refused close must leave the policy open"
    await _close_policy_at(conn, policy_id, at="clock_timestamp()")
    assert await conn.fetchval(
        "SELECT upper(effective_period) IS NOT NULL FROM public.visa_decision_retention_policies WHERE id = $1",
        policy_id,
    ), "closing after the bound row's created_at must succeed"


async def test_closing_before_a_bound_document_created_at_strands(
    db_tx: asyncpg.Connection,
) -> None:
    await _apply_forward(db_tx)
    policy_id = await _seed_policy(db_tx, policy_scope="GARUDA_DOCUMENT")
    await _insert_document(db_tx)
    await _assert_strand_guard_holds(db_tx, policy_id=policy_id)


async def test_closing_before_a_bound_practice_artifact_created_at_strands(
    db_tx: asyncpg.Connection,
) -> None:
    await _apply_forward(db_tx)
    policy_id = await _seed_policy(db_tx, policy_scope="GARUDA_DOCUMENT")
    await _insert_practice_artifact(db_tx)
    await _assert_strand_guard_holds(db_tx, policy_id=policy_id)


async def test_the_five_older_tables_still_guard(db_tx: asyncpg.Connection) -> None:
    """One case standing for the five pre-486 tables: garuda_magic_link_tokens."""
    await _apply_forward(db_tx)
    policy_id = await _seed_policy(db_tx, policy_scope="GARUDA_MAGIC_LINK")
    await _insert_magic_link_token(db_tx)
    await _assert_strand_guard_holds(db_tx, policy_id=policy_id)


async def test_applying_the_forward_twice_is_safe(db_tx: asyncpg.Connection) -> None:
    await _apply_forward(db_tx, times=2)
    policy_id = await _seed_policy(db_tx, policy_scope="GARUDA_DOCUMENT")
    await _insert_document(db_tx)
    await _assert_strand_guard_holds(db_tx, policy_id=policy_id)


async def test_the_rollback_restores_the_286_behaviour(db_tx: asyncpg.Connection) -> None:
    """After the rollback section runs, a bound document no longer restrains
    the close (the be-garuda-finance-53 hole reopens -- proof the rollback
    body really is 286's), while a pre-486 table keeps its guard."""
    await _apply_forward(db_tx)
    _, rollback = _split()
    await db_tx.execute(rollback)

    document_policy = await _seed_policy(db_tx, policy_scope="GARUDA_DOCUMENT")
    await _insert_document(db_tx)
    await _close_policy_at(db_tx, document_policy, at="transaction_timestamp() - INTERVAL '1 hour'")
    assert await db_tx.fetchval(
        "SELECT upper(effective_period) IS NOT NULL FROM public.visa_decision_retention_policies WHERE id = $1",
        document_policy,
    ), "the 286 body strands a bound document: the early close must now succeed"

    magic_link_policy = await _seed_policy(db_tx, policy_scope="GARUDA_MAGIC_LINK")
    await _insert_magic_link_token(db_tx)
    with pytest.raises(asyncpg.RaiseError, match=_STRAND_MESSAGE):
        async with db_tx.transaction():
            await _close_policy_at(
                db_tx, magic_link_policy, at="transaction_timestamp() - INTERVAL '1 hour'"
            )

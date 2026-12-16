"""Real-database tests for the concrete L7 handoff adapters.

The point of this suite is the one thing an in-memory fake structurally cannot
check. `ports.py::CrmWriter` requires a real adapter to move idempotency INTO
the database, because `CrmHandoffService` does check-then-act across two awaits
and two concurrent deliveries can both observe `None`. A single-threaded fake
satisfies every other test in the repo while being wide open to that race, so
`test_two_concurrent_writers_racing_the_same_key_create_exactly_one_practice`
runs two genuinely concurrent writers on two connections and counts rows. If
`ON CONFLICT` were dropped from the insert, that test — and only that test —
goes red.

DSN: `INTAKE_TEST_DSN` (what CI sets), `GARUDA_L3_TEST_DSN` as a local
override, matching the sibling garuda suites. In CI a connection failure fails
rather than skips: a skip in a gate is a fail-open.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import inspect
import logging
import os
import textwrap
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

asyncpg = pytest.importorskip("asyncpg")

from backend.services.garuda_ops.adapters_pg import (
    CREATED_BY_GARUDA,
    UNPROVEN_MATCH_NOTE,
    MissingCustomerEmail,
    MissingCustomerIdentity,
    MissingCustomerName,
    PostgresCrmWriter,
    PostgresOrderSnapshotProvider,
    UnknownPracticeType,
)
from backend.services.garuda_ops.ports import OrderSnapshot

_DSN = (
    os.environ.get("GARUDA_L3_TEST_DSN")
    or os.environ.get("INTAKE_TEST_DSN")
    or "postgresql://localhost:5432/garuda_outbox_test_0826"
)

pytestmark = pytest.mark.asyncio

#: A code that is really in the `practice_types` catalogue (migration 221).
#: It used to be the string "VOA", which matches NO row — so every test wrote a
#: practice whose type could not be resolved, and the suite could not have
#: noticed that the adapter left `practice_type_id` NULL.
PRACTICE_TYPE = "visa_b1_voa"


async def _reset_suite_rows(p: asyncpg.Pool) -> None:
    """Clear everything this suite's tests can have written.

    Called both BEFORE a test (clean up after a previous run that crashed
    mid-test, or a stale pool from a prior file in this same process) and
    AFTER one (so the LAST test in this file never leaves committed rows
    behind for whatever runs next on this connection/worker).

    That second call site closes a real cross-file leak, not a hypothetical
    one: every write in this file goes through a plain `pool.acquire()`
    connection, not a transaction that rolls back at teardown, so anything
    written here is COMMITTED. Before this function was also called after
    yield, the row this suite writes with `practice_type_code = 'visa_b1_voa'`
    (see `PRACTICE_TYPE` above) survived past the last test — and on
    whichever xdist worker/shard happened to also run
    `test_migration_303_voa_price_roundtrip.py` afterwards, that test's
    `DELETE FROM practice_types WHERE code = 'visa_b1_voa'` hit
    `practices_practice_type_id_fkey` on a row this file left behind. Sharding
    is a partition over test FILES (round-robin, `scripts/ci/shard_tests.py`),
    so ANY new test file added to the corpus can shift this file onto the same
    shard/worker as 303's — this suite must not depend on which neighbours it
    happens to get.
    """
    async with p.acquire() as conn:
        await conn.execute(
            "TRUNCATE garuda_practices, garuda_order_outbox, "
            "garuda_order_journal, garuda_orders, garuda_voa_check_results "
            "CASCADE"
        )
        # Magic-link sessions this suite seeds to prove mailbox control.
        # Scoped to the suite's own address convention — other suites share
        # this table and their rows are not ours to delete.
        await conn.execute(
            "DELETE FROM garuda_account_sessions WHERE email LIKE '%@example.invalid'"
        )
        # Client-visible milestone rows the writer may have left on any
        # practice this suite wrote. 42P01-tolerant: the garuda CI schema
        # does not carry the prod timeline_events table unless a test
        # created it, and a missing table must not fail the reset.
        try:
            await conn.execute(
                "DELETE FROM timeline_events WHERE practice_id IN "
                "(SELECT id FROM practices WHERE source_idempotency_key IS NOT NULL)"
            )
        except asyncpg.UndefinedTableError:
            pass
        # Two deletes, in this order, and the SECOND is not redundant.
        # The first clears rows this suite's adapter wrote (they all carry a
        # key). The second clears rows a test wrote with a NULL key — which
        # the first cannot see — and it must run BEFORE the client delete or
        # `practices_client_id_fkey` rejects it. Found the hard way: a test
        # that inserts a NULL-key practice to demonstrate what the partial
        # index does NOT constrain left the client undeletable, and every
        # later test in the file errored in teardown rather than in its own
        # body, which points the blame at the wrong test.
        await conn.execute("DELETE FROM practices WHERE source_idempotency_key IS NOT NULL")
        await conn.execute(
            "DELETE FROM practices WHERE client_id IN "
            "(SELECT id FROM clients WHERE email LIKE '%@example.invalid')"
        )
        await conn.execute("DELETE FROM clients WHERE email LIKE '%@example.invalid'")


@pytest.fixture
async def pool():
    try:
        p = await asyncpg.create_pool(_DSN, min_size=2, max_size=6)
    except (OSError, asyncpg.PostgresError) as exc:
        if os.environ.get("CI"):
            pytest.fail(f"no reachable Postgres in CI at {_DSN}: {exc}")
        pytest.skip(f"no reachable Postgres at {_DSN}: {exc}")
    try:
        await _reset_suite_rows(p)
        yield p
        # Post-test cleanup, not just pre-test: see `_reset_suite_rows`'s
        # docstring for the cross-file FK violation this closes.
        await _reset_suite_rows(p)
    finally:
        await p.close()


# --------------------------------------------------------------------------
# seeding: the real tables, the real column names
# --------------------------------------------------------------------------


async def _seed_full_case(
    pool, *, email: str = "traveller@example.invalid", full_name: str = "SPECIMEN TRAVELLER"
) -> tuple[str, str]:
    """Create check -> order -> journal event -> practice. Returns (practice_id, event_id)."""

    result_id = f"chk_{uuid.uuid4().hex}"  # also seeds session_secret_hash (UNIQUE)
    order_id = f"ord_{uuid.uuid4().hex}"
    practice_id = f"prc_{uuid.uuid4().hex}"
    event_id = f"evt_{uuid.uuid4().hex}"

    async with pool.acquire() as conn:
        # The check-results table is fail-closed by design (D2): a trigger
        # refuses any INSERT that has no active retention policy for its scope,
        # which is why L2 could not build a check store before L1 shipped one.
        # A test fixture must therefore seed a policy rather than work around
        # the trigger — disabling it would be testing a table that does not
        # exist in production. `environment = 'test'` matches the check row.
        await conn.execute(
            """
            INSERT INTO visa_decision_retention_policies
                (environment, policy_version, retention_interval,
                 idempotency_retention_interval, legal_hold_review_interval,
                 retention_anchor, effective_period, approved_by,
                 approval_reference, policy_scope)
            SELECT 'TEST', 'test-fixture-' || gen_random_uuid(), INTERVAL '30 days',
                   -- A UNIQUE (environment, policy_scope, policy_version)
                   -- exists, and sibling suites CLOSE the periods they
                   -- seeded rather than deleting the rows. A fixed version
                   -- string therefore collides with a closed policy from an
                   -- earlier module in the same run, even though the guard
                   -- below correctly found no ACTIVE one.
                   INTERVAL '30 days', INTERVAL '7 days',
                   'CREATED_AT', tstzrange(now(), NULL, '[)'),
                   -- Starts at now(), NOT in the past: an exclusion
                   -- constraint forbids overlapping periods per
                   -- (environment, scope), and this table is full of
                   -- closed ranges left by sibling suites. `[)` includes
                   -- the lower bound, and the check row's created_at is
                   -- the same transaction clock, so it lands inside.
                   'test-fixture', 'adapters_pg test fixture', 'GARUDA_CHECK'
             WHERE NOT EXISTS (
                SELECT 1 FROM visa_decision_retention_policies
                 WHERE policy_scope = 'GARUDA_CHECK' AND environment = 'TEST'
                   -- `@> now()` is load-bearing, not defensive padding. Sibling
                   -- garuda suites seed policies and then CLOSE their effective
                   -- period, so this table routinely holds dozens of rows that
                   -- match scope+environment and satisfy the trigger for none
                   -- of them. Without this clause the guard sees "a policy
                   -- exists", skips the insert, and every check-result INSERT
                   -- then fails with "no active Zero-approved retention policy".
                   AND effective_period @> now()
             )
            """
        )
        await conn.execute(
            """
            INSERT INTO garuda_voa_check_results
                (result_id, session_secret_hash, environment, case_type, nationality,
                 entry_date, passport_expiry_date, extension_already_used, purpose,
                 travellers, self_pay, decision, reason_codes,
                 published_filing_deadline, price_idr, price_source,
                 retention_notice_acknowledged_at)
            VALUES ($1, substr(md5($1) || md5($1 || 'x'), 1, 64), 'TEST', 'issuance', 'ITA',
                    DATE '2026-09-20', DATE '2031-01-01', false, 'tourism',
                    1, true, 'ACCEPT', '[]'::jsonb,
                    DATE '2026-10-13', 790000, 'B1 Visa on Arrival (VOA)',
                    -- `created_at` is deliberately left to its default: a
                    -- trigger on this table rejects any value that is not the
                    -- transaction clock, so passing statement_timestamp()
                    -- here fails with "must use the database transaction clock".
                    transaction_timestamp())
            """,
            result_id,
        )
        await conn.execute(
            """
            INSERT INTO garuda_orders
                (order_id, result_id_ref, case_type, applicant_full_name,
                 applicant_email, applicant_phone, applicant_passport_number,
                 price_idr, price_catalogue_key, state)
            VALUES ($1, $2, 'issuance', $3, $4, '+009900000017', 'Z9345678',
                    790000, 'B1 Visa on Arrival (VOA)', 'paid')
            """,
            order_id,
            result_id,
            full_name,
            email,
        )
        await conn.execute(
            """
            INSERT INTO garuda_order_journal
                (event_id, event_name, aggregate_type, aggregate_id,
                 transition_id, customer_visible)
            VALUES ($1, 'payment.paid', 'order', $2, 'OP-02', true)
            """,
            event_id,
            order_id,
        )
        await conn.execute(
            """
            INSERT INTO garuda_practices
                (practice_id, order_id, state, source_paid_journal_event_id)
            VALUES ($1, $2, 'Received', $3)
            """,
            practice_id,
            order_id,
            event_id,
        )
    return practice_id, event_id


def _snapshot(**over) -> OrderSnapshot:
    base = {
        "order_aggregate_id": f"ord_{uuid.uuid4().hex}",
        "customer_email": "traveller@example.invalid",
        "customer_full_name": "SPECIMEN TRAVELLER",
        "case_type": "issuance",
        "purpose": "tourism",
        "nationality": "ITA",
        "entry_date": date(2026, 9, 20),
        "price_idr": 790000,
        "submit_by_date": None,
    }
    base.update(over)
    return OrderSnapshot(**base)


# --------------------------------------------------------------------------
# the snapshot provider
# --------------------------------------------------------------------------


async def test_the_provider_walks_practice_to_order_to_check(pool):
    practice_id, _ = await _seed_full_case(pool)

    snap = await PostgresOrderSnapshotProvider(pool).get(practice_id)

    assert snap is not None
    assert snap.customer_email == "traveller@example.invalid"
    assert snap.customer_full_name == "SPECIMEN TRAVELLER"
    assert snap.case_type == "issuance"
    assert snap.price_idr == 790000
    # These three live on the CHECK row, not the order — the middle hop of the
    # join is what supplies them, so this pins that the join is real.
    assert snap.purpose == "tourism"
    assert snap.nationality == "ITA"
    assert snap.entry_date == date(2026, 9, 20)


async def test_the_provider_returns_none_for_an_unknown_practice(pool):
    assert await PostgresOrderSnapshotProvider(pool).get("prc_does_not_exist_0000") is None


async def test_the_provider_refuses_to_invent_fields_when_the_check_is_gone(pool):
    """`result_id_ref` is a soft cross-lane reference: the check CAN disappear.

    Retention deletion is the expected cause. The adapter must return None
    rather than a snapshot with guessed purpose/nationality/entry_date — this
    test goes red if someone "helpfully" defaults those.
    """

    practice_id, _ = await _seed_full_case(pool)
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM garuda_voa_check_results")

    assert await PostgresOrderSnapshotProvider(pool).get(practice_id) is None


# (The old test_submit_by_date_is_none_and_not_the_published_deadline was
# retired 2026-11-11: submit_by is now recomputed from the engine
# calendar — see test_the_provider_recomputes_submit_by_from_the_engine_calendar,
# which keeps the not-the-published-deadline pin.)


# --------------------------------------------------------------------------
# the CRM writer
# --------------------------------------------------------------------------


async def test_a_write_creates_one_client_and_one_practice(pool):
    writer = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"

    practice_id = await writer.create_client_and_practice(
        _snapshot(), source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
    )

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT client_id, practice_type_code, quoted_price, currency, "
            "source_idempotency_key FROM practices WHERE id = $1",
            practice_id,
        )
        assert row["source_idempotency_key"] == key
        assert row["practice_type_code"] == PRACTICE_TYPE
        assert int(row["quoted_price"]) == 790000
        assert row["currency"] == "IDR"
        client_email = await conn.fetchval(
            "SELECT email FROM clients WHERE id = $1", row["client_id"]
        )
        assert client_email == "traveller@example.invalid"

    assert await writer.find_practice_by_source_idempotency_key(key) == practice_id


async def test_the_practice_title_carries_no_applicant_identity(pool):
    """SYMBIOSIS Law 2: the CRM title must not transcribe the traveller."""

    writer = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"
    practice_id = await writer.create_client_and_practice(
        _snapshot(customer_full_name="Jane Q Specimen"),
        source_idempotency_key=key,
        practice_type_code=PRACTICE_TYPE,
    )
    async with pool.acquire() as conn:
        title = await conn.fetchval("SELECT title FROM practices WHERE id = $1", practice_id)
    assert "Specimen" not in title
    assert "Jane" not in title


async def test_a_sequential_retry_returns_the_same_practice(pool):
    writer = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"

    first = await writer.create_client_and_practice(
        _snapshot(), source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
    )
    second = await writer.create_client_and_practice(
        _snapshot(), source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
    )

    assert first == second
    async with pool.acquire() as conn:
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practices WHERE source_idempotency_key = $1", key
            )
            == 1
        )


async def test_two_concurrent_writers_racing_the_same_key_create_exactly_one_practice(
    pool,
):
    """THE test this whole module exists for.

    `CrmHandoffService` does check-then-act across two awaits, so two
    deliveries of the same payment event can both see "no practice yet". The
    port's docstring demands the database settle it. Both writers run on their
    own pooled connections, started together — remove the `ON CONFLICT` from
    `create_client_and_practice` and this produces two practices for one
    payment while every sequential test above stays green.
    """

    writer_a = PostgresCrmWriter(pool)
    writer_b = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"

    a, b = await asyncio.gather(
        writer_a.create_client_and_practice(
            _snapshot(), source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
        ),
        writer_b.create_client_and_practice(
            _snapshot(), source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
        ),
    )

    assert a == b, "both deliveries must resolve to the SAME practice"
    async with pool.acquire() as conn:
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practices WHERE source_idempotency_key = $1", key
            )
            == 1
        ), "one payment must never produce two CRM practices"


async def test_two_concurrent_orders_from_one_customer_create_one_client(pool):
    """The same race, one level down: the client row must not double either."""

    writer = PostgresCrmWriter(pool)
    email = "repeat.customer@example.invalid"

    await asyncio.gather(
        writer.create_client_and_practice(
            _snapshot(customer_email=email),
            source_idempotency_key=f"evt_{uuid.uuid4().hex}",
            practice_type_code=PRACTICE_TYPE,
        ),
        writer.create_client_and_practice(
            _snapshot(customer_email=email),
            source_idempotency_key=f"evt_{uuid.uuid4().hex}",
            practice_type_code=PRACTICE_TYPE,
        ),
    )

    async with pool.acquire() as conn:
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM clients WHERE LOWER(BTRIM(email)) = $1", email
            )
            == 1
        )


async def test_email_case_and_whitespace_resolve_to_the_same_client(pool):
    """Matches `uq_clients_email_lower_not_blank` (migration 166) exactly.

    A lookup on bare `LOWER(email)` would miss a stored address with trailing
    whitespace and create a duplicate client — the mismatch this normalization
    exists to close.
    """

    writer = PostgresCrmWriter(pool)
    await writer.create_client_and_practice(
        _snapshot(customer_email="  Mixed.Case@Example.invalid "),
        source_idempotency_key=f"evt_{uuid.uuid4().hex}",
        practice_type_code=PRACTICE_TYPE,
    )
    await writer.create_client_and_practice(
        _snapshot(customer_email="mixed.case@example.invalid"),
        source_idempotency_key=f"evt_{uuid.uuid4().hex}",
        practice_type_code=PRACTICE_TYPE,
    )

    async with pool.acquire() as conn:
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM clients WHERE LOWER(BTRIM(email)) = $1",
                "mixed.case@example.invalid",
            )
            == 1
        )


async def test_a_nameless_snapshot_is_refused_and_writes_nothing(pool):
    """`clients.full_name` is NOT NULL; a placeholder would look like data."""

    writer = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"

    with pytest.raises(MissingCustomerName):
        await writer.create_client_and_practice(
            _snapshot(customer_full_name=None),
            source_idempotency_key=key,
            practice_type_code=PRACTICE_TYPE,
        )

    async with pool.acquire() as conn:
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practices WHERE source_idempotency_key = $1", key
            )
            == 0
        )


async def test_a_blank_name_is_refused_too(pool):
    with pytest.raises(MissingCustomerName):
        await PostgresCrmWriter(pool).create_client_and_practice(
            _snapshot(customer_full_name="   "),
            source_idempotency_key=f"evt_{uuid.uuid4().hex}",
            practice_type_code=PRACTICE_TYPE,
        )


async def test_a_missing_email_raises_its_OWN_exception_not_the_name_one(pool):
    """The exception must name the field that is actually absent.

    Both refusals used to raise `MissingCustomerName`, including the one for a
    missing EMAIL — so a caller or an alert branching on the class could not
    tell the two apart without parsing the message string, and the class name
    was false at half its raise sites. The assertion that carries the weight is
    the NEGATIVE one: raising the base class alone would satisfy `pytest.raises`
    on a subclass check, but not `not isinstance(..., MissingCustomerName)`.
    """

    key = f"evt_{uuid.uuid4().hex}"

    with pytest.raises(MissingCustomerEmail) as caught:
        await PostgresCrmWriter(pool).create_client_and_practice(
            _snapshot(customer_full_name="SPECIMEN TRAVELLER", customer_email="   "),
            source_idempotency_key=key,
            practice_type_code=PRACTICE_TYPE,
        )

    assert not isinstance(caught.value, MissingCustomerName), (
        "a missing email must not be reported as a missing name"
    )
    assert isinstance(caught.value, MissingCustomerIdentity), (
        "both refusals must stay catchable as one 'snapshot not identifiable' class"
    )

    async with pool.acquire() as conn:
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practices WHERE source_idempotency_key = $1", key
            )
            == 0
        ), "a refused snapshot must leave no half-written practice"
        # The CLIENT assertion is the one that carries weight here, and it was
        # missing: unlike the name and key guards, the email guard raises INSIDE
        # the open transaction, so this is the only refusal path where a client
        # row could survive a rollback that did not happen.
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM clients WHERE email LIKE $1",
                "%@example.invalid",
            )
            == 0
        ), "a refusal inside the transaction must roll the client back too"


@pytest.mark.parametrize("bad_key", ["", "   "])
async def test_an_empty_idempotency_key_is_refused_before_it_can_duplicate(pool, bad_key):
    """A blank key defeats the whole point of the adapter, silently.

    A falsy key fails in TWO directions, and the guard refuses both. NULL is
    outside the partial index (`WHERE source_idempotency_key IS NOT NULL`), so
    it arbitrates against nothing and one payment retried three times becomes
    three CRM practices. A blank STRING is INSIDE that index, so it does
    arbitrate — and every blank-key order in the system collapses onto one
    shared practice, which is silent and lossy. The `str` annotation catches
    neither: it is a hint, not a check.
    """

    with pytest.raises(ValueError, match="source_idempotency_key"):
        await PostgresCrmWriter(pool).create_client_and_practice(
            _snapshot(),
            source_idempotency_key=bad_key,
            practice_type_code=PRACTICE_TYPE,
        )


async def test_only_a_NULL_key_escapes_the_index_a_blank_STRING_collides(pool):
    """What a falsy key actually does — measured, because the first version of
    this test asserted the opposite and was wrong.

    The guard's original rationale said a blank key "inserts every single time"
    and duplicates. False for a blank STRING: `''` satisfies `IS NOT NULL`, so
    it is INSIDE the partial index and IS arbitrated — two blank-string keys
    collapse onto ONE practice. Only NULL escapes the index and duplicates.

    So the hazard has two faces and the guard is right for both: NULL
    duplicates (one payment, many practices), a blank string COLLIDES (many
    different payments, one shared practice, which is worse because it is
    silent and lossy). This test pins both directions, in raw SQL, because the
    adapter now refuses to produce either.
    """

    async with pool.acquire() as conn:
        client_id = await conn.fetchval(
            "INSERT INTO clients (full_name, email) VALUES ($1, $2) RETURNING id",
            "SPECIMEN TRAVELLER",
            f"blank-key-{uuid.uuid4().hex}@example.invalid",
        )
        type_id = await conn.fetchval(
            "SELECT id FROM practice_types WHERE code = $1", PRACTICE_TYPE
        )
        insert = """
            INSERT INTO practices
                (client_id, practice_type_id, practice_type_code, title,
                 quoted_price, currency, source_idempotency_key)
            VALUES ($1, $2, $3, 'falsy key probe', 1, 'IDR', $4)
            ON CONFLICT (source_idempotency_key)
                WHERE source_idempotency_key IS NOT NULL
                DO NOTHING
        """

        for _ in range(2):
            await conn.execute(insert, client_id, type_id, PRACTICE_TYPE, None)
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practices "
                "WHERE client_id = $1 AND source_idempotency_key IS NULL",
                client_id,
            )
            == 2
        ), "NULL is outside the partial index, so it DUPLICATES"

        for _ in range(2):
            await conn.execute(insert, client_id, type_id, PRACTICE_TYPE, "")
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practices "
                "WHERE client_id = $1 AND source_idempotency_key = ''",
                client_id,
            )
            == 1
        ), "a blank STRING is inside the index, so it COLLIDES onto one row"


async def test_find_returns_none_for_an_unknown_key(pool):
    assert (
        await PostgresCrmWriter(pool).find_practice_by_source_idempotency_key("evt_never_written")
        is None
    )


async def test_pre_existing_human_created_practices_are_untouched_by_the_index(pool):
    """The partial unique index must not constrain the CRM's own rows.

    Every practice created by a human has a NULL key. Two of them must coexist
    — a non-partial unique index over a NOT NULL column would forbid this, and
    the migration's whole nullable/partial design exists for it.
    """

    async with pool.acquire() as conn:
        client_id = await conn.fetchval(
            "INSERT INTO clients (full_name, email) VALUES "
            "('HUMAN ENTERED', 'human@example.invalid') RETURNING id"
        )
        # `practice_type_id` is supplied because a real human-created practice
        # has one: `crm/models.py` declares the column NOT NULL and every live
        # writer passes it. Omitting it here worked only because
        # `scripts/ci_bootstrap_schema.py` drops that constraint for CI — this
        # test was the SECOND place in the file resting on a constraint CI
        # removes, and it failed the moment the constraint was restored.
        type_id = await conn.fetchval(
            "SELECT id FROM practice_types WHERE code = $1", PRACTICE_TYPE
        )
        first = await conn.fetchval(
            "INSERT INTO practices (client_id, practice_type_id, title) "
            "VALUES ($1, $2, 'manual A') RETURNING id",
            client_id,
            type_id,
        )
        second = await conn.fetchval(
            "INSERT INTO practices (client_id, practice_type_id, title) "
            "VALUES ($1, $2, 'manual B') RETURNING id",
            client_id,
            type_id,
        )
        assert first != second
        await conn.execute("DELETE FROM practices WHERE id = ANY($1::int[])", [first, second])


# --------------------------------------------------------------------------
# the practice must be VISIBLE, not merely present
# --------------------------------------------------------------------------


async def test_the_practice_carries_a_resolved_practice_type_id(pool):
    """A NULL `practice_type_id` makes the row invisible, not merely incomplete.

    The CRM joins `practice_types` on `p.practice_type_id = pt.id` with an INNER
    join in its list, analytics, dashboard and shared-memory queries
    (crm_practices, crm_clients, crm_analytics, crm_enhanced, crm_interactions,
    crm_shared_memory). A practice with NULL there is silently dropped from all
    of them: the customer paid, the row exists, and no surface shows it.

    The first draft of this adapter wrote only `practice_type_code`. No test in
    this file could have caught it, because `scripts/ci_bootstrap_schema.py`
    runs `ALTER TABLE practices ALTER COLUMN practice_type_id DROP NOT NULL`
    while `crm/models.py` declares the column NOT NULL — so the green suite was
    resting on a constraint CI removes.
    """

    key = f"evt_{uuid.uuid4().hex}"
    practice_id = await PostgresCrmWriter(pool).create_client_and_practice(
        _snapshot(), source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
    )

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT practice_type_id, practice_type_code FROM practices WHERE id = $1",
            practice_id,
        )
        assert row["practice_type_id"] is not None, (
            "a NULL practice_type_id drops this row out of every CRM inner join"
        )
        expected = await conn.fetchval(
            "SELECT id FROM practice_types WHERE code = $1", PRACTICE_TYPE
        )
        assert row["practice_type_id"] == expected
        assert row["practice_type_code"] == PRACTICE_TYPE

        # The assertion that actually proves visibility: the row survives the
        # same INNER join the CRM's own list query uses.
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practices p "
                "JOIN practice_types pt ON p.practice_type_id = pt.id "
                "WHERE p.id = $1",
                practice_id,
            )
            == 1
        ), "the practice must survive the CRM's inner join, not just exist"


async def test_an_unknown_practice_type_is_refused_and_writes_nothing(pool):
    """Refusing beats writing an invisible row.

    A code absent from the catalogue used to be accepted (the suite's own
    constant was "VOA", which matches no row in migration 221), producing a
    practice that no CRM surface could display. It now raises before any INSERT.
    """

    key = f"evt_{uuid.uuid4().hex}"

    with pytest.raises(UnknownPracticeType, match="practice_types catalogue"):
        await PostgresCrmWriter(pool).create_client_and_practice(
            _snapshot(),
            source_idempotency_key=key,
            practice_type_code="definitely_not_a_real_code",
        )

    async with pool.acquire() as conn:
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practices WHERE source_idempotency_key = $1", key
            )
            == 0
        )


async def test_the_practice_is_reachable_by_a_non_admin_team_member(pool):
    """`assigned_to` and `created_by` are RBAC columns, not metadata.

    `crm_practices.py` gates every non-admin read and write on
    `created_by = me OR assigned_to = me` (:1225, :1749, :2259, :2357, :2422,
    plus the list filter at :1834). A practice with both NULL is reachable by
    the three CRM admins and by nobody else — so the team member who has to act
    on the paid order cannot see it. That is the same invisibility as a NULL
    `practice_type_id`, one column over, and it is why this asserts the actual
    RBAC predicate rather than just `IS NOT NULL`.
    """

    writer = PostgresCrmWriter(pool)
    practice_id = await writer.create_client_and_practice(
        _snapshot(assigned_to="ari@balizero.com"),
        source_idempotency_key=f"evt_{uuid.uuid4().hex}",
        practice_type_code=PRACTICE_TYPE,
    )

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT assigned_to, created_by, inquiry_date FROM practices WHERE id = $1",
            practice_id,
        )
        assert row["assigned_to"] == "ari@balizero.com"
        assert row["created_by"] == CREATED_BY_GARUDA
        assert row["inquiry_date"] is not None

        # The predicate a non-admin actually runs.
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practices "
                "WHERE id = $1 AND (created_by = $2 OR assigned_to = $2)",
                practice_id,
                "ari@balizero.com",
            )
            == 1
        ), "the assigned team member must be able to see their own practice"


@contextlib.asynccontextmanager
async def _team(pool, members: list[tuple[str, str, bool]]):
    """Put `members` (email, role, active) in team_members, and take them out again."""
    async with pool.acquire() as conn:
        for address, role, active in members:
            await conn.execute("DELETE FROM team_members WHERE email = $1", address)
            await conn.execute(
                "INSERT INTO team_members "
                "(id, full_name, email, pin_hash, role, department, active) "
                "VALUES ($1, 'SPECIMEN MEMBER', $2, 'x', $3, 'setup', $4)",
                f"tm-{uuid.uuid4().hex[:24]}",
                address,
                role,
                active,
            )
    try:
        yield
    finally:
        async with pool.acquire() as conn:
            for address, _, _ in members:
                await conn.execute("DELETE FROM team_members WHERE email = $1", address)


async def _handoff_for_a_client_owned_by(
    pool, *, stored_owner: str, members: list[tuple[str, str, bool]]
) -> tuple[str | None, str | None]:
    """Pay an order of a returning client; give back (practice owner, client owner).

    `members` is the whole team the routing may pick from.
    """
    email = f"returning-{uuid.uuid4().hex[:8]}@example.invalid"
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO clients (full_name, email, assigned_to) "
            "VALUES ('SPECIMEN TRAVELLER', $1, $2)",
            email,
            stored_owner,
        )
    async with _team(pool, members):
        practice_id = await PostgresCrmWriter(pool).create_client_and_practice(
            _snapshot(customer_email=email, assigned_to=None),
            source_idempotency_key=f"evt_{uuid.uuid4().hex}",
            practice_type_code=PRACTICE_TYPE,
        )
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT p.assigned_to AS practice_owner, c.assigned_to AS client_owner "
            "FROM practices p JOIN clients c ON c.id = p.client_id WHERE p.id = $1",
            practice_id,
        )
    return row["practice_owner"], row["client_owner"]


@pytest.mark.parametrize(
    ("stored", "role"),
    [
        ("owner@example.invalid", "Executive Consultant"),
        (" Owner@Example.invalid ", "Executive Consultant"),
        ("owner@example.invalid", "Accounting"),
    ],
    ids=["plain", "stored-with-case-and-spaces", "active-but-not-in-the-routing-roles"],
)
async def test_an_unassigned_order_inherits_the_clients_active_owner(pool, stored, role):
    """Same fallback the canonical writer uses, so GARUDA rows are not special.

    Being active is the only condition: an active owner can open the case
    whatever their role is, so the routing has no reason to take it from them.
    """
    practice_owner, client_owner = await _handoff_for_a_client_owned_by(
        pool,
        stored_owner=stored,
        members=[
            ("owner@example.invalid", role, True),
            ("aaa-idle@example.invalid", "Executive Consultant", True),
        ],
    )
    assert practice_owner == stored
    assert client_owner == stored


@pytest.mark.parametrize("has_row", [True, False], ids=["deactivated", "no-team-row"])
async def test_an_owner_who_left_does_not_get_the_new_practice(pool, has_row):
    """A paid case must land on someone who can still log in.

    The practice goes through the routing a brand-new customer gets. The
    client row keeps its stored owner: moving a whole client is not this
    adapter's decision.
    """
    members = [("idle@example.invalid", "Executive Consultant", True)]
    if has_row:
        members.append(("left@example.invalid", "Executive Consultant", False))
    practice_owner, client_owner = await _handoff_for_a_client_owned_by(
        pool, stored_owner="left@example.invalid", members=members
    )
    assert practice_owner == "idle@example.invalid"
    assert client_owner == "left@example.invalid"


async def test_a_brand_new_customer_is_routed_to_a_team_member(pool):
    """The shape the real provider produces: assigned_to None everywhere.

    Before the cure this practice was visible to CRM admins only
    (created_by='garuda@balizero.com', assigned_to NULL). The adapter must
    route it via the department strategy and the assignee must pass the
    CRM's own non-admin predicate — plus the client-visible timeline
    milestone the canonical writer leaves.
    """
    member = "routed-member@example.invalid"
    async with pool.acquire() as conn:
        # timeline_events is a prod table (canonical writer inserts into
        # it) that the garuda test DB schema does not carry; create the
        # prod shape here so the milestone assertion tests the adapter,
        # not the fixture's completeness.
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS timeline_events (
                id SERIAL PRIMARY KEY,
                client_id INTEGER NOT NULL,
                practice_id INTEGER,
                event_type VARCHAR(100) NOT NULL,
                title VARCHAR(255) NOT NULL,
                description TEXT,
                event_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                client_visible BOOLEAN NOT NULL DEFAULT TRUE,
                color VARCHAR(50) DEFAULT 'info',
                created_by VARCHAR(255)
            )
            """
        )
        await conn.execute("DELETE FROM team_members WHERE email = $1", member)
        await conn.execute(
            # id + pin_hash are NOT NULL with no default in the CI
            # create_all shape (identity/models.py) — prod defaults
            # them, CI does not, so the seed supplies both.
            "INSERT INTO team_members (id, full_name, email, pin_hash, role, department, active) "
            "VALUES ('tm-routed-test-1111', 'ROUTED MEMBER', $1, 'x', "
            "'Executive Consultant', 'setup', true)",
            member,
        )
    try:
        writer = PostgresCrmWriter(pool)
        key = f"evt_{uuid.uuid4().hex}"
        snap = _snapshot(customer_email="brand-new@example.invalid", assigned_to=None)
        practice_id = await writer.create_client_and_practice(
            snap, source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
        )
        # Duplicate delivery, same idempotency key: same practice, and
        # the milestone must still exist EXACTLY once.
        again = await writer.create_client_and_practice(
            snap, source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
        )
        assert again == practice_id
        async with pool.acquire() as conn:
            assignee = await conn.fetchval(
                "SELECT assigned_to FROM practices WHERE id = $1", practice_id
            )
            assert assignee, "brand-new customer's practice must be routed, not orphaned"
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM team_members WHERE email = $1 AND active = true",
                    assignee,
                )
                == 1
            ), "the assignee must be a real active team member"
            assert (
                await conn.fetchval(
                    "SELECT assigned_to FROM clients WHERE email = $1",
                    "brand-new@example.invalid",
                )
                == assignee
            ), "the client must inherit the routed owner (duplicate delivery must not move it)"
            # The CRM detail predicate, verbatim from crm_practices.py
            # (client lead OR practice creator OR practice assignee):
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM practices p "
                    "JOIN clients c ON p.client_id = c.id "
                    "WHERE p.id = $1 AND (c.assigned_to = $2 OR p.created_by = $2 "
                    "OR LOWER(p.assigned_to) = $2)",
                    practice_id,
                    assignee,
                )
                == 1
            ), "the routed member must pass the detail RBAC predicate"
            # The stats/list RBAC filter, verbatim: assigned_to = user.
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM practices WHERE id = $1 AND assigned_to = $2",
                    practice_id,
                    assignee,
                )
                == 1
            ), "the routed member must pass the list RBAC filter"
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM practices p "
                    "JOIN clients c ON p.client_id = c.id "
                    "WHERE p.id = $1 AND (c.assigned_to = $2 OR p.created_by = $2 "
                    "OR LOWER(p.assigned_to) = $2)",
                    practice_id,
                    "unrelated@example.invalid",
                )
                == 0
            ), "guilt: an unrelated member must NOT see the practice"
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM timeline_events "
                    "WHERE practice_id = $1 AND client_visible = true",
                    practice_id,
                )
                == 1
            ), "exactly one client-visible milestone, even after a duplicate delivery"
    finally:
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM team_members WHERE email = $1", member)


# --------------------------------------------------------------------------
# the client-visible milestone: written only for a client THIS payment
# can vouch for (created by it, or a mailbox proven by that check's
# magic link). Everything else keeps the practice and skips the step.
# --------------------------------------------------------------------------


async def _ensure_timeline_events_table(conn) -> None:
    """Same prod-shape CREATE the brand-new-customer test documents:
    timeline_events is a prod table the garuda CI schema may not carry."""
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS timeline_events (
            id SERIAL PRIMARY KEY,
            client_id INTEGER NOT NULL,
            practice_id INTEGER,
            event_type VARCHAR(100) NOT NULL,
            title VARCHAR(255) NOT NULL,
            description TEXT,
            event_date TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            client_visible BOOLEAN NOT NULL DEFAULT TRUE,
            color VARCHAR(50) DEFAULT 'info',
            created_by VARCHAR(255)
        )
        """
    )


async def _seed_account_session(conn, *, result_id: str, email: str, expired: bool = False) -> None:
    """A garuda_account_sessions row exactly as magic_link_store.exchange
    writes it: sha256-hex secret hash, address stored AS SUBMITTED (no case
    normalization, per that module), 30-day TTL. `expired=True` ages the
    whole row (minted 31 days ago, lapsed 1 day ago — the table's own
    CHECK (expires_at > created_at) forbids expiry before creation): an
    expired row must still prove mailbox control."""
    created = datetime.now(UTC) - timedelta(days=31 if expired else 0)
    await conn.execute(
        """
        INSERT INTO garuda_account_sessions
            (session_secret_hash, result_id, email, created_at, expires_at)
        VALUES ($1, $2, $3, $4, $5)
        """,
        uuid.uuid4().hex * 2,  # 64 hex chars, unique per row
        result_id,
        email,
        created,
        created + timedelta(days=30),
    )


async def _visible_milestone_count(conn, practice_id: int) -> int:
    return await conn.fetchval(
        "SELECT count(*) FROM timeline_events WHERE practice_id = $1 AND client_visible = true",
        practice_id,
    )


async def _visibility(conn, practice_id: int):
    row = await conn.fetchrow(
        "SELECT client_visible, internal_notes FROM practices WHERE id = $1", practice_id
    )
    return row["client_visible"], row["internal_notes"]


async def test_a_payment_that_creates_the_client_writes_the_milestone(pool):
    """Case (a): the client did not exist before this payment, so no proof
    is needed — the snapshot does not even carry a result_id_ref here."""

    async with pool.acquire() as conn:
        await _ensure_timeline_events_table(conn)
    writer = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"

    practice_id = await writer.create_client_and_practice(
        _snapshot(customer_email="first.time@example.invalid"),
        source_idempotency_key=key,
        practice_type_code=PRACTICE_TYPE,
    )

    async with pool.acquire() as conn:
        assert await _visible_milestone_count(conn, practice_id) == 1
        assert await _visibility(conn, practice_id) == (True, None)


async def test_an_existing_client_without_a_session_gets_no_milestone(pool, caplog):
    """The practice is attached exactly as today — same client, same owner
    inheritance — but nothing client-visible is written for it, and the one
    log line carries the practice id and no personal data."""

    async with pool.acquire() as conn:
        await _ensure_timeline_events_table(conn)
        client_id = await conn.fetchval(
            "INSERT INTO clients (full_name, email, assigned_to) "
            "VALUES ('SPECIMEN TRAVELLER', 'owned.nostep@example.invalid', "
            "'sahira@balizero.com') RETURNING id"
        )
    caplog.set_level(logging.INFO, logger="garuda.ops.adapters_pg")
    writer = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"

    async with _team(pool, [("sahira@balizero.com", "Executive Consultant", True)]):
        practice_id = await writer.create_client_and_practice(
            _snapshot(
                customer_email="owned.nostep@example.invalid",
                assigned_to=None,
                result_id_ref=f"chk_{uuid.uuid4().hex}",
            ),
            source_idempotency_key=key,
            practice_type_code=PRACTICE_TYPE,
        )

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT client_id, assigned_to FROM practices WHERE id = $1", practice_id
        )
        assert row["client_id"] == client_id, "the practice attaches to the SAME client"
        assert row["assigned_to"] == "sahira@balizero.com", "owner inheritance is unchanged"
        assert await _visible_milestone_count(conn, practice_id) == 0
        visible, note = await _visibility(conn, practice_id)
        assert visible is False, "matched by the typed e-mail only: born hidden"
        assert note == UNPROVEN_MATCH_NOTE
        assert "owned.nostep" not in note and "SPECIMEN" not in note

    skips = [r.getMessage() for r in caplog.records if "milestone skipped" in r.getMessage()]
    assert len(skips) == 1
    assert str(practice_id) in skips[0]
    assert "owned.nostep@example.invalid" not in skips[0]
    assert "SPECIMEN" not in skips[0]


@pytest.mark.parametrize(
    ("session_email", "expired"),
    [
        ("returning.customer@example.invalid", False),
        ("  Returning.Customer@Example.INVALID ", False),  # case + spaces variant
        ("returning.customer@example.invalid", True),  # expired still proves
    ],
)
async def test_an_existing_client_with_a_proven_session_gets_the_milestone(
    pool, session_email, expired
):
    """Case (b): a garuda_account_sessions row of THIS order's check whose
    address normalizes to the order's address proves the payer controlled
    the mailbox — even typed in another case or with spaces, and even after
    the session itself has expired."""

    email = "returning.customer@example.invalid"
    result_id = f"chk_{uuid.uuid4().hex}"
    async with pool.acquire() as conn:
        await _ensure_timeline_events_table(conn)
        client_id = await conn.fetchval(
            "INSERT INTO clients (full_name, email) VALUES ('SPECIMEN TRAVELLER', $1) RETURNING id",
            email,
        )
        await _seed_account_session(conn, result_id=result_id, email=session_email, expired=expired)

    writer = PostgresCrmWriter(pool)
    practice_id = await writer.create_client_and_practice(
        _snapshot(customer_email=email, result_id_ref=result_id),
        source_idempotency_key=f"evt_{uuid.uuid4().hex}",
        practice_type_code=PRACTICE_TYPE,
    )

    async with pool.acquire() as conn:
        assert (
            await conn.fetchval("SELECT client_id FROM practices WHERE id = $1", practice_id)
            == client_id
        )
        assert await _visible_milestone_count(conn, practice_id) == 1
        assert await _visibility(conn, practice_id) == (True, None)


async def test_a_session_of_another_check_or_another_email_proves_nothing(pool):
    """The proof must bind BOTH the check and the address: a session minted
    for a different result_id, and one for the right check but a different
    mailbox, each leave the timeline untouched."""

    email = "other.sessions@example.invalid"
    result_id = f"chk_{uuid.uuid4().hex}"
    async with pool.acquire() as conn:
        await _ensure_timeline_events_table(conn)
        await conn.execute(
            "INSERT INTO clients (full_name, email) VALUES ('SPECIMEN TRAVELLER', $1)",
            email,
        )
        # Same mailbox, but the session belongs to ANOTHER check.
        await _seed_account_session(conn, result_id=f"chk_{uuid.uuid4().hex}", email=email)
        # The RIGHT check, but a different mailbox.
        await _seed_account_session(
            conn, result_id=result_id, email="somebody.else@example.invalid"
        )

    writer = PostgresCrmWriter(pool)
    practice_id = await writer.create_client_and_practice(
        _snapshot(customer_email=email, result_id_ref=result_id),
        source_idempotency_key=f"evt_{uuid.uuid4().hex}",
        practice_type_code=PRACTICE_TYPE,
    )

    async with pool.acquire() as conn:
        assert await _visible_milestone_count(conn, practice_id) == 0
        assert await _visibility(conn, practice_id) == (False, UNPROVEN_MATCH_NOTE)


async def test_a_failing_proof_lookup_keeps_the_practice_and_skips_the_step(
    pool, monkeypatch, caplog
):
    """Fail CLOSED: the proof lookup raising (a missing or drifted
    garuda_account_sessions table in production) must read as 'not proven' —
    the practice is kept, the step is skipped, one warning is logged."""

    email = "lookup.fails@example.invalid"
    async with pool.acquire() as conn:
        await _ensure_timeline_events_table(conn)
        await conn.execute(
            "INSERT INTO clients (full_name, email) VALUES ('SPECIMEN TRAVELLER', $1)",
            email,
        )
    caplog.set_level(logging.WARNING, logger="garuda.ops.adapters_pg")
    fetchval = asyncpg.connection.Connection.fetchval

    async def broken_proof_lookup(self, query, *args, **kwargs):
        if "garuda_account_sessions" in query:
            raise asyncpg.UndefinedColumnError('column "result_id" does not exist')
        return await fetchval(self, query, *args, **kwargs)

    monkeypatch.setattr(asyncpg.connection.Connection, "fetchval", broken_proof_lookup)
    writer = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"
    practice_id = await writer.create_client_and_practice(
        _snapshot(customer_email=email, result_id_ref=f"chk_{uuid.uuid4().hex}"),
        source_idempotency_key=key,
        practice_type_code=PRACTICE_TYPE,
    )
    monkeypatch.undo()

    assert await writer.find_practice_by_source_idempotency_key(key) == practice_id
    async with pool.acquire() as conn:
        assert await _visible_milestone_count(conn, practice_id) == 0
        assert await _visibility(conn, practice_id) == (False, UNPROVEN_MATCH_NOTE)
    warnings = [r.getMessage() for r in caplog.records if "proof lookup" in r.getMessage()]
    assert warnings == ["mailbox proof lookup failed (UndefinedColumnError); treated as not proven"]
    assert all(email not in w and "SPECIMEN" not in w for w in warnings)


async def test_a_missing_proof_table_keeps_the_paid_practice_hidden(pool, monkeypatch):
    """A REAL 42P01 inside the order's own transaction (a statement on a table
    that does not exist, so Postgres aborts the transaction): the savepoint
    isolates it, the practice survives the COMMIT, hidden with its note. No
    shared table is touched."""

    email = "no.proof.table@example.invalid"
    async with pool.acquire() as conn:
        await _ensure_timeline_events_table(conn)
        await conn.execute(
            "INSERT INTO clients (full_name, email) VALUES ('SPECIMEN TRAVELLER', $1)",
            email,
        )

    async def lookup_on_a_missing_table(conn, snapshot):
        return await conn.fetchval("SELECT 1 FROM garuda_account_sessions_does_not_exist")

    monkeypatch.setattr(
        PostgresCrmWriter,
        "_magic_link_proves_mailbox",
        staticmethod(lookup_on_a_missing_table),
    )
    writer = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"
    practice_id = await writer.create_client_and_practice(
        _snapshot(customer_email=email, result_id_ref=f"chk_{uuid.uuid4().hex}"),
        source_idempotency_key=key,
        practice_type_code=PRACTICE_TYPE,
    )
    monkeypatch.undo()

    assert await writer.find_practice_by_source_idempotency_key(key) == practice_id
    async with pool.acquire() as conn:
        assert await _visibility(conn, practice_id) == (False, UNPROVEN_MATCH_NOTE)
        assert await _visible_milestone_count(conn, practice_id) == 0


async def test_a_duplicate_delivery_leaves_visibility_and_note_as_they_were(pool):
    """The delivery that loses the conflict changes nothing on the practice
    already there, even when its own proof would now differ."""

    email = "dup.delivery@example.invalid"
    result_id = f"chk_{uuid.uuid4().hex}"
    async with pool.acquire() as conn:
        await _ensure_timeline_events_table(conn)
        await conn.execute(
            "INSERT INTO clients (full_name, email) VALUES ('SPECIMEN TRAVELLER', $1)",
            email,
        )
    writer = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"
    snapshot = _snapshot(customer_email=email, result_id_ref=result_id)
    first = await writer.create_client_and_practice(
        snapshot, source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
    )
    async with pool.acquire() as conn:
        await _seed_account_session(conn, result_id=result_id, email=email)
    second = await writer.create_client_and_practice(
        snapshot, source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
    )

    assert second == first
    async with pool.acquire() as conn:
        assert await _visibility(conn, first) == (False, UNPROVEN_MATCH_NOTE)
        assert await _visible_milestone_count(conn, first) == 0


async def test_two_payments_for_one_new_email_write_exactly_one_milestone(pool):
    """The race from the rule: two payments for a brand-new address arrive
    together. The loser matches the winner's client (it did not CREATE it)
    and holds no magic-link proof, so only the winner's practice gets a
    client-visible step."""

    async with pool.acquire() as conn:
        await _ensure_timeline_events_table(conn)
    email = "simultaneous@example.invalid"
    writer_a = PostgresCrmWriter(pool)
    writer_b = PostgresCrmWriter(pool)

    a, b = await asyncio.gather(
        writer_a.create_client_and_practice(
            _snapshot(customer_email=email),
            source_idempotency_key=f"evt_{uuid.uuid4().hex}",
            practice_type_code=PRACTICE_TYPE,
        ),
        writer_b.create_client_and_practice(
            _snapshot(customer_email=email),
            source_idempotency_key=f"evt_{uuid.uuid4().hex}",
            practice_type_code=PRACTICE_TYPE,
        ),
    )

    assert a != b, "two payments are two practices"
    async with pool.acquire() as conn:
        total = await conn.fetchval(
            "SELECT count(*) FROM timeline_events "
            "WHERE practice_id = ANY($1::int[]) AND client_visible = true",
            [a, b],
        )
        assert total == 1, "only the payment that CREATED the client may write the step"
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM clients WHERE LOWER(BTRIM(email)) = $1", email
            )
            == 1
        )


async def test_a_replayed_payment_adds_no_second_milestone(pool):
    """Replay of the same payment (same idempotency key) on a proven
    existing client: same practice, and the timeline still holds exactly
    one row."""

    email = "replayed.proven@example.invalid"
    result_id = f"chk_{uuid.uuid4().hex}"
    async with pool.acquire() as conn:
        await _ensure_timeline_events_table(conn)
        await conn.execute(
            "INSERT INTO clients (full_name, email) VALUES ('SPECIMEN TRAVELLER', $1)",
            email,
        )
        await _seed_account_session(conn, result_id=result_id, email=email)

    writer = PostgresCrmWriter(pool)
    key = f"evt_{uuid.uuid4().hex}"
    snap = _snapshot(customer_email=email, result_id_ref=result_id)
    first = await writer.create_client_and_practice(
        snap, source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
    )
    again = await writer.create_client_and_practice(
        snap, source_idempotency_key=key, practice_type_code=PRACTICE_TYPE
    )

    assert again == first
    async with pool.acquire() as conn:
        assert await _visible_milestone_count(conn, first) == 1


async def test_the_snapshot_carries_the_orders_result_id_ref(pool):
    """The proof lookup keys on the ORDER's own result_id_ref, so the
    snapshot must carry it — the check row itself can be gone (soft
    reference) while the order's column remains."""

    practice_id, _ = await _seed_full_case(pool)
    snap = await PostgresOrderSnapshotProvider(pool).get(practice_id)
    assert snap is not None
    async with pool.acquire() as conn:
        expected = await conn.fetchval("SELECT result_id_ref FROM garuda_orders LIMIT 1")
    assert snap.result_id_ref == expected


async def test_the_provider_recomputes_submit_by_from_the_engine_calendar(pool):
    """submit_by_date = the engine's own last_open_day_before(entry_date).

    Never the published D-7 deadline: the two dates are different by
    construction and the snapshot must carry the internal commitment.
    """
    from backend.services.garuda_flow import operating_calendar

    practice_id, _ = await _seed_full_case(pool)
    snap = await PostgresOrderSnapshotProvider(pool).get(practice_id)
    assert snap is not None
    expected = operating_calendar.last_open_day_before(date(2026, 9, 20))
    assert snap.submit_by_date == expected and expected is not None
    async with pool.acquire() as conn:
        published = await conn.fetchval(
            "SELECT published_filing_deadline FROM garuda_voa_check_results "
            "WHERE entry_date = DATE '2026-09-20' LIMIT 1"
        )
    assert snap.submit_by_date != published, (
        "submit_by_date must not silently be the published deadline"
    )


def test_the_race_refusal_raises_INSIDE_the_transaction():
    """Structural, and structural ON PURPOSE — say so rather than imply more.

    `IdempotencyRaceLost` is documented-unreachable under READ COMMITTED (the
    only isolation this adapter supports), so no behavioural test in this file
    can drive it. That is exactly what let the bug live: the `if existing is
    None:` sat one indent level OUTSIDE the `async with conn.transaction()`, so
    the transaction COMMITTED — persisting the client created moments earlier —
    and only then raised. A committed customer record with no practice, on the
    one path the exception exists for.

    An indentation regression is invisible to every runtime assertion here and
    obvious to the parser, so the parser is the right instrument. What this
    does NOT prove: that the rollback itself works, or that the raise is
    correct. It proves the raise cannot happen after a commit.
    """

    src = textwrap.dedent(inspect.getsource(PostgresCrmWriter.create_client_and_practice))
    tree = ast.parse(src)

    async_withs = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncWith)]
    assert async_withs, "create_client_and_practice no longer opens a transaction block"

    def raises_race_lost(node):
        return [
            r
            for r in ast.walk(node)
            if isinstance(r, ast.Raise)
            and isinstance(r.exc, ast.Call)
            and isinstance(r.exc.func, ast.Name)
            and r.exc.func.id == "IdempotencyRaceLost"
        ]

    in_module = raises_race_lost(tree)
    assert len(in_module) == 1, f"expected exactly one raise site, found {len(in_module)}"

    inside = [r for w in async_withs for r in raises_race_lost(w)]
    assert inside, (
        "the IdempotencyRaceLost raise is OUTSIDE the transaction block — the "
        "transaction will have committed the client before it fires, leaving "
        "an orphan customer record"
    )


# --------------------------------------------------------------------------
# Zero ruling 2026-08-26: a paid VOA is born paid and in progress
# --------------------------------------------------------------------------


def _practices_insert_sql() -> str:
    """The INSERT statement text, read out of the real source.

    Structural rather than DB-backed on purpose: this property must hold on a
    machine with no Postgres, because the failure it guards is a WRONG LITERAL,
    not a schema violation, and a suite that skips is a suite that never
    objects.
    """

    src = textwrap.dedent(inspect.getsource(PostgresCrmWriter.create_client_and_practice))
    tree = ast.parse(src)
    statements = [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and "INSERT INTO practices" in node.value
    ]
    assert len(statements) == 1, f"expected exactly one practices INSERT, found {len(statements)}"
    return " ".join(statements[0].split())


def test_a_paid_garuda_practice_is_never_born_inquiry_or_unpaid() -> None:
    """RED-if-wrong. Before this ruling the adapter set neither column, so the
    row took the table defaults — `status='inquiry'` and
    `payment_status='unpaid'` — on a practice created FROM a committed
    payment.paid event. Both statements were false about a customer who had
    already paid and already uploaded documents."""

    sql = _practices_insert_sql()
    assert "'on_process'" in sql
    assert "'paid'" in sql
    assert "'inquiry'" not in sql
    assert "'unpaid'" not in sql


def test_the_status_values_written_exist_in_the_crm_vocabulary() -> None:
    """No new state is coined. Reads the router's own sets rather than
    restating them here, so a future narrowing of either vocabulary reddens
    this instead of silently permitting an invalid write."""

    from backend.app.routers.crm_practices import PAYMENT_STATUS_VALUES, STATUS_VALUES

    assert "on_process" in STATUS_VALUES
    assert "paid" in PAYMENT_STATUS_VALUES


def test_a_paid_practice_carries_an_amount_the_revenue_report_can_see() -> None:
    """The consequence the ruling implies but does not state.

    `crm_practices.py`'s revenue query ends `WHERE actual_price IS NOT NULL`,
    so a practice marked `payment_status='paid'` with a NULL actual price does
    not merely look inconsistent — it VANISHES from revenue. RED if either
    column is dropped from the insert while `'paid'` stays."""

    sql = _practices_insert_sql()
    assert "actual_price" in sql
    assert "paid_amount" in sql


async def _my_upload_client(conn, monkeypatch, practice_id, slot):
    """Drive My Process through the real route and document writer. Stub external effects only."""
    import base64
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock, Mock

    import httpx
    from fastapi import FastAPI

    from backend.app.routers import crm_enhanced_documents as storage
    from backend.app.routers import crm_practices as route

    class TransactionPool:
        @asynccontextmanager
        async def acquire(self):
            yield conn

    files = {}
    notices = AsyncMock()

    async def upload(*, folder_id, file_content, file_name, mime_type):
        if file_name == "interrupt.pdf":
            raise OSError("Synthetic interruption")
        file_id = f"test-file-{len(files)}"
        files[file_id] = file_content
        return {"id": file_id, "webViewLink": "https://storage.example.invalid/" + file_id}

    drive = AsyncMock()
    drive.ensure_client_folder.return_value = {"root_folder_id": "test-root"}
    drive.resolve_canonical_folder.return_value = "test-folder"
    drive.upload_file_to_folder.side_effect = upload
    monkeypatch.setattr(storage, "ServiceAccountDriveService", lambda: drive)
    monkeypatch.setattr(storage, "physical_root_layout", lambda *args, **kwargs: "individual")
    monkeypatch.setattr(storage, "_schedule_upload_ocr", Mock())
    monkeypatch.setattr(storage, "invalidate_cache", AsyncMock())
    monkeypatch.setattr(route, "invalidate_cache", AsyncMock())
    monkeypatch.setattr(route, "notify_consultant_of_client_upload", notices)
    app = FastAPI()
    app.include_router(route.router)
    app.dependency_overrides[route.get_database_pool] = TransactionPool
    identity = {"role": "client", "email": "other@example.invalid"}
    app.dependency_overrides[route.get_current_user] = lambda: identity

    async def submit(name, expected):
        payload = b"%PDF-1.4\n% synthetic fixture " + name.encode() + b"\n%%EOF"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as api:
            response = await api.post(
                f"/api/crm/practices/{practice_id}/upload-client-document",
                json={
                    "required_doc_id": slot["id"],
                    "file": base64.b64encode(payload).decode(),
                    "file_name": name,
                },
            )
        assert response.status_code == expected, response.text
        if expected == 200:
            doc_id = response.json()["document_id"]
            row = await conn.fetchrow(
                "SELECT file_id, uploaded_source FROM documents WHERE id=$1", doc_id
            )
            assert files[row["file_id"]] == payload
            assert row["uploaded_source"] == "client"
            return doc_id
        return None

    await submit("other.pdf", 403)
    identity["email"] = "traveller@example.invalid"
    await conn.execute("UPDATE practices SET client_visible=false WHERE id=$1", practice_id)
    await submit("hidden.pdf", 404)
    await conn.execute("UPDATE practices SET client_visible=true WHERE id=$1", practice_id)
    await submit("interrupt.pdf", 500)
    assert not files and not notices.await_count
    assert await conn.fetchval(
        "SELECT status FROM practice_required_documents WHERE id=$1", slot["id"]
    ) == "pending"
    return submit, notices


@pytest.mark.parametrize(
    "block,resume,target,action,label",
    [
        ("PR-03", "PR-09", "In_review", "upload_passport_page", "Passport identity page"),
        ("PR-05", "PR-09", "In_review", "upload_colour_portrait", "Colour portrait"),
        ("PR-05", "PR-09", "In_review", "upload_return_or_onward_ticket", "Return or onward ticket"),
        ("PR-08", "PR-10", "Submitted", "upload_current_stay_permit", "Current stay permit"),
    ],
)
async def test_kita_request_requires_proven_mailbox_and_current_verified_my_file(
    pool, block, resume, target, action, label, monkeypatch
):
    import hashlib
    from unittest.mock import AsyncMock

    from fastapi import HTTPException

    from backend.app.core.database import init_asyncpg_connection
    from backend.app.routers.portal import REQUIRED_DOCUMENTS_SQL
    from backend.services.garuda_orders import journal
    from backend.services.garuda_portal.document_bridge import document_progress
    from backend.services.garuda_portal.staff_transitions import apply_transition

    practice, event = await _seed_full_case(pool)
    crm = await PostgresCrmWriter(pool).create_client_and_practice(
        _snapshot(),
        source_idempotency_key=hashlib.sha256(event.encode()).hexdigest(),
        practice_type_code=PRACTICE_TYPE,
    )
    async with pool.acquire() as conn:
        await init_asyncpg_connection(conn)
        rollback = conn.transaction()
        await rollback.start()
        try:
            # These legacy production columns and slots are not created by the CI bootstrap.
            await conn.execute("""
                ALTER TABLE practices ADD COLUMN IF NOT EXISTS client_notification_sent boolean DEFAULT true;
                CREATE TEMP TABLE practice_required_documents (
                    id serial PRIMARY KEY, practice_id integer, document_type varchar(50),
                    document_label text, description text, is_required boolean, created_by text,
                    uploaded_by_client boolean DEFAULT false, uploaded_at timestamptz,
                    client_notes text, updated_at timestamptz, created_at timestamptz default now(), uploaded_file_id int,
                    status text DEFAULT 'pending', UNIQUE(practice_id,document_type)
                ) ON COMMIT DROP;
            """)
            await conn.execute(
                "UPDATE practices SET assigned_to='review@example.invalid' WHERE id=$1", crm
            )

            await conn.execute(
                "UPDATE garuda_practices SET assigned_to='review@example.invalid' WHERE practice_id=$1",
                practice,
            )

            async def progress(email="review@example.invalid"):
                row = await conn.fetchrow(
                    "SELECT * FROM garuda_practices WHERE practice_id=$1", practice
                )
                return await document_progress(conn, row, {"email": email})

            async def transition(tid, **fields):
                async with conn.transaction():
                    return await apply_transition(
                        conn,
                        practice_id=practice,
                        transition_id=tid,
                        fields=fields,
                        actor={"email": "review@example.invalid", "is_admin": False},
                        key_digest=uuid.uuid4().bytes * 2,
                        payload_digest=uuid.uuid4().bytes * 2,
                    )

            if block in ("PR-05", "PR-08"):
                await transition("PR-02")
            if block == "PR-08":
                await transition("PR-04", evidence_id="evidence_filing_0000000001")
            data = {
                "customer_reason_key": "garuda_voa.practice.missing_document",
                "required_action_key": f"garuda_voa.action.{action}",
                "private_staff_note": "Internal only",
            }
            with pytest.raises(HTTPException) as err:
                await transition(block, **data)
            assert err.value.status_code == 409
            assert not await conn.fetchval("SELECT count(*) FROM practice_required_documents")
            result = await conn.fetchval("SELECT result_id_ref FROM garuda_orders")
            await _seed_account_session(conn, result_id=result, email="traveller@example.invalid")
            await conn.execute("UPDATE practices SET client_visible=false WHERE id=$1", crm)
            with pytest.raises(HTTPException):
                await transition(block, **data)
            await conn.execute(
                "UPDATE practices SET client_visible=true, assigned_to='other@example.invalid' WHERE id=$1",
                crm,
            )
            with pytest.raises(HTTPException) as denied:
                await transition(block, **data)
            assert denied.value.status_code == 403
            await conn.execute(
                "UPDATE practices SET assigned_to='review@example.invalid' WHERE id=$1", crm
            )
            with monkeypatch.context() as patch:
                patch.setattr(journal, "enqueue_outbox", AsyncMock(side_effect=RuntimeError("queue")))
                with pytest.raises(RuntimeError, match="queue"):
                    await transition(block, **data)
            assert not await conn.fetchval("SELECT count(*) FROM practice_required_documents")
            assert not await conn.fetchval(
                "SELECT count(*) FROM practice_document_requests WHERE practice_id=$1", crm
            )
            assert await conn.fetchval(
                "SELECT status FROM practices WHERE id=$1", crm
            ) == "on_process"
            await transition(block, **data)
            assert await conn.fetchval(
                "SELECT count(*) FROM garuda_order_outbox WHERE job_type='practice_blocked_email'"
            ) == 1
            with pytest.raises(HTTPException):
                await transition(block, **data)
            client = await conn.fetchval("SELECT client_id FROM practices WHERE id=$1", crm)
            portal_rows = await conn.fetch(REQUIRED_DOCUMENTS_SQL, client)
            assert len(portal_rows) == 1 and portal_rows[0]["case_requested_at"]
            assert portal_rows[0]["process_status"] == "waiting_documents"
            assert "Internal only" not in str(dict(portal_rows[0]))
            assert not await conn.fetch(REQUIRED_DOCUMENTS_SQL, -1)
            await conn.execute("UPDATE practices SET client_visible=false WHERE id=$1", crm)
            assert not await conn.fetch(REQUIRED_DOCUMENTS_SQL, client)
            await conn.execute("UPDATE practices SET client_visible=true WHERE id=$1", crm)
            slot = await conn.fetchrow(
                "SELECT * FROM practice_required_documents WHERE practice_id=$1", crm
            )
            assert await progress() == {"status": "pending", "practice_id": crm}
            assert await progress("another@example.invalid") == {"status": "pending"}
            assert slot["status"] == "pending" and slot["document_label"] == label
            assert "Internal only" not in slot["description"]
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM practice_document_requests WHERE practice_id=$1", crm
                )
                == 1
            )
            active = await conn.fetchval(
                "SELECT active_block_id FROM garuda_practices WHERE practice_id=$1", practice
            )
            with pytest.raises(HTTPException):
                await transition(resume, resolved_block_id=active)
            upload, notices = await _my_upload_client(conn, monkeypatch, crm, slot)
            first_doc = await upload("ticket.pdf", 200)
            assert notices.await_count == 1
            assert (await progress())["status"] == "uploaded"
            assert (await conn.fetchrow(REQUIRED_DOCUMENTS_SQL, client))["status"] == "uploaded"
            await conn.execute("UPDATE practice_required_documents SET status='rejected'")
            assert (await progress())["status"] == "rejected"
            with pytest.raises(HTTPException):
                await transition(resume, resolved_block_id=active)
            doc = await upload("corrected.pdf", 200)
            assert doc != first_doc and notices.await_count == 2
            assert (await progress())["status"] == "uploaded"
            with pytest.raises(HTTPException):
                await transition(resume, resolved_block_id=active)
            await conn.execute("UPDATE practice_required_documents SET status='verified'")
            await conn.execute("UPDATE documents SET deleted_at=now() WHERE id=$1", doc)
            with pytest.raises(HTTPException):
                await transition(resume, resolved_block_id=active)
            await conn.execute("UPDATE documents SET deleted_at=NULL WHERE id=$1", doc)
            assert (await progress())["status"] == "verified"
            if action == "upload_passport_page":
                await upload("late-retry.pdf", 409)
                assert notices.await_count == 2
                assert (await progress())["status"] == "verified"
            if action == "upload_current_stay_permit":
                await conn.execute("UPDATE practices SET practice_type_code='other' WHERE id=$1", crm)
                assert await progress() == {"status": "unavailable"}
                await conn.execute(
                    "UPDATE practices SET practice_type_code=$2 WHERE id=$1", crm, PRACTICE_TYPE
                )
            await conn.execute(
                "UPDATE practices SET assigned_to='another@example.invalid' WHERE id=$1", crm
            )
            assert await progress() == {"status": "verified"}
            with pytest.raises(HTTPException) as reassigned:
                await transition(resume, resolved_block_id=active)
            assert reassigned.value.status_code == 403
            await conn.execute(
                "UPDATE practices SET assigned_to='  REVIEW@example.invalid  ' WHERE id=$1", crm
            )
            assert (await progress())["practice_id"] == crm
            assert (await transition(resume, resolved_block_id=active))["state"] == target
            assert await progress() is None
            assert (await conn.fetchrow(REQUIRED_DOCUMENTS_SQL, client))[
                "process_status"
            ] == "on_process"
            assert (
                await conn.fetchval("SELECT status FROM practices WHERE id=$1", crm) == "on_process"
            )
            await transition("PR-08" if target == "Submitted" else "PR-05", **data)
            assert (await progress())["status"] == "pending"
            new_block = await conn.fetchval(
                "SELECT active_block_id FROM garuda_practices WHERE practice_id=$1", practice
            )
            assert active != new_block
            with pytest.raises(HTTPException):
                await transition(resume, resolved_block_id=new_block)
            # The correct client and practice still do not make an old file current.
            await conn.execute(
                "UPDATE practice_required_documents SET uploaded_file_id=$1, status='verified' "
                "WHERE practice_id=$2 AND id<>$3",
                doc, crm, slot["id"],
            )
            assert (await progress())["status"] == "unavailable"
            with pytest.raises(HTTPException):
                await transition(resume, resolved_block_id=new_block)
        finally:
            await rollback.rollback()

async def test_document_authority_retains_the_verified_crm_role_without_promoting_garuda_access():
    from backend.app.utils.crm_utils import is_crm_admin
    from backend.services.garuda_portal.staff_auth import _staff_principal_from_role

    actor = _staff_principal_from_role("crm-review@example.invalid", "admin")
    assert actor and not actor["is_admin"]
    assert is_crm_admin(actor)

"""Real-database integration tests for GarudaOrderRepository.

Requires a real Postgres. DSN resolution (gate finding, round 3, corrected):
CI never set `GARUDA_L3_TEST_DSN` -- that name appears nowhere in
`.github/` -- so every test here was silently `pytest.skip`ping in the ONLY
run that gates the merge, on a suite that is nothing but the money paths
(amount reconciliation, double-charge, late-money remediation). A skip in a
gate is a fail-open.

Every other garuda lane reaches Postgres through `INTAKE_TEST_DSN` -- a
variable this repo already established and CI already sets (see
`.github/workflows/tests.yml`). This module now reads it the same way, so
it joins the pattern the rest of the product already uses instead of being
the one branch nobody wired. `GARUDA_L3_TEST_DSN` remains as an optional
override for a local throwaway database. In CI (`CI` env var set), a
connection failure now FAILS the test run instead of skipping it -- no
reachable database in CI is a finding, not a reason to pass.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest

asyncpg = pytest.importorskip("asyncpg")

from backend.services.garuda_flow.intake import CaseType
from backend.services.garuda_orders.errors import (
    HonouredWithoutPaidPayment,
    NoOpenLateCase,
    PaymentProviderUnavailable,
)
from backend.services.garuda_orders.idempotency import canonical_payload_sha256, scoped_key_sha256
from backend.services.garuda_orders.models import Applicant
from backend.services.garuda_orders.ports import ReviewedCheckSnapshot
from backend.services.garuda_orders.repository import GarudaOrderRepository
from backend.services.payments.midtrans import MidtransFeeConfig, MidtransPaymentProvider
from backend.services.payments.port import (
    ChargeConfirmation,
    NormalizedFailureEvent,
    NormalizedPaidEvent,
    NormalizedRefundEvent,
    RefundFailed,
)
from backend.services.payments.terminal_taxonomy import FailureOutcome, classify
from backend.tests.fixtures.prod_shaped_pool import create_prod_shaped_pool

_DSN = (
    os.environ.get("GARUDA_L3_TEST_DSN")
    or os.environ.get("INTAKE_TEST_DSN")
    or "postgresql://localhost:5432/nuzantara_test"
)


class _FakeLookup:
    def __init__(self, case_type: CaseType = CaseType.ISSUANCE) -> None:
        self._case_type = case_type

    async def get_reviewed_check(self, result_id: str) -> ReviewedCheckSnapshot | None:
        return ReviewedCheckSnapshot(
            price_idr=790_000,
            result_id=result_id, case_type=self._case_type, review_confirmed=True
        )


class _FakeProvider:
    def __init__(self) -> None:
        self.refund_calls: list[str] = []
        # OP-F08: None keeps every existing test's behaviour (reconciliation
        # always confirms unpaid). Set this to make the provider answer "yes,
        # there is a charge" for the OP-F08 late-case-from-reconciliation tests.
        self.charge_confirmation_override: ChargeConfirmation | None = None

    async def create_checkout_session(self, *, order_id, price_idr, idempotency_key):
        from backend.services.payments.port import CheckoutSession

        return CheckoutSession(
            provider_session_id=f"sess-{order_id}",
            checkout_url="https://sandbox.xendit.co/checkout/fake",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )

    def verify_signature(self, *, raw_body, headers):
        return None

    def parse_event(self, *, raw_body, headers):
        raise NotImplementedError

    async def confirm_no_successful_charge(self, *, provider_session_id: str) -> ChargeConfirmation:
        if self.charge_confirmation_override is not None:
            return self.charge_confirmation_override
        return ChargeConfirmation(confirmed_unpaid=True)

    async def refund(self, *, provider_charge_id: str, idempotency_key: str) -> str:
        self.refund_calls.append(provider_charge_id)
        # A refund with no charge id is not a refund. The real adapter posts
        # `{"invoice_id": provider_charge_id}` and the provider answers 404,
        # which `xendit.py::refund` turns into `RefundFailed`. The fake owes
        # the same refusal, or a test could assert "no wrong refund happened"
        # while the code under test quietly believed a refund succeeded.
        if not provider_charge_id:
            raise RefundFailed("no charge id to refund")
        return "refund-fake-1"


async def _ensure_garuda_order_test_policy(conn: asyncpg.Connection) -> str:
    """Install this suite's own Zero-approved GARUDA_ORDER retention policy fixture.

    SM-G01/OP-F07 (migration 284, `active_garuda_order_policy_available`) fails
    closed by construction -- migration 281 deliberately seeds NO policy row for
    ANY scope, GARUDA_ORDER included: a policy is a Zero-approved business
    decision, never a migration default (products/garuda-voa/DECISIONS.md).
    Every test in this file exercises `create_order_and_checkout`, which reads
    that gate, so the fixture -- not a migration -- installs the row this suite
    needs, exactly like `test_retention.py` / `test_garuda_voa_retention.py`
    already do for GARUDA_CHECK via `_insert_garuda_check_policy`.

    `environment='TEST'` matches the `repository` fixture below
    (`GarudaOrderRepository(..., environment="TEST")`) -- both were 'PRODUCTION'
    in an earlier draft (review finding: a row that says PRODUCTION is not
    self-evidently a test artifact from that column alone, unlike L1's own
    fixture, which already used 'TEST'). Nothing about the code under test
    requires 'PRODUCTION' specifically; the environment string is just the
    scoping key the DB function filters on.

    `policy_version` is a FRESH uuid4 per pool-fixture run, not a fixed
    string (review finding, round 2): `visa_decision_retention_policies` is
    genuinely append-only -- `guard_visa_decision_retention_policy_mutation`
    (migration 264) unconditionally raises on DELETE, and permits an UPDATE
    ONLY to close a still-open `effective_period` (verified against the
    trigger source, not assumed). A DELETE-based teardown is therefore not
    possible on this table by design, unlike a plain fixture table. The
    correspoding `_close_garuda_order_test_policy` (below) closes this run's
    row in the `pool` fixture's teardown -- the one mutation the guard
    allows -- so it stops satisfying `active_garuda_order_policy_available()`
    once the test run ends (review finding, scar W96: a fixture must not
    leave a live, usable policy in a database other test files/CI runs also
    write to) without violating the append-only invariant the table exists
    to enforce. Each run's fresh `policy_version` means a later run's INSERT
    never conflicts with an earlier run's now-closed row -- closed rows
    accumulate harmlessly as exactly the kind of policy-history audit trail
    this table is designed to keep. Bare `ON CONFLICT DO NOTHING` (no
    target) still guards the INSERT itself against a same-process retry
    racing on the same version (astronomically unlikely with a uuid4, but
    free); it does NOT swallow anything else -- CHECK/NOT NULL violations
    on this table (verified against migrations 264+281) are outside
    `ON CONFLICT`'s scope and still raise, so a genuinely different insert
    failure still fails this fixture (and every test using it) loudly.

    SELF-HEAL FIRST (round 2 finding, caught live): a fresh uuid version
    alone is not sufficient. The EXCLUDE constraint on
    `(environment, policy_scope, effective_period WITH &&)` allows at most
    ONE open-ended (upper bound NULL) policy per (environment, policy_scope)
    at a time REGARDLESS of policy_version -- that is its entire purpose
    (see `test_two_overlapping_garuda_check_policies_are_structurally_
    impossible` for the GARUDA_CHECK analog). If any earlier run's teardown
    never executed (crash, Ctrl-C, or -- reproduced live while building this
    fix -- a stale row left by an earlier, buggy version of this same
    fixture), that leftover OPEN row silently blocks this run's INSERT via
    the same bare `ON CONFLICT DO NOTHING`: the insert is skipped, no
    exception is raised, and every test in the file quietly runs against
    the STALE row's (possibly wrong) shape instead of the fresh one this
    call intended to install. So: close any dangling open GARUDA_ORDER/TEST
    row FIRST, unconditionally, using the same guard-permitted close this
    function's teardown counterpart uses -- a no-op if none exists (the
    UPDATE's WHERE matches zero rows), and otherwise self-heals the mess a
    crashed prior run left behind instead of silently reusing it.

    LOWER BOUND IS `clock_timestamp()`, NOT BACKDATED (round 2 finding,
    also caught live): L1's own `_insert_garuda_check_policy` backdates its
    lower bound by 1 day, because its sandbox is a THROWAWAY per-test
    database with no policy history to collide with. Copying that same
    backdate here reintroduced the exact overlap this self-heal exists to
    prevent: a policy just closed at `clock_timestamp()` still has a lower
    bound from up to a day earlier, so a fresh row starting "1 day ago"
    still overlaps it, and the EXCLUDE conflict (silently swallowed by
    `ON CONFLICT DO NOTHING`) recurred even with the self-heal in place --
    reproduced live, traced to this exact line. Nothing here needs a
    lookback window: the repository call this fixture serves reads
    `datetime.now(UTC)` in Python strictly AFTER this INSERT commits, and
    `clock_timestamp()` evaluated in a later statement on the same
    connection is guaranteed >= any earlier statement's close time. An
    unbackdated lower bound therefore never overlaps a prior row this same
    self-heal already closed, on this run or any before it.
    """
    await conn.execute(
        """
        UPDATE public.visa_decision_retention_policies
           SET effective_period = tstzrange(lower(effective_period), clock_timestamp(), '[)')
         WHERE environment = 'TEST' AND policy_scope = 'GARUDA_ORDER'
           AND upper(effective_period) IS NULL
        """
    )
    policy_version = f"l3-test-fixture-{uuid.uuid4().hex[:16]}"
    await conn.execute(
        """
        INSERT INTO public.visa_decision_retention_policies (
            environment, policy_scope, policy_version, retention_interval,
            idempotency_retention_interval, legal_hold_review_interval,
            retention_anchor, effective_period, approved_by, approval_reference
        ) VALUES (
            'TEST', 'GARUDA_ORDER', $1, INTERVAL '90 days',
            INTERVAL '1 hour', INTERVAL '30 days',
            'CREATED_AT', tstzrange(clock_timestamp(), NULL, '[)'),
            'zero-test-approver', 'ZERO-GARUDA-ORDER-RETENTION-TEST-APPROVAL'
        )
        ON CONFLICT DO NOTHING
        """,
        policy_version,
    )
    return policy_version


async def _close_garuda_order_test_policy(conn: asyncpg.Connection, policy_version: str) -> None:
    """Teardown counterpart to `_ensure_garuda_order_test_policy` (scar W96).

    Closes (never deletes -- see that function's docstring for why DELETE is
    structurally impossible here) exactly this run's row, scoped by its
    unique `policy_version`: never a bare scope/environment update, which
    could touch a row a different suite or a real approval also placed
    under GARUDA_ORDER. `WHERE upper(effective_period) IS NULL` makes this
    safe to call even if the row were somehow already closed -- the guard
    trigger rejects closing an already-closed row, so the predicate must
    exclude it rather than let the exception surface in teardown.
    """
    await conn.execute(
        """
        UPDATE public.visa_decision_retention_policies
           SET effective_period = tstzrange(lower(effective_period), clock_timestamp(), '[)')
         WHERE policy_scope = 'GARUDA_ORDER'
           AND policy_version = $1
           AND upper(effective_period) IS NULL
        """,
        policy_version,
    )


@pytest.fixture
async def pool():
    try:
        p = await create_prod_shaped_pool(_DSN, min_size=1, max_size=2)
    except (OSError, asyncpg.PostgresError) as exc:
        if os.environ.get("CI"):
            # A skip in a gate is a fail-open (gate finding, round 3): every
            # test in this file is a money path. If CI cannot reach the
            # Postgres it advertises via INTAKE_TEST_DSN (or a
            # GARUDA_L3_TEST_DSN override), that is a red build, never a
            # quiet skip.
            pytest.fail(
                f"CI has no reachable Postgres for INTAKE_TEST_DSN "
                f"(or GARUDA_L3_TEST_DSN override) -- {_DSN!r} unreachable: {exc}. "
                f"This is the gate for this directory's money tests; it must "
                f"never silently pass by skipping."
            )
        pytest.skip(f"no local Postgres reachable at {_DSN}: {exc}")
        raise AssertionError("unreachable: pytest.skip always raises") from exc
    async with p.acquire() as conn:
        await conn.execute(
            "TRUNCATE garuda_order_outbox, garuda_order_journal, garuda_payment_inbox, garuda_order_idempotency, garuda_orders CASCADE"
        )
        policy_version = await _ensure_garuda_order_test_policy(conn)
    yield p
    async with p.acquire() as conn:
        await _close_garuda_order_test_policy(conn, policy_version)
    await p.close()


@pytest.fixture
def repository(pool, monkeypatch):
    # Pricing freshness (G-FRESHNESS-FAIL-CLOSED) is garuda_flow's own tested
    # concern, not this lane's — the real catalogue in this checkout happens
    # to be >90 days stale as of "today", which correctly fails closed
    # (proving the guard works) but would fail every test in this file for a
    # reason unrelated to what they check. Pin a fixed, fresh price here.
    import backend.services.garuda_orders.repository as repository_module

    monkeypatch.setattr(
        repository_module.pricing,
        "price_for_case",
        lambda case_type, *, today: (790_000, "B1 Visa on Arrival (VOA)"),
    )
    return GarudaOrderRepository(
        pool, eligibility_lookup=_FakeLookup(), provider=_FakeProvider(), environment="TEST"
    )


def _applicant() -> Applicant:
    return Applicant(
        full_name="Test User", email="t@example.com", phone="+10000010", passport_number="P9900001"
    )


@pytest.mark.asyncio
async def test_create_order_happy_path_then_paid_then_duplicate_paid_is_noop(pool, repository):
    key_digest = scoped_key_sha256(
        actor="actor-1", operation="createOrderFromCheck", raw_key="idem-key-happy-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-1-0840000000", "applicant": {"e": 1}}
    )

    body, replayed = await repository.create_order_and_checkout(
        result_id="result-1-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    assert replayed is False
    assert body["order_state"] == "awaiting_payment"
    assert body["price_idr"] > 0
    order_id = body["order_id"]

    # Exact replay: no second order, cached response returned.
    body2, replayed2 = await repository.create_order_and_checkout(
        result_id="result-1-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    assert replayed2 is True
    assert body2["order_id"] == order_id
    count = await pool.fetchval("SELECT count(*) FROM garuda_orders WHERE order_id = $1", order_id)
    assert count == 1

    event = NormalizedPaidEvent(
        provider_event_id="evt-paid-1",
        provider_charge_id="charge-1",
        provider_session_id=f"sess-{order_id}",
        amount_idr=body["price_idr"],
        currency="IDR",
    )
    transition = await repository.handle_paid_event(event, canonical_payload_sha256=b"\x00" * 32)
    assert transition == "OP-02"
    state = await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
    assert state == "paid"

    # OP-09: exact duplicate webhook delivery (same provider_event_id) is a no-op.
    transition_dup = await repository.handle_paid_event(
        event, canonical_payload_sha256=b"\x00" * 32
    )
    assert transition_dup == "OP-09"
    journal_count = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal WHERE aggregate_id = $1 AND transition_id = 'OP-02'",
        order_id,
    )
    assert journal_count == 1  # not duplicated

    # OP-08: a genuinely distinct second charge on an already-paid order
    # is recorded and opens a remediation case, but state stays `paid`.
    second_charge_event = NormalizedPaidEvent(
        provider_event_id="evt-paid-2-distinct-charge",
        provider_charge_id="charge-2",
        provider_session_id=f"sess-{order_id}",
        amount_idr=body["price_idr"],
        currency="IDR",
    )
    transition_dup_charge = await repository.handle_paid_event(
        second_charge_event, canonical_payload_sha256=b"\x01" * 32
    )
    assert transition_dup_charge == "OP-08"
    state_after, late_open = await pool.fetchrow(
        "SELECT state, late_case_open FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert state_after == "paid"
    assert late_open is True


@pytest.mark.asyncio
async def test_op_f04_late_paid_after_refund_keeps_refunded_and_opens_no_practice(pool, repository):
    key_digest = scoped_key_sha256(
        actor="actor-2", operation="createOrderFromCheck", raw_key="idem-key-f04-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-2-0840000000", "applicant": {"e": 2}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-2-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]

    # awaiting_payment -> refunded is OP-05 (a valid refund arriving before paid).
    refund_event = NormalizedRefundEvent(
        provider_event_id="evt-refund-1",
        provider_refund_id="refund-1",
        provider_charge_id="charge-x",
        provider_session_id=f"sess-{order_id}",
    )
    transition = await repository.handle_refund_event(
        refund_event, canonical_payload_sha256=b"\x02" * 32
    )
    assert transition == "OP-05"
    state = await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
    assert state == "refunded"

    # A LATE valid `paid` now arrives. This must NOT flip state back to paid —
    # the trigger would reject it anyway (bite-proofed at the SQL layer), but
    # the repository must handle it gracefully as OP-F04, not crash.
    late_paid_event = NormalizedPaidEvent(
        provider_event_id="evt-late-paid-1",
        # A DIFFERENT charge than the refunded one ("charge-x"): independent
        # new money. The same charge would be the original payment (OP-09).
        provider_charge_id="charge-late-y",
        provider_session_id=f"sess-{order_id}",
        amount_idr=body["price_idr"],
        currency="IDR",
    )
    transition2 = await repository.handle_paid_event(
        late_paid_event, canonical_payload_sha256=b"\x03" * 32
    )
    assert transition2 == "OP-F04"
    state_after = await pool.fetchval(
        "SELECT state FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert state_after == "refunded"  # unchanged — never flips back


@pytest.mark.asyncio
async def test_op_f05_late_paid_after_terminal_opens_remediation_and_refuses_honouring(
    pool, repository
):
    key_digest = scoped_key_sha256(
        actor="actor-3", operation="createOrderFromCheck", raw_key="idem-key-f05-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-9-9000000107", "applicant": {"e": 3}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-9-9000000107",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]

    failure_event = NormalizedFailureEvent(
        provider_event_id="evt-fail-1",
        provider_session_id=f"sess-{order_id}",
        failure=classify(FailureOutcome.DECLINED_BY_ISSUER),
    )
    transition = await repository.handle_failure_event(
        failure_event, canonical_payload_sha256=b"\x04" * 32
    )
    assert transition == "OP-03"
    state = await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
    assert state == "failed"

    late_paid_event = NormalizedPaidEvent(
        provider_event_id="evt-late-paid-2",
        provider_charge_id="charge-late",
        provider_session_id=f"sess-{order_id}",
        amount_idr=body["price_idr"],
        currency="IDR",
    )
    transition2 = await repository.handle_paid_event(
        late_paid_event, canonical_payload_sha256=b"\x05" * 32
    )
    assert transition2 == "OP-F05"
    state_after, late_open = await pool.fetchrow(
        "SELECT state, late_case_open FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert state_after == "failed"  # kept terminal, per Q10
    assert late_open is True

    # Q2 gives staff exactly two outcomes, and `honoured` is REFUSED here —
    # this order never recorded a `payment.paid`, so there is no practice to
    # release and no event id to release it against. Accepting it used to close
    # the case and then raise `PracticeNotMinted` on every drain until the job
    # exhausted: case shut, customer charged, service never started. Refusing is
    # the code's half of that fix; what an honoured case should MINT for an
    # unpaid order is a product decision, and the code does not invent it.
    resolve_key = scoped_key_sha256(
        actor="staff-1", operation="resolveLateOrder", raw_key="idem-key-resolve-0001"
    )
    resolve_payload = canonical_payload_sha256(
        {"order_id": order_id, "resolution": "honoured", "staff_reference": "case-42"}
    )
    with pytest.raises(HonouredWithoutPaidPayment):
        await repository.resolve_late_order(
            order_id=order_id,
            resolution="honoured",
            staff_reference="case-42",
            idempotency_key_sha256=resolve_key,
            canonical_payload_sha256=resolve_payload,
        )
    # The refusal leaves NOTHING behind: the case is still open (so the staff
    # page still stands) and no impossible job was queued.
    still_open, still_unresolved = await pool.fetchrow(
        "SELECT late_case_open, late_case_resolution FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert still_open is True
    assert still_unresolved is None
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM garuda_order_outbox WHERE order_id = $1 "
            "AND job_type = 'practice_release'",
            order_id,
        )
        == 0
    )

    # The outcome that IS available for an unpaid late case closes it.
    refund_key = scoped_key_sha256(
        actor="staff-1", operation="resolveLateOrder", raw_key="idem-key-resolve-0001b"
    )
    refund_payload = canonical_payload_sha256(
        {"order_id": order_id, "resolution": "refunded_in_full", "staff_reference": "case-42"}
    )
    resolution_body, replayed = await repository.resolve_late_order(
        order_id=order_id,
        resolution="refunded_in_full",
        staff_reference="case-42",
        idempotency_key_sha256=refund_key,
        canonical_payload_sha256=refund_payload,
    )
    assert replayed is False
    assert resolution_body["resolution"] == "refunded_in_full"
    late_open_after, resolution_col = await pool.fetchrow(
        "SELECT late_case_open, late_case_resolution FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert late_open_after is False
    assert resolution_col == "refunded_in_full"

    # A second resolve attempt on an already-closed case must fail — Q2's
    # "never neither" cuts both ways: it also never resolves the SAME case twice
    # under a fresh idempotency key.
    resolve_key_2 = scoped_key_sha256(
        actor="staff-1", operation="resolveLateOrder", raw_key="idem-key-resolve-0002"
    )
    resolve_payload_2 = canonical_payload_sha256(
        {"order_id": order_id, "resolution": "refunded_in_full", "staff_reference": "case-42-again"}
    )
    with pytest.raises(NoOpenLateCase):
        await repository.resolve_late_order(
            order_id=order_id,
            resolution="refunded_in_full",
            staff_reference="case-42-again",
            idempotency_key_sha256=resolve_key_2,
            canonical_payload_sha256=resolve_payload_2,
        )


@pytest.mark.asyncio
async def test_reconciliation_expires_unpaid_checkout(pool, repository):
    key_digest = scoped_key_sha256(
        actor="actor-4", operation="createOrderFromCheck", raw_key="idem-key-recon-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-4-0000000200", "applicant": {"e": 4}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-4-0000000200",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]
    await pool.execute(
        "UPDATE garuda_orders SET checkout_expires_at = now() - interval '1 hour' WHERE order_id = $1",
        order_id,
    )

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    summary = await reconcile_expired_checkouts(pool, repository, limit=10)
    assert summary.candidates == 1
    assert summary.expired == 1
    state = await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
    assert state == "expired"


# --- The four tests below were added AFTER an independent cross-family
# refuter (Kimi K3) reviewed commit e1a0f708a and found four real defects.
# Each test proves the specific defect is fixed; none of these passed
# before the corresponding repository.py/migration edit.


@pytest.mark.asyncio
async def test_op_f04_opens_a_remediation_case_and_persists_the_late_charge_id(pool, repository):
    """Refuter finding (high): the OP-F04 branch previously journaled and
    paged but never set `late_case_open`, so `resolveLateOrder` could never
    act on exactly the orders it was paging staff about."""

    key_digest = scoped_key_sha256(
        actor="actor-5", operation="createOrderFromCheck", raw_key="idem-key-f04b-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-8-4000620000", "applicant": {"e": 5}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-8-4000620000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]

    refund_event = NormalizedRefundEvent(
        provider_event_id="evt-refund-2",
        provider_refund_id="refund-2",
        provider_charge_id="charge-original",
        provider_session_id=f"sess-{order_id}",
    )
    await repository.handle_refund_event(refund_event, canonical_payload_sha256=b"\x10" * 32)
    assert (
        await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
        == "refunded"
    )

    late_paid_event = NormalizedPaidEvent(
        provider_event_id="evt-late-paid-3",
        provider_charge_id="charge-the-late-one",
        provider_session_id=f"sess-{order_id}",
        amount_idr=body["price_idr"],
        currency="IDR",
    )
    transition = await repository.handle_paid_event(
        late_paid_event, canonical_payload_sha256=b"\x11" * 32
    )
    assert transition == "OP-F04"

    late_open, late_charge_id, state_after = await pool.fetchrow(
        "SELECT late_case_open, late_case_charge_id, state FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert late_open is True  # was False before the fix — resolveLateOrder is now reachable
    assert late_charge_id == "charge-the-late-one"  # never the original refunded charge
    assert state_after == "refunded"  # unchanged, per OP-F04


@pytest.mark.asyncio
async def test_resolve_late_order_refunds_the_late_charge_not_the_original(pool, repository):
    """Refuter finding (critical): `provider_charge_id` on a refunded order
    still names the ORIGINAL already-refunded charge. resolveLateOrder must
    refund `late_case_charge_id` (the late payment), never that one."""

    key_digest = scoped_key_sha256(
        actor="actor-6", operation="createOrderFromCheck", raw_key="idem-key-f04c-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-6-0000000200", "applicant": {"e": 6}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-6-0000000200",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]

    await repository.handle_refund_event(
        NormalizedRefundEvent(
            provider_event_id="evt-refund-3",
            provider_refund_id="refund-3",
            provider_charge_id="charge-original-2",
            provider_session_id=f"sess-{order_id}",
        ),
        canonical_payload_sha256=b"\x12" * 32,
    )
    await repository.handle_paid_event(
        NormalizedPaidEvent(
            provider_event_id="evt-late-paid-4",
            provider_charge_id="charge-the-actually-late-one",
            provider_session_id=f"sess-{order_id}",
            amount_idr=body["price_idr"],
            currency="IDR",
        ),
        canonical_payload_sha256=b"\x13" * 32,
    )

    resolve_key = scoped_key_sha256(
        actor="staff-2", operation="resolveLateOrder", raw_key="idem-key-resolve-0003"
    )
    resolve_payload = canonical_payload_sha256(
        {"order_id": order_id, "resolution": "refunded_in_full", "staff_reference": "case-99"}
    )
    resolution_body, _ = await repository.resolve_late_order(
        order_id=order_id,
        resolution="refunded_in_full",
        staff_reference="case-99",
        idempotency_key_sha256=resolve_key,
        canonical_payload_sha256=resolve_payload,
    )
    assert resolution_body["resolution"] == "refunded_in_full"
    assert repository._provider.refund_calls == [
        "charge-the-actually-late-one"
    ]  # never "charge-original-2"


@pytest.mark.asyncio
async def test_paid_event_with_wrong_amount_is_quarantined_never_marks_paid(pool, repository):
    """Refuter finding (critical): a signed webhook proves WHO paid, never
    HOW MUCH. `handle_paid_event` must reconcile amount/currency against
    the frozen order price before flipping state to `paid`."""

    key_digest = scoped_key_sha256(
        actor="actor-7", operation="createOrderFromCheck", raw_key="idem-key-amt-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-7-0000001000", "applicant": {"e": 7}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-7-0000001000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]
    assert body["price_idr"] == 790_000

    wrong_amount_event = NormalizedPaidEvent(
        provider_event_id="evt-wrong-amount-1",
        provider_charge_id="charge-wrong-amount",
        provider_session_id=f"sess-{order_id}",
        amount_idr=1,  # far below the real 790.000 price
        currency="IDR",
    )
    transition = await repository.handle_paid_event(
        wrong_amount_event, canonical_payload_sha256=b"\x14" * 32
    )
    assert transition == "OP-F03"
    state = await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
    assert state == "awaiting_payment"  # never flipped to paid on a mismatched amount

    # ... and the REASON is on the record, not just the refusal (migration 298).
    # RED IF: `_quarantine` stops recording a cause, or records the wrong one.
    # Without this, the alarm that reads these rows can only say "1 event
    # quarantined, cause unknown" — and an amount mismatch, an unknown checkout
    # session and an unbound order are three different incidents with three
    # different cures.
    quarantine = await pool.fetchrow(
        "SELECT outcome, quarantine_reason, order_id FROM garuda_payment_inbox "
        "WHERE provider = 'xendit' AND provider_event_id = $1",
        "evt-wrong-amount-1",
    )
    assert quarantine["outcome"] == "quarantined"
    assert quarantine["quarantine_reason"] == "amount_mismatch"
    # RED IF: `_quarantine` still leaves `order_id` NULL here. The repository
    # had the order row in hand (it just checked its price) and quarantined
    # it anyway — the operator loses the one identifier reconciliation needs
    # unless it travels through (L1606).
    assert quarantine["order_id"] == order_id


@pytest.mark.asyncio
async def test_two_orders_for_the_same_check_are_rejected_at_the_db_layer(pool):
    """Refuter finding (medium-high): before the partial unique index, two
    createOrderFromCheck calls for the SAME check under two DIFFERENT
    Idempotency-Keys created two live orders — a double-charge path OP-08's
    same-session dedup cannot see. Proven directly against the schema
    (not through the repository, since the repository has no uniqueness
    check of its own — the DB constraint IS the fix)."""

    await pool.execute(
        """
        INSERT INTO garuda_orders (order_id, result_id_ref, case_type, applicant_full_name,
            applicant_email, applicant_phone, applicant_passport_number, price_idr, price_catalogue_key)
        VALUES ($1, 'result-8-4000030000', 'issuance', 'Test User', 't@example.com', '+10000010',
                'P9900001', 790000, 'B1 Visa on Arrival (VOA)')
        """,
        "order-dup-check-a-0000000",
    )
    with pytest.raises(asyncpg.exceptions.UniqueViolationError):
        await pool.execute(
            """
            INSERT INTO garuda_orders (order_id, result_id_ref, case_type, applicant_full_name,
                applicant_email, applicant_phone, applicant_passport_number, price_idr, price_catalogue_key)
            VALUES ($1, 'result-8-4000030000', 'issuance', 'Test User', 't@example.com', '+10000010',
                    'P9900001', 790000, 'B1 Visa on Arrival (VOA)')
            """,
            "order-dup-check-b-0000000",
        )


@pytest.mark.asyncio
async def test_fresh_idempotency_key_against_a_still_live_order_does_not_crash(pool, repository):
    """Gate finding: a customer who reloads and issues a FRESH Idempotency-
    Key against a still-live `result_id_ref` used to hit `INSERT INTO
    garuda_orders` head-on into `uq_garuda_orders_result_id_ref_live` with no
    ON CONFLICT -- a raw asyncpg.UniqueViolationError -> 500 on the
    self-recovery path of a payment flow. The repository must instead find
    the live order and bind the new key to it, returning ITS real state."""

    key_digest_1 = scoped_key_sha256(
        actor="actor-9", operation="createOrderFromCheck", raw_key="idem-key-reload-0001"
    )
    payload_digest_1 = canonical_payload_sha256(
        {"result_id": "result-9-0840000000", "applicant": {"e": 9}}
    )
    body1, replayed1 = await repository.create_order_and_checkout(
        result_id="result-9-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest_1,
        canonical_payload_sha256=payload_digest_1,
    )
    assert replayed1 is False
    order_id = body1["order_id"]

    # A DIFFERENT (fresh) Idempotency-Key -- e.g. the customer reloaded the
    # checkout page and their client minted a new key -- against the SAME
    # still-live result_id_ref. This must not raise, and must resolve to
    # the SAME order rather than attempting (and failing) to create a second
    # live one.
    key_digest_2 = scoped_key_sha256(
        actor="actor-9", operation="createOrderFromCheck", raw_key="idem-key-reload-0002"
    )
    payload_digest_2 = canonical_payload_sha256(
        {"result_id": "result-9-0840000000", "applicant": {"e": 9}}
    )
    body2, replayed2 = await repository.create_order_and_checkout(
        result_id="result-9-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest_2,
        canonical_payload_sha256=payload_digest_2,
    )
    # Not a "replay" in the idempotency-cache sense (different key), but it
    # must resolve to the SAME live order, not a crash and not a duplicate.
    assert replayed2 is False
    assert body2["order_id"] == order_id
    assert body2["order_state"] == "awaiting_payment"
    assert body2["checkout_url"] is None
    assert "pending-resume:" not in str(body2)

    count = await pool.fetchval(
        "SELECT count(*) FROM garuda_orders WHERE result_id_ref = 'result-9-0840000000'"
    )
    assert count == 1  # never a duplicate live order for the same check


@pytest.mark.asyncio
async def test_concurrent_order_creation_race_falls_back_to_the_winner_not_a_crash(
    pool, repository, monkeypatch
):
    """Gate finding: the live-order lookup and the INSERT are two separate
    statements, not one atomic unit -- two concurrent requests with two
    fresh keys and no live order can both read `existing=None` and both
    attempt the insert. Reproduces the LOSER's exact race window by forcing
    its own lookup to return None (as if it ran BEFORE the winner's insert
    committed), so its INSERT hits the REAL unique-constraint violation the
    winner already created -- and asserts it recovers by binding to the
    winner's order instead of raising."""

    winner_body, _ = await repository.create_order_and_checkout(
        result_id="result-10-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=scoped_key_sha256(
            actor="actor-10", operation="createOrderFromCheck", raw_key="idem-key-race-winner-01"
        ),
        canonical_payload_sha256=canonical_payload_sha256(
            {"result_id": "result-10-0840000000", "applicant": {"e": 10}}
        ),
    )
    winner_order_id = winner_body["order_id"]

    # Force the LOSER's live-order lookup to see `existing=None` exactly
    # once, as if it executed before the winner's INSERT committed. Patched
    # at the level actually invoked through `pool.acquire()`
    # (PoolConnectionProxy.fetchrow calls self._execute directly -- it does
    # NOT delegate to Connection.fetchrow, so that is the wrong patch point).
    real_fetchrow = asyncpg.pool.PoolConnectionProxy.fetchrow
    state = {"suppressed": False}

    async def _patched_fetchrow(self, query, *args, **kwargs):
        if (
            not state["suppressed"]
            and "SELECT order_id FROM garuda_orders" in query
            and "state IN ('created', 'awaiting_payment', 'paid')" in query
        ):
            state["suppressed"] = True
            return None
        return await real_fetchrow(self, query, *args, **kwargs)

    monkeypatch.setattr(asyncpg.pool.PoolConnectionProxy, "fetchrow", _patched_fetchrow)

    loser_body, replayed = await repository.create_order_and_checkout(
        result_id="result-10-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=scoped_key_sha256(
            actor="actor-10", operation="createOrderFromCheck", raw_key="idem-key-race-loser-01"
        ),
        canonical_payload_sha256=canonical_payload_sha256(
            {"result_id": "result-10-0840000000", "applicant": {"e": 10}}
        ),
    )
    assert replayed is False
    assert loser_body["order_id"] == winner_order_id  # falls back to the real winner, no crash
    assert loser_body["checkout_url"] is None
    assert "pending-resume:" not in str(loser_body)

    count = await pool.fetchval(
        "SELECT count(*) FROM garuda_orders WHERE result_id_ref = 'result-10-0840000000'"
    )
    assert count == 1  # the loser never created a second live order


# --- OP-F08: reconciliation finds a charge no webhook ever delivered ------


@pytest.mark.asyncio
async def test_op_f08_opens_a_late_case_when_reconciliation_finds_a_charge_and_no_webhook_ever_came(
    pool, repository
):
    """Before this existed, `expire_if_unpaid` only logged a warning when the
    provider reported a charge -- the order stayed `awaiting_payment` and no
    human was ever told. OP-F08 makes that case a visible, refundable late
    case instead of a silent log line."""

    key_digest = scoped_key_sha256(
        actor="actor-11", operation="createOrderFromCheck", raw_key="idem-key-f08a-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-11-0840000000", "applicant": {"e": 11}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-11-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]
    await pool.execute(
        "UPDATE garuda_orders SET checkout_expires_at = now() - interval '1 hour' WHERE order_id = $1",
        order_id,
    )
    repository._provider.charge_confirmation_override = ChargeConfirmation(
        confirmed_unpaid=False, provider_charge_id="charge-op-f08-1", provider_status="SETTLED"
    )

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    summary = await reconcile_expired_checkouts(pool, repository, limit=10)
    assert summary.expired == 0
    assert summary.late_cases_opened == 1
    assert summary.left_for_webhook == 0

    state, late_open, late_charge_id = await pool.fetchrow(
        "SELECT state, late_case_open, late_case_charge_id FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert state == "awaiting_payment"  # only a signed webhook may write `paid`
    assert late_open is True
    assert late_charge_id == "charge-op-f08-1"

    journal_count = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal "
        "WHERE aggregate_id = $1 AND event_name = 'payment.charge_detected_without_webhook' "
        "AND transition_id = 'OP-F08'",
        order_id,
    )
    assert journal_count == 1
    outbox_count = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_outbox o "
        "JOIN garuda_order_journal j ON j.event_id = o.journal_event_id "
        "WHERE o.order_id = $1 AND o.job_type = 'staff_page_charge_without_webhook'",
        order_id,
    )
    assert outbox_count == 1


@pytest.mark.asyncio
async def test_op_f08_pages_once_per_case_not_once_per_scheduler_tick(pool, repository):
    """Idempotency proof, at BOTH layers, because they defend differently.

    The sweep's SELECT now excludes an order whose late case is open, so
    ticks 2 and 3 never reach the repository at all (that is the cure for
    re-asking the provider about the same order forever). The repository's
    compare-and-set is the layer BELOW it, and a filter that stops
    exercising the CAS would quietly retire the guard it was written for —
    so this test calls `expire_if_unpaid` directly afterwards, which is the
    path a concurrent tick or a manual replay still takes.
    """

    key_digest = scoped_key_sha256(
        actor="actor-12", operation="createOrderFromCheck", raw_key="idem-key-f08b-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-99-0000001004", "applicant": {"e": 12}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-99-0000001004",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]
    await pool.execute(
        "UPDATE garuda_orders SET checkout_expires_at = now() - interval '1 hour' WHERE order_id = $1",
        order_id,
    )
    repository._provider.charge_confirmation_override = ChargeConfirmation(
        confirmed_unpaid=False, provider_charge_id="charge-op-f08-2", provider_status="SETTLED"
    )

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    for _ in range(3):
        await reconcile_expired_checkouts(pool, repository, limit=10)

    late_open = await pool.fetchval(
        "SELECT late_case_open FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert late_open is True
    journal_count = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal "
        "WHERE aggregate_id = $1 AND event_name = 'payment.charge_detected_without_webhook'",
        order_id,
    )
    assert journal_count == 1  # not once per tick
    outbox_count = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_outbox o "
        "JOIN garuda_order_journal j ON j.event_id = o.journal_event_id "
        "WHERE o.order_id = $1 AND o.job_type = 'staff_page_charge_without_webhook'",
        order_id,
    )
    assert outbox_count == 1

    swept = await pool.fetchval(
        """
        SELECT count(*) FROM garuda_orders
         WHERE order_id = $1
           AND state = 'awaiting_payment'
           AND checkout_expires_at < now()
           AND late_case_open = FALSE
           AND late_case_resolution IS NULL
        """,
        order_id,
    )
    assert swept == 0  # the sweep's own predicate no longer selects it

    # The layer below: a direct call (what a concurrent tick does) must still
    # find the CAS closed against it.
    direct_outcome = await repository.expire_if_unpaid(
        order_id=order_id, provider_session_id=f"sess-{order_id}"
    )
    assert direct_outcome.expired is False
    assert direct_outcome.late_case_opened is False
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM garuda_order_journal "
            "WHERE aggregate_id = $1 AND event_name = 'payment.charge_detected_without_webhook'",
            order_id,
        )
        == 1
    )


@pytest.mark.asyncio
async def test_reconciliation_still_expires_an_order_the_provider_confirms_unpaid(pool, repository):
    """Innocence control for OP-F08: when the provider confirms no charge
    exists, reconciliation still reaches OP-04 as before -- no late case, no
    OP-F08 journal event."""

    key_digest = scoped_key_sha256(
        actor="actor-13", operation="createOrderFromCheck", raw_key="idem-key-f08c-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-13-0840000000", "applicant": {"e": 13}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-13-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]
    await pool.execute(
        "UPDATE garuda_orders SET checkout_expires_at = now() - interval '1 hour' WHERE order_id = $1",
        order_id,
    )
    # repository._provider.charge_confirmation_override left at its default
    # (None -> ChargeConfirmation(confirmed_unpaid=True)): the provider
    # confirms no accepted charge, exactly OP-04's happy path.

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    summary = await reconcile_expired_checkouts(pool, repository, limit=10)
    assert summary.expired == 1

    state, late_open = await pool.fetchrow(
        "SELECT state, late_case_open FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert state == "expired"
    assert late_open is False
    journal_count = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal "
        "WHERE aggregate_id = $1 AND event_name = 'payment.charge_detected_without_webhook'",
        order_id,
    )
    assert journal_count == 0


async def _snap_404_order(pool, repository, *, n: int, expired_ago: timedelta) -> str:
    key_digest = scoped_key_sha256(
        actor=f"actor-s404-{n}", operation="createOrderFromCheck", raw_key=f"idem-key-s404-{n:04d}"
    )
    result_id = f"result-s404-{n:010d}"
    payload_digest = canonical_payload_sha256({"result_id": result_id, "applicant": {"e": n}})
    body, _ = await repository.create_order_and_checkout(
        result_id=result_id,
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]
    await pool.execute(
        "UPDATE garuda_orders SET checkout_expires_at = now() - $2::interval WHERE order_id = $1",
        order_id,
        expired_ago,
    )
    repository._provider.charge_confirmation_override = ChargeConfirmation(
        confirmed_unpaid=False,
        provider_charge_id=None,
        provider_status="not_found",
        unpaid_once_checkout_expired=True,
    )
    return order_id


@pytest.mark.asyncio
async def test_snap_404_past_window_and_grace_expires_the_order_without_a_late_case(
    pool, repository
):
    order_id = await _snap_404_order(pool, repository, n=1, expired_ago=timedelta(hours=1))

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    summary = await reconcile_expired_checkouts(pool, repository, limit=10)
    assert summary.expired == 1
    assert summary.late_cases_opened == 0

    state, late_open = await pool.fetchrow(
        "SELECT state, late_case_open FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert state == "expired"
    assert late_open is False


@pytest.mark.asyncio
async def test_snap_404_inside_the_grace_margin_waits_for_the_next_sweep(pool, repository):
    order_id = await _snap_404_order(pool, repository, n=2, expired_ago=timedelta(minutes=1))

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    summary = await reconcile_expired_checkouts(pool, repository, limit=10)
    assert summary.expired == 0
    assert summary.late_cases_opened == 0

    state, late_open = await pool.fetchrow(
        "SELECT state, late_case_open FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert state == "awaiting_payment"
    assert late_open is False
    # (c) a not-confirmed answer WITHOUT the flag still opens the late case:
    # pinned by test_op_f08_opens_a_late_case_when_reconciliation_finds_a_charge_and_no_webhook_ever_came.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("n", "expired_ago", "expected_state"),
    [
        (3, timedelta(minutes=4, seconds=30), "awaiting_payment"),
        (4, timedelta(minutes=5, seconds=30), "expired"),
    ],
)
async def test_the_grace_after_the_checkout_window_is_five_minutes(
    pool, repository, n: int, expired_ago: timedelta, expected_state: str
):
    order_id = await _snap_404_order(pool, repository, n=n, expired_ago=expired_ago)

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    await reconcile_expired_checkouts(pool, repository, limit=10)
    state = await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
    assert state == expected_state


@pytest.mark.asyncio
@pytest.mark.parametrize(("n", "moved_on_to"), [(5, "paid"), (6, "expired")])
async def test_a_snap_404_writes_nothing_on_an_order_that_already_moved_on(
    pool, repository, n: int, moved_on_to: str
):
    order_id = await _snap_404_order(pool, repository, n=n, expired_ago=timedelta(hours=1))
    if moved_on_to == "paid":
        price_idr = await pool.fetchval(
            "SELECT price_idr FROM garuda_orders WHERE order_id = $1", order_id
        )
        await repository.handle_paid_event(
            NormalizedPaidEvent(
                provider_event_id="evt-s404-paid",
                provider_charge_id="charge-s404",
                provider_session_id=f"sess-{order_id}",
                amount_idr=price_idr,
                currency="IDR",
            ),
            canonical_payload_sha256=b"\x21" * 32,
        )
    else:
        first = await repository.expire_if_unpaid(
            order_id=order_id, provider_session_id=f"sess-{order_id}"
        )
        assert first.expired is True
    count = "SELECT count(*) FROM garuda_order_journal WHERE aggregate_id = $1"
    before = await pool.fetchval(count, order_id)

    outcome = await repository.expire_if_unpaid(
        order_id=order_id, provider_session_id=f"sess-{order_id}"
    )

    assert (outcome.expired, outcome.late_case_opened) == (False, False)
    state = await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
    assert state == moved_on_to
    assert await pool.fetchval(count, order_id) == before


@pytest.mark.asyncio
async def test_a_midtrans_outage_opens_no_late_case_and_the_next_sweep_expires_the_order(
    pool, repository
):
    """The real Midtrans adapter behind the sweep: first a 503, then its answer."""
    order_id = await _snap_404_order(pool, repository, n=7, expired_ago=timedelta(hours=1))
    answers = [
        httpx.Response(503, json={"status_code": "503"}),
        httpx.Response(200, json={"transaction_status": "expire", "transaction_id": "txn_test"}),
    ]
    midtrans = MidtransPaymentProvider(
        server_key="SB-Mid-server-TESTONLY",
        fee_config=MidtransFeeConfig(),
        public_base_url="https://example.com",
        client=httpx.AsyncClient(transport=httpx.MockTransport(lambda request: answers.pop(0))),
    )
    repository._provider.confirm_no_successful_charge = midtrans.confirm_no_successful_charge
    row = "SELECT state, late_case_open FROM garuda_orders WHERE order_id = $1"

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    outage = await reconcile_expired_checkouts(pool, repository, limit=10)
    assert (outage.candidates, outage.expired, outage.late_cases_opened) == (1, 0, 0)
    assert tuple(await pool.fetchrow(row, order_id)) == ("awaiting_payment", False)

    answered = await reconcile_expired_checkouts(pool, repository, limit=10)
    assert (answered.expired, answered.late_cases_opened) == (1, 0)
    assert tuple(await pool.fetchrow(row, order_id)) == ("expired", False)


@pytest.mark.asyncio
async def test_op_f08_does_not_open_a_case_on_an_order_the_webhook_already_paid(pool, repository):
    """Guilt test for the `state = 'awaiting_payment'` predicate (Codex
    gpt-5.6-sol finding, BLOCKING). Only `late_case_open` was checked before
    this: reconciliation selects an order, then the real webhook can land
    before the CAS UPDATE runs, opening a late case on an order that
    meanwhile reached `paid` -- and `resolve_late_order` does not re-check
    state before refunding, so a legitimate, fully reconciled payment became
    refundable.

    `reconcile_expired_checkouts` only SELECTs `awaiting_payment` rows, so
    driving the race through it would only prove the SELECT's own filter,
    not the UPDATE's guard. This calls `repository.expire_if_unpaid`
    directly on an order already `paid` -- the exact shape of the race
    window, where nothing upstream has filtered the order out yet -- so it
    is the UPDATE's own `state = 'awaiting_payment'` predicate under test."""

    key_digest = scoped_key_sha256(
        actor="actor-14", operation="createOrderFromCheck", raw_key="idem-key-f08d-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-14-0840000000", "applicant": {"e": 14}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-14-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]

    paid_event = NormalizedPaidEvent(
        provider_event_id="evt-f08-race-paid",
        provider_charge_id="charge-f08-race",
        provider_session_id=f"sess-{order_id}",
        amount_idr=body["price_idr"],
        currency="IDR",
    )
    transition = await repository.handle_paid_event(
        paid_event, canonical_payload_sha256=b"\x20" * 32
    )
    assert transition == "OP-02"
    assert (
        await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
        == "paid"
    )

    # The provider still reports a charge (it is the SAME charge the webhook
    # just recorded) -- reconciliation catching up to a payment it does not
    # yet know landed, the real race this predicate guards against.
    repository._provider.charge_confirmation_override = ChargeConfirmation(
        confirmed_unpaid=False, provider_charge_id="charge-f08-race", provider_status="SETTLED"
    )
    outcome = await repository.expire_if_unpaid(
        order_id=order_id, provider_session_id=f"sess-{order_id}"
    )
    assert outcome.expired is False
    # and NOT because a case was opened instead: the webhook won, so neither
    # branch fired. The bare bool this replaced could not tell those apart.
    assert outcome.late_case_opened is False

    state, late_open = await pool.fetchrow(
        "SELECT state, late_case_open FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert state == "paid"  # unchanged -- and never became refundable
    assert late_open is False
    journal_count = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal "
        "WHERE aggregate_id = $1 AND event_name = 'payment.charge_detected_without_webhook'",
        order_id,
    )
    assert journal_count == 0


@pytest.mark.asyncio
async def test_op_f08_does_not_reopen_a_case_staff_already_resolved(pool, repository):
    """Guilt test for the `late_case_resolution IS NULL` predicate (Codex
    gpt-5.6-sol finding, MAJOR). After staff close a case as `honoured` the
    order KEEPS `awaiting_payment` (OP-F08 never writes `paid`) and the
    provider keeps answering "there is a charge", so an unguarded UPDATE
    would try to reopen it on the very next tick -- and migration 284's CHECK
    forbids `(late_case_open = TRUE, late_case_resolution IS NOT NULL)`, so
    that is not a duplicate page, it is a `check_violation` on EVERY tick
    forever, silently swallowed by the caller's `except Exception: continue`.
    """

    key_digest = scoped_key_sha256(
        actor="actor-15", operation="createOrderFromCheck", raw_key="idem-key-f08e-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-99-0000001005", "applicant": {"e": 15}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-99-0000001005",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]
    await pool.execute(
        "UPDATE garuda_orders SET checkout_expires_at = now() - interval '1 hour' WHERE order_id = $1",
        order_id,
    )
    repository._provider.charge_confirmation_override = ChargeConfirmation(
        confirmed_unpaid=False, provider_charge_id="charge-f08-resolved", provider_status="SETTLED"
    )

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    await reconcile_expired_checkouts(pool, repository, limit=10)
    assert (
        await pool.fetchval(
            "SELECT late_case_open FROM garuda_orders WHERE order_id = $1", order_id
        )
        is True
    )

    # THE API NO LONGER REACHES THIS STATE, and the test says so before
    # entering it by hand: `resolve_late_order` refuses `honoured` for an order
    # with no `payment.paid`, which an OP-F08 order never has (OP-F01 forbids
    # any non-webhook writer from setting `paid`).
    resolve_key = scoped_key_sha256(
        actor="staff-2", operation="resolveLateOrder", raw_key="idem-key-f08-resolve-0001"
    )
    resolve_payload = canonical_payload_sha256(
        {"order_id": order_id, "resolution": "honoured", "staff_reference": "case-f08-1"}
    )
    with pytest.raises(HonouredWithoutPaidPayment):
        await repository.resolve_late_order(
            order_id=order_id,
            resolution="honoured",
            staff_reference="case-f08-1",
            idempotency_key_sha256=resolve_key,
            canonical_payload_sha256=resolve_payload,
        )

    # The predicate under test is a DB-level one, and it has to hold for a row
    # in that shape however the row got there — a resolution written before the
    # refusal existed, a hand-fix, a future outcome that legitimately closes a
    # case on an unpaid order. So the row is put in that shape directly. (In
    # PROD today: 3 orders, 0 resolved cases — measured before this change, so
    # the refusal orphans nothing.)
    await pool.execute(
        "UPDATE garuda_orders SET late_case_open = FALSE, late_case_resolution = 'honoured', "
        "late_case_staff_reference = 'case-f08-1' WHERE order_id = $1",
        order_id,
    )
    late_open_after, resolution_col = await pool.fetchrow(
        "SELECT late_case_open, late_case_resolution FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert late_open_after is False
    assert resolution_col == "honoured"
    # GUILT for the `refunded_in_full` guard, and it belongs HERE rather than in
    # the refund test: this is the only place that resolves an OP-F08 case as
    # `honoured`, so it is the only place where writing `refunded`
    # unconditionally would be wrong. A gate session measured that without this
    # line the whole suite stays green under exactly that mutation -- and the
    # order would then sit in `refunded`, which the DB trigger makes terminal,
    # with `refund_calls == []`: money never returned, order frozen as if it
    # had been.
    assert (
        await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
        == "awaiting_payment"
    )

    # The order is STILL awaiting_payment (resolve_late_order writes `state`
    # only on the `refunded_in_full` branch) and the provider is STILL
    # answering "there is a charge" --
    # exactly the shape that would retrigger the tick forever without the
    # resolution predicate. This must raise no exception.
    summary = await reconcile_expired_checkouts(pool, repository, limit=10)
    # STRONGER than "the write was refused": the sweep's own SELECT no longer
    # selects a resolved order at all, so the provider is never asked about it
    # again. Without that filter this order stays a candidate for the rest of
    # its life -- one provider call per tick, forever, and with `limit` rows
    # taken oldest-first, enough of them eventually crowd out real candidates.
    assert summary.candidates == 0
    assert summary.expired == 0
    assert summary.late_cases_opened == 0
    assert summary.left_for_webhook == 0

    late_open_final, resolution_final = await pool.fetchrow(
        "SELECT late_case_open, late_case_resolution FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert late_open_final is False
    assert resolution_final == "honoured"  # unchanged by the second tick

    journal_count = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal "
        "WHERE aggregate_id = $1 AND event_name = 'payment.charge_detected_without_webhook'",
        order_id,
    )
    assert journal_count == 1  # still exactly one -- the resolved tick added none


@pytest.mark.asyncio
async def test_a_refunded_op_f08_case_leaves_awaiting_payment_so_a_replay_cannot_pay_it(
    pool, repository
):
    """GUILT for the pair the fresh-Opus final gate MEASURED on the head of
    PR #6841, after three review rounds had passed over it.

    `resolve_late_order` never wrote `state`, and OP-F08 is the first writer
    in this lane to open a late case on an order that is still LIVE -- every
    other case (OP-F04, OP-F05, OP-08) is opened on an order that already
    reached a terminal state, so a refund could not be followed by anything.
    Here it could: a refunded OP-F08 case left the order reading
    `awaiting_payment`, and the staff page's own first instruction is
    "register the callback URL and replay the webhook". The replay walks into
    OP-02, which guards on exactly that state -- order `paid`, practice
    minted, "payment received" emailed, on money we had just returned. Probe
    on the pre-cure code: `TRANSITION AFTER REFUND: OP-02 / PRACTICES: 1`.

    The cure writes the terminal state the refund already means (OP-05,
    `awaiting_payment -> refunded`), and the replayed webhook then lands in
    the OP-F04 branch, which has always known what a paid webhook for a
    refunded order is: keep `refunded`, open a remediation case carrying the
    LATE charge id, page staff, mint nothing.
    """

    key_digest = scoped_key_sha256(
        actor="actor-16", operation="createOrderFromCheck", raw_key="idem-key-f08f-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-16-0840000000", "applicant": {"e": 16}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-16-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]
    await pool.execute(
        "UPDATE garuda_orders SET checkout_expires_at = now() - interval '1 hour' WHERE order_id = $1",
        order_id,
    )
    repository._provider.charge_confirmation_override = ChargeConfirmation(
        confirmed_unpaid=False, provider_charge_id="charge-f08-refunded", provider_status="SETTLED"
    )

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    summary = await reconcile_expired_checkouts(pool, repository, limit=10)
    assert summary.late_cases_opened == 1

    resolve_key = scoped_key_sha256(
        actor="staff-3", operation="resolveLateOrder", raw_key="idem-key-f08-refund-0001"
    )
    resolve_payload = canonical_payload_sha256(
        {"order_id": order_id, "resolution": "refunded_in_full", "staff_reference": "case-f08-2"}
    )
    resolution_body, replayed = await repository.resolve_late_order(
        order_id=order_id,
        resolution="refunded_in_full",
        staff_reference="case-f08-2",
        idempotency_key_sha256=resolve_key,
        canonical_payload_sha256=resolve_payload,
    )
    assert replayed is False
    # Innocence, first half: the money actually went back, and it went back on
    # the LATE charge id -- the state write must not have displaced the refund.
    assert repository._provider.refund_calls == ["charge-f08-refunded"]
    assert resolution_body["order_state"] == "refunded"

    state_after_refund = await pool.fetchval(
        "SELECT state FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert state_after_refund == "refunded", (
        "an order refunded out of an OP-F08 case stayed in `awaiting_payment` -- "
        "the next replayed webhook will pay it"
    )
    # Name, transition, visibility AND detail -- `events.yaml` declares all
    # four and NOTHING machine-compares an emitted row against it (ledgered),
    # so the assertions that exist have to carry the contract themselves.
    # `customer_visible` is FALSE on purpose: `order.late_resolved` is the
    # customer's notice, and the detail here is the resolution enum, never the
    # staff free text that `resolveLateOrder` accepts with no charset rule.
    refund_event = await pool.fetchrow(
        "SELECT customer_visible, detail FROM garuda_order_journal "
        "WHERE aggregate_id = $1 AND event_name = 'payment.refunded_after_late_case' "
        "AND transition_id = 'OP-05'",
        order_id,
    )
    assert refund_event is not None, "the refund wrote no OP-05 journal row"
    assert refund_event["customer_visible"] is False
    assert refund_event["detail"] == {"resolution": "refunded_in_full"}

    # THE REPLAY. This is not a hypothetical: it is the first action the
    # OP-F08 staff page tells a human to take.
    transition = await repository.handle_paid_event(
        NormalizedPaidEvent(
            provider_event_id="evt-f08-replayed-1",
            provider_charge_id="charge-f08-refunded",
            provider_session_id=f"sess-{order_id}",
            amount_idr=body["price_idr"],
            currency="IDR",
        ),
        canonical_payload_sha256=b"\x21" * 32,
    )
    assert transition == "OP-F04", (
        f"the replayed webhook was admitted as {transition} -- on a refunded order"
    )

    state_final, late_open_final, late_charge_final, staff_ref_final = await pool.fetchrow(
        "SELECT state, late_case_open, late_case_charge_id, late_case_staff_reference "
        "FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert state_final == "refunded"
    # The NEW case starts empty: `case-f08-2` belonged to the case staff just
    # closed, and migration 284's CHECK forbids an open case carrying the
    # previous one's resolution. The staff reference travels with it -- a page
    # about case B must not show the ticket number of case A.
    assert staff_ref_final is None, (
        f"the new case inherited the resolved case's staff reference: {staff_ref_final!r}"
    )
    # The replay opens a FRESH remediation case on the same order: money we
    # refunded has arrived again, and a human has to send it back.
    assert late_open_final is True
    assert late_charge_final == "charge-f08-refunded"

    practices = await pool.fetchval(
        "SELECT count(*) FROM garuda_practices WHERE order_id = $1", order_id
    )
    assert practices == 0, "a practice was minted on refunded money"
    paid_events = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal "
        "WHERE aggregate_id = $1 AND event_name = 'payment.paid'",
        order_id,
    )
    assert paid_events == 0
    paid_emails = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_outbox WHERE order_id = $1 AND job_type = $2",
        order_id,
        "payment_paid_email",
    )
    assert paid_emails == 0, '"payment received" was queued for a refunded order'
    # Innocence, second half: the staff page for the replay IS queued, and so
    # was the refund confirmation the resolution owes the customer.
    for job_type in ("late_refund_confirmation_email", "staff_page_late_paid_after_refund"):
        queued = await pool.fetchval(
            "SELECT count(*) FROM garuda_order_outbox WHERE order_id = $1 AND job_type = $2",
            order_id,
            job_type,
        )
        assert queued == 1, f"{job_type} was not queued exactly once"


@pytest.mark.asyncio
async def test_a_duplicate_charge_after_an_honoured_late_case_opens_a_second_case(pool, repository):
    """The sibling path, and it needs no change of mine to be reachable: since
    #6841 OP-02 closes an open late case as `honoured` in the paying
    transaction, so the order carries `late_case_resolution = 'honoured'`
    while reading `paid`. A second charge then lands on OP-08, which opens a
    case — and (open TRUE, resolution NOT NULL) is precisely the shape
    migration 284's CHECK forbids. Measured as `CheckViolationError` before
    `_open_late_case` started clearing the resolution, on a path where the
    money is real and the page is the only thing that tells a human.
    """

    key_digest = scoped_key_sha256(
        actor="actor-17", operation="createOrderFromCheck", raw_key="idem-key-f08g-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-17-0840000000", "applicant": {"e": 17}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-17-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]
    await pool.execute(
        "UPDATE garuda_orders SET checkout_expires_at = now() - interval '1 hour' WHERE order_id = $1",
        order_id,
    )
    repository._provider.charge_confirmation_override = ChargeConfirmation(
        confirmed_unpaid=False, provider_charge_id="charge-f08-honoured", provider_status="SETTLED"
    )

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    await reconcile_expired_checkouts(pool, repository, limit=10)

    # The webhook finally arrives: OP-02 pays the order AND closes the case.
    first = await repository.handle_paid_event(
        NormalizedPaidEvent(
            provider_event_id="evt-f08-honoured-1",
            provider_charge_id="charge-f08-honoured",
            provider_session_id=f"sess-{order_id}",
            amount_idr=body["price_idr"],
            currency="IDR",
        ),
        canonical_payload_sha256=b"\x22" * 32,
    )
    assert first == "OP-02"
    state, late_open, resolution = await pool.fetchrow(
        "SELECT state, late_case_open, late_case_resolution FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert (state, late_open, resolution) == ("paid", False, "honoured")

    # A SECOND charge for the same order. OP-08 must open a fresh case.
    second = await repository.handle_paid_event(
        NormalizedPaidEvent(
            provider_event_id="evt-f08-honoured-2",
            provider_charge_id="charge-f08-second",
            provider_session_id=f"sess-{order_id}",
            amount_idr=body["price_idr"],
            currency="IDR",
        ),
        canonical_payload_sha256=b"\x23" * 32,
    )
    assert second == "OP-08"
    state_final, late_open_final, resolution_final = await pool.fetchrow(
        "SELECT state, late_case_open, late_case_resolution FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert state_final == "paid"
    assert late_open_final is True
    assert resolution_final is None, (
        "the new case inherited the previous case's resolution — the CHECK "
        "forbids it and the whole webhook transaction aborts"
    )
    duplicate_events = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal "
        "WHERE aggregate_id = $1 AND event_name = 'payment.duplicate_charge_detected'",
        order_id,
    )
    assert duplicate_events == 1

    # THE MONEY HALF, and it is why `_open_late_case` writes the charge id
    # unconditionally instead of COALESCE-ing it. OP-08 has no charge id to
    # give: the duplicate's id is in the journal detail, and this column is
    # what `resolve_late_order` refunds. Inheriting the OP-F08 case's id would
    # leave `ch-legit-f08` here -- the charge that PAID for the service -- and
    # a staff refund would give back the customer's real payment. A gate probe
    # measured exactly that (`REFUND CALLS = ['ch-LEGIT']`).
    charge_id_after = await pool.fetchval(
        "SELECT late_case_charge_id FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert charge_id_after is None, (
        f"the OP-08 case inherited an earlier case's charge id: {charge_id_after!r}"
    )
    # `staff_ref_after` is deliberately NOT asserted here: no staff resolution
    # ran in this test, so the column was never written and NULL would prove
    # nothing. It is pinned in the refund test, where a resolution DID set it.

    # And the refusal is LOUD. Not "the wrong charge was skipped" -- the staff
    # action fails with the error the router maps to a 503, so a human sees it
    # instead of a receipt for a refund that returned the wrong money.
    resolve_key = scoped_key_sha256(
        actor="staff-4", operation="resolveLateOrder", raw_key="idem-key-op08-refund-0001"
    )
    resolve_payload = canonical_payload_sha256(
        {"order_id": order_id, "resolution": "refunded_in_full", "staff_reference": "case-op08"}
    )
    with pytest.raises(PaymentProviderUnavailable):
        await repository.resolve_late_order(
            order_id=order_id,
            resolution="refunded_in_full",
            staff_reference="case-op08",
            idempotency_key_sha256=resolve_key,
            canonical_payload_sha256=resolve_payload,
        )
    assert "charge-f08-honoured" not in repository._provider.refund_calls, (
        "resolveLateOrder refunded the charge that bought the service"
    )

    # The OTHER half of the new state guard, the one the `honoured` assertion
    # above cannot reach: `resolve_late_order` writes `refunded` only for an
    # order still in `awaiting_payment`. This order is `paid`, so even a
    # refund resolution must leave the state alone.
    state_unmoved = await pool.fetchval(
        "SELECT state FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert state_unmoved == "paid"


@pytest.mark.asyncio
async def test_a_late_case_is_closed_as_honoured_by_the_webhook_that_finally_arrives(
    pool, repository
):
    """GUILT for the mirror-image race (Codex `gpt-5.6-sol`, BLOCKING).

    OP-F08 opens a case on an order that is still LIVE -- that is what makes
    it different from OP-F04/F05, which only ever fire on terminal orders.
    So the webhook it is complaining about can still arrive: the callback URL
    gets registered, Xendit replays, OP-02 marks the order `paid` and mints
    the practice. Before this cure the case SURVIVED that: the order read
    `paid`, with a practice running, and an open `late_case_open` beside it --
    and `resolve_late_order` does not re-check `state` before calling
    `provider.refund`. A staff member working the page would have refunded a
    payment that had already bought the service.

    The close rides in OP-02's own transaction, so there is no window where
    the order is paid and the case is still open.
    """

    key_digest = scoped_key_sha256(
        actor="actor-16", operation="createOrderFromCheck", raw_key="idem-key-f08f-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-16-0840000000", "applicant": {"e": 16}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-16-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]
    await pool.execute(
        "UPDATE garuda_orders SET checkout_expires_at = now() - interval '1 hour' WHERE order_id = $1",
        order_id,
    )
    repository._provider.charge_confirmation_override = ChargeConfirmation(
        confirmed_unpaid=False, provider_charge_id="inv-f08-late", provider_status="PAID"
    )

    from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

    await reconcile_expired_checkouts(pool, repository, limit=10)
    assert (
        await pool.fetchval(
            "SELECT late_case_open FROM garuda_orders WHERE order_id = $1", order_id
        )
        is True
    )

    transition = await repository.handle_paid_event(
        NormalizedPaidEvent(
            provider_event_id="evt-paid-f08-late",
            provider_charge_id="inv-f08-late",
            provider_session_id=f"sess-{order_id}",
            amount_idr=body["price_idr"],
            currency="IDR",
        ),
        canonical_payload_sha256=b"\x16" * 32,
    )
    assert transition == "OP-02"

    state, late_open, resolution = await pool.fetchrow(
        "SELECT state, late_case_open, late_case_resolution FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert state == "paid"
    assert late_open is False
    assert resolution == "honoured"


@pytest.mark.asyncio
async def test_a_paid_order_that_never_had_a_late_case_records_no_resolution(pool, repository):
    """INNOCENCE control for the close above: `CASE WHEN late_case_open` reads
    the OLD row, so an order that never had a case must not come out of OP-02
    wearing a resolution for a case that never existed -- migration 284's CHECK
    admits `(open FALSE, resolution NOT NULL)` only as the shape of a case that
    was really closed."""

    key_digest = scoped_key_sha256(
        actor="actor-17", operation="createOrderFromCheck", raw_key="idem-key-f08g-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-17-0840000000", "applicant": {"e": 17}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-17-0840000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]

    transition = await repository.handle_paid_event(
        NormalizedPaidEvent(
            provider_event_id="evt-paid-no-case",
            provider_charge_id="inv-no-case",
            provider_session_id=f"sess-{order_id}",
            amount_idr=body["price_idr"],
            currency="IDR",
        ),
        canonical_payload_sha256=b"\x17" * 32,
    )
    assert transition == "OP-02"

    state, late_open, resolution = await pool.fetchrow(
        "SELECT state, late_case_open, late_case_resolution FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert state == "paid"
    assert late_open is False
    assert resolution is None


@pytest.mark.asyncio
async def test_refunding_an_op_f05_case_never_moves_the_order_out_of_failed(pool, repository):
    """The guilt half the suite was missing (ledger row
    `garuda-resolve-late-order-state-guard-is-half-unpinned`).

    `resolve_late_order` writes `refunded` only when the resolution is
    `refunded_in_full` AND the order is still `awaiting_payment` — the OP-F08
    shape, the only late case that sits on a LIVE order. Both halves of that
    guard could be deleted with the whole suite still green (measured:
    `19 passed`, the untouched baseline), and the consequence is not cosmetic:
    an OP-F05 case has a real charge id, so `provider.refund` SUCCEEDS, and the
    state write that would follow is one the DB trigger forbids
    (`guard_garuda_order_state_transition` raises on `failed -> refunded`) —
    a 500 on a staff action AFTER the money left.
    """

    key_digest = scoped_key_sha256(
        actor="actor-f05-guard", operation="createOrderFromCheck", raw_key="idem-key-f05g-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-f05g-000000", "applicant": {"e": 21}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-f05g-000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]

    transition = await repository.handle_failure_event(
        NormalizedFailureEvent(
            provider_event_id="evt-fail-f05g",
            provider_session_id=f"sess-{order_id}",
            failure=classify(FailureOutcome.DECLINED_BY_ISSUER),
        ),
        canonical_payload_sha256=b"\x21" * 32,
    )
    assert transition == "OP-03"

    transition2 = await repository.handle_paid_event(
        NormalizedPaidEvent(
            provider_event_id="evt-late-paid-f05g",
            provider_charge_id="charge-late-f05g",
            provider_session_id=f"sess-{order_id}",
            amount_idr=body["price_idr"],
            currency="IDR",
        ),
        canonical_payload_sha256=b"\x22" * 32,
    )
    assert transition2 == "OP-F05"

    resolve_key = scoped_key_sha256(
        actor="staff-f05-guard", operation="resolveLateOrder", raw_key="idem-key-resolve-f05g"
    )
    resolve_payload = canonical_payload_sha256(
        {"order_id": order_id, "resolution": "refunded_in_full", "staff_reference": "case-f05g"}
    )
    # No exception escapes: with either half of the guard removed this call
    # reaches the forbidden state write and the trigger raises through it.
    resolution_body, replayed = await repository.resolve_late_order(
        order_id=order_id,
        resolution="refunded_in_full",
        staff_reference="case-f05g",
        idempotency_key_sha256=resolve_key,
        canonical_payload_sha256=resolve_payload,
    )
    assert replayed is False
    assert resolution_body["resolution"] == "refunded_in_full"
    # The money DID leave — this is not a test about refusing to refund.
    assert repository._provider.refund_calls == ["charge-late-f05g"]

    state_after, late_open_after = await pool.fetchrow(
        "SELECT state, late_case_open FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert state_after == "failed", (
        "an OP-F05 order left its terminal state on a refund — the state write "
        "is for OP-F08 (`awaiting_payment`) only"
    )
    assert late_open_after is False

    # ...and the OP-F08-only journal row is absent, which is the same guard
    # read from the append-only side rather than from the row.
    moved_events = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal WHERE aggregate_id = $1 "
        "AND event_name = 'payment.refunded_after_late_case'",
        order_id,
    )
    assert moved_events == 0


@pytest.mark.asyncio
async def test_honouring_a_paid_order_releases_against_the_payment_not_the_resolution(
    pool, repository
):
    """The half of the cure that is not a refusal.

    `practice_release` is claimed by `garuda_practices.source_paid_journal_event_id`,
    which only ever holds a `payment.paid` event id. Enqueuing it against the
    RESOLUTION event produced a job no practice could match — `PracticeNotMinted`
    on every drain until exhaustion. For an order that IS paid (the OP-08 shape:
    a duplicate charge opens a case on an order already paid) the right id
    exists, so the job is enqueued against THAT, and `enqueue_outbox`'s
    `ON CONFLICT DO NOTHING` means the release OP-02 already queued is not
    duplicated: one job, pointing at the payment.
    """

    key_digest = scoped_key_sha256(
        actor="actor-h1", operation="createOrderFromCheck", raw_key="idem-key-hon-0001"
    )
    payload_digest = canonical_payload_sha256(
        {"result_id": "result-hon-0000000", "applicant": {"e": 31}}
    )
    body, _ = await repository.create_order_and_checkout(
        result_id="result-hon-0000000",
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=key_digest,
        canonical_payload_sha256=payload_digest,
    )
    order_id = body["order_id"]

    assert (
        await repository.handle_paid_event(
            NormalizedPaidEvent(
                provider_event_id="evt-paid-hon",
                provider_charge_id="charge-hon-first",
                provider_session_id=f"sess-{order_id}",
                amount_idr=body["price_idr"],
                currency="IDR",
            ),
            canonical_payload_sha256=b"\x31" * 32,
        )
        == "OP-02"
    )
    paid_event_id = await pool.fetchval(
        "SELECT event_id FROM garuda_order_journal WHERE aggregate_id = $1 "
        "AND event_name = 'payment.paid'",
        order_id,
    )

    # A SECOND charge on the paid order: OP-08 opens the remediation case.
    assert (
        await repository.handle_paid_event(
            NormalizedPaidEvent(
                provider_event_id="evt-paid-hon-dup",
                provider_charge_id="charge-hon-duplicate",
                provider_session_id=f"sess-{order_id}",
                amount_idr=body["price_idr"],
                currency="IDR",
            ),
            canonical_payload_sha256=b"\x32" * 32,
        )
        == "OP-08"
    )

    resolve_key = scoped_key_sha256(
        actor="staff-h1", operation="resolveLateOrder", raw_key="idem-key-hon-resolve"
    )
    resolve_payload = canonical_payload_sha256(
        {"order_id": order_id, "resolution": "honoured", "staff_reference": "case-hon"}
    )
    resolution_body, _replayed = await repository.resolve_late_order(
        order_id=order_id,
        resolution="honoured",
        staff_reference="case-hon",
        idempotency_key_sha256=resolve_key,
        canonical_payload_sha256=resolve_payload,
    )
    assert resolution_body["resolution"] == "honoured"

    release_jobs = await pool.fetch(
        "SELECT journal_event_id FROM garuda_order_outbox WHERE order_id = $1 "
        "AND job_type = 'practice_release'",
        order_id,
    )
    assert [r["journal_event_id"] for r in release_jobs] == [paid_event_id], (
        "the release must point at the payment that authorized the practice — a job "
        "against the resolution event matches no practice and dies on every drain"
    )
    # ...and the practice it names actually exists, which is the property the
    # handler's lookup needs and the old code could never satisfy.
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM garuda_practices WHERE source_paid_journal_event_id = $1",
            paid_event_id,
        )
        == 1
    )


# ---- resumeOrderCheckout: tracker "Pay now" (owner decision 2026-11-18) ----
#
# The tracker re-serves the order's ONE bound provider session, read from the
# provider at request time. These tests pin the money-path promises: nothing
# is written, the URL is stored nowhere, no second session is ever created,
# and only the owning session reaches an `awaiting_payment` order.

_RESUME_URL = "https://checkout.xendit.co/web/inv-resume-fake-0001"
_GARUDA_TABLES = (
    "garuda_orders",
    "garuda_order_journal",
    "garuda_order_outbox",
    "garuda_order_idempotency",
    "garuda_payment_inbox",
)


class _ResumableProvider(_FakeProvider):
    checkout_hosts = frozenset({"checkout.xendit.co", "checkout-staging.xendit.co"})

    def __init__(self) -> None:
        super().__init__()
        self.create_calls = 0
        self.resume_calls: list[str] = []
        self.resume_answer: object = None

    async def create_checkout_session(self, *, order_id, price_idr, idempotency_key):
        self.create_calls += 1
        return await super().create_checkout_session(
            order_id=order_id, price_idr=price_idr, idempotency_key=idempotency_key
        )

    async def resume_checkout_session(self, *, provider_session_id: str):
        from backend.services.payments.port import CheckoutSessionStatus

        self.resume_calls.append(provider_session_id)
        if isinstance(self.resume_answer, Exception):
            raise self.resume_answer
        if self.resume_answer is None:
            return CheckoutSessionStatus(
                is_open=True, checkout_url=_RESUME_URL, provider_status="PENDING"
            )
        return self.resume_answer


@pytest.fixture
def resumable(pool, repository):
    provider = _ResumableProvider()
    repository._provider = provider
    repository._providers = {"xendit": provider}
    return repository, provider


async def _awaiting_order(repository, result_id: str) -> str:
    body, _ = await repository.create_order_and_checkout(
        result_id=result_id,
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=scoped_key_sha256(
            actor=result_id, operation="createOrderFromCheck", raw_key=f"idem-{result_id}"
        ),
        canonical_payload_sha256=canonical_payload_sha256({"result_id": result_id}),
    )
    assert body["order_state"] == "awaiting_payment"
    return body["order_id"]


async def _snapshot(pool) -> dict[str, str]:
    out = {}
    for table in _GARUDA_TABLES:
        out[table] = await pool.fetchval(
            f"SELECT coalesce(string_agg(row_to_json(t)::text, '|' ORDER BY row_to_json(t)::text), '') FROM {table} t"
        )
    return out


@pytest.mark.asyncio
async def test_resume_reserves_the_open_session_and_writes_nothing(pool, resumable):
    repository, provider = resumable
    order_id = await _awaiting_order(repository, "result-resume-open-000001")
    before = await _snapshot(pool)
    creates_before = provider.create_calls

    url = await repository.resume_checkout(order_id=order_id, result_id="result-resume-open-000001")
    url_again = await repository.resume_checkout(
        order_id=order_id, result_id="result-resume-open-000001"
    )

    assert url == url_again == _RESUME_URL
    assert provider.resume_calls == [f"sess-{order_id}", f"sess-{order_id}"]
    assert provider.create_calls == creates_before  # never a second session
    after = await _snapshot(pool)
    assert after == before  # no row written anywhere
    assert all(_RESUME_URL not in dump for dump in after.values())


@pytest.mark.parametrize("provider_status", ["PAID", "SETTLED", "EXPIRED", "SOMETHING_NEW"])
@pytest.mark.asyncio
async def test_resume_refuses_a_closed_session_and_never_mints_another(
    pool, resumable, provider_status
):
    from backend.services.garuda_orders.errors import CheckoutNotResumable
    from backend.services.payments.port import CheckoutSessionStatus

    repository, provider = resumable
    order_id = await _awaiting_order(repository, f"result-resume-closed-{provider_status}")
    provider.resume_answer = CheckoutSessionStatus(is_open=False, provider_status=provider_status)
    before = await _snapshot(pool)
    creates_before = provider.create_calls

    with pytest.raises(CheckoutNotResumable):
        await repository.resume_checkout(
            order_id=order_id, result_id=f"result-resume-closed-{provider_status}"
        )
    assert provider.create_calls == creates_before
    assert await _snapshot(pool) == before
    state = await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
    assert state == "awaiting_payment"


@pytest.mark.asyncio
async def test_resume_after_the_webhook_paid_the_order_is_refused_before_the_provider(
    pool, resumable
):
    from backend.services.garuda_orders.errors import InvalidStateTransition

    repository, provider = resumable
    order_id = await _awaiting_order(repository, "result-resume-paid-0000001")
    await repository.handle_paid_event(
        NormalizedPaidEvent(
            provider_event_id="evt-resume-paid-1",
            provider_charge_id="charge-resume-1",
            provider_session_id=f"sess-{order_id}",
            amount_idr=790_000,
            currency="IDR",
        ),
        canonical_payload_sha256=b"\x01" * 32,
    )
    with pytest.raises(InvalidStateTransition):
        await repository.resume_checkout(order_id=order_id, result_id="result-resume-paid-0000001")
    assert provider.resume_calls == []


@pytest.mark.asyncio
async def test_resume_refuses_an_expired_order(pool, resumable):
    from backend.services.garuda_orders.errors import InvalidStateTransition

    repository, provider = resumable
    order_id = await _awaiting_order(repository, "result-resume-expired-0001")
    outcome = await repository.expire_if_unpaid(
        order_id=order_id, provider_session_id=f"sess-{order_id}"
    )
    assert outcome.expired is True
    with pytest.raises(InvalidStateTransition):
        await repository.resume_checkout(order_id=order_id, result_id="result-resume-expired-0001")
    assert provider.resume_calls == []


@pytest.mark.asyncio
async def test_resume_for_another_sessions_order_is_not_found(pool, resumable):
    from backend.services.garuda_orders.errors import OrderNotFound

    repository, provider = resumable
    order_id = await _awaiting_order(repository, "result-resume-owner-00001")
    with pytest.raises(OrderNotFound):
        await repository.resume_checkout(order_id=order_id, result_id="result-resume-intruder-1")
    with pytest.raises(OrderNotFound):
        await repository.resume_checkout(
            order_id="ord_does_not_exist", result_id="result-resume-owner-00001"
        )
    assert provider.resume_calls == []


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://checkout.xendit.co/web/inv-1",
        "https://checkout.xendit.co.example.net/web/inv-1",
        "https://checkout.xendit.co@example.net/web/inv-1",
        "https://checkout.xendit.co:8443/web/inv-1",
        "javascript:alert(1)",
        "",
    ],
)
@pytest.mark.asyncio
async def test_resume_refuses_a_url_off_the_provider_checkout_hosts(pool, resumable, bad_url):
    from backend.services.garuda_orders.errors import PaymentProviderUnavailable
    from backend.services.payments.port import CheckoutSessionStatus

    repository, provider = resumable
    order_id = await _awaiting_order(repository, "result-resume-badurl-0001")
    provider.resume_answer = CheckoutSessionStatus(
        is_open=True, checkout_url=bad_url, provider_status="PENDING"
    )
    with pytest.raises(PaymentProviderUnavailable):
        await repository.resume_checkout(order_id=order_id, result_id="result-resume-badurl-0001")


@pytest.mark.asyncio
async def test_resume_provider_error_is_unavailable_and_writes_nothing(pool, resumable):
    from backend.services.garuda_orders.errors import PaymentProviderUnavailable

    repository, provider = resumable
    order_id = await _awaiting_order(repository, "result-resume-error-00001")
    provider.resume_answer = RuntimeError("provider transport down")
    before = await _snapshot(pool)
    with pytest.raises(PaymentProviderUnavailable):
        await repository.resume_checkout(order_id=order_id, result_id="result-resume-error-00001")
    assert await _snapshot(pool) == before


@pytest.mark.asyncio
async def test_resume_on_an_adapter_without_the_capability_is_not_resumable(pool, repository):
    from backend.services.garuda_orders.errors import CheckoutNotResumable

    # The plain fake, like Midtrans, has no `resume_checkout_session`.
    order_id = await _awaiting_order(repository, "result-resume-nocap-00001")
    with pytest.raises(CheckoutNotResumable):
        await repository.resume_checkout(order_id=order_id, result_id="result-resume-nocap-00001")


# --- "Pay again": a closed (expired / failed) order does not block a new one
# for the same check. The live-order unique index covers created /
# awaiting_payment / paid only, so createOrderFromCheck with a fresh key
# inserts order B with its own provider session and leaves order A untouched.


async def _order_a_row_and_journal(pool, order_id: str) -> tuple[str, str]:
    row = await pool.fetchval(
        "SELECT row_to_json(o)::text FROM garuda_orders o WHERE order_id = $1", order_id
    )
    journal = await pool.fetchval(
        "SELECT coalesce(string_agg(row_to_json(j)::text, '|' ORDER BY row_to_json(j)::text), '') "
        "FROM garuda_order_journal j WHERE aggregate_id = $1",
        order_id,
    )
    return row, journal


async def _create_for(repository, result_id: str, raw_key: str):
    return await repository.create_order_and_checkout(
        result_id=result_id,
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=scoped_key_sha256(
            actor=result_id, operation="createOrderFromCheck", raw_key=raw_key
        ),
        canonical_payload_sha256=canonical_payload_sha256({"result_id": result_id}),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("closed_state", ["expired", "failed"])
async def test_a_closed_order_lets_the_same_check_open_a_new_order(pool, repository, closed_state):
    result_id = f"result-again-{closed_state}-00001"
    body_a, _ = await _create_for(repository, result_id, f"idem-again-a-{closed_state}")
    order_a = body_a["order_id"]

    if closed_state == "failed":
        transition = await repository.handle_failure_event(
            NormalizedFailureEvent(
                provider_event_id=f"evt-again-fail-{closed_state}",
                provider_session_id=f"sess-{order_a}",
                failure=classify(FailureOutcome.DECLINED_BY_ISSUER),
            ),
            canonical_payload_sha256=b"\x07" * 32,
        )
        assert transition == "OP-03"
    else:
        await pool.execute(
            "UPDATE garuda_orders SET checkout_expires_at = now() - interval '1 hour' WHERE order_id = $1",
            order_a,
        )
        from backend.services.garuda_orders.reconciliation import reconcile_expired_checkouts

        summary = await reconcile_expired_checkouts(pool, repository, limit=10)
        assert summary.expired == 1
    assert (
        await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_a)
        == closed_state
    )
    before = await _order_a_row_and_journal(pool, order_a)

    body_b, replayed = await _create_for(repository, result_id, f"idem-again-b-{closed_state}")

    assert replayed is False
    assert body_b["order_id"] != order_a
    assert body_b["order_state"] == "awaiting_payment"
    rows = await pool.fetch(
        "SELECT order_id, state, provider_session_id FROM garuda_orders "
        "WHERE result_id_ref = $1 ORDER BY created_at",
        result_id,
    )
    assert [r["state"] for r in rows] == [closed_state, "awaiting_payment"]
    assert rows[1]["provider_session_id"] == f"sess-{body_b['order_id']}"
    assert rows[1]["provider_session_id"] != rows[0]["provider_session_id"]
    # A's row (late-case fields included), and A's journal, are byte-identical.
    assert await _order_a_row_and_journal(pool, order_a) == before


@pytest.mark.asyncio
async def test_a_live_order_is_returned_not_duplicated_when_pay_again_is_attempted(
    pool, repository
):
    """Innocence: with A still awaiting_payment the same call yields A, no B."""
    result_id = "result-again-live-0000001"
    body_a, _ = await _create_for(repository, result_id, "idem-again-live-a")
    body_b, _ = await _create_for(repository, result_id, "idem-again-live-b")
    assert body_b["order_id"] == body_a["order_id"]
    count = await pool.fetchval(
        "SELECT count(*) FROM garuda_orders WHERE result_id_ref = $1", result_id
    )
    assert count == 1


# --- Xendit event identity carries the lifecycle status ------------------------
#
# Events here are built THROUGH `XenditPaymentProvider.parse_event` from
# realistic callback bodies, not hand-invented ids: the defect lived in the
# adapter's identity, so a hand-built event would have hidden it.


def _xendit_event(body: dict):
    import json

    import httpx

    from backend.services.payments.xendit import XenditFeeConfig, XenditPaymentProvider

    adapter = XenditPaymentProvider(
        secret_key="xnd_development_fake_key_for_tests",  # pragma: allowlist secret
        callback_verification_token="fake-token",  # pragma: allowlist secret
        public_base_url="https://example.com",
        fee_config=XenditFeeConfig(percentage_bps=350, fixed_idr=6000),
        client=httpx.AsyncClient(),
    )
    raw = json.dumps(body).encode()
    return adapter.parse_event(raw_body=raw, headers={}), raw


def _digest(raw: bytes) -> bytes:
    import hashlib

    return hashlib.sha256(raw).digest()


@pytest.mark.asyncio
async def test_xendit_late_payment_after_expiry_is_a_late_case_not_a_duplicate(pool, repository):
    order_id = await _awaiting_order(repository, "result-xid-late-000001")
    price = await pool.fetchval("SELECT price_idr FROM garuda_orders WHERE order_id = $1", order_id)
    invoice = f"sess-{order_id}"

    expired, raw_e = _xendit_event({"id": invoice, "status": "EXPIRED"})
    assert (
        await repository.handle_failure_event(expired, canonical_payload_sha256=_digest(raw_e))
        == "OP-03"
    )
    assert (
        await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
        == "failed"
    )

    paid, raw_p = _xendit_event(
        {"id": invoice, "status": "PAID", "paid_amount": price, "currency": "IDR"}
    )
    assert (
        await repository.handle_paid_event(paid, canonical_payload_sha256=_digest(raw_p))
        == "OP-F05"
    )
    state, late_open = await pool.fetchrow(
        "SELECT state, late_case_open FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert (state, late_open) == ("failed", True)
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM garuda_order_outbox WHERE order_id = $1 "
            "AND job_type = 'staff_page_late_paid_after_terminal'",
            order_id,
        )
        == 1
    )


@pytest.mark.asyncio
async def test_xendit_refund_after_paid_runs_the_refund_handler_not_a_duplicate(pool, repository):
    order_id = await _awaiting_order(repository, "result-xid-refund-00001")
    price = await pool.fetchval("SELECT price_idr FROM garuda_orders WHERE order_id = $1", order_id)
    invoice = f"sess-{order_id}"

    paid, raw_p = _xendit_event(
        {"id": invoice, "status": "PAID", "paid_amount": price, "currency": "IDR"}
    )
    assert (
        await repository.handle_paid_event(paid, canonical_payload_sha256=_digest(raw_p)) == "OP-02"
    )

    refund, raw_r = _xendit_event({"id": invoice, "status": "REFUNDED", "refund_id": "rfd-xid-1"})
    assert (
        await repository.handle_refund_event(refund, canonical_payload_sha256=_digest(raw_r))
        == "OP-06"
    )
    assert (
        await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
        == "refunded"
    )


@pytest.mark.asyncio
async def test_xendit_exact_redeliveries_are_still_duplicates(pool, repository):
    # PAID twice
    paid_order = await _awaiting_order(repository, "result-xid-dup-paid-001")
    price = await pool.fetchval(
        "SELECT price_idr FROM garuda_orders WHERE order_id = $1", paid_order
    )
    paid, raw_p = _xendit_event(
        {"id": f"sess-{paid_order}", "status": "PAID", "paid_amount": price, "currency": "IDR"}
    )
    assert (
        await repository.handle_paid_event(paid, canonical_payload_sha256=_digest(raw_p)) == "OP-02"
    )
    assert (
        await repository.handle_paid_event(paid, canonical_payload_sha256=_digest(raw_p)) == "OP-09"
    )

    # EXPIRED twice
    exp_order = await _awaiting_order(repository, "result-xid-dup-exp-0001")
    expired, raw_e = _xendit_event({"id": f"sess-{exp_order}", "status": "EXPIRED"})
    assert (
        await repository.handle_failure_event(expired, canonical_payload_sha256=_digest(raw_e))
        == "OP-03"
    )
    assert (
        await repository.handle_failure_event(expired, canonical_payload_sha256=_digest(raw_e))
        == "OP-09"
    )

    # the same refund twice
    ref_order = await _awaiting_order(repository, "result-xid-dup-ref-0001")
    ref_price = await pool.fetchval(
        "SELECT price_idr FROM garuda_orders WHERE order_id = $1", ref_order
    )
    rpaid, raw_rp = _xendit_event(
        {"id": f"sess-{ref_order}", "status": "PAID", "paid_amount": ref_price, "currency": "IDR"}
    )
    await repository.handle_paid_event(rpaid, canonical_payload_sha256=_digest(raw_rp))
    refund, raw_r = _xendit_event(
        {"id": f"sess-{ref_order}", "status": "REFUNDED", "refund_id": "rfd-dup-1"}
    )
    assert (
        await repository.handle_refund_event(refund, canonical_payload_sha256=_digest(raw_r))
        == "OP-06"
    )
    assert (
        await repository.handle_refund_event(refund, canonical_payload_sha256=_digest(raw_r))
        == "OP-09"
    )


@pytest.mark.asyncio
async def test_xendit_original_paid_after_out_of_order_refund_is_not_a_late_case(pool, repository):
    order_id = await _awaiting_order(repository, "result-xid-oop-refund-01")
    price = await pool.fetchval("SELECT price_idr FROM garuda_orders WHERE order_id = $1", order_id)
    invoice = f"sess-{order_id}"

    refund, raw_r = _xendit_event({"id": invoice, "status": "REFUNDED", "refund_id": "rfd-oop-1"})
    assert (
        await repository.handle_refund_event(refund, canonical_payload_sha256=_digest(raw_r))
        == "OP-05"
    )
    assert (
        await pool.fetchval(
            "SELECT provider_charge_id FROM garuda_orders WHERE order_id = $1", order_id
        )
        == invoice
    )
    jobs_before = await pool.fetch(
        "SELECT job_type FROM garuda_order_outbox WHERE order_id = $1 ORDER BY job_type", order_id
    )

    paid, raw_p = _xendit_event(
        {"id": invoice, "status": "PAID", "paid_amount": price, "currency": "IDR"}
    )
    assert (
        await repository.handle_paid_event(paid, canonical_payload_sha256=_digest(raw_p)) == "OP-09"
    )
    state, late_open, late_charge = await pool.fetchrow(
        "SELECT state, late_case_open, late_case_charge_id FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert (state, late_open, late_charge) == ("refunded", False, None)
    jobs_after = await pool.fetch(
        "SELECT job_type FROM garuda_order_outbox WHERE order_id = $1 ORDER BY job_type", order_id
    )
    assert [j["job_type"] for j in jobs_after] == [j["job_type"] for j in jobs_before]
    assert "staff_page_late_paid_after_refund" not in [j["job_type"] for j in jobs_after]


@pytest.mark.asyncio
async def test_refunded_order_paid_with_a_different_charge_is_still_a_late_case(pool, repository):
    from backend.services.payments.port import NormalizedPaidEvent

    order_id = await _awaiting_order(repository, "result-xid-oop-refund-02")
    price = await pool.fetchval("SELECT price_idr FROM garuda_orders WHERE order_id = $1", order_id)
    invoice = f"sess-{order_id}"

    refund, raw_r = _xendit_event({"id": invoice, "status": "REFUNDED", "refund_id": "rfd-oop-2"})
    assert (
        await repository.handle_refund_event(refund, canonical_payload_sha256=_digest(raw_r))
        == "OP-05"
    )

    other = NormalizedPaidEvent(
        provider_event_id="evt-independent-new-money-1",
        provider_charge_id="charge-independent-new-money-1",
        provider_session_id=invoice,
        amount_idr=price,
        currency="IDR",
    )
    assert (
        await repository.handle_paid_event(other, canonical_payload_sha256=_digest(b"independent"))
        == "OP-F04"
    )
    state, late_open, late_charge = await pool.fetchrow(
        "SELECT state, late_case_open, late_case_charge_id FROM garuda_orders WHERE order_id = $1",
        order_id,
    )
    assert (state, late_open, late_charge) == ("refunded", True, "charge-independent-new-money-1")
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM garuda_order_outbox WHERE order_id = $1 "
            "AND job_type = 'staff_page_late_paid_after_refund'",
            order_id,
        )
        == 1
    )


# ---- Midtrans `deny` is one refused card attempt, not the end of the order ----


async def _midtrans_order(repository, tag):
    body, _ = await _create_for(repository, f"result-deny-{tag}-00001", f"idem-deny-{tag}")
    return body["order_id"], body["price_idr"]


def _deny_event(order_id, *, event_id="txn-deny-1:deny:202", retryable=True):
    return NormalizedFailureEvent(
        provider_event_id=event_id,
        provider_session_id=f"sess-{order_id}",
        failure=classify(FailureOutcome.DECLINED_BY_ISSUER),
        attempt_only_while_checkout_open=retryable,
    )


async def _outbox_jobs(pool, order_id):
    rows = await pool.fetch(
        "SELECT job_type FROM garuda_order_outbox WHERE order_id = $1 "
        "AND job_type <> 'checkout_ready_email' ORDER BY 1",
        order_id,
    )
    return [r["job_type"] for r in rows]


@pytest.mark.asyncio
async def test_deny_inside_the_checkout_window_keeps_the_order_awaiting_payment(pool, repository):
    order_id, _ = await _midtrans_order(repository, "in")

    transition = await repository.handle_failure_event(
        _deny_event(order_id), canonical_payload_sha256=b"\x21" * 32
    )

    assert transition == "ATTEMPT_DECLINED"
    assert (
        await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
        == "awaiting_payment"
    )
    assert await _outbox_jobs(pool, order_id) == []  # no failure e-mail, no staff page
    # No journal row at all for the attempt (OP-07 is the browser observation).
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM garuda_order_journal WHERE aggregate_id = $1 "
            "AND (event_name = 'payment.attempt_declined' OR transition_id = 'OP-07')",
            order_id,
        )
        == 0
    )
    assert (
        await pool.fetchval(
            "SELECT outcome || ':' || coalesce(transition_id, 'NULL') FROM garuda_payment_inbox "
            "WHERE provider_event_id = 'txn-deny-1:deny:202'"
        )
        == "committed:NULL"
    )


@pytest.mark.asyncio
async def test_deny_then_settlement_ends_paid_with_no_late_case(pool, repository):
    order_id, price = await _midtrans_order(repository, "pay")
    await repository.handle_failure_event(
        _deny_event(order_id), canonical_payload_sha256=b"\x22" * 32
    )

    transition = await repository.handle_paid_event(
        NormalizedPaidEvent(
            provider_event_id="txn-retry-1:paid",
            provider_charge_id="txn-retry-1",
            provider_session_id=f"sess-{order_id}",
            amount_idr=price,
            currency="IDR",
        ),
        canonical_payload_sha256=b"\x23" * 32,
    )

    assert transition == "OP-02"
    state, late_open = await pool.fetchrow(
        "SELECT state, late_case_open FROM garuda_orders WHERE order_id = $1", order_id
    )
    assert (state, late_open) == ("paid", False)


@pytest.mark.asyncio
async def test_deny_after_checkout_expiry_is_terminal_as_before(pool, repository):
    order_id, _ = await _midtrans_order(repository, "late")
    await pool.execute(
        "UPDATE garuda_orders SET checkout_expires_at = now() - interval '1 minute' "
        "WHERE order_id = $1",
        order_id,
    )

    transition = await repository.handle_failure_event(
        _deny_event(order_id), canonical_payload_sha256=b"\x24" * 32
    )

    assert transition == "OP-03"
    assert (
        await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
        == "failed"
    )
    assert await _outbox_jobs(pool, order_id) == ["payment_failed_email"]


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", [FailureOutcome.EXPIRED, FailureOutcome.PROVIDER_UNAVAILABLE])
async def test_expire_and_cancel_stay_terminal_inside_the_window(pool, repository, outcome):
    order_id, _ = await _midtrans_order(repository, f"term-{outcome.value.lower()}")

    transition = await repository.handle_failure_event(
        NormalizedFailureEvent(
            provider_event_id=f"txn-term-{outcome.value}:x:407",
            provider_session_id=f"sess-{order_id}",
            failure=classify(outcome),
            attempt_only_while_checkout_open=False,
        ),
        canonical_payload_sha256=b"\x25" * 32,
    )

    assert transition == "OP-03"
    assert (
        await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
        == "failed"
    )


@pytest.mark.asyncio
async def test_a_non_midtrans_decline_is_still_terminal_inside_the_window(pool, repository):
    order_id, _ = await _midtrans_order(repository, "xnd")

    transition = await repository.handle_failure_event(
        _deny_event(order_id, event_id="evt-xnd-decline", retryable=False),
        canonical_payload_sha256=b"\x26" * 32,
    )

    assert transition == "OP-03"
    assert (
        await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id)
        == "failed"
    )


@pytest.mark.parametrize(
    "value",
    ["TKT-1", "TKT-1\n\t+62", "é日😀", "\x01\x7f", "\uffff", "TKT-1\x00", "\ud800", "\udc00 TKT-1"],
    ids=["plain", "break-tab", "multibyte", "control", "non-character", "nul", "high", "low"],
)
async def test_storable_text_agrees_with_the_database(pool, value: str) -> None:
    """The late-resolution route refuses exactly what a TEXT column cannot keep."""
    from backend.app.routers.garuda_orders_router import _storable_text

    try:
        kept = await pool.fetchval("SELECT $1::text", value) == value
    except (asyncpg.DataError, asyncpg.CharacterNotInRepertoireError, UnicodeEncodeError):
        kept = False
    assert _storable_text(value) is kept


@pytest.mark.asyncio
@pytest.mark.parametrize("stale", [(800_000, "test"), (None, None), (790_000, None)])
async def test_price_refusal_rolls_back_reservation_before_a_corrected_retry(
    pool, repository, monkeypatch, stale
):
    from backend.services.garuda_orders.errors import PriceUnresolvable
    from backend.services.garuda_orders.repository import pricing

    args = {
        "result_id": "result-quote-retry-0000001",
        "applicant": _applicant(),
        "review_confirmed": True,
        "idempotency_key_sha256": b"r" * 32,
        "canonical_payload_sha256": b"v" * 32,
    }
    with monkeypatch.context() as patch:
        patch.setattr(pricing, "price_for_case", lambda *a, **kw: stale)
        with pytest.raises(PriceUnresolvable):
            await repository.create_order_and_checkout(**args)
    assert await pool.fetchval("SELECT count(*) FROM garuda_orders") == 0
    assert await pool.fetchval("SELECT count(*) FROM garuda_order_idempotency") == 0
    args.update(canonical_payload_sha256=b"w" * 32)
    response, replay = await repository.create_order_and_checkout(**args)
    assert not replay and response["price_idr"] == 790_000
    assert await pool.fetchval("SELECT count(*) FROM garuda_orders") == 1


@pytest.mark.asyncio
async def test_parked_provider_preserves_order_reads_but_cannot_resume(pool, repository, monkeypatch):
    from unittest.mock import AsyncMock

    from backend.services.garuda_orders.errors import PaymentProviderUnavailable

    args = {
        "result_id": "result-quote-resume-000001",
        "applicant": _applicant(),
        "review_confirmed": True,
        "idempotency_key_sha256": b"q" * 32,
        "canonical_payload_sha256": b"p" * 32,
    }
    body, _ = await repository.create_order_and_checkout(**args)
    monkeypatch.setattr(repository, "_environment", "PRODUCTION")
    monkeypatch.setattr(repository, "_active_order_policy_available", AsyncMock(return_value=True))
    provider = repository.provider_for("xendit")
    resume = AsyncMock(side_effect=AssertionError("must not contact a parked provider"))
    monkeypatch.setattr(provider, "resume_checkout_session", resume, raising=False)
    with pytest.raises(PaymentProviderUnavailable):
        await repository.resume_checkout(order_id=body["order_id"], result_id=args["result_id"])
    resume.assert_not_awaited()
    for digest, replayed in ((b"q", True), (b"s", False)):
        args.update(idempotency_key_sha256=digest * 32)
        read, replay = await repository.create_order_and_checkout(**args)
        assert replay is replayed
        assert read == {**body, "checkout_url": None}
    assert await pool.fetchval("SELECT count(*) FROM garuda_orders") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("same_key", [True, False])
async def test_overlapping_checkouts_share_one_session_and_one_notice(
    pool, repository, monkeypatch, same_key
):
    provider = repository.provider_for("xendit")
    original = provider.create_checkout_session
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def delayed(**kwargs):
        calls.append(kwargs["order_id"])
        entered.set()
        await asyncio.wait_for(release.wait(), timeout=5)
        return await original(**kwargs)

    monkeypatch.setattr(provider, "create_checkout_session", delayed)

    async def submit(key):
        return await repository.create_order_and_checkout(
            result_id="result-synthetic-inflight-0001",
            applicant=_applicant(),
            review_confirmed=True,
            idempotency_key_sha256=key * 32,
            canonical_payload_sha256=b"p" * 32,
        )

    first = asyncio.create_task(submit(b"a"))
    await asyncio.wait_for(entered.wait(), timeout=5)
    # The order and reservation must be durable before the first provider call.
    assert await pool.fetchval("SELECT state FROM garuda_orders") == "created"
    second = asyncio.create_task(submit(b"a" if same_key else b"b"))
    try:
        await asyncio.sleep(0.15)
    finally:
        release.set()
    replies = await asyncio.wait_for(asyncio.gather(first, second), timeout=5)
    (initial, replay1), (copy, replay2) = replies
    assert not replay1 and replay2 is same_key
    assert initial["checkout_url"] and copy == {**initial, "checkout_url": None}
    assert calls == [initial["order_id"]]
    assert await pool.fetchval("SELECT count(*) FROM garuda_orders") == 1
    assert await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal WHERE event_name='payment.awaiting'"
    ) == 1
    assert await pool.fetchval(
        "SELECT count(*) FROM garuda_order_outbox WHERE job_type='checkout_ready_email'"
    ) == 1


@pytest.mark.asyncio
async def test_retry_with_a_new_browser_key_reuses_the_original_provider_key(
    pool, repository, monkeypatch
):
    provider = repository.provider_for("xendit")
    original = provider.create_checkout_session
    keys = []

    async def interrupted(**kwargs):
        keys.append(kwargs["idempotency_key"])
        if len(keys) == 1:
            raise TimeoutError("synthetic interruption")
        return await original(**kwargs)

    monkeypatch.setattr(provider, "create_checkout_session", interrupted)
    args = {
        "result_id": "result-synthetic-interrupt-01",
        "applicant": _applicant(),
        "review_confirmed": True,
        "canonical_payload_sha256": b"h" * 32,
    }
    with pytest.raises(PaymentProviderUnavailable):
        await repository.create_order_and_checkout(**args, idempotency_key_sha256=b"a" * 32)
    saved, _ = await repository.create_order_and_checkout(**args, idempotency_key_sha256=b"b" * 32)
    assert keys == [(b"a" * 32).hex()] * 2
    assert saved["checkout_url"] and saved["order_state"] == "awaiting_payment"
    assert await pool.fetchval("SELECT count(*) FROM garuda_orders") == 1


@pytest.mark.asyncio
async def test_cancelled_checkout_releases_its_turn_and_can_resume(pool, repository, monkeypatch):
    provider = repository.provider_for("xendit")
    entered = asyncio.Event()

    async def parked(**kwargs):
        entered.set()
        await asyncio.Event().wait()

    args = {
        "result_id": "result-synthetic-cancel-0001",
        "applicant": _applicant(),
        "review_confirmed": True,
        "idempotency_key_sha256": b"x" * 32,
        "canonical_payload_sha256": b"y" * 32,
    }
    with monkeypatch.context() as patch:
        patch.setattr(provider, "create_checkout_session", parked)
        pending = asyncio.create_task(repository.create_order_and_checkout(**args))
        await asyncio.wait_for(entered.wait(), timeout=5)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending

    assert await pool.fetchval("SELECT state FROM garuda_orders") == "created"
    assert await pool.fetchval("SELECT count(*) FROM garuda_order_outbox") == 0
    body, replay = await asyncio.wait_for(repository.create_order_and_checkout(**args), timeout=5)
    assert body["checkout_url"] and not replay
    assert await pool.fetchval("SELECT count(*) FROM garuda_order_outbox") == 1

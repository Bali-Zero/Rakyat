"""Shared fixtures for the ``visa_engine`` PR1 test suite.

Every fixture builds real ``models.py`` objects (never raw dicts left
unvalidated) so a test that wants a "guilt" case constructs an otherwise
fully-valid pack and mutates exactly the one thing under test.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio

from backend.db.migration_base import split_migration_sql
from backend.services.visa_engine import models as M
from backend.services.visa_engine.repository import VisaEngineRepository

GOLD_EFFECTIVE_AT = datetime(2026, 7, 17, 0, 0, 0, tzinfo=timezone.utc)

_OPEN_PERIOD = {"from": GOLD_EFFECTIVE_AT, "to": None}

#: Every ``HitPolicyDeclaration`` field is a JSON Schema ``const`` with no
#: Python default as of the PR1 hardening round (Codex finding 2) — every
#: builder that used to rely on ``hit_policy={}`` now spells this out.
_HIT_POLICY = {
    "hard_filter": "COLLECT_ALL",
    "eligibility": "COVER_ALL_DECLARED_PURPOSES",
    "human_review": "COLLECT_ALL",
    "ranking": "SUM_TRUE_INTEGER_WEIGHTS",
}


def make_source_record(
    *,
    source_record_id: uuid.UUID | None = None,
    source_key: str = "kepmen.2025.gr01",
) -> M.SourceRecord:
    return M.SourceRecord(
        source_record_id=source_record_id or uuid.uuid4(),
        source_key=source_key,
        version=1,
        authority_type="PRIMARY_LAW",
        status="VERIFIED",
        jurisdiction="ID",
        title="Kepmen M.IP-08.GR.01.01/2025",
        publisher="Kemenimipas",
        canonical_url="https://jdih.imipas.go.id/example",
        language="id",
        document_number=None,
        locators=[],
        content_sha256="a" * 64,
        legal_period=_OPEN_PERIOD,
        recorded_period=_OPEN_PERIOD,
        retrieved_at=GOLD_EFFECTIVE_AT,
        verified_at=GOLD_EFFECTIVE_AT,
        verified_by="analyst.a",
        supersedes_source_record_id=None,
    )


def make_product(
    *,
    product_version_id: uuid.UUID,
    source_refs: Sequence[uuid.UUID],
    product_code: str = "C1",
    covered_purposes: Sequence[str] = ("TOURISM",),
) -> M.VisaProductVersion:
    return M.VisaProductVersion(
        product_version_id=product_version_id,
        product_code=product_code,
        legacy_codes=[],
        legacy_slugs=[],
        names={"id": f"Visa {product_code}", "en": f"{product_code} product"},
        category="SHORT_STAY",
        status="ACTIVE",
        valid_period=_OPEN_PERIOD,
        covered_purposes=list(covered_purposes),
        prohibited_activities=[],
        sponsor_types=["NONE"],
        entry_policy={"entry_count": "SINGLE"},
        stay_policy={"kind": "FIXED_DAYS", "minimum_days": 30, "maximum_days": 30},
        extension_policy={"allowed": True, "maximum_extensions": 1, "days_per_extension": 30},
        clock_policy={"available": True, "anchor": "ENTRY_DATE", "checkpoints": []},
        pricing_key={"category": "visa", "item_key": f"{product_code.lower()}_tourism"},
        source_refs=list(source_refs),
        public_catalog=True,
    )


def make_support_rule(
    *,
    rule_id: str,
    product_version_ids: Sequence[uuid.UUID],
    source_refs: Sequence[uuid.UUID],
    covered_purposes: Sequence[str] = ("TOURISM",),
    when: dict | None = None,
    required_facts: Sequence[str] = ("intent.purposes",),
) -> M.Rule:
    return M.Rule(
        rule_id=rule_id,
        stage="ELIGIBILITY",
        scope="PRODUCTS",
        product_version_ids=list(product_version_ids),
        priority=100,
        valid_period=_OPEN_PERIOD,
        when=when
        or {"op": "intersects", "fact": "intent.purposes", "values": list(covered_purposes)},
        effect={
            "type": "SUPPORT",
            "reason_code": "PURPOSE_SUPPORTED",
            "covered_purposes": list(covered_purposes),
        },
        on_unknown="NEEDS_INPUT",
        required_facts=list(required_facts),
        source_refs=list(source_refs),
        explanation_key="explain.support",
        safety_critical=False,
    )


def make_rule_pack_payload(
    *,
    rules: Sequence[M.Rule],
    products: Sequence[M.VisaProductVersion],
    source_records: Sequence[M.SourceRecord],
    sequence: int = 1,
    environment: str = "TEST",
) -> M.RulePackPayload:
    return M.RulePackPayload(
        rule_pack_id=uuid.uuid4(),
        sequence=sequence,
        version="1.0.0",
        environment=environment,
        jurisdiction="ID",
        decision_domain="IMMIGRATION_VISA",
        engine_contract_version="1.0.0",
        engine_min_version="1.0.0",
        engine_max_version="1.0.0",
        valid_period=_OPEN_PERIOD,
        created_at=GOLD_EFFECTIVE_AT,
        created_by="pipeline.compiler",
        previous_payload_sha256=None if sequence == 1 else "d" * 64,
        rollback_of_payload_sha256=None,
        hit_policy=_HIT_POLICY,
        source_records=list(source_records),
        products=list(products),
        rules=list(rules),
    )


def make_rule_pack(payload: M.RulePackPayload, *, environment: str = "TEST") -> M.RulePack:
    return M.RulePack(
        canonicalization="RFC8785",
        protected={
            "domain": "balizero.visa-rulepack.v1",
            "alg": "Ed25519",
            "kid": "key-2026-07",
            "signed_at": GOLD_EFFECTIVE_AT,
            "schema_version": "1.0.0",
            "environment": environment,
        },
        payload=payload,
        payload_sha256="b" * 64,
        signature="c" * 86,
    )


def make_applicant_facts(*, assessment_id: uuid.UUID | None = None) -> M.ApplicantFacts:
    """Every one of the 46 fact paths as an ``UnknownFact`` (the simplest
    valid ``facts`` payload — proves the "all keys required, additionalProperties:
    false" shape without needing 46 different ``Known*`` builders).
    """
    unknown = {"status": "UNKNOWN", "reason": "NOT_ASKED"}
    facts = {
        "person.birth_date": unknown,
        "person.nationalities": unknown,
        "person.marital_status": unknown,
        "immigration.currently_in_indonesia": unknown,
        "immigration.current_status_code": unknown,
        "immigration.current_status_expiry": unknown,
        "immigration.last_entry_date": unknown,
        "immigration.overstay_days": unknown,
        "immigration.violation_history": unknown,
        "intent.purposes": unknown,
        "intent.stay_days": unknown,
        "intent.desired_entry_date": unknown,
        "intent.entry_pattern": unknown,
        "intent.requested_product_code": unknown,
        "work.employer_country_code": unknown,
        "work.employer_is_indonesian_entity": unknown,
        "work.serves_indonesian_clients": unknown,
        "work.indonesia_source_compensation": unknown,
        "work.indonesian_work_sponsor_confirmed": unknown,
        "work.annual_foreign_income_usd": unknown,
        "investment.pt_pma_committed": unknown,
        "investment.investment_capital_idr": unknown,
        "investment.paid_up_capital_idr": unknown,
        "investment.own_shareholding_idr": unknown,
        "investment.sponsoring_company_confirmed": unknown,
        "family.spouse_application_support_confirmed": unknown,
        "investment.proposed_role": unknown,
        "investment.investment_amount_usd": unknown,
        "family.relation_to_sponsor": unknown,
        "family.sponsor_nationalities": unknown,
        "family.sponsor_status_code": unknown,
        "family.marriage_registered": unknown,
        "family.stepchild_marriage_certificate_confirmed": unknown,
        "family.stepchild_birth_certificate_confirmed": unknown,
        "family.sponsor_permit_basis": unknown,
        "immigration.renewal_paid": unknown,
        "family.sponsor_confirmed": unknown,
        "study.level": unknown,
        "study.admission_confirmed": unknown,
        "study.sponsor_confirmed": unknown,
        "sponsor.type": unknown,
        "secondhome.bank_deposit_usd": unknown,
        "secondhome.bank_deposit_at_state_bank": unknown,
        "secondhome.bank_deposit_in_own_name": unknown,
        "secondhome.qualifying_property_value_usd": unknown,
        "secondhome.passive_monthly_income_usd": unknown,
        "process.application_channel": unknown,
        "process.wants_onshore_conversion": unknown,
        "commercial.service_fee_budget_idr": unknown,
        "commercial.wants_quote": unknown,
    }
    return M.ApplicantFacts(
        schema_version="1.0.0",
        assessment_id=assessment_id or uuid.uuid4(),
        collected_at=GOLD_EFFECTIVE_AT,
        facts=facts,
    )


def make_fingerprint(*, digest: str = "f" * 64) -> M.Fingerprint:
    return M.Fingerprint(algorithm="HMAC-SHA256", key_id="fingerprint.key.1", digest=digest)


def make_rule_pack_ref(*, rule_pack_id: uuid.UUID | None = None) -> M.RulePackRef:
    return M.RulePackRef(
        rule_pack_id=rule_pack_id or uuid.uuid4(),
        sequence=1,
        version="1.0.0",
        payload_sha256="a" * 64,
    )


def make_reason(*, code: str = "SOME_REASON") -> M.Reason:
    return M.Reason(code=code, rule_ids=["rule.some"], source_refs=[uuid.uuid4()])


def make_price_quote(
    *,
    product_version_id: uuid.UUID,
    status: str = "AVAILABLE",
) -> M.PriceQuote:
    if status == "AVAILABLE":
        return M.PriceQuote(
            quote_id=uuid.uuid4(),
            product_version_id=product_version_id,
            product_code="C1",
            status=status,
            currency="IDR",
            amount=1_500_000,
            pricing_key={"category": "visa", "item_key": "c1_tourism"},
            catalog_version="2026.07",
            catalog_sha256="a" * 64,
            row_sha256="b" * 64,
            quoted_at=GOLD_EFFECTIVE_AT,
            valid_until=None,
            reason_code="PRICE_FOUND",
        )
    return M.PriceQuote(
        quote_id=uuid.uuid4(),
        product_version_id=product_version_id,
        product_code="C1",
        status=status,
        currency="IDR",
        amount=None,
        pricing_key={"category": "visa", "item_key": "c1_tourism"},
        catalog_version=None,
        catalog_sha256=None,
        row_sha256=None,
        quoted_at=GOLD_EFFECTIVE_AT,
        valid_until=None,
        reason_code="PRICE_UNAVAILABLE",
    )


def make_candidate(*, product_version_id: uuid.UUID) -> M.Candidate:
    return M.Candidate(
        rank=1,
        product_version_id=product_version_id,
        product_code="C1",
        score=10,
        covered_purposes=["TOURISM"],
        support_rule_ids=["rule.c1.tourism.support"],
        source_refs=[uuid.uuid4()],
        reason_codes=["PURPOSE_SUPPORTED"],
    )


def make_supported_candidates_decision(*, product_version_id: uuid.UUID) -> M.Decision:
    """A ``state=SUPPORTED_CANDIDATES`` Decision — every field the state's
    ``allOf`` conditional requires, populated.
    """
    return M.Decision(
        schema_version="1.0.0",
        decision_id=uuid.uuid4(),
        public_id="a" * 16,
        state="SUPPORTED_CANDIDATES",
        effective_at=GOLD_EFFECTIVE_AT,
        observed_at=GOLD_EFFECTIVE_AT,
        evaluated_at=GOLD_EFFECTIVE_AT,
        rule_pack=make_rule_pack_ref(),
        facts_fingerprint=make_fingerprint(),
        candidates=[make_candidate(product_version_id=product_version_id)],
        missing_facts=[],
        review_reasons=[],
        no_path_reasons=[],
        outage=None,
        quotes=[make_price_quote(product_version_id=product_version_id)],
        notices=[],
        trace_sha256="e" * 64,
        decision_integrity=make_fingerprint(digest="d" * 64),
    )


@pytest.fixture
def source_record() -> M.SourceRecord:
    return make_source_record()


@pytest.fixture
def minimal_valid_pack(source_record: M.SourceRecord) -> M.RulePack:
    """One product (C1, TOURISM), one ELIGIBILITY SUPPORT rule, zero defects."""
    product_id = uuid.uuid4()
    product = make_product(
        product_version_id=product_id, source_refs=[source_record.source_record_id]
    )
    rule = make_support_rule(
        rule_id="rule.c1.tourism.support",
        product_version_ids=[product_id],
        source_refs=[source_record.source_record_id],
    )
    payload = make_rule_pack_payload(
        rules=[rule], products=[product], source_records=[source_record]
    )
    return make_rule_pack(payload)


# ---------------------------------------------------------------------------
# VisaEngineRepository (PR4) DB fixtures.
#
# ``visa_rule_packs`` is append-only (migration 250's
# ``visa_rule_packs_immutable`` trigger rejects UPDATE/DELETE), so the usual
# "per-test transaction, rollback at teardown" pattern (backend/tests/db/
# conftest.py's ``db_tx``, compliance/intel's ``db_pool``/``db_tx``) is not
# enough on its own to isolate repository tests from each other: two tests
# both writing ``environment='TEST'`` rows (the (environment, jurisdiction,
# decision_domain) space is exactly 3 x 1 x 1 possible values — see migration
# 250's CHECK constraints) with even accidentally-overlapping legal_period/
# system_period would collide on the GiST EXCLUDE constraint, one test
# poisoning another. DROP TABLE is DDL, not a row-level UPDATE/DELETE, so it
# is NOT blocked by the immutability trigger — drop-then-recreate (the
# ``visa_schema`` fixture below) is what makes a genuinely clean slate
# possible per test, mirroring backend/tests/services/crm/partners/
# conftest.py's ``db_conn`` fixture (fresh schema per test, DROP in
# teardown), rather than compliance/intel's shared-table transaction-rollback
# pattern.
#
# DB URL resolution mirrors every sibling conftest in this suite
# (compliance, intel, db/conftest.py): ``TEST_DATABASE_URL`` env var, else
# nuzantara_dev. In practice ``backend/tests/conftest.py`` (root) already
# ``setdefault``s ``TEST_DATABASE_URL`` to ``nuzantara_test`` before this
# module is ever imported, so the literal nuzantara_dev fallback below is
# dead code in a normal suite run — kept only for convention-consistency
# with the sibling conftests. Because this fixture DROPs and recreates two
# whole tables, a manual/local run of just this file MUST NOT be pointed at
# a shared DB holding real data: export TEST_DATABASE_URL to a disposable
# database with migration 250's forward SQL reachable (this fixture applies
# it itself — the target DB does not need to pre-exist).
# ---------------------------------------------------------------------------

_DEFAULT_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://nuzantara@localhost:5432/nuzantara_test",
)

_BACKEND_DIR = Path(__file__).resolve().parents[3]
_MIGRATION_250_PATH = _BACKEND_DIR / "db" / "migrations_v2" / "250_visa_engine_core.sql"
_MIGRATION_251_PATH = _BACKEND_DIR / "db" / "migrations_v2" / "251_visa_activation_writer.sql"
_MIGRATION_253_PATH = (
    _BACKEND_DIR / "db" / "migrations_v2" / "253_visa_activation_writer_hardening.sql"
)
_MIGRATION_254_PATH = (
    _BACKEND_DIR / "db" / "migrations_v2" / "254_visa_activation_system_period_infinity_guard.sql"
)
_MIGRATION_267_PATH = _BACKEND_DIR / "db" / "migrations_v2" / "267_visa_replace_activation_set.sql"

# STEP-6b gate round-2 fix (2026-07-20): migration 252 adds
# ``visa_decisions.rule_pack_id`` / ``.ruleset_activation_id`` FKs onto the
# two tables migration 250's rollback drops below. In CI (and any local run
# pointed at a DB where migration 252 has already been applied end-to-end,
# e.g. via ``python -m backend.db.migrate apply-all``), those FK
# constraints are permanently present on the SHARED ``nuzantara_test``
# database this fixture's ``rollback_250`` targets -- migration 250's own
# rollback (correctly) predates 252 and knows nothing about them, so its
# bare ``DROP TABLE IF EXISTS visa_ruleset_activations`` /
# ``visa_rule_packs`` fails with
# ``asyncpg.exceptions.DependentObjectsStillExistError`` the moment 252 is
# present downstream. Dropping just the two FK CONSTRAINTs first (never the
# ``visa_decisions`` table or its rows) is a no-op when 252 hasn't been
# applied (``IF EXISTS`` throughout, table-and-constraint both) and
# resolves the dependency the rest of the time. Never edit migration 250's
# own rollback SQL for this -- 250/251 are already-merged and out of scope
# here; this is test-fixture-local defensive cleanup only. Safe because no
# other test in this suite reads ``visa_decisions`` off the shared
# ``nuzantara_test``/``nuzantara_dev`` DB (test_write_substrate.py's own
# migration-252 tests run against a private throwaway database instead —
# see that file's module docstring).
_DROP_MIGRATION_252_FK_DEPENDENCIES_SQL = """
ALTER TABLE IF EXISTS public.visa_decisions
    DROP CONSTRAINT IF EXISTS visa_decisions_ruleset_activation_id_fkey;
ALTER TABLE IF EXISTS public.visa_decisions
    DROP CONSTRAINT IF EXISTS visa_decisions_rule_pack_id_fkey;
"""


async def tables_exist(conn: asyncpg.Connection, *table_names: str) -> bool:
    """True iff every named table in the ``public`` schema currently exists.

    Shared home for a guard three fixtures in this directory need, so the fourth
    does not have to rediscover it. Migrations after 252 are NOT written to the
    "safe regardless of current state" standard 250-257 are: several statements in
    264 are bare ``ALTER TABLE`` / ``DROP TRIGGER ... ON <table>`` / ``CREATE
    TRIGGER`` forms that require their target table to already exist (Postgres has
    no ``ALTER TABLE IF EXISTS ... DROP COLUMN IF EXISTS``). On a shared xdist-worker
    clone another file may have torn one of those tables down without restoring it,
    so running such a rollback unconditionally raises ``UndefinedTableError`` instead
    of being a no-op. Guard with this, and check only the tables that migration's own
    SQL touches unconditionally.

    ``test_shadow_evidence.py`` carries its own private copy of this predicate,
    written first; it is deliberately left alone here (it is green and its xdist
    interactions cannot be exercised outside a full ``visa_engine/`` run) rather than
    refactored from under a working fixture.
    """
    return bool(
        await conn.fetchval(
            "SELECT bool_and(to_regclass('public.' || name) IS NOT NULL) "
            "FROM unnest($1::text[]) AS name",
            list(table_names),
        )
    )


_MIGRATION_264_PATH = (
    _BACKEND_DIR / "db" / "migrations_v2" / "264_visa_decision_retention_policy.sql"
)


def _read_migration_264() -> tuple[str, str]:
    sql = _MIGRATION_264_PATH.read_text(encoding="utf-8")
    forward, rollback = split_migration_sql(sql)
    assert rollback, "migration 264 must carry a '-- === ROLLBACK ===' section"
    return forward, rollback


# GARUDA_VOA_RETENTION_FK_DEPENDENTS — the registry the two docstrings below
# point at. Every migration that adds an FK onto
# ``visa_decision_retention_policies`` (264) from a table OUTSIDE this
# module's own 250-266 stack belongs here, ascending by migration number.
# ``marker_table``/``marker_column`` is a column that exists iff this
# migration's forward SQL has been applied — cheap enough to poll instead of
# tracking each fixture's own bookkeeping.
#
# 2026-08-25 (PR #4902 follow-up): this registry was a single hardcoded
# migration (281) with the check and the SQL file both inlined directly in
# ``unwind_garuda_voa_retention_fk``'s body. 285 (GARUDA magic-link auth)
# added a THIRD FK onto this table and was never taught to this function —
# PR #4901 merged with two unrelated visa_engine tests red
# (DependentObjectsStillExistError) because 264's rollback carries no
# CASCADE (deliberately — see this directory's 252/264 fixture docstrings
# on why a bare DROP is the right call for THIS table specifically) and
# nothing enforced that a new dependent gets registered here. See
# ``test_visa_engine_retention_fk_registry.py`` for the tripwire that now
# catches the NEXT migration's author at authoring time instead of at
# merge time three lanes away.
_GARUDA_VOA_RETENTION_FK_DEPENDENTS: tuple[tuple[int, str, str, str], ...] = (
    (281, "281_garuda_voa_retention.sql", "garuda_voa_checks", "retention_policy_id"),
    (285, "285_garuda_magic_link.sql", "garuda_magic_link_tokens", "retention_policy_id"),
    (
        286,
        "286_garuda_voa_check_results.sql",
        "garuda_voa_check_results",
        "retention_policy_id",
    ),
    (304, "304_garuda_documents.sql", "garuda_documents", "retention_policy_id"),
    (
        313,
        "313_garuda_practice_artifacts.sql",
        "garuda_practice_artifacts",
        "retention_policy_id",
    ),
)


def _read_migration(filename: str) -> tuple[str, str]:
    sql = (_BACKEND_DIR / "db" / "migrations_v2" / filename).read_text(encoding="utf-8")
    forward, rollback = split_migration_sql(sql)
    assert rollback, f"migration {filename} must carry a '-- === ROLLBACK ===' section"
    return forward, rollback


#: The registered dependent that introduced ``policy_scope``. Its rollback
#: drops that column and re-creates 264's scope-less
#: ``EXCLUDE (environment WITH =, effective_period WITH &&)``.
_SCOPE_INTRODUCING_DEPENDENT = 281


async def _drop_policy_rows_without_a_264_shape(conn: asyncpg.Connection) -> None:
    """Delete every retention-policy row whose scope is not 264's own
    (``VISA_DECISION``), just before 281 is rolled back.

    Test files that commit GARUDA policies (``test_check_to_order_journey.py``
    seeds a GARUDA_CHECK and a GARUDA_ORDER row per test, open at the same
    instant, closed at teardown) leave rows that 281's per-scope EXCLUDE
    accepts but 264's scope-less one cannot: two TEST rows whose periods
    overlap. On an xdist worker clone that ran such a file first, 281's
    rollback then raised ``ExclusionViolationError`` and every caller of this
    unwind went red (2026-09-16, Backend Shard 3). A 264-shaped table has no
    place for another product's scope anyway -- restore used to bring such
    rows back relabelled VISA_DECISION. The rows are append-only, and
    GARUDA_CHECK rows may still be referenced from 281's own tables, which
    281's rollback drops right after; ``session_replication_role = replica``
    skips both the guard trigger and the FK triggers for this one statement.
    VISA_DECISION rows are untouched: 281's EXCLUDE already keeps them apart.
    """
    if not await conn.fetchval(
        "SELECT EXISTS (SELECT 1 FROM public.visa_decision_retention_policies "
        "WHERE policy_scope <> 'VISA_DECISION')"
    ):
        return
    async with conn.transaction():
        await conn.execute("SET LOCAL session_replication_role = replica")
        await conn.execute(
            "DELETE FROM public.visa_decision_retention_policies "
            "WHERE policy_scope <> 'VISA_DECISION'"
        )


#: PostgreSQL never reuses the attnum of a dropped column, and a table is capped at
#: 1600 of them. ``unwind_garuda_voa_retention_fk`` rolls migration 281 back (DROP of
#: the five ``garuda_voa_checks`` columns) and ``restore_garuda_voa_retention_fk``
#: replays it (ADD of the same five): every cycle burns five attnums for good, ten per
#: fixture lifecycle (setup + teardown). CI builds a fresh database per worker and
#: never notices; a PERSISTENT test database dies after ~157 setups with
#: ``TooManyColumnsError`` on whatever test runs next. Fail loudly well before that.
_GARUDA_VOA_CHECKS_ATTNUM_LIMIT = 1500

#: The five columns migration 281 adds to ``garuda_voa_checks``.
_GARUDA_VOA_281_CHECK_COLUMNS: tuple[str, ...] = (
    "environment",
    "legal_hold",
    "retention_policy_id",
    "retention_until",
    "retention_notice_acknowledged_at",
)


async def require_garuda_voa_checks_attnum_budget(
    conn: asyncpg.Connection, *, limit: int = _GARUDA_VOA_CHECKS_ATTNUM_LIMIT
) -> None:
    """``pytest.fail`` (never skip: a skip would hide the guarantee again) when
    ``garuda_voa_checks`` has already consumed more than ``limit`` attnums.

    Reads ``max(attnum)`` and the dropped-column count from ``pg_attribute`` and
    does nothing else: no DDL, no DML. Absent table: nothing to burn, passes.
    """
    row = await conn.fetchrow(
        "SELECT COALESCE(max(attnum), 0) AS max_attnum, "
        "count(*) FILTER (WHERE attisdropped) AS dropped "
        "FROM pg_attribute "
        "WHERE attrelid = to_regclass('public.garuda_voa_checks') AND attnum > 0"
    )
    max_attnum = int(row["max_attnum"]) if row is not None else 0
    dropped = int(row["dropped"]) if row is not None else 0
    if max_attnum > limit:
        pytest.fail(
            f"public.garuda_voa_checks has consumed attnum {max_attnum} "
            f"({dropped} dropped columns), above the guard of {limit} "
            "(PostgreSQL caps a table at 1600 and never reuses a dropped attnum; "
            "each unwind/restore of migration 281 burns 5). Recreate the TEST "
            "database (an operator action; do not drop the shared table)."
        )


async def _garuda_voa_281_check_state(conn: asyncpg.Connection) -> str:
    """``complete`` when all five 281 columns exist on ``garuda_voa_checks``,
    ``absent`` when none does, ``partial`` otherwise. The FK and the policy-table
    side are a separate concern: ``_reattach_garuda_voa_281`` checks them."""
    present = {
        record["column_name"]
        for record in await conn.fetch(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'garuda_voa_checks' "
            "AND column_name = ANY($1::text[])",
            list(_GARUDA_VOA_281_CHECK_COLUMNS),
        )
    }
    if not present:
        return "absent"
    return "complete" if present == set(_GARUDA_VOA_281_CHECK_COLUMNS) else "partial"


#: (table, constraint name) of the FKs 281 puts on the policies table, with the
#: default names Postgres gave the unnamed ``REFERENCES`` clauses.
_GARUDA_281_POLICY_FKS: tuple[tuple[str, str], ...] = (
    ("garuda_voa_checks", "garuda_voa_checks_retention_policy_id_fkey"),
    (
        "garuda_voa_check_legal_hold_events",
        "garuda_voa_check_legal_hold_events_retention_policy_id_fkey",
    ),
)


async def _garuda_281_policy_fk_present(conn: asyncpg.Connection, table: str) -> bool:
    return bool(
        await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_constraint c "
            "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey) "
            "WHERE c.contype = 'f' AND c.conrelid = to_regclass($1) "
            "AND c.confrelid = to_regclass('public.visa_decision_retention_policies') "
            "AND a.attname = 'retention_policy_id')",
            f"public.{table}",
        )
    )


_GARUDA_281_FORWARD_TAIL_MARK = "CREATE INDEX idx_garuda_voa_checks_retention_purge"
_GARUDA_281_ROLLBACK_COLUMN_MARK = "ALTER TABLE public.garuda_voa_checks\n    DROP CONSTRAINT IF EXISTS garuda_voa_checks_retention_required"


def _garuda_281_sql_slices() -> tuple[str, str, str]:
    """(policy_side, forward_tail, rollback_head) cut out of 281's own SQL.

    * policy_side: forward text before its first ``ALTER TABLE public.garuda_voa_checks``
      (policy_scope, scope constraints, widened UNIQUE/EXCLUDE, guard function).
    * forward_tail: forward text from ``CREATE INDEX idx_garuda_voa_checks_retention_purge``
      on (index, bind trigger, legal-hold events table, guards, purge functions...),
      i.e. everything after the five-column block.
    * rollback_head: rollback text before the ``DROP COLUMN`` block (triggers, functions,
      events table, index), i.e. everything but the column drops and the policy side,
      which dies with the policies table.
    """
    forward_sql, rollback_sql = _read_migration("281_garuda_voa_retention.sql")
    policy_side, sep, _ = forward_sql.partition("\nALTER TABLE public.garuda_voa_checks")
    assert sep and "ADD COLUMN policy_scope" in policy_side
    assert "ADD COLUMN environment" not in policy_side
    head, mark, tail = forward_sql.partition(_GARUDA_281_FORWARD_TAIL_MARK)
    assert mark and "ADD COLUMN environment" in head
    forward_tail = mark + tail
    rollback_head, sep, _ = rollback_sql.partition(_GARUDA_281_ROLLBACK_COLUMN_MARK)
    assert sep, "migration 281's rollback no longer has its column-drop block where expected"
    return policy_side, forward_tail, rollback_head


async def _detach_garuda_voa_281(conn: asyncpg.Connection) -> bool:
    """Column-preserving stand-in for 281's rollback: run everything of it EXCEPT the
    drop of the five ``garuda_voa_checks`` columns (triggers, functions, the events
    table, the index), and drop the FK onto ``visa_decision_retention_policies``, so
    ``rollback_252``/``rollback_264`` find nothing of 281 left depending on them. No
    attnum is burned; the policy table's 281 side dies with the table itself.
    Returns True iff the FK was there to detach."""
    _, _, rollback_head = _garuda_281_sql_slices()
    detached = False
    if await conn.fetchval("SELECT to_regclass('public.garuda_voa_checks')") is not None:
        for record in await conn.fetch(
            "SELECT c.conname FROM pg_constraint c "
            "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey) "
            "WHERE c.contype = 'f' AND c.conrelid = to_regclass('public.garuda_voa_checks') "
            "AND c.confrelid = to_regclass('public.visa_decision_retention_policies') "
            "AND a.attname = 'retention_policy_id'"
        ):
            await conn.execute(
                f'ALTER TABLE public.garuda_voa_checks DROP CONSTRAINT "{record["conname"]}"'
            )
            detached = True
    await conn.execute(rollback_head)
    return detached


async def _reattach_garuda_voa_281(conn: asyncpg.Connection) -> None:
    """Counterpart of ``_detach_garuda_voa_281``, run after ``forward_264``:
    re-apply 281's policy-table side if the recreated table lacks it, its post-column
    tail if the events table is gone, and the FK if missing. Idempotent: replays
    nothing when all is in place."""
    policy_side, forward_tail, _ = _garuda_281_sql_slices()
    has_scope = await conn.fetchval(
        "SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' "
        "AND table_name = 'visa_decision_retention_policies' AND column_name = 'policy_scope'"
    )
    if not has_scope:
        await conn.execute(policy_side)
    if (
        await conn.fetchval("SELECT to_regclass('public.garuda_voa_check_legal_hold_events')")
        is None
    ):
        await conn.execute(forward_tail)
    if not await _garuda_281_policy_fk_present(conn, "garuda_voa_checks"):
        # NOT VALID only when garuda_voa_checks already holds rows bound to the policy
        # table just recreated (a test left committed bound rows); the FK still guards new rows.
        dangling = await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM public.garuda_voa_checks t "
            "WHERE t.retention_policy_id IS NOT NULL AND NOT EXISTS ("
            "SELECT 1 FROM public.visa_decision_retention_policies p "
            "WHERE p.id = t.retention_policy_id))"
        )
        await conn.execute(
            "ALTER TABLE public.garuda_voa_checks ADD CONSTRAINT "
            '"garuda_voa_checks_retention_policy_id_fkey" '
            "FOREIGN KEY (retention_policy_id) "
            "REFERENCES public.visa_decision_retention_policies (id)"
            + (" NOT VALID" if dangling else "")
        )


#: The policy guard as it was before the first unwind, per database, until it is restored.
#: 281 and 286 each carry their own body of this function, so replaying them leaves an OLD
#: one in place whenever a later migration (486) has restated the function and nothing else.
_RETENTION_GUARD = "public.guard_visa_decision_retention_policy_mutation()"
_retention_guard_before_unwind: dict[str, str] = {}


async def _remember_retention_guard(conn: asyncpg.Connection) -> None:
    body = await conn.fetchval(
        "SELECT pg_get_functiondef(p.oid) FROM pg_proc p WHERE p.oid = to_regprocedure($1)",
        _RETENTION_GUARD,
    )
    if body is not None:
        _retention_guard_before_unwind.setdefault(
            await conn.fetchval("SELECT current_database()"), body
        )


async def _restore_retention_guard(conn: asyncpg.Connection) -> None:
    body = _retention_guard_before_unwind.pop(
        await conn.fetchval("SELECT current_database()"), None
    )
    if body is not None:
        await conn.execute(body)


async def unwind_garuda_voa_retention_fk(
    conn: asyncpg.Connection, *, keep_garuda_checks_columns: bool = False
) -> bool:
    """Roll back every registered dependent migration's FK onto
    ``visa_decision_retention_policies`` (264) that is currently applied, in
    REVERSE migration-number order. Call this BEFORE any ``rollback_264`` in
    this directory's fixtures/tests. Returns ``True`` iff it actually rolled
    back at least one dependent, so the caller knows whether
    ``restore_garuda_voa_retention_fk`` is owed later.

    The rule this encodes, not just the mechanism: unwinding a migration stack
    in reverse order means honouring dependents added ABOVE you, including
    from another product's migration. Migration 264 (this repo's visa-engine)
    owns ``visa_decision_retention_policies``; later migrations from a
    DIFFERENT product (GARUDA-VOA) keep adding FKs onto it — see
    ``_GARUDA_VOA_RETENTION_FK_DEPENDENTS`` above for the live list.
    ``rollback_264``'s ``DROP TABLE`` carries no ``CASCADE``, so unless every
    registered dependent is unwound first, ``rollback_264`` fails with
    ``asyncpg.exceptions.DependentObjectsStillExistError``. Whoever adds a NEXT
    migration that FKs onto this table too registers it in
    ``_GARUDA_VOA_RETENTION_FK_DEPENDENTS`` above — one line, not a sixth call
    site taught the same lesson by hand — and
    ``test_visa_engine_retention_fk_registry.py`` fails CI at authoring time
    if that line is missing.
    """
    await require_garuda_voa_checks_attnum_budget(conn)
    unwound_any = False
    for number, filename, marker_table, marker_column in sorted(
        _GARUDA_VOA_RETENTION_FK_DEPENDENTS, key=lambda entry: entry[0], reverse=True
    ):
        applied = await conn.fetchval(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = $1 AND column_name = $2",
            marker_table,
            marker_column,
        )
        if applied:
            await _remember_retention_guard(conn)
        if applied and number == _SCOPE_INTRODUCING_DEPENDENT and keep_garuda_checks_columns:
            await _detach_garuda_voa_281(conn)
            unwound_any = True
        elif applied:
            _, rollback_sql = _read_migration(filename)
            if number == _SCOPE_INTRODUCING_DEPENDENT:
                await _drop_policy_rows_without_a_264_shape(conn)
            await conn.execute(rollback_sql)
            unwound_any = True
    return unwound_any


async def restore_garuda_voa_retention_fk(conn: asyncpg.Connection) -> None:
    """Re-apply ONLY the registered dependent migrations that are currently
    MISSING, in ASCENDING migration-number order — the companion to
    ``unwind_garuda_voa_retention_fk``. Call this AFTER ``forward_264`` has
    re-established ``visa_decision_retention_policies``.

    DELIBERATE OVERRIDE (2026-08-25, team-lead finding, PR #4902 follow-up):
    this function used to be unconditional, on the stated grounds that
    "there is no cheap 'already applied' check that isn't just re-deriving
    the caller's own bookkeeping" — true when the registry held ONE entry,
    because ``unwind``'s single aggregate ``bool`` return value was then
    unambiguous (``True`` could only mean "281 was unwound, put 281 back").
    Generalizing the registry to TWO-OR-MORE entries broke that: the
    aggregate bool can no longer say WHICH entries were actually unwound, so
    an unconditional restore can re-apply a migration ``unwind`` never
    touched (e.g. a DB where 281 is applied but 285 is not: unwind rolls
    back only 281 and returns ``True``; an unconditional restore would then
    apply BOTH forward SQLs, handing back a database carrying 285 though it
    was never live going in). ``unwind``'s own per-entry ``information_schema``
    probe already IS the cheap "already applied" check the old docstring
    said didn't exist — it just wasn't being reused on this side. Probing
    for absence here removes the asymmetry: restore now puts back exactly
    what unwind actually took away, no more, no less, regardless of how many
    entries the registry grows to.
    """
    for number, filename, marker_table, marker_column in sorted(
        _GARUDA_VOA_RETENTION_FK_DEPENDENTS, key=lambda entry: entry[0]
    ):
        if number == _SCOPE_INTRODUCING_DEPENDENT:
            # 281 adds five columns to an EXISTING table, so replaying it is the
            # one step that burns attnums for good: a no-op when it is complete,
            # and never replayed over a half-applied state (the forward would
            # raise duplicate-column and hide the real cause).
            state = await _garuda_voa_281_check_state(conn)
            if state == "partial":
                pytest.fail(
                    "garuda_voa_checks carries only some of migration 281's columns "
                    f"{_GARUDA_VOA_281_CHECK_COLUMNS}: the test database is in a state "
                    "no fixture produces. Recreate the TEST database (an operator action)."
                )
            if state == "complete":
                await _reattach_garuda_voa_281(conn)
                continue
            await require_garuda_voa_checks_attnum_budget(conn)
            forward_sql, _ = _read_migration(filename)
            await conn.execute(forward_sql)
            continue
        already_present = await conn.fetchval(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = $1 AND column_name = $2",
            marker_table,
            marker_column,
        )
        if not already_present:
            forward_sql, _ = _read_migration(filename)
            await conn.execute(forward_sql)
    await _restore_retention_guard(conn)


def _read_migration_250() -> tuple[str, str]:
    """Return (forward_sql, rollback_sql) for migration 250.

    Uses the same ``split_migration_sql`` the real migration runner
    (``backend/db/migration_base.py``) uses, so this fixture applies exactly
    what production would apply — never a hand-copied approximation.
    """
    sql = _MIGRATION_250_PATH.read_text(encoding="utf-8")
    forward, rollback = split_migration_sql(sql)
    assert rollback, "migration 250 must carry a '-- === ROLLBACK ===' section"
    return forward, rollback


def _read_migration_251() -> tuple[str, str]:
    """Return (forward_sql, rollback_sql) for migration 251 — the STEP-6a
    activation writer (``visa_activate_rule_pack`` SECURITY DEFINER function
    + the ``activated_by_principal`` column + the hardened migration-250
    trigger functions). Same ``split_migration_sql`` helper as 250's own
    reader above."""
    sql = _MIGRATION_251_PATH.read_text(encoding="utf-8")
    forward, rollback = split_migration_sql(sql)
    assert rollback, "migration 251 must carry a '-- === ROLLBACK ===' section"
    return forward, rollback


def _read_migration_253() -> tuple[str, str]:
    """Return (forward_sql, rollback_sql) for migration 253 — the STEP-6a
    FIX-ROUND hardening applied as a roll-forward correction against the
    ALREADY-APPLIED migration 251 (251 merged+deployed to prod in flawed
    form before the fix-round could land — see 253's own header). Schema-
    qualifies the four trigger functions, adds the two TRUNCATE guards, the
    two activated_by/activation_reason token-format CHECK constraints, and
    the corrected self-healing/fail-closed grant block. Same
    ``split_migration_sql`` helper as 250/251's own readers above."""
    sql = _MIGRATION_253_PATH.read_text(encoding="utf-8")
    forward, rollback = split_migration_sql(sql)
    assert rollback, "migration 253 must carry a '-- === ROLLBACK ===' section"
    return forward, rollback


def _read_migration_254() -> tuple[str, str]:
    """Return (forward_sql, rollback_sql) for migration 254 — the
    ``visa_ruleset_activations.system_period`` 'infinity'-close guard
    (roll-forward against the ALREADY-APPLIED migrations 250/251/253; see
    254's own header). Widens ``reject_visa_activation_mutation()``'s
    close-validation to reject an explicit 'infinity' upper bound (mirrors
    migration 252's identical fix for ``visa_source_records``), and adds a
    matching table CHECK constraint. Same ``split_migration_sql`` helper as
    250/251/253's own readers above."""
    sql = _MIGRATION_254_PATH.read_text(encoding="utf-8")
    forward, rollback = split_migration_sql(sql)
    assert rollback, "migration 254 must carry a '-- === ROLLBACK ===' section"
    return forward, rollback


def _read_migration_267() -> tuple[str, str]:
    """Return migration 267's atomic activation-set replacement writer."""

    sql = _MIGRATION_267_PATH.read_text(encoding="utf-8")
    forward, rollback = split_migration_sql(sql)
    assert rollback, "migration 267 must carry a '-- === ROLLBACK ===' section"
    return forward, rollback


@pytest_asyncio.fixture(scope="function")
async def db_pool() -> asyncpg.Pool:
    pool = await asyncpg.create_pool(_DEFAULT_DB_URL, min_size=1, max_size=5)
    yield pool
    await pool.close()


@pytest_asyncio.fixture(scope="function")
async def visa_schema(db_pool: asyncpg.Pool) -> None:
    """Fresh ``visa_rule_packs``/``visa_ruleset_activations`` + the STEP-6a
    activation writer for one test.

    Applies migration 250's forward SQL, then 251's, 253's, 254's, and 267's —
    same order a real deploy applies them (251 lands in the same release as
    250 per 251's own header note; 253 is the FIX-ROUND roll-forward
    correction against 251, which merged+deployed to prod in flawed form
    before the fix-round could land — see 253's own header; 254 is the
    'infinity'-close-guard roll-forward on top of 253 — see 254's own header)
    — so every test starts from a schema that includes the
    ``activated_by_principal`` column, the schema-qualified/
    ``search_path``-pinned trigger functions, the TRUNCATE guards, the
    activated_by/activation_reason token-format CHECK constraints, the
    ``visa_activate_rule_pack`` writer function, AND the
    ``system_period``-'infinity'-rejection guard (both the widened trigger
    check and the table CHECK constraint), with zero rows regardless of what
    a previous test committed.

    Setup AND teardown both roll back 254 THEN 253 THEN 251 THEN 250
    (dependency-safe reverse order — 254's rollback drops its own CHECK
    constraint and reverts the trigger function to its pre-254 (253-applied)
    body; 253's rollback drops its own TRUNCATE guards/CHECK constraints and
    reverts the four trigger functions to their pre-253 (251-applied)
    bodies; 251's rollback then drops the writer function, reverts those
    same four trigger functions further to their pre-251 bodies, and drops
    the ``activated_by_principal`` column/constraint, all while the tables
    still exist; only THEN does 250's rollback drop the tables themselves).
    251's, 253's, and 254's rollbacks use ``ALTER TABLE IF EXISTS``/
    ``DROP TRIGGER IF EXISTS``/``DROP CONSTRAINT IF EXISTS`` throughout
    specifically so calling them at setup — defensively, before any of the
    four migrations' forward SQL has ever run against a brand-new disposable
    DB — never errors on a table/trigger/constraint that doesn't exist yet.

    Also drops migration 252's two FK constraints onto these tables first
    (``_DROP_MIGRATION_252_FK_DEPENDENCIES_SQL``, no-op if 252 isn't
    present, executed just before 250's rollback in both setup and
    teardown) — see that constant's comment for why.
    """
    forward_250, rollback_250 = _read_migration_250()
    forward_251, rollback_251 = _read_migration_251()
    forward_253, rollback_253 = _read_migration_253()
    forward_254, rollback_254 = _read_migration_254()
    forward_267, rollback_267 = _read_migration_267()
    async with db_pool.acquire() as conn:
        await conn.execute(rollback_267)
        await conn.execute(rollback_254)
        await conn.execute(rollback_253)
        await conn.execute(rollback_251)
        await conn.execute(_DROP_MIGRATION_252_FK_DEPENDENCIES_SQL)
        await conn.execute(rollback_250)
        await conn.execute(forward_250)
        await conn.execute(forward_251)
        await conn.execute(forward_253)
        await conn.execute(forward_254)
        await conn.execute(forward_267)
    yield
    async with db_pool.acquire() as conn:
        await conn.execute(rollback_267)
        await conn.execute(rollback_254)
        await conn.execute(rollback_253)
        await conn.execute(rollback_251)
        await conn.execute(_DROP_MIGRATION_252_FK_DEPENDENCIES_SQL)
        await conn.execute(rollback_250)


@pytest_asyncio.fixture(scope="function")
async def repo(db_pool: asyncpg.Pool, visa_schema: None) -> VisaEngineRepository:
    return VisaEngineRepository(db_pool)


# ---------------------------------------------------------------------------
# PR4 FIX-FIRST (2026-07-19) — a SECOND pool to the SAME test DB, with the
# production jsonb/json type codec registered (mirrors
# ``backend/app/core/database.py``'s ``init_db_connection`` byte-for-byte).
# P0-1's actual bug only reproduces under THIS pool shape: asyncpg's codec
# also runs on a parameter cast with ``::jsonb``, so a Python ``str`` that is
# already ``json.dumps``-encoded gets encoded a SECOND time, landing as a
# JSONB *string* rather than an *object*. The rest of this suite's `db_pool`/
# `repo` fixtures are deliberately codec-less (the OTHER pool shape the
# repository must also stay correct against) — this fixture exists only for
# the test that needs to prove correctness against BOTH shapes at once.
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(scope="function")
async def db_pool_codec() -> asyncpg.Pool:
    async def init_db_connection(conn: asyncpg.Connection) -> None:
        await conn.set_type_codec(
            "jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog"
        )
        await conn.set_type_codec(
            "json", encoder=json.dumps, decoder=json.loads, schema="pg_catalog"
        )

    pool = await asyncpg.create_pool(
        _DEFAULT_DB_URL, min_size=1, max_size=5, init=init_db_connection
    )
    yield pool
    await pool.close()


@pytest_asyncio.fixture(scope="function")
async def repo_codec(db_pool_codec: asyncpg.Pool, visa_schema: None) -> VisaEngineRepository:
    """Same target DB/schema as ``repo`` (``visa_schema`` drops+recreates the
    tables once per test regardless of which pool fixture pulls it in), but
    reads/writes go through the codec-registered pool instead."""
    return VisaEngineRepository(db_pool_codec)

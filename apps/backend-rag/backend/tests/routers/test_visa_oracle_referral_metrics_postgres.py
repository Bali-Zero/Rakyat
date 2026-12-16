"""Exercise the shipping SQL on a throwaway database with unique cluster roles."""

import asyncio
import hashlib
import json
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest
import pytest_asyncio

from backend.db.migration_base import split_migration_sql
from backend.services.visa_engine.privacy_policy import default_policy_path

BACKEND = Path(__file__).resolve().parents[2]
MIGRATION = BACKEND / "db/migrations_v2/462_visa_referral_metrics.sql"
PROVISION = BACKEND / "scripts/visa_engine/provision_referral_capabilities.sql"
RECORD = "SELECT public.record_visa_referral_metric($1,$2,$3,$4)"
PURGE = "SELECT * FROM public.purge_visa_referral_metrics()"
pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def sandbox():
    target = urlsplit(
        os.environ.get("TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test")
    )
    # Match the other Visa PostgreSQL tests: never accept a production database.
    assert target.path.startswith(("/nuzantara_test", "/nuzantara_dev", "/visa_referral_test"))
    suffix = uuid.uuid4().hex[:12]
    database = f"referral_test_{suffix}"
    roles = {
        name: f"ref_{suffix}_{kind}"
        for name, kind in (
            ("visa_ledger_owner", "owner"),
            ("backend_rag_v2", "app"),
            ("visa_retention_executor", "retention"),
            ("nuzantara_readonly", "reader"),
        )
    }

    def dsn(name):
        return urlunsplit(target._replace(path=f"/{name}"))

    def scoped(text):
        for real, ephemeral in roles.items():
            text = text.replace(real, ephemeral)
        return text

    @asynccontextmanager
    async def session(role=None):
        conn = await asyncpg.connect(dsn(database))
        try:
            if role:
                await conn.execute(f"SET ROLE {roles[role]}")
            yield conn
        finally:
            await conn.close()

    admin = await asyncpg.connect(dsn("postgres"))
    try:
        await admin.execute(f"CREATE DATABASE {database}")
        for role in roles.values():
            await admin.execute(f"CREATE ROLE {role} NOLOGIN")
        async with session() as conn:
            await conn.execute(
                scoped("""
                GRANT CREATE ON SCHEMA public TO backend_rag_v2;
                CREATE TABLE public.visa_evaluate_idempotency(
                    key_sha256 bytea PRIMARY KEY, environment text, response_body jsonb,
                    expires_at timestamptz, completed_at timestamptz);
                CREATE TABLE public.visa_decisions(
                    decision_id uuid PRIMARY KEY, environment text, traffic_source text,
                    verdict text, engine_surface text, engine_mode text);
                ALTER TABLE public.visa_evaluate_idempotency OWNER TO visa_ledger_owner;
                ALTER TABLE public.visa_decisions OWNER TO visa_ledger_owner;
                ALTER DEFAULT PRIVILEGES FOR ROLE backend_rag_v2 IN SCHEMA public
                    GRANT SELECT, INSERT ON TABLES TO nuzantara_readonly;
            """)
            )
        async with session("backend_rag_v2") as conn:
            forward, _ = split_migration_sql(MIGRATION.read_text())
            await conn.execute(scoped(forward))
            assert not await conn.fetchval(RECORD, bytes(32), None, "displayed", "human_review")
        async with session() as conn:
            await conn.execute(scoped(PROVISION.read_text()))
        yield session
    finally:
        try:
            await admin.execute(f"DROP DATABASE IF EXISTS {database}")
            for role in roles.values():
                await admin.execute(f"DROP ROLE IF EXISTS {role}")
        finally:
            await admin.close()


async def seed(conn, verdict, traffic="real", offset=0):
    digest = hashlib.sha256(str(uuid.uuid4()).encode()).digest()
    decision = uuid.uuid4()
    await conn.execute(
        "INSERT INTO public.visa_decisions VALUES($1,'PRODUCTION',$2,$3,'RECOMMEND','ENFORCE')",
        decision,
        traffic,
        verdict,
    )
    await conn.execute(
        """INSERT INTO public.visa_evaluate_idempotency VALUES
           ($1,'PRODUCTION',$2::jsonb,now()+interval '24 hours',now()+$3*interval '1 second')""",
        digest,
        json.dumps({"decision": {"decision_id": str(decision)}}),
        float(offset),
    )
    return digest


async def test_concurrent_retries_and_expiry_keep_younger_control(sandbox):
    async with sandbox("visa_ledger_owner") as owner:
        key = await seed(owner, "NO_SUPPORTED_PATH", "synthetic_driver")

    async def record(event):
        async with sandbox("backend_rag_v2") as app:
            return await app.fetchval(RECORD, key, None, event, "filing_channel")

    results = await asyncio.gather(
        *(
            record(event)
            for event in [
                "whatsapp_opened",
                "channel_corrected",
                "whatsapp_opened",
                "channel_corrected",
            ]
        )
    )
    assert sum(results) == 2
    async with sandbox("backend_rag_v2") as app:
        assert not await app.fetchval(RECORD, key, None, "displayed", "other_no_path")
        assert not await app.fetchval(RECORD, key, None, "displayed", "filing_channel")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await app.fetch(PURGE)
    async with sandbox("visa_ledger_owner") as owner:
        assert (
            await owner.fetchval(
                "SELECT sum(count) FROM public.visa_referral_metric_buckets WHERE traffic_class='synthetic'"
            )
            == 3
        )
        policy = json.loads(default_policy_path().read_text())["referral_analytics"]
        days = await owner.fetchval(
            "SELECT extract(epoch FROM expires_at - bucket_start) / 86400 "
            "FROM public.visa_referral_metric_buckets WHERE event = 'displayed'"
        )
        assert days == policy["retention_days"] == 365
        await owner.execute("""
            UPDATE public.visa_referral_metric_dedup SET expires_at=now()-interval '1 day' WHERE event='displayed';
            UPDATE public.visa_referral_metric_buckets SET bucket_start=bucket_start-interval '366 days' WHERE event='displayed';
        """)
    async with sandbox("visa_retention_executor") as executor:
        assert tuple(await executor.fetchrow(PURGE)) == (1, 1)
        assert tuple(await executor.fetchrow(PURGE)) == (0, 0)
    async with sandbox("nuzantara_readonly") as reader:
        assert (
            await reader.fetchval("SELECT sum(count) FROM public.visa_referral_metric_buckets") == 2
        )
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await reader.fetch("SELECT * FROM public.visa_referral_metric_dedup")


async def test_supported_requires_later_distinct_persisted_decision_of_same_traffic(sandbox):
    async with sandbox("visa_ledger_owner") as owner:
        earlier = await seed(owner, "SUPPORTED_CANDIDATES", offset=-60)
        origin = await seed(owner, "HUMAN_REVIEW_REQUIRED")
        synthetic = await seed(owner, "SUPPORTED_CANDIDATES", "synthetic_gold", 60)
        later = await seed(owner, "SUPPORTED_CANDIDATES", offset=60)
    async with sandbox("backend_rag_v2") as app:
        for invalid in (earlier, origin, synthetic):
            assert not await app.fetchval(RECORD, origin, invalid, "supported", "human_review")
        assert await app.fetchval(RECORD, origin, later, "supported", "human_review")
        assert not await app.fetchval(RECORD, origin, later, "supported", "human_review")
    async with sandbox("nuzantara_readonly") as reader:
        assert (
            await reader.fetchval(
                "SELECT sum(count) FROM public.visa_referral_metric_buckets WHERE traffic_class='real'"
            )
            == 2
        )


async def test_burst_and_replays_count_each_verified_step_once_in_postgres(sandbox):
    journeys = []
    async with sandbox("visa_ledger_owner") as owner:
        for _ in range(64):
            original = await seed(owner, "NO_SUPPORTED_PATH", "synthetic_driver")
            later = await seed(owner, "SUPPORTED_CANDIDATES", "synthetic_driver", offset=60)
            journeys.append((original, later))

    events = ("whatsapp_opened", "supported", "channel_corrected", "displayed")

    async def deliver(group):
        async with sandbox("backend_rag_v2") as app:
            for original, later in group:
                for event in events:
                    outcome = later if event == "supported" else None
                    await app.fetchval(RECORD, original, outcome, event, "filing_channel")

    # Mix original and duplicate deliveries across independent connections.
    for batch in (journeys, list(reversed(journeys))):
        await asyncio.gather(*(deliver(batch[index::8]) for index in range(8)))

    async with sandbox("nuzantara_readonly") as reader:
        rows = await reader.fetch(
            "SELECT traffic_class, event, SUM(count) AS total "
            "FROM public.visa_referral_metric_buckets GROUP BY traffic_class, event"
        )
    assert {(row["traffic_class"], row["event"]): row["total"] for row in rows} == {
        ("synthetic", event): len(journeys) for event in events
    }

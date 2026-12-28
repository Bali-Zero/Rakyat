"""The one write of the match order trial, on a real Postgres with the production jsonb codec:
one row per transfer, whatever is shown later, holding a JSON object. Invented ids only.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.services.accounting import order_trial
from backend.tests.services.test_accounting_reconcile_integration import _drop_db, _fresh_db

# As in production (\\d crm_audit_log, 28 December 2026).
AUDIT_TABLE = """
CREATE TABLE crm_audit_log (
    id SERIAL PRIMARY KEY,
    entity_type VARCHAR(50) NOT NULL,
    entity_id INTEGER NOT NULL,
    change_type VARCHAR(50) NOT NULL,
    user_email VARCHAR(255) NOT NULL,
    old_state JSONB,
    new_state JSONB,
    changes JSONB,
    metadata JSONB,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def _first(invoice_id: int) -> list:
    return [SimpleNamespace(invoice_id=invoice_id)]


@pytest.mark.asyncio
async def test_a_transfer_is_written_once_with_what_it_showed_first(monkeypatch, caplog) -> None:
    monkeypatch.setattr(order_trial, "today", lambda: order_trial.LAST_DAY)
    conn, dbname, user = await _fresh_db()
    try:
        await conn.execute(AUDIT_TABLE)
        for txn_id, before, by_date in [(7, 11, 12), (7, 13, 14), (8, 11, 12)]:
            await order_trial.record_shown(
                conn,
                txn_id=txn_id,
                order=order_trial.NEAREST_DATE,
                as_before=_first(before),
                nearest_date=_first(by_date),
            )
        rows = await conn.fetch(
            "SELECT entity_type, entity_id, change_type, user_email, jsonb_typeof(new_state) AS kind,"
            " new_state->>'order' AS shown, (new_state->>'as_before')::int AS before,"
            " (new_state->>'nearest_date')::int AS by_date FROM crm_audit_log ORDER BY id"
        )
    finally:
        await _drop_db(conn, dbname, user)
    assert "not recorded" not in caplog.text
    written = ("bank_transaction", "match_order_shown", "system", "object", "nearest_date", 11, 12)
    assert [tuple(r) for r in rows] == [
        (written[0], 7, *written[1:]),
        (written[0], 8, *written[1:]),
    ]

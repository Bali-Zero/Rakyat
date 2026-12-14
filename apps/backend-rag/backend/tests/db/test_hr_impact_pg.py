"""Exercise the actual migration and atomic decisions in temporary tables only."""

import json
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException

from backend.app.routers import hr_impact as api
from backend.app.services.hr.impact import Viewer


@pytest.mark.asyncio
async def test_decision_and_scope(db_tx, monkeypatch):
    monkeypatch.setattr(api, "today", lambda: date(2026, 12, 14))
    await db_tx.execute("""
        CREATE TEMP TABLE team_members (id varchar(36) PRIMARY KEY);
        INSERT INTO team_members VALUES ('a'), ('b'), ('c');
        CREATE TEMP TABLE lead_intents
            (matched_at timestamptz, matched_client_id int, created_at timestamptz);
        CREATE TEMP TABLE portal_messages (created_at timestamptz, client_id int, direction text);
        CREATE TEMP TABLE reconciliation_log
            (confirmed_at timestamptz, practice_id int, status_after text);
        INSERT INTO lead_intents VALUES
            ('2026-10-31 16:00:00+00', 7, '2026-10-31 15:59:59+00'),
            ('2026-11-02 00:00:00+00', 7, '2026-11-01 00:00:00+00');
    """)
    path = Path(__file__).parents[2] / "db/migrations_v2/479_hr_impact_proofs.sql"
    up = path.read_text().split("-- === ROLLBACK ===")[0]
    assert up.count("CREATE TABLE IF NOT EXISTS") == 1
    await db_tx.execute(up.replace("CREATE TABLE IF NOT EXISTS", "CREATE TEMP TABLE"))
    member = Viewer("a", "b", False, 10)
    owner = Viewer("a", "b", True, 10)
    rows = "day,metric,pr,group,event_hash,value\n" + "\n".join(
        f"2026-{m}-01,portal,3,{g},{i:064x},{int(g == 'exposed' and m == '11')}"
        for i, (m, g) in enumerate(
            [("10", "exposed"), ("11", "exposed"), ("10", "control"), ("11", "control")] * 30
        )
    )
    body = api.Submission(metric="portal", pr=3, action="submit", rows=rows, attested=True)
    submitted = await api.decide("2026-11", body, member, db_tx)
    key = json.loads(submitted.body)["id"]
    verify = body.model_copy(update={"action": "verify", "record": key})
    changed = verify.model_copy(update={"rows": rows.replace(",1\n", ",0\n", 1)})
    for actor, attempt in [(member, body), (owner, changed), (Viewer("c", "b", True, 10), verify)]:
        with pytest.raises(HTTPException) as denied:
            await api.decide("2026-11", attempt, actor, db_tx)
        assert denied.value.status_code == 409
    await api.decide("2026-11", verify, owner, db_tx)
    with pytest.raises(HTTPException) as replay:
        await api.decide("2026-11", verify, owner, db_tx)
    assert replay.value.status_code == 409
    statement = json.loads((await api.statement("2026-11", member, db_tx)).body)
    assert [s["matched"] for s in statement["signals"]] == [0, 1]
    assert [s["handoffs"] for s in statement["signals"]] == [1, 1]
    assert [s["matched_day"] for s in statement["signals"]] == [1, 0]
    assert statement["records"][0]["state"] == "verified"
    assert statement["records"][0]["amount"] == 150
    other = await api.statement("2026-11", Viewer("a", "c", False, 10), db_tx)
    assert not json.loads(other.body)["records"]

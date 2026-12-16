"""Exercise the migration in transaction-scoped tables using synthetic records."""

from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException

from backend.app.services.hr import impact, impact_records, impact_statement
from backend.app.services.hr.impact_rules import RULES

MONTH = "2027-01"
LAUNCH = date(2027, 1, 1)
END = date(2027, 2, 1)
GOALS = {
    MONTH: {
        "usage": (1000, 1200),
        "contacts": (1000, 800),
        "replies": (1000, 800),
        "invitations": (1000, 1100),
        "completion": (1000, 1100),
        "passports": (0, 7000, 9000),
    }
}
MEMBER = impact.Viewer("a", "b", False, 7, LAUNCH, GOALS)
OWNER = impact.Viewer("a", "b", True, 7, LAUNCH, GOALS)
SOURCE = "SOURCE00001"
KEY = "RESULT00001"
VALUES = {"n": 7, "benefited": 1}


async def setup(db):
    await db.execute("""
      CREATE TEMP TABLE team_members(id varchar(36) PRIMARY KEY);
      INSERT INTO team_members VALUES ('a'),('b'),('c');
      CREATE TEMP TABLE lead_intents
        (matched_at timestamptz, matched_client_id int, created_at timestamptz);
      CREATE TEMP TABLE portal_messages (created_at timestamptz,client_id int,direction text);
      CREATE TEMP TABLE invoices(paid_date timestamptz);
      INSERT INTO invoices VALUES ('2026-12-31 16:00:00+00'), ('2027-01-31 16:00:00+00');
      CREATE TEMP TABLE reconciliation_log
        (id int,confirmed_at timestamptz,practice_id int,status_after text,reversal_of_id int);
      INSERT INTO lead_intents VALUES
        ('2026-12-31 16:00:00+00',7,'2026-12-31 15:59:59+00'),
        ('2027-01-02 00:00:00+00',7,'2027-01-01 00:00:00+00');
      INSERT INTO reconciliation_log VALUES (1,'2027-01-01 05:00:00+00', 1,'paid',NULL),
        (2,'2027-01-01 08:00:00+00',1,'open',1);
    """)
    path = Path(__file__).parents[2] / "db/migrations_v2/479_hr_impact_proofs.sql"
    sql = path.read_text().split("-- === ROLLBACK ===")[0]
    assert sql.count("CREATE TABLE IF NOT EXISTS") == 1
    await db.execute(sql.replace("CREATE TABLE IF NOT EXISTS", "CREATE TEMP TABLE"))


def cmd(action, rev, metric="initiative", month=MONTH, **extra):
    data = {
        "action": action,
        "revision": rev,
        "metric": metric,
        "attested": True,
        "plan": MEMBER.plan(month),
    }
    if action in ("submit", "verify"):
        data.update(source=SOURCE, benefits=[KEY], values=VALUES)
    return impact_records.Submission(**{**data, **extra})


async def read(db, who=MEMBER):
    return impact_statement.statement(who, MONTH, END, await impact_records.history(db, who, MONTH))


@pytest.mark.asyncio
async def test_replace_pending_without_verifying_stale_figures(db_tx):
    await setup(db_tx)
    save = impact_records.append
    await save(db_tx, MEMBER, MONTH, LAUNCH, cmd("submit", 0))
    assert (await read(db_tx))["groups"][-1]["items"][0]["actions"] == ["submit"]
    corrected = {"n": 11, "benefited": 0}
    await save(db_tx, MEMBER, MONTH, END, cmd("submit", 1, values=corrected))
    for rev in (1, 2):
        with pytest.raises(HTTPException):
            await save(db_tx, OWNER, MONTH, END, cmd("verify", rev))
    await save(db_tx, OWNER, MONTH, END, cmd("verify", 2, values=corrected))
    assert (await read(db_tx))["amount"] == 0
    assert [r["facts"] for r in await impact_records.history(db_tx, MEMBER, MONTH)] == [
        VALUES,
        corrected,
        corrected,
    ]


@pytest.mark.asyncio
async def test_independent_decision_and_dispute(db_tx):
    await setup(db_tx)
    save = impact_records.append
    await save(db_tx, MEMBER, MONTH, LAUNCH, cmd("submit", 0))
    pending = await read(db_tx, OWNER)
    item = pending["groups"][-1]["items"][0]
    assert item["source"] == SOURCE and item["values"] is None and item["observed"] is None
    assert pending["amount"] is None and pending["pending"] == 1 and not pending["can_sign"]
    for actor, now, body in (
        (MEMBER, END, cmd("submit", 0)),
        (OWNER, END, cmd("sign", 1, "")),
        (OWNER, LAUNCH, cmd("verify", 1)),
        (OWNER, END, cmd("verify", 1, values={"n": 8, "benefited": 1})),
        (OWNER, END, cmd("verify", 1, benefits=["DIFFERENTCODE"])),
        (OWNER, END, cmd("reject", 1)),
        (MEMBER, END, cmd("verify", 1)),
    ):
        with pytest.raises(HTTPException):
            await save(db_tx, actor, MONTH, now, body)
    await save(db_tx, OWNER, MONTH, END, cmd("verify", 1))
    assert (await read(db_tx))["amount"] == 70
    with pytest.raises(HTTPException):
        await save(db_tx, OWNER, MONTH, END, cmd("verify", 1))
    await save(db_tx, MEMBER, MONTH, END, cmd("dispute", 2, reason="correction"))
    assert (await read(db_tx))["amount"] is None
    await save(db_tx, OWNER, MONTH, END, cmd("reject", 3, reason="source"))
    assert (await read(db_tx))["groups"][-1]["items"][0]["state"] == "rejected"
    with pytest.raises(HTTPException):
        await save(db_tx, MEMBER, MONTH, END, cmd("submit", 4))
    changed = {"n": 7, "benefited": 0}
    await save(db_tx, MEMBER, MONTH, END, cmd("submit", 4, values=changed))
    await save(db_tx, OWNER, MONTH, END, cmd("verify", 5, values=changed))
    assert (await read(db_tx, OWNER))["can_sign"]
    await save(db_tx, OWNER, MONTH, END, cmd("sign", 6, ""))
    final = await read(db_tx)
    assert final["amount"] == 0 and final["signed_at"]
    item = final["groups"][-1]["items"][0]
    assert item["actions"] == [] and [h["state"] for h in item["history"]] == [
        "pending",
        "verified",
        "disputed",
        "rejected",
        "pending",
        "verified",
    ]
    assert item["history"][3]["reason"] == "Source does not match"
    with pytest.raises(HTTPException):
        await save(db_tx, MEMBER, MONTH, END, cmd("dispute", 7, reason="omission"))
    with pytest.raises(HTTPException):
        await save(db_tx, OWNER, MONTH, END, cmd("sign", 7, ""))
    assert await db_tx.fetchval("SELECT count(*) FROM hr_impact_proofs") == 7
    for other in (
        impact.Viewer("a", "b", False, 8, LAUNCH, GOALS),
        impact.Viewer("c", "b", True, 7, LAUNCH, GOALS),
        impact.Viewer("a", "b", False, 7, LAUNCH),
    ):
        with pytest.raises(HTTPException):
            await read(db_tx, other)


@pytest.mark.asyncio
async def test_context_reversals_and_no_automatic_credit(db_tx):
    await setup(db_tx)
    early = await impact.context(db_tx, LAUNCH, END, END)
    assert early["handoff_days"] == 30
    assert [r["handoffs"] for r in early["samples"]] == [0, 1]
    counts = await impact.context(db_tx, LAUNCH, END, date(2027, 2, 2))
    assert counts["handoff_days"] == 31
    assert [r["matched"] for r in counts["samples"]] == [0, 1]
    assert [r["dated_invoices"] for r in counts["samples"]] == [0, 1]
    assert [r["handoffs"] for r in counts["samples"]] == [1, 1]
    assert [r["settled"] for r in counts["samples"]] == [0, 0]
    assert [r["matched_day"] for r in counts["samples"]] == [1, 0]
    assert (await read(db_tx))["amount"] is None


@pytest.mark.asyncio
async def test_overlap_across_categories_and_months(db_tx):
    await setup(db_tx)
    save = impact_records.append
    for role, action, rev in [(MEMBER, "submit", 0), (OWNER, "verify", 1)]:
        await save(db_tx, role, MONTH, END, cmd(action, rev, benefits=[KEY, "OTHERBENEFIT"]))
    for month, rev in [(MONTH, 2), ("2027-02", 0)]:
        for src, refs in [
            (SOURCE, ["NEWBENEFIT01"]),
            ("OTHERSOURCE", ["OTHERBENEFIT", "ANOTHER0001"]),
        ]:
            with pytest.raises(HTTPException, match="already in use"):
                await save(
                    db_tx,
                    MEMBER,
                    month,
                    END,
                    cmd(
                        "submit",
                        rev,
                        "innovation",
                        month,
                        source=src,
                        benefits=refs,
                        values={"gross": 999, "delivery": 1, "upkeep": 2},
                    ),
                )
    for role, action, rev in [(MEMBER, "submit", 2), (OWNER, "verify", 3)]:
        await save(
            db_tx,
            role,
            MONTH,
            END,
            cmd(
                action,
                rev,
                "innovation",
                source="AWARDSOURCE",
                benefits=["INNOVATION01"],
                values={"gross": 70001, "delivery": 1, "upkeep": 0},
            ),
        )
    view = await read(db_tx)
    assert view["amount"] == 70 and view["award"]["amount"] == 2100
    with pytest.raises(HTTPException, match="already in use"):
        await save(
            db_tx,
            MEMBER,
            "2027-02",
            END,
            cmd(
                "submit",
                0,
                "innovation",
                "2027-02",
                source="ANOTHERREF1",
                benefits=["innovation01"],
                values={"gross": 8888, "delivery": 1, "upkeep": 2},
            ),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "condition",
    [
        "pending",
        "other_reason",
        "ever_verified",
        "dispute",
        "changed",
        "signed_before",
        "signed_after",
        "correction_dropped_code",
        "plan_change",
        "target_in_use",
        "target_signed",
    ],
)
async def test_month_correction_cannot_displace_a_decision(db_tx, condition):
    await setup(db_tx)
    save = impact_records.append
    target = "2027-02"
    now = date(2027, 3, 1)
    await save(db_tx, MEMBER, MONTH, now, cmd("submit", 0))
    rev = 1
    if condition == "ever_verified":
        await save(db_tx, OWNER, MONTH, now, cmd("verify", rev))
        rev += 1
    if condition == "correction_dropped_code":
        await save(db_tx, MEMBER, MONTH, now, cmd("submit", rev, benefits=["Corrected0001"]))
        rev += 1
    if condition != "pending":
        reason = "source" if condition == "other_reason" else "period"
        await save(db_tx, OWNER, MONTH, now, cmd("reject", rev, reason=reason))
        rev += 1
    if condition == "signed_before":
        await save(db_tx, OWNER, MONTH, now, cmd("sign", rev, ""))
        rev += 1
    if condition in ("pending", "other_reason", "ever_verified", "signed_before"):
        assert "release" not in (await read(db_tx, OWNER))["groups"][-1]["items"][0]["actions"]
        with pytest.raises(HTTPException) as refused:
            await save(db_tx, OWNER, MONTH, now, cmd("release", rev))
        assert refused.value.status_code == 409
    else:
        await save(db_tx, OWNER, MONTH, now, cmd("release", rev))
        rev += 1
        if condition == "dispute":
            await save(db_tx, MEMBER, MONTH, now, cmd("dispute", rev, reason="correction"))
        if condition == "changed":
            await save(
                db_tx, MEMBER, MONTH, now, cmd("submit", rev, values={"n": 9, "benefited": 1})
            )
        if condition == "signed_after":
            await save(db_tx, OWNER, MONTH, now, cmd("sign", rev, ""))
    claimant = impact.Viewer("a", "b", False, 7, LAUNCH) if condition == "plan_change" else MEMBER
    dest = 0
    if condition in ("target_in_use", "target_signed"):
        other = cmd("submit", 0, month=target, source="SecondSource", benefits=["OtherResult"])
        await save(db_tx, MEMBER, target, now, other)
        dest = 1
        if condition == "target_signed":
            await save(db_tx, OWNER, target, now, cmd("reject", 1, month=target, reason="period"))
            await save(db_tx, OWNER, target, now, cmd("sign", 2, "", target))
            dest = 3
    before = await read(db_tx)
    with pytest.raises(HTTPException) as denied:
        await save(db_tx, claimant, target, now, cmd("submit", dest, month=target))
    assert denied.value.status_code == 409
    assert await read(db_tx) == before
    assert (
        await db_tx.fetchval("SELECT count(*) FROM hr_impact_proofs WHERE period=$1", END) == dest
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case", ["tied", "backwards", "signed_ancestor", "signed_after_grant", "cohort"]
)
async def test_month_ownership_follows_links_not_the_wall_clock(db_tx, case):
    from backend.app.services.hr import impact_cohorts

    await setup(db_tx)
    first, second = "2027-03", "2027-02"
    now = date(2027, 4, 2)
    save = impact_records.append
    await save(db_tx, MEMBER, first, now, cmd("submit", 0, month=first))
    await save(db_tx, OWNER, first, now, cmd("reject", 1, month=first, reason="period"))
    await save(db_tx, OWNER, first, now, cmd("release", 2, month=first))
    await save(db_tx, MEMBER, second, now, cmd("submit", 0, month=second))
    if case == "signed_ancestor":
        await save(db_tx, OWNER, first, now, cmd("sign", 3, "", first))
    await save(db_tx, OWNER, second, now, cmd("reject", 1, month=second, reason="period"))
    actor = OWNER
    if case == "cohort":
        study = impact_cohorts.Cohort(
            benefit=KEY, approved="2026-12-01", minimum=1, max_age_hours=48
        )
        actor = impact.Viewer("a", "b", True, 7, LAUNCH, GOALS, {MONTH: {"initiative": study}})
    if case in {"cohort", "signed_ancestor"}:
        previous = await impact_records.history(db_tx, actor, second)
        page = impact_statement.statement(actor, second, now, previous)
        assert page["groups"][-1]["items"][0]["actions"] == []
        with pytest.raises(HTTPException) as refused:
            await save(db_tx, actor, second, now, cmd("release", 2, month=second))
        assert refused.value.status_code == 409
        return
    await save(db_tx, OWNER, second, now, cmd("release", 2, month=second))
    if case == "signed_after_grant":
        await save(db_tx, OWNER, first, now, cmd("sign", 3, "", first))
        with pytest.raises(HTTPException) as refused:
            await save(db_tx, MEMBER, MONTH, now, cmd("submit", 0))
        assert refused.value.status_code == 409
        return
    await save(db_tx, MEMBER, MONTH, now, cmd("submit", 0))
    # Adversarial clocks on this isolated table only.
    await db_tx.execute("UPDATE pg_temp.hr_impact_proofs SET occurred_at='2027-04-01'")
    if case == "backwards":
        await db_tx.execute(
            "UPDATE pg_temp.hr_impact_proofs SET occurred_at='2027-03-31' WHERE period=$1", LAUNCH
        )
    await save(db_tx, OWNER, MONTH, now, cmd("verify", 1))
    assert (await read(db_tx, OWNER))["amount"] == 70
    for month in (first, second):
        with pytest.raises(HTTPException):
            await save(
                db_tx,
                MEMBER,
                month,
                now,
                cmd("submit", 3, month=month, values={"n": 9, "benefited": 0}),
            )


@pytest.mark.parametrize("links", [{1: 2, 2: 1}, {1: 2, 3: 4}, {1: 2, 2: 3, 4: 4}, {1: 3, 2: 3}])
def test_ambiguous_month_correction_has_no_winner(links):
    from backend.app.services.hr import impact_live

    with pytest.raises(HTTPException, match="Check the month correction history") as refused:
        impact_live._recipient({date(2027, k, 1): date(2027, v, 1) for k, v in links.items()})
    assert refused.value.status_code == 409


@pytest.mark.asyncio
async def test_benefit_alias_replay_requires_the_original_code_roles(db_tx):
    await setup(db_tx)
    target = "2027-02"
    save = impact_records.append
    original = [KEY, SOURCE]
    await save(db_tx, MEMBER, MONTH, END, cmd("submit", 0, benefits=original))
    await save(db_tx, OWNER, MONTH, END, cmd("reject", 1, reason="period"))
    await save(db_tx, OWNER, MONTH, END, cmd("release", 2))
    with pytest.raises(HTTPException, match="already in use"):
        await save(db_tx, MEMBER, target, END, cmd("submit", 0, month=target))
    await save(db_tx, MEMBER, target, END, cmd("submit", 0, month=target, benefits=original))
    assert (await read(db_tx))["groups"][-1]["items"][0]["moved"]


@pytest.mark.asyncio
async def test_refile_applies_the_destination_agreement(db_tx):
    await setup(db_tx)
    target = "2027-02"
    end = date(2027, 3, 1)
    save = impact_records.append
    facts = {"n": 100, "base_n": 100, "before": 10, "after": 15}
    await save(db_tx, MEMBER, MONTH, end, cmd("submit", 0, "usage", values=facts))
    await save(db_tx, OWNER, MONTH, end, cmd("reject", 1, "usage", reason="period"))
    await save(db_tx, OWNER, MONTH, end, cmd("release", 2, "usage"))
    with pytest.raises(HTTPException) as denied:
        await save(db_tx, MEMBER, target, end, cmd("submit", 0, "usage", target, values=facts))
    assert denied.value.status_code == 422
    goals = {**GOALS, target: {"usage": (1000, 2000)}}
    for rev, (owner, action) in enumerate([(False, "submit"), (True, "verify")]):
        viewer = impact.Viewer("a", "b", owner, 7, LAUNCH, goals)
        await save(
            db_tx,
            viewer,
            target,
            end,
            cmd(action, rev, "usage", target, values=facts, plan=viewer.plan(target)),
        )
    assert (await impact_records.history(db_tx, viewer, target))[-1]["estimate"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["other_period", "target"])
async def test_refile_stops_when_sources_fail(db_tx, monkeypatch, failure):
    from backend.app.services.hr import impact_live

    await setup(db_tx)
    target = "2027-02"
    save = impact_records.append
    await save(db_tx, MEMBER, MONTH, END, cmd("submit", 0))
    await save(db_tx, OWNER, MONTH, END, cmd("reject", 1, reason="period"))
    await save(db_tx, OWNER, MONTH, END, cmd("release", 2))

    async def unavailable(*args):
        if failure == "other_period":
            raise TimeoutError
        return {"usage": {"status": "error", "refs": []}}

    monkeypatch.setattr(
        impact_live, "elsewhere" if failure == "other_period" else "measure", unavailable
    )
    with pytest.raises(HTTPException) as denied:
        await save(db_tx, MEMBER, target, END, cmd("submit", 0, month=target))
    assert denied.value.status_code == 409
    assert await db_tx.fetchval("SELECT count(*) FROM hr_impact_proofs") == 3


@pytest.mark.asyncio
async def test_exact_monthly_cap_and_extra_award(db_tx):
    await setup(db_tx)
    rates = {"base_n": 100, "n": 100, "before": 10, "after": 30}
    all_inputs = {
        "time": {**rates, "before": 5500, "after": 1000, "overhead": 150, "overlap": 40},
        "leads": {
            **rates,
            "after": 35,
            "control_before": 0,
            "control_after": 0,
            "control_base_n": 100,
            "control_n": 100,
            "attributed": 25,
        },
        "paid": {**rates, "attributed": 5},
        "duplicates": {**rates, "after": 2},
        "overwrites": {**rates, "after": 0},
        "stalls": {"n": 20, "late": 0},
        "integrity": {"incidents": 2, "n": 30, "recurrences": 0},
        "usage": rates,
        "contacts": {**rates, "after": 8},
        "replies": {**rates, "after": 8},
        "invitations": rates,
        "passports": {**rates, "before": 0, "after": 95},
        "completion": rates,
        "speed": {**rates, "before": 43},
        "workflows": {"n": 3, "passed": 3},
        "reporting": {"n": 4, "passed": 4},
        "initiative": VALUES,
        "innovation": {"gross": 70002, "delivery": 1, "upkeep": 1},
    }
    assert set(all_inputs) == set(RULES)
    for i, (key, values) in enumerate(all_inputs.items()):
        for who, action, rev in ((MEMBER, "submit", i * 2), (OWNER, "verify", i * 2 + 1)):
            await impact_records.append(
                db_tx,
                who,
                MONTH,
                END,
                cmd(
                    action,
                    rev,
                    key,
                    source=f"SOURCECODE{i:03d}",
                    benefits=[f"RESULTCODE{i:03d}"],
                    values=values,
                ),
            )
    view = await read(db_tx, OWNER)
    # The rows add up to 980, more than the ceiling: the total is clamped to 840, signed alike.
    assert view["cap"] == view["amount"] == 840
    assert all(a["amount"] == a["cap"] for a in view["groups"])
    assert view["award"]["amount"] == 2100
    assert view["missing"] == view["unconfigured"] == view["pending"] == 0
    await impact_records.append(db_tx, OWNER, MONTH, END, cmd("sign", view["revision"], ""))
    assert (await read(db_tx))["amount"] == 840


@pytest.mark.asyncio
@pytest.mark.parametrize(("passports_after", "extra"), [(95, True), (75, False)])
async def test_the_extra_step_needs_all_six_at_their_highest_step(db_tx, passports_after, extra):
    await setup(db_tx)
    rates = {"base_n": 100, "n": 100, "before": 10, "after": 30}
    six = {
        "workflows": {"n": 3, "passed": 3},
        "passports": {**rates, "before": 0, "after": passports_after},
        "invitations": rates,
        "completion": rates,
        "usage": rates,
        "replies": {**rates, "after": 8},
    }
    for i, (key, values) in enumerate(six.items()):
        for who, action, rev in ((MEMBER, "submit", i * 2), (OWNER, "verify", i * 2 + 1)):
            await impact_records.append(
                db_tx,
                who,
                MONTH,
                END,
                cmd(
                    action,
                    rev,
                    key,
                    source=f"SOURCECODE{i:03d}",
                    benefits=[f"RESULTCODE{i:03d}"],
                    values=values,
                ),
            )
    view = await read(db_tx, OWNER)
    steps = 10 if passports_after >= 90 else 5
    areas = (5 + steps + 5 + 5 + 5 + 5) * 7
    assert view["amount"] == areas + (5 * 7 if extra else 0)
    assert view["extra"]["amount"] == (5 * 7 if extra else 0)
    assert view["extra"]["measures"] == [
        "workflows",
        "passports",
        "invitations",
        "completion",
        "usage",
        "replies",
    ]
    await impact_records.append(db_tx, OWNER, MONTH, END, cmd("sign", view["revision"], ""))
    assert (await read(db_tx))["amount"] == view["amount"]

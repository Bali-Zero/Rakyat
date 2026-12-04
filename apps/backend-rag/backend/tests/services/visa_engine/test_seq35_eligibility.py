"""Regressions through the public request reader and decision adapter."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.scripts.visa_engine import gold_coverage_eval as replay
from backend.scripts.visa_engine.compile_pack import compile_pack_source, wrap_as_unsigned_pack
from backend.scripts.visa_engine.fold_pack_generic import anchor_portal_stamp
from backend.scripts.visa_engine.fold_pack_seq35 import (
    AGREEMENT,
    GOLDEN,
    PACKS,
    PERMIT,
    build_source,
)
from backend.services.visa_engine.compiler import build_compiled_pack

NOW = datetime(2026, 12, 4, 7, 37, tzinfo=UTC)
SOURCE = PACKS / "rulepack-prod-035.source.json"
ROLLBACK_SOURCE = PACKS / "rulepack-prod-034.source.json"
WALKS = Path(__file__).parent / "gold_coverage/fixtures/walks"
REMOTE = "offshore_remote_foreign_only_income_60000"
FAMILY = [
    ("offshore_family_PARENT_spNat_IT_minor", "E31E"),
    ("offshore_family_CHILD_spNat_IT", "E31H"),
]


def test_pack_derives_from_verified_parent():
    assert build_source() == json.loads(SOURCE.read_bytes())


def test_eligibility_preserves_reattestation_and_uses_the_published_e33g_sources():
    parent = json.loads((PACKS / "rulepack-prod-034.source.json").read_bytes())
    source = build_source()
    assert source["source_records"] == parent["source_records"]
    portals = [
        record
        for record in source["source_records"]
        if record["authority_type"] == "OFFICIAL_PORTAL"
    ]
    assert anchor_portal_stamp(portals) == "2026-11-27T09:47:36Z"

    by_key = {record["source_key"]: record for record in source["source_records"]}
    catalog = by_key["kepmen-mip-08-gr-01-01-2025-visa-catalog"]
    regulation = by_key["peraturan-bpk.permenkumham-22-2023.visa-izin-tinggal"]
    assert {"kind": "PAGE", "value": "/wna/daftar-visa-indonesia/E33G"} in catalog["locators"]
    rules = {rule["rule_id"]: rule for rule in source["rules"]}
    for identifier in (
        "el.e33g.remote-work",
        "hf.e33g.indonesian-employer",
        "hf.e33g.no-foreign-employment-agreement",
    ):
        assert {regulation["source_record_id"], catalog["source_record_id"]} <= set(
            rules[identifier]["source_refs"]
        )


@pytest.fixture(scope="module")
def compiled():
    payload, report = compile_pack_source(SOURCE, observed_at=NOW)
    assert report.ok, report.errors
    return build_compiled_pack(wrap_as_unsigned_pack(payload, observed_at=NOW))


def test_family_visit_notice_retires_when_guardian_consent_withdraws_the_visit(compiled):
    from backend.scripts.visa_engine import gold_replay_driver as gold

    persona = next(persona for persona in gold.PERSONAS if persona.id == 6)
    request = gold.build_persona_request(persona)
    facts = request.applicant_facts()
    raw = gold.evaluator.evaluate(
        facts,
        compiled,
        effective_at=NOW,
        observed_at=NOW,
        identity_provider=gold._offline_identity_provider,
    )
    decision = gold.evaluate_path.apply_public_policy_adapters(raw, facts, compiled)
    assert decision.state.value == "NEEDS_INPUT"
    assert [path.value for path in decision.missing_facts] == ["person.guardian_consent"]
    assert not decision.notices


@pytest.fixture
def decide(monkeypatch, compiled):
    monkeypatch.setattr(replay, "_verified_compiled_pack", lambda _: (SOURCE, compiled))

    def decision(walk, changes, *, as_of=NOW):
        facts = json.loads((WALKS / f"{walk}.json").read_bytes())["overrides"]
        for key, value in changes.items():
            if value is None:
                facts.pop(key, None)
            elif isinstance(value, dict):
                facts[key] = value
            else:
                facts[key] = {"status": "KNOWN", "value": value}
        return replay._evaluate(facts, walk, as_of=as_of)["actual"]

    return decision


def _successor_decide(monkeypatch, tmp_path, *, parent: Path, sequence: int, rollback: bool):
    source = json.loads(parent.read_bytes())
    source.update(
        {
            "sequence": sequence,
            "version": f"1.0.{sequence}",
            "previous_payload_sha256": "d" * 64,
            "rollback_of_payload_sha256": "a" * 64 if rollback else None,
        }
    )
    successor = tmp_path / f"rulepack-prod-{sequence:03d}.source.json"
    successor.write_text(json.dumps(source), encoding="utf-8")
    payload, report = compile_pack_source(successor, observed_at=NOW)
    assert report.ok, report.errors
    compiled = build_compiled_pack(wrap_as_unsigned_pack(payload, observed_at=NOW))
    monkeypatch.setattr(replay, "_verified_compiled_pack", lambda _: (successor, compiled))

    def decision(walk, changes):
        facts = json.loads((WALKS / f"{walk}.json").read_bytes())["overrides"]
        for key, value in changes.items():
            if value is None:
                facts.pop(key, None)
            else:
                facts[key] = (
                    value if isinstance(value, dict) else {"status": "KNOWN", "value": value}
                )
        return replay._evaluate(facts, walk, as_of=NOW)["actual"]

    def engine_decision(walk, changes, *, as_of=NOW):
        facts_data = json.loads((WALKS / f"{walk}.json").read_bytes())["overrides"]
        for key, value in changes.items():
            if value is None:
                facts_data.pop(key, None)
            else:
                facts_data[key] = (
                    value if isinstance(value, dict) else {"status": "KNOWN", "value": value}
                )
        persona = replay.Persona(
            id=0, label=walk, overrides=facts_data, expected_state=replay.DecisionState.NEEDS_INPUT
        )
        facts = replay.build_persona_request(persona).applicant_facts()
        raw = replay.evaluator.evaluate(
            facts,
            compiled,
            effective_at=as_of,
            observed_at=as_of,
            identity_provider=replay._offline_identity_provider,
        )
        return raw, facts

    def raw_decision(walk, changes):
        raw, facts = engine_decision(walk, changes)
        return replay.evaluate_path.apply_public_policy_adapters(raw, facts, compiled)

    decision.engine = engine_decision
    decision.raw = raw_decision
    decision.compiled = compiled
    return decision


@pytest.fixture
def rollback_decide(monkeypatch, tmp_path):
    return _successor_decide(
        monkeypatch, tmp_path, parent=ROLLBACK_SOURCE, sequence=36, rollback=True
    )


@pytest.fixture
def reattested_without_marker_decide(monkeypatch, tmp_path):
    return _successor_decide(
        monkeypatch, tmp_path, parent=ROLLBACK_SOURCE, sequence=37, rollback=False
    )


@pytest.fixture
def future_retaining_decide(monkeypatch, tmp_path):
    return _successor_decide(monkeypatch, tmp_path, parent=SOURCE, sequence=37, rollback=False)


def test_e33g_uses_the_legal_effective_date_rather_than_the_portal_read_date(decide):
    for instant in (datetime(2026, 12, 3, 12, tzinfo=UTC), NOW):
        result = decide(REMOTE, {AGREEMENT: True}, as_of=instant)
        assert result["state"] == "SUPPORTED_CANDIDATES"
        assert "E33G" in result["candidates"]


@pytest.mark.parametrize(("walk", "product"), FAMILY)
@pytest.mark.parametrize("ordinary_answer", [None, False])
@pytest.mark.parametrize("days", [121, 365])
def test_conflicting_permit_basis_cannot_be_cleared_by_golden_followup(
    decide, walk, product, ordinary_answer, days
):
    result = decide(
        walk,
        {
            PERMIT: "E23",
            GOLDEN: ordinary_answer,
            "family.sponsor_permit_basis": {"status": "UNKNOWN", "reason": "CONFLICTING"},
            "intent.stay_days": days,
        },
    )
    assert product not in result["candidates"]
    assert "FAMILY_STAY_SPONSOR_STATUS_UNCONFIRMED" not in result["notice_codes"]
    assert GOLDEN not in result["missing_facts"]
    if days == 121:
        assert result["state"] == "SUPPORTED_CANDIDATES"
        assert result["candidates"] == ["C1"]
        assert "FAMILY_SPONSOR_PERMIT_BASIS_CONFLICT" in result["notice_codes"]
    else:
        assert result["state"] == "HUMAN_REVIEW_REQUIRED"
        assert "FAMILY_SPONSOR_PERMIT_BASIS_CONFLICT" in result["review_reason_codes"]


@pytest.mark.parametrize(("walk", "product"), FAMILY)
def test_confirmed_golden_exclusion_remains_decisive_with_a_conflicting_basis(
    decide, walk, product
):
    result = decide(
        walk,
        {
            PERMIT: "E23",
            GOLDEN: True,
            "family.sponsor_permit_basis": {"status": "UNKNOWN", "reason": "CONFLICTING"},
            "intent.stay_days": 365,
        },
    )
    assert product not in result["candidates"]
    assert result["state"] == "NO_SUPPORTED_PATH"
    assert "FAMILY_SPONSOR_PERMIT_BASIS_CONFLICT" not in result["review_reason_codes"]
    assert "FAMILY_SPONSOR_PERMIT_BASIS_CONFLICT" not in result["notice_codes"]


@pytest.mark.parametrize("agreement", [True, False, None])
def test_foreign_employment_agreement(decide, agreement):
    result = decide(REMOTE, {AGREEMENT: agreement})
    assert ("E33G" in result["candidates"]) == (agreement is True)
    if agreement is None:
        assert result["state"] == "NEEDS_INPUT"
        assert AGREEMENT in result["missing_facts"]


@pytest.mark.parametrize(("walk", "product"), FAMILY)
@pytest.mark.parametrize("status", [True, False, None])
def test_family_permit_status(decide, walk, product, status):
    result = decide(walk, {PERMIT: "E23", GOLDEN: status, "intent.stay_days": 365})
    assert (product in result["candidates"]) == (status is False)
    if status is None:
        assert result["state"] == "NEEDS_INPUT"
        assert GOLDEN in result["missing_facts"]


@pytest.mark.parametrize(("walk", "product"), FAMILY)
def test_unknown_sponsor_preserves_independent_short_visit(decide, walk, product):
    result = decide(walk, {PERMIT: "E23", GOLDEN: None, "intent.stay_days": 121})
    assert result["candidates"] == ["C1"]
    assert "FAMILY_STAY_SPONSOR_STATUS_UNCONFIRMED" in result["notice_codes"]


@pytest.mark.parametrize(("walk", "product"), FAMILY)
@pytest.mark.parametrize(
    "permit", ["E28B", "E28C", "E28D", "E28F", "E33", "E33A", "E33B", "E33C", "E33E"]
)
def test_golden_only_code_overrides_conflicting_answer(decide, walk, product, permit):
    result = decide(walk, {PERMIT: permit, GOLDEN: False})
    assert product not in result["candidates"]


@pytest.mark.parametrize(("walk", "product"), FAMILY)
def test_shared_code_distinguishes_actual_permit(decide, walk, product):
    assert product in decide(walk, {PERMIT: "E33F", GOLDEN: False})["candidates"]
    assert product not in decide(walk, {PERMIT: "E33F", GOLDEN: True})["candidates"]


def test_indonesian_employer_country_overrides_conflicting_agreement(decide):
    result = decide(
        REMOTE,
        {
            AGREEMENT: True,
            "work.employer_country_code": "ID",
            "work.employer_is_indonesian_entity": False,
        },
    )
    assert "E33G" not in result["candidates"]


@pytest.mark.parametrize("fixture_name", ["rollback_decide", "reattested_without_marker_decide"])
@pytest.mark.parametrize("agreement", [True, False, None])
def test_withdrawn_e33g_check_never_produces_a_positive(request, fixture_name, agreement):
    result = request.getfixturevalue(fixture_name)(REMOTE, {AGREEMENT: agreement})
    assert "E33G" not in result["candidates"]
    assert result["state"] == "HUMAN_REVIEW_REQUIRED"
    assert result["review_reason_codes"] == ["ELIGIBILITY_CHECKS_UNAVAILABLE"]


@pytest.mark.parametrize(
    ("walk", "changes"),
    [
        (REMOTE, {AGREEMENT: True}),
        (FAMILY[1][0], {"intent.stay_days": 365, PERMIT: "E23", GOLDEN: False}),
        (FAMILY[1][0], {"intent.stay_days": 121, PERMIT: "E23", GOLDEN: False}),
    ],
)
def test_stale_source_precedes_withdrawn_eligibility(rollback_decide, walk, changes):
    raw, facts = rollback_decide.engine(walk, changes, as_of=datetime(2026, 12, 30, tzinfo=UTC))
    assert raw.candidates
    public = replay.evaluate_path.apply_public_policy_adapters(raw, facts, rollback_decide.compiled)
    assert public.state.value == "HUMAN_REVIEW_REQUIRED"
    assert {"DECISIVE_SOURCE_STALE", "SAFETY_CRITICAL_SOURCE_STALE"} & {
        reason.code for reason in public.review_reasons
    }
    assert all(reason.code != "ELIGIBILITY_CHECKS_UNAVAILABLE" for reason in public.notices)


def test_disclosure_withdraws_the_independent_visit_and_its_side_notice(rollback_decide):
    raw, facts = rollback_decide.engine(
        FAMILY[1][0], {"intent.stay_days": 121, PERMIT: "E23", GOLDEN: False}
    )
    assert {candidate.product_code for candidate in raw.candidates} == {"C1", "E31H"}
    public = replay.evaluate_path.apply_public_policy_adapters(
        raw,
        facts,
        rollback_decide.compiled,
        disclosed_review_flags=(replay.evaluate_path.DisclosedReviewFlag.CRIMINAL_RECORD,),
    )
    assert public.state.value == "HUMAN_REVIEW_REQUIRED"
    assert "DISCLOSED_CRIMINAL_RECORD_REVIEW" in [reason.code for reason in public.review_reasons]
    assert not public.candidates
    assert all(reason.code != "ELIGIBILITY_CHECKS_UNAVAILABLE" for reason in public.notices)


def test_refused_minor_guardian_consent_is_an_explained_hold(decide):
    public = decide("offshore_work_minor_guardian_no", {})
    assert public["state"] == "HUMAN_REVIEW_REQUIRED"
    assert public["review_reason_codes"] == ["MINOR_GUARDIAN_PRIVACY_REVIEW"]
    assert not public["candidates"]


@pytest.mark.parametrize(("walk", "product"), FAMILY)
@pytest.mark.parametrize(
    "changes",
    [{PERMIT: "E23", GOLDEN: False}, {PERMIT: "E33", GOLDEN: False}],
)
def test_withdrawn_family_checks_never_produce_a_positive_for_valid_or_unknown_applicants(
    reattested_without_marker_decide, walk, product, changes
):
    result = reattested_without_marker_decide(walk, {"intent.stay_days": 365, **changes})
    assert product not in result["candidates"]
    assert result["state"] == "HUMAN_REVIEW_REQUIRED"
    assert result["review_reason_codes"] == ["ELIGIBILITY_CHECKS_UNAVAILABLE"]


def test_capability_guard_reranks_independent_candidate_without_stale_family_notice(
    rollback_decide, future_retaining_decide
):
    independent = rollback_decide(
        FAMILY[0][0], {"intent.stay_days": 121, PERMIT: "E23", GOLDEN: True}
    )
    assert independent["state"] == "SUPPORTED_CANDIDATES"
    assert independent["candidates"] == ["C1"]
    assert not independent["notice_codes"]
    assert "FAMILY_STAY_SPONSOR_STATUS_UNCONFIRMED" not in independent["notice_codes"]
    assert "FAMILY_SPONSOR_PERMIT_BASIS_CONFLICT" not in independent["notice_codes"]

    e31, facts = rollback_decide.engine(
        FAMILY[0][0], {"intent.stay_days": 365, PERMIT: "E23", GOLDEN: False}
    )
    c1, _ = rollback_decide.engine(
        FAMILY[0][0], {"intent.stay_days": 121, PERMIT: "E23", GOLDEN: True}
    )
    combined = e31.model_copy(
        update={
            "candidates": (e31.candidates[0], c1.candidates[0].model_copy(update={"rank": 2})),
            "quotes": (),
        }
    )
    reranked = replay.evaluate_path.apply_public_policy_adapters(
        combined, facts, rollback_decide.compiled
    )
    assert [candidate.product_code for candidate in reranked.candidates] == ["C1"]
    assert [candidate.rank for candidate in reranked.candidates] == [1]
    assert reranked.decision_integrity is None
    assert "ELIGIBILITY_CHECKS_UNAVAILABLE" in [reason.code for reason in reranked.notices]

    remote = future_retaining_decide(REMOTE, {AGREEMENT: True, "work.employer_country_code": "US"})
    assert remote["state"] == "SUPPORTED_CANDIDATES"
    assert "E33G" in remote["candidates"]

    family = future_retaining_decide(
        FAMILY[0][0], {"intent.stay_days": 365, PERMIT: "E23", GOLDEN: False}
    )
    assert family["state"] == "SUPPORTED_CANDIDATES"
    assert "E31E" in family["candidates"]


@pytest.mark.parametrize(("walk", "product"), FAMILY)
@pytest.mark.parametrize(
    "extra",
    [
        {PERMIT: "E31B"},
        {PERMIT: "E31A"},
        {"family.sponsor_permit_basis": "FAMILY_REUNIFICATION"},
        {"family.sponsor_confirmed": False},
    ],
)
def test_family_dependency_or_missing_commitment(decide, walk, product, extra):
    facts = {PERMIT: "E23", GOLDEN: False, "intent.stay_days": 365, **extra}
    assert product not in decide(walk, facts)["candidates"]

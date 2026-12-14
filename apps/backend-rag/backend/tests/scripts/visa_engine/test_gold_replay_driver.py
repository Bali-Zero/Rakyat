"""Offline unit coverage for the Visa Oracle G-b gold replay driver."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from backend.scripts.visa_engine import gold_replay_driver as driver
from backend.services.visa_engine import evaluator
from backend.services.visa_engine.api_models import (
    DisclosedReviewFlag,
    VisaOracleEvaluateRequest,
)
from backend.services.visa_engine.models import ApplicantFactsData, Decision
from backend.tests.services.visa_engine import _gold_fixtures as gf
from backend.tests.services.visa_engine.gold_replay import _persona_expected
from backend.tests.services.visa_engine.test_evaluator_gold import (
    PERSONAS,
    production_replay_expectations_for_sequence,
)

_GOLD_AT = gf.GOLD_EFFECTIVE_AT

# The offline clock must sit AFTER every repository pack's signed_at: the
# driver verifies the selected bundle with observed_at=generated_at, and the
# verifier rejects a signed_at in the future beyond its 5-minute tolerance.
# A frozen wall date here is a frozen measurement that silently expires the
# day a newer pack is signed — the seq-11 bundle broke the previous pin
# (2026-08-19T12:00Z) within hours of signing. Deriving the clock from the
# packs themselves keeps the test deterministic per checkout and immune to
# every future pack landing.
_OFFLINE_AT = max(
    datetime.fromisoformat(
        json.loads(path.read_text(encoding="utf-8"))["protected"]["signed_at"].replace(
            "Z", "+00:00"
        )
    )
    for path in driver.PACKS_DIR.glob("*.signed.json")
) + timedelta(hours=1)


def _fixture_decisions() -> tuple[Decision, ...]:
    compiled = gf.build_gold_compiled_pack()
    return tuple(
        evaluator.evaluate(
            driver.build_persona_request(persona).applicant_facts(),
            compiled,
            effective_at=_GOLD_AT,
            observed_at=_GOLD_AT,
        )
        for persona in PERSONAS
    )


def _fixture_report(
    decisions: tuple[Decision, ...],
    *,
    explanations: dict[int, driver.AcceptedExplanation] | None = None,
) -> dict:
    def synthetic_expected(persona) -> dict:
        expected = _persona_expected(persona)
        return {
            "state": expected["state"],
            "candidate_products": expected["candidates"],
            "missing_facts": expected["missing_facts"],
            "review_reason_codes": expected["review_reason_codes"],
            "no_path_reason_codes": expected["no_path_reason_codes"],
            "notice_codes": expected["notice_codes"],
        }

    # These tests isolate report mechanics with the synthetic fixture pack.
    # The production expectation table has its own signed-pack replay below.
    with patch.object(driver, "_normalized_expected", synthetic_expected):
        return driver.build_report(
            mode="offline",
            generated_at=_GOLD_AT,
            decisions=decisions,
            pack_source={"kind": "test"},
            explanations=explanations,
        )


def test_all_canonical_personas_map_to_the_real_wire_model() -> None:
    expected_fact_aliases = {
        field.alias for field in ApplicantFactsData.model_fields.values() if field.alias
    }

    for persona in PERSONAS:
        payload = driver.build_persona_payload(persona)
        validated = VisaOracleEvaluateRequest.model_validate(payload)

        assert validated.assessment_id == driver._persona_assessment_id(persona.id)
        assert set(payload["facts"]) == expected_fact_aliases
        # 57, not 41 (2026-08-23 vocabulary extension, PR #4650; 44→45
        # 2026-08-24 F4/PR #4719 adds `immigration.renewal_paid`; 45→46
        # PR-D4c-1 adds `investment.investment_amount_usd`; 46→56 W-VO-S21
        # adds the ten seq-21 qualification booleans; 56→57 Slice A7-B
        # (2026-09-21) adds `person.guardian_consent`; 57→58 seq-28 Step A
        # adds `work.annual_foreign_income_usd`; 58→59 E28A Step A adds
        # `investment.own_shareholding_idr`): the count
        # is derived structurally above from `ApplicantFactsData.model_fields`
        # aliases, so this literal is a redundant pin, not the source of
        # truth — bump it in lockstep whenever that model gains a field.
        assert len(payload["facts"]) == 64
        assert payload["disclosed_review_flags"] == []


def test_report_structure_preserves_expected_actual_and_null_explanation() -> None:
    report = _fixture_report(_fixture_decisions())

    assert report["gate"] == "G-b"
    assert report["mode"] == "offline"
    assert report["persona_count"] == 20
    assert report["pack"] == {
        "rule_pack_id": str(gf.build_gold_compiled_pack().rule_pack_id),
        "sequence": 1,
        "version": "1.0.0",
        "payload_sha256": "b" * 64,
        "consistent_across_personas": True,
    }
    assert report["summary"] == {
        "personas_total": 20,
        "personas_match": 20,
        "personas_with_divergence": 0,
        "explained_divergences": 0,
        "unexplained_divergences": 0,
    }
    assert report["overall_pass"] is True
    for row in report["personas"]:
        assert row["expected"]["state"] == row["actual"]["state"]
        assert row["expected"]["candidate_products"] == row["actual"]["candidate_products"]
        assert row["divergence"] is False
        assert row["differences"] == []
        assert row["explanation"] is None


def test_exit_code_counts_only_unexplained_divergences() -> None:
    decisions = list(_fixture_decisions())
    decisions[0] = decisions[1]

    unexplained = _fixture_report(tuple(decisions))
    assert unexplained["personas"][0]["divergence"] is True
    assert unexplained["personas"][0]["explanation"] is None
    assert unexplained["summary"]["unexplained_divergences"] == 1
    assert driver.exit_code_for_report(unexplained) == 1

    row = unexplained["personas"][0]
    accepted = driver.AcceptedExplanation(
        explanation="Accepted after independent review: policy intentionally changed.",
        expected=row["expected"],
        actual=row["actual"],
        pack=row["pack"],
        differences=row["differences"],
    )
    explained = _fixture_report(
        tuple(decisions),
        explanations={1: accepted},
    )
    assert explained["personas"][0]["divergence"] is True
    assert explained["personas"][0]["explanation"]
    assert explained["summary"]["explained_divergences"] == 1
    assert explained["summary"]["unexplained_divergences"] == 0
    assert explained["overall_pass"] is True
    assert driver.exit_code_for_report(explained) == 0

    stale = driver.AcceptedExplanation(
        explanation=accepted.explanation,
        expected=accepted.expected,
        actual={**accepted.actual, "state": "STALE_DIFFERENT_RESULT"},
        pack=accepted.pack,
        differences=accepted.differences,
    )
    stale_report = _fixture_report(tuple(decisions), explanations={1: stale})
    assert stale_report["personas"][0]["explanation"] is None
    assert driver.exit_code_for_report(stale_report) == 1


def test_accepted_explanations_are_loaded_only_from_persona_rows(tmp_path: Path) -> None:
    decisions = list(_fixture_decisions())
    decisions[2] = decisions[0]
    report = _fixture_report(tuple(decisions))
    report["personas"][2]["explanation"] = "Accepted regulation change."
    report_path = tmp_path / "reviewed.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")

    loaded = driver._load_accepted_explanations(report_path)
    assert set(loaded) == {3}
    assert loaded[3].explanation == "Accepted regulation change."


@pytest.mark.asyncio
async def test_live_replay_uses_mocked_http_and_never_logs_token(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "driver-token-that-must-never-appear"
    token_path = tmp_path / "driver-token"
    token_path.write_text(secret + "\n", encoding="utf-8")
    token_path.chmod(0o600)
    endpoint_decision = _fixture_decisions()[0]
    requests_seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        assert str(request.url).startswith(driver.LIVE_ENDPOINT)
        assert request.url.params["traffic_source"] == "synthetic_gold"
        assert request.headers["X-Visa-Driver-Token"] == secret
        VisaOracleEvaluateRequest.model_validate(json.loads(request.content))
        return httpx.Response(
            200,
            json={"decision": endpoint_decision.model_dump(mode="json")},
        )

    caplog.set_level(logging.DEBUG)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        report = await driver.build_live_report(
            client,
            generated_at=_OFFLINE_AT,
            token_path=token_path,
        )

    assert len(requests_seen) == 20
    assert report["mode"] == "live"
    assert report["pack"]["sequence"] == endpoint_decision.rule_pack.sequence
    assert report["pack"]["version"] == endpoint_decision.rule_pack.version
    assert report["pack_source"]["pack_metadata_source"].startswith("each endpoint response")
    assert secret not in caplog.text


def test_driver_token_has_no_argv_surface() -> None:
    parser = driver._parser()
    option_strings = {option for action in parser._actions for option in action.option_strings}
    args = parser.parse_args(["--live"])

    assert not any("token" in option for option in option_strings)
    assert not any("token" in key for key in vars(args))


# ---------------------------------------------------------------------------
# Driver token file custody: same fail-closed posture as probe_evaluate
# ---------------------------------------------------------------------------


def _token_file_at_mode(path: Path, mode: int) -> Path:
    path.write_text("test-driver-token-never-log\n", encoding="utf-8")
    path.chmod(mode)
    return path


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604])
def test_read_driver_token_refuses_group_or_other_accessible_file(
    tmp_path: Path, mode: int
) -> None:
    token_path = _token_file_at_mode(tmp_path / "driver-token", mode)

    with pytest.raises(driver.GoldReplayDriverError, match="group/other-accessible"):
        driver._read_driver_token(token_path)


def test_read_driver_token_refuses_a_directory(tmp_path: Path) -> None:
    token_dir = tmp_path / "driver-token-dir"
    token_dir.mkdir()

    with pytest.raises(driver.GoldReplayDriverError, match="not a regular file"):
        driver._read_driver_token(token_dir)


def test_read_driver_token_loads_a_0600_regular_file(tmp_path: Path) -> None:
    token_path = tmp_path / "driver-token"
    token_path.write_text("test-driver-token-never-log\n", encoding="utf-8")
    token_path.chmod(0o600)

    assert driver._read_driver_token(token_path) == "test-driver-token-never-log"


def test_read_driver_token_follows_a_symlink_to_a_0600_file(tmp_path: Path) -> None:
    # The check stats the TARGET (path.stat(), not lstat): a symlink whose
    # target is a 0600 regular file is accepted -- pinned on purpose.
    target = tmp_path / "real-driver-token"
    target.write_text("test-driver-token-never-log\n", encoding="utf-8")
    target.chmod(0o600)
    link = tmp_path / "linked-driver-token"
    link.symlink_to(target)

    assert driver._read_driver_token(link) == "test-driver-token-never-log"


@pytest.mark.asyncio
async def test_live_replay_refuses_loose_token_file_before_any_http_call(
    tmp_path: Path,
) -> None:
    token_path = _token_file_at_mode(tmp_path / "driver-token", 0o644)

    def no_network(request: httpx.Request) -> httpx.Response:
        raise AssertionError("network must not be called when token custody fails")

    async with httpx.AsyncClient(transport=httpx.MockTransport(no_network)) as client:
        with pytest.raises(driver.GoldReplayDriverError, match="group/other-accessible"):
            await driver.build_live_report(
                client,
                generated_at=_OFFLINE_AT,
                token_path=token_path,
            )


def test_offline_replay_uses_highest_signed_pack_without_claiming_it_is_active() -> None:
    selected_path, selected_raw = driver.select_highest_repository_pack()
    selected_sequence = selected_raw["payload"]["sequence"]
    report = driver.build_offline_report(generated_at=_OFFLINE_AT)

    assert report["mode"] == "offline"
    assert report["persona_count"] == 20
    assert report["pack"]["sequence"] == selected_sequence
    assert report["pack"]["version"] == selected_raw["payload"]["version"]
    assert report["pack_source"]["file"].endswith(selected_path.name)
    assert report["pack_source"]["selection"].startswith("highest signed PRODUCTION")
    assert report["pack_source"]["production_activation_status"].startswith("not checked")
    assert report["pack_source"]["policy_adapters"] == list(
        driver.evaluate_path.PUBLIC_POLICY_ADAPTER_NAMES
    )
    assert "active_database_binding" in report["pack_source"]["runtime_operations_excluded"]


def test_offline_replay_match_count_does_not_regress_below_measured_floor() -> None:
    """G-b regression floor for the offline gold-persona replay.

    Re-derived 2026-09-10 from the 20 named persona descriptions and the
    legal citations stored in ``PRODUCTION_REPLAY_EXPECTATIONS``; then
    independently measured against signed production pack sequence 20:
    17/20 matched and 3 divergences remained.  The three are deliberately
    NOT laundered into the expectation:

    * persona 1: an Indonesian citizen remains outside the foreign visa set
      under UU 6/2011 jo. UU 63/2024 (cured 2026-10-08, see below);
    * persona 9: the described direct C1-to-E28A onshore conversion remains
      unsupported under Permenkumham 22/2023 jo. 11/2024;
    * persona 10: the described status-bridging route remains adviser-review
      work under the same regulation.

    Floor raised 2026-10-08 to 18/20 and the ceiling lowered to 2, measured
    against signed pack sequence 25: persona 1 already reached
    ``NO_SUPPORTED_PATH`` with the citizen exclusion; only its code list was
    incomplete (the other products' own hard filters fire on the same facts
    since seq-23), so its expectation now names all four codes.  Personas 9
    and 10 stay divergent on purpose: no rule in any production pack reads
    ``process.application_channel``, so the engine cannot tell an onshore
    conversion or a status-bridging request from an offshore one.

    Re-measured 2026-10-14 (E31-B01, owner-approved OPS-2) against signed pack
    sequence 29: a no-path decision caused by a global hard filter now lists
    only the global causes, so the per-product nationality codes
    (``BVK_NATIONALITY_ONLY``, ``VOA_NATIONALITY_ONLY``,
    ``VOA_DUAL_NATIONALITY_NOT_ASSESSED``) left personas 1, 3 and 4.  That
    moves reason-code matches only: state and candidate set are identical on
    all 20 personas before and after.  Against the old expectations the count
    fell to 15/20; with the three expectations re-pinned in
    ``SEQ28_PRODUCTION_REPLAY_EXPECTATIONS`` it is measured 18/20 again, 2
    divergences (personas 9 and 10), so the floor stays 18 and the ceiling 2.

    Re-measured 2026-10-22 against signed pack sequence 32: 16/20 before re-deriving,
    because C2 (business visit, no sponsor needed since seq-32) now joins D12 for
    personas 16 and 17.  Their expectations moved in ``SEQ32_PRODUCTION_REPLAY_EXPECTATIONS``;
    the measurement is 18/20 again, 2 divergences (personas 9 and 10, still the
    application-channel gap), so the floor stays 18 and the ceiling 2.

    The previous floor was measured 2026-08-23:
    ``python -m backend.scripts.visa_engine.gold_replay_driver --offline``
    against the highest-sequence signed PRODUCTION pack then in the
    repository (``rulepack-prod-012.signed.json``, sequence=12) replayed
    the 20 canonical gold personas and matched exactly 4/20, with 16
    unexplained divergences. That count was NOT previously asserted by any
    test — the driver's other offline-mode test above checks the report's
    *structure* (mode, persona_count, pack identity) but never its *content*,
    so a regression in the match count could land on main with every check
    green.

    Re-measured 2026-11-04 against signed33: 20/20, zero divergences. Persona9
    requires sponsor.type; persona10 requires STATUS_BRIDGING_REVIEW. The
    historical32 table and its two divergent channel cases remain pinned separately.

    The match count is a FLOOR to raise as divergences get cured, never a target to hold
    steady at and never something to lower back down to make this test pass
    again. This test exists to catch the count going DOWN (a real engine or
    pack regression), not to celebrate it staying flat — if a fix legitimately
    raises the match count, bump the floor below (and the mirrored
    ``unexplained_divergences`` ceiling) up to the newly measured value in the
    same PR as the fix, with a fresh timestamp/measurement in this docstring.
    A future signed PRODUCTION pack landing (sequence > 12) will also replay
    here, since ``build_offline_report`` always selects the highest sequence
    present on disk — if that changes the count, re-measure and move the
    floor, do not just widen the assertion.
    """

    report = driver.build_offline_report(generated_at=_OFFLINE_AT)

    summary = report["summary"]
    assert summary["personas_total"] == 20
    floor = 20 if report["pack"]["sequence"] >= 33 else 18
    ceiling = 20 - floor
    assert summary["personas_match"] >= floor, (
        f"gold-persona offline replay regressed below the measured floor: "
        f"{summary['personas_match']}/20 matched (floor={floor}), "
        f"{summary['unexplained_divergences']} unexplained divergences "
        f"(ceiling={ceiling}) against pack sequence={report['pack']['sequence']}"
    )
    assert summary["unexplained_divergences"] <= ceiling
    unexplained_persona_ids = {
        row["persona_id"]
        for row in report["personas"]
        if row["divergence"]
        and (not isinstance(row["explanation"], str) or not row["explanation"].strip())
    }
    assert unexplained_persona_ids == (set() if floor == 20 else {9, 10})
    _assert_engine_gap_pinned(report)


# Historical signed32 channel gaps (re-measured before the signed33 correction): the engine ignores the
# application channel, so both answer the pre-investment visit visa with no reason code at
# all.  Since seq-32 the C2 business visit (no sponsor needed) rides along with D12.  The
# gap is NOT closed: the gold still expects a dead end / human review for these two.
# Pinned so that a silent worsening (a new state, a different candidate, a new reason
# code) fails here instead of hiding behind "still personas 9 and 10".
_ENGINE_GAP_ACTUALS = {
    9: {
        "state": "SUPPORTED_CANDIDATES",
        "candidate_products": ["C2", "D12"],
        "review_reason_codes": [],
        "no_path_reason_codes": [],
    },
    10: {
        "state": "SUPPORTED_CANDIDATES",
        "candidate_products": ["C2", "D12"],
        "review_reason_codes": [],
        "no_path_reason_codes": [],
    },
}


_SEQ33_CHANNEL_ACTUALS = {
    9: {
        "state": "NEEDS_INPUT",
        "candidate_products": [],
        "missing_facts": ["sponsor.type"],
        "review_reason_codes": [],
        "no_path_reason_codes": [],
    },
    10: {
        "state": "HUMAN_REVIEW_REQUIRED",
        "candidate_products": [],
        "missing_facts": [],
        "review_reason_codes": ["STATUS_BRIDGING_REVIEW"],
        "no_path_reason_codes": [],
    },
}


def _assert_engine_gap_pinned(report: dict) -> None:
    rows = {row["persona_id"]: row for row in report["personas"]}
    expected = _SEQ33_CHANNEL_ACTUALS if report["pack"]["sequence"] >= 33 else _ENGINE_GAP_ACTUALS
    for persona_id, pinned in expected.items():
        actual = {key: rows[persona_id]["actual"][key] for key in pinned}
        assert actual == pinned, f"persona {persona_id} diverges differently now: {actual}"


def test_engine_gap_pin_fails_when_persona_9_gets_worse() -> None:
    report = driver.build_offline_report(generated_at=_OFFLINE_AT)
    _assert_engine_gap_pinned(report)

    row = next(row for row in report["personas"] if row["persona_id"] == 9)
    row["actual"]["state"] = "NO_SUPPORTED_PATH"
    row["actual"]["candidate_products"] = []
    with pytest.raises(AssertionError, match="persona 9 diverges differently now"):
        _assert_engine_gap_pinned(report)


# The persona-1 list before E31-B01 (OPS-2): the citizen exclusion plus the
# per-product nationality codes that no longer ride along with a global cause.
_PERSONA_1_PRE_E31_EXPECTATION = (
    "BVK_NATIONALITY_ONLY",
    "APPLICANT_IS_INDONESIAN_CITIZEN",
    "VOA_DUAL_NATIONALITY_NOT_ASSESSED",
)


def test_persona_1_expectation_matches_the_highest_pack_and_the_old_one_does_not() -> None:
    report = driver.build_offline_report(generated_at=_OFFLINE_AT)
    row = next(row for row in report["personas"] if row["persona_id"] == 1)
    expected = production_replay_expectations_for_sequence(report["pack"]["sequence"])[1]

    assert row["divergence"] is False
    assert row["actual"]["state"] == "NO_SUPPORTED_PATH"
    assert tuple(row["actual"]["no_path_reason_codes"]) == expected.no_path_codes
    assert "APPLICANT_IS_INDONESIAN_CITIZEN" in expected.no_path_codes
    assert tuple(row["actual"]["no_path_reason_codes"]) != _PERSONA_1_PRE_E31_EXPECTATION


def test_every_production_expectation_has_a_named_legal_basis() -> None:
    for sequence in (27, 28, 32, 33):
        expectations = production_replay_expectations_for_sequence(sequence)
        assert set(expectations) == {persona.id for persona in PERSONAS}
        for persona in PERSONAS:
            expectation = expectations[persona.id]
            assert expectation.legal_citations, (sequence, persona.label)
            assert expectation.rationale, (sequence, persona.label)


@pytest.mark.parametrize(
    ("overstay_days", "expected_flags"),
    [
        (0, ()),
        (2, (DisclosedReviewFlag.CONFLICTING_IMMIGRATION_STATUS,)),
    ],
)
def test_offline_replay_passes_effective_review_flags_to_public_adapters(
    monkeypatch: pytest.MonkeyPatch,
    overstay_days: int,
    expected_flags: tuple[DisclosedReviewFlag, ...],
) -> None:
    persona = PERSONAS[0]
    wire = driver.build_persona_payload(persona)
    wire["facts"]["immigration.currently_in_indonesia"] = {
        "status": "KNOWN",
        "value": False,
    }
    wire["facts"]["immigration.overstay_days"] = {
        "status": "KNOWN",
        "value": overstay_days,
    }
    request = VisaOracleEvaluateRequest.model_validate(wire)
    flags_seen: list[tuple[DisclosedReviewFlag, ...]] = []

    def recording_adapter(
        decision,
        facts,
        compiled,
        *,
        disclosed_review_flags=(),
    ):
        flags_seen.append(disclosed_review_flags)
        return decision

    monkeypatch.setattr(driver, "PERSONAS", (persona,))
    monkeypatch.setattr(driver, "build_persona_request", lambda _: request)
    monkeypatch.setattr(
        driver.evaluate_path,
        "apply_public_policy_adapters",
        recording_adapter,
    )

    driver.replay_offline_decisions(evaluated_at=_OFFLINE_AT)

    assert flags_seen == [expected_flags]


def test_public_policy_helper_and_manifest_are_explicit_exports() -> None:
    assert {
        "PUBLIC_POLICY_ADAPTER_NAMES",
        "apply_public_policy_adapters",
    } <= set(driver.evaluate_path.__all__)


def test_public_policy_helper_preserves_endpoint_adapter_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decision = _fixture_decisions()[0]
    facts = driver.build_persona_request(PERSONAS[0]).applicant_facts()
    compiled = gf.build_gold_compiled_pack()
    calls: list[str] = []

    def minor(current, current_facts):
        assert current_facts is facts
        calls.append("_apply_minor_privacy_hold")
        return current

    def capability(current, current_compiled):
        assert current_compiled is compiled
        calls.append("_apply_eligibility_capability_guard")
        return current

    def decisive(current, current_compiled):
        assert current_compiled is compiled
        calls.append("_apply_decisive_source_authority_hold")
        return current

    def safety(current, current_compiled):
        assert current_compiled is compiled
        calls.append("_apply_safety_critical_source_hold")
        return current

    def disclosed(current, flags):
        assert flags == ()
        calls.append("_apply_disclosed_review_flags")
        return current

    monkeypatch.setattr(driver.evaluate_path, "_apply_minor_privacy_hold", minor)
    monkeypatch.setattr(driver.evaluate_path, "_apply_eligibility_capability_guard", capability)
    monkeypatch.setattr(driver.evaluate_path, "_apply_decisive_source_authority_hold", decisive)
    monkeypatch.setattr(driver.evaluate_path, "_apply_safety_critical_source_hold", safety)
    monkeypatch.setattr(driver.evaluate_path, "_apply_disclosed_review_flags", disclosed)

    assert driver.evaluate_path.apply_public_policy_adapters(decision, facts, compiled) is decision
    assert calls == list(driver.evaluate_path.PUBLIC_POLICY_ADAPTER_NAMES)


def test_offline_replay_applies_public_policy_adapter_to_every_persona(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = driver.evaluate_path.apply_public_policy_adapters
    persona_calls: list[str] = []

    def recording_adapter(decision, facts, compiled, *, disclosed_review_flags=()):
        persona_calls.append(facts.assessment_id)
        return original(
            decision,
            facts,
            compiled,
            disclosed_review_flags=disclosed_review_flags,
        )

    monkeypatch.setattr(driver.evaluate_path, "apply_public_policy_adapters", recording_adapter)
    decisions, _ = driver.replay_offline_decisions(evaluated_at=_OFFLINE_AT)

    assert len(decisions) == len(PERSONAS)
    assert persona_calls == [driver._persona_assessment_id(persona.id) for persona in PERSONAS]


def test_historical_seq32_channel_gap_remains_pinned(tmp_path: Path) -> None:
    source = driver.PACKS_DIR / "rulepack-prod-032.signed.json"
    raw = source.read_bytes()
    (tmp_path / source.name).write_bytes(raw)
    historical_clock = datetime.fromisoformat(json.loads(raw)["protected"]["signed_at"])
    report = driver.build_offline_report(generated_at=historical_clock, packs_dir=tmp_path)
    assert report["pack"]["sequence"] == 32
    assert report["summary"]["personas_match"] == 18
    assert {r["persona_id"] for r in report["personas"] if r["divergence"]} == {9, 10}
    _assert_engine_gap_pinned(report)

"""Golden and adversarial tests for the same-pass deterministic trace."""

from __future__ import annotations

from datetime import timedelta

import pytest

from backend.services.visa_engine.compiler import CompiledRulePack
from backend.services.visa_engine.crypto import resolve_engine_hmac_keyring
from backend.services.visa_engine.decision_seal import seal_decision, verify_decision_seal
from backend.services.visa_engine.enums import (
    EngineMode,
    Environment,
    RuleScope,
    RuleStage,
    TruthValue,
)
from backend.services.visa_engine.evaluate_path import _save_evaluate_decision
from backend.services.visa_engine.evaluator import EvaluationResult, evaluate_with_trace
from backend.tests.services.visa_engine.gold_harness import loader as gold_loader


def _business_result() -> tuple[CompiledRulePack, EvaluationResult]:
    compiled = gold_loader.load_and_compile_rule_pack()
    persona = gold_loader.load_persona(gold_loader.PERSONAS_DIR / "02_business_c2.json")
    result = evaluate_with_trace(
        persona.facts,
        compiled,
        effective_at=gold_loader.GOLD_EFFECTIVE_AT,
        observed_at=gold_loader.GOLD_EFFECTIVE_AT,
    )
    return compiled, result


def test_trace_golden_vector_and_observed_clock_invariance() -> None:
    compiled, first = _business_result()
    persona = gold_loader.load_persona(gold_loader.PERSONAS_DIR / "02_business_c2.json")
    second = evaluate_with_trace(
        persona.facts,
        compiled,
        effective_at=gold_loader.GOLD_EFFECTIVE_AT,
        observed_at=gold_loader.GOLD_EFFECTIVE_AT + timedelta(hours=6),
    )

    # Golden vector: changes require an explicit review of the canonical
    # trace contract, not an automatic fixture rewrite.
    #
    # Moved 2026-08-10 (`acad1aff…` -> `73aa8af1…`) when `sponsor.type` joined
    # the fact vocabulary. Reviewed, and the reason is recorded here because a
    # golden literal that changes without a recorded cause is indistinguishable
    # from one that was rubber-stamped: `facts_hmac` is an HMAC over
    # `canonical_fact_payload`, which is `facts.model_dump(by_alias=True)` —
    # the WHOLE snapshot, not the subset some rule happened to read. So every
    # persona gaining one `UNKNOWN` key necessarily moves it.
    #
    # Moved again 2026-08-23 (`73aa8af1…` -> `4e18c56e…`) when
    # `family.stepchild_marriage_certificate_confirmed`,
    # `family.stepchild_birth_certificate_confirmed` and
    # `family.sponsor_permit_basis` joined the fact vocabulary (vocabulary-only
    # PR — no rule consumes them yet). Same precedent, same verification:
    # zero of the 84 trace nodes name any of the three new facts (still 84,
    # unchanged count), and all 23 `gold_harness` personas plus all 20
    # canonical `test_evaluator_gold` personas still replay their expected
    # decisions unchanged (`test_gold_replay_artifact.py` zero-divergence).
    #
    # Moved a third time 2026-08-24 (`4e18c56e…` -> `cbdf4e61…`) when
    # `immigration.renewal_paid` joined the fact vocabulary (F4, owner
    # ruling on a renewal-in-process KITAS holder). Different from the two
    # moves above in one respect worth naming: this fact IS consumed —
    # `derived.has_active_stay_permit`'s FactSpec gained it as a new
    # dependency, and `_derive_has_active_stay_permit` reads it as an early
    # short-circuit — but 02_business_c2 (this test's persona) never
    # supplies a KNOWN value for it, so the short-circuit does not fire and
    # the derived fact's VALUE is unchanged. Verified, not assumed: node
    # count is still 84 (no new trace node — the derived fact was already a
    # node since 2026-08-23; only its dependency set widened), and
    # `test_gold_replay_artifact.py::test_report_has_zero_divergences` is
    # green — all 23 gold personas plus all canonical `test_evaluator_gold`
    # personas replay their expected decisions unchanged. The literal moves
    # here for the same reason as the two prior moves: `facts_hmac` is over
    # the WHOLE snapshot (`canonical_fact_payload`), so every persona
    # gaining one more UNKNOWN key necessarily moves it, independent of
    # whether any rule reads that key.
    # Moved a fourth time 2026-09-13 (`cbdf4e61…` -> `64d4f54e…`) when
    # PR-D4c-1 added `investment.investment_amount_usd` to the fact
    # vocabulary (contract-only — no question/mapper/rule yet, D4c-2 adds
    # those). Same precedent, same verification as every move above: node
    # count is still 84 (no new trace node — nothing references this fact
    # yet), and `test_gold_replay_artifact.py::test_report_has_zero_
    # divergences` is green — all 23 gold personas plus all canonical
    # `test_evaluator_gold` personas replay their expected decisions
    # unchanged. The literal moves for the same reason as every prior
    # move: `facts_hmac` is over the WHOLE snapshot (`canonical_fact_
    # payload`), so every persona gaining one more UNKNOWN key necessarily
    # moves it, independent of whether any rule reads that key.
    #
    # Moved a fifth time 2026-09-13 (`64d4f54e…` -> `4bda56cb…`) when
    # W-VO-S21 registered the TEN seq-21 qualification booleans (five
    # `sponsor.*`, five `investment.*`) — consumed only by rules in the
    # unsigned `rulepack-prod-021.source.json`, never by the harness fixture
    # `gold_rule_pack.json` this test compiles. Same verification as every move above: node count
    # is still 84, and `test_gold_replay_artifact.py` is green. The literal
    # moves because `facts_hmac` is over the WHOLE snapshot.
    #
    # Moved a sixth time 2026-09-21 (`4bda56cb…` -> `8ae9f577…`) when Slice
    # A7-B registered `person.guardian_consent` — consumed only by
    # `evaluate_path._apply_minor_privacy_hold`, a PUBLIC POLICY ADAPTER
    # that runs AFTER `evaluate_with_trace`, never by a compiled RULE this
    # trace could name. Same verification as every move above: node count
    # is still 84 (no new trace node), and `test_gold_replay_artifact.py`
    # is green. The literal moves because `facts_hmac` is over the WHOLE
    # snapshot, so 02_business_c2 gaining one more UNKNOWN key moves it
    # independent of whether any compiled rule reads that key.
    #
    # Moved a seventh time 2026-10-11 (`8ae9f577…` -> `3d5dde06…`) when
    # seq-28 Step A registered `work.annual_foreign_income_usd`. No pack
    # rule ships in this step, so the trace node set and decisions stay
    # unchanged; only the whole-snapshot `facts_hmac` input gained the new
    # UNKNOWN/NOT_ASKED fact.
    #
    # Moved an eighth time 2026-10-17 (`3d5dde06…` -> `4861ae4d…`) when the
    # E28A own-shareholding Step A registered `investment.own_shareholding_idr`.
    # No pack rule reads it, the trace node count is still 84 and decisions
    # are unchanged; only the whole-snapshot `facts_hmac` input gained the
    # new UNKNOWN/NOT_ASKED fact.
    #
    # The company-sponsorship fact adds one UNKNOWN input to the snapshot HMAC.
    # The signed rules and trace node set stay the same.
    #
    # The new spouse application confirmation also contributes an unknown fact
    # to that fingerprint. The signed decision and all trace nodes still match.
    #
    # The two eligibility confirmations change only facts_hmac. All 84 trace
    # nodes, the effective time, the pack digest and the decision were replayed.
    #
    # If this literal ever moves again while the node set or a persona's
    # decision ALSO changed, that is a behaviour change wearing a fixture's
    # clothes — do not update the number, find out what evaluated differently.
    assert (
        first.trace.sha256() == "7836309060dc7fba2a300f74a556ccaf677e839ed445f28b1e87c5e2a06c2d64"
    )
    assert first.decision.trace_sha256 == first.trace.sha256()
    assert second.trace == first.trace
    assert second.decision.trace_sha256 == first.decision.trace_sha256


def test_trace_is_complete_canonically_ordered_and_records_all_tri_states() -> None:
    compiled, result = _business_result()
    nodes = result.trace.ordered_nodes
    assert tuple(node.ordering_key() for node in nodes) == tuple(
        sorted(node.ordering_key() for node in nodes)
    )

    active_products = tuple(
        product
        for product in compiled.products
        if product.product.status.value == "ACTIVE"
        and product.product.valid_period.from_ <= gold_loader.GOLD_EFFECTIVE_AT
        and (
            product.product.valid_period.to is None
            or gold_loader.GOLD_EFFECTIVE_AT < product.product.valid_period.to
        )
    )
    global_prepass_count = sum(
        rule.scope is RuleScope.GLOBAL
        and rule.stage is RuleStage.HUMAN_REVIEW
        and rule.source_rule.valid_period.from_ <= gold_loader.GOLD_EFFECTIVE_AT
        and (
            rule.source_rule.valid_period.to is None
            or gold_loader.GOLD_EFFECTIVE_AT < rule.source_rule.valid_period.to
        )
        for rule in compiled.rules
    )
    product_proof_count = sum(
        rule.stage is not RuleStage.RANKING
        for product in active_products
        for rule in compiled.rules_for(product, effective_at=gold_loader.GOLD_EFFECTIVE_AT)
    )
    candidate_ids = {candidate.product_version_id for candidate in result.decision.candidates}
    ranking_count = sum(
        rule.stage is RuleStage.RANKING
        for product in active_products
        if product.product_version_id in candidate_ids
        for rule in compiled.rules_for(product, effective_at=gold_loader.GOLD_EFFECTIVE_AT)
    )
    assert len(nodes) == global_prepass_count + product_proof_count + ranking_count

    rules_by_id = {rule.rule_id: rule for rule in compiled.rules}
    for node in nodes:
        rule = rules_by_id[node.rule_id]
        # ``evaluate_condition`` traverses every AST child. The trace carries
        # every signed required path even when an earlier child decides truth.
        assert {path.value for path in node.referenced_fact_paths} == set(rule.required_facts)

    contradictory = gold_loader.load_persona(
        gold_loader.PERSONAS_DIR / "20_contradictory_facts_no_crash.json"
    )
    adversarial = evaluate_with_trace(
        contradictory.facts,
        compiled,
        effective_at=gold_loader.GOLD_EFFECTIVE_AT,
        observed_at=gold_loader.GOLD_EFFECTIVE_AT,
    )
    assert {node.condition_result for node in adversarial.trace.ordered_nodes} == {
        TruthValue.TRUE,
        TruthValue.FALSE,
        TruthValue.UNKNOWN,
    }
    assert any(node.unknown_facts for node in adversarial.trace.ordered_nodes)


def test_trace_contains_no_raw_fact_values_and_tampering_fails_closed() -> None:
    _, result = _business_result()
    wire = result.trace.model_dump(mode="json")

    def assert_no_value_key(value: object) -> None:
        if isinstance(value, dict):
            assert "value" not in value
            for child in value.values():
                assert_no_value_key(child)
        elif isinstance(value, list):
            for child in value:
                assert_no_value_key(child)

    assert_no_value_key(wire)

    first_node = result.trace.ordered_nodes[0]
    changed_truth = (
        TruthValue.TRUE if first_node.condition_result is not TruthValue.TRUE else TruthValue.FALSE
    )
    tampered_trace = result.trace.model_copy(
        update={
            "ordered_nodes": (
                first_node.model_copy(update={"condition_result": changed_truth}),
                *result.trace.ordered_nodes[1:],
            )
        }
    )
    assert not tampered_trace.matches(result.decision.trace_sha256)

    key = resolve_engine_hmac_keyring(
        Environment.TEST,
        gold_loader.GOLD_EFFECTIVE_AT,
    ).minting_key
    sealed = seal_decision(result.decision, key=key, trace=result.trace)
    assert verify_decision_seal(sealed, key=key, trace=result.trace)
    assert not verify_decision_seal(sealed, key=key, trace=tampered_trace)
    with pytest.raises(ValueError, match="does not match"):
        seal_decision(result.decision, key=key, trace=tampered_trace)


@pytest.mark.asyncio
async def test_persistence_rejects_an_unsealed_decision_before_database_access() -> None:
    _, result = _business_result()
    assert result.decision.rule_pack is not None
    assert result.decision.decision_id is not None
    with pytest.raises(ValueError, match="trace-bound and authenticated"):
        await _save_evaluate_decision(
            object(),  # type: ignore[arg-type] -- must never be dereferenced
            decision=result.decision,
            rule_pack_db_id=result.decision.rule_pack.rule_pack_id,
            ruleset_activation_id=result.decision.decision_id,
            environment="TEST",
            engine_mode=EngineMode.SHADOW,
            request_fingerprint=b"f" * 32,
            request_category="business",
            traffic_source="synthetic_gold",
        )

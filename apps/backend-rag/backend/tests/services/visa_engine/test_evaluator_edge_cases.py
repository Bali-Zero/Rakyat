"""Empty-pack / no-active-products / all-excluded edge cases (task TDD item
#5): every one of these must still resolve to ``NO_SUPPORTED_PATH`` WITH at
least one reason — ``models.Decision`` itself enforces "non-empty
no_path_reasons for this state", so a bug here surfaces as a
``ValidationError`` from ``evaluate()``, never a silently-empty response.

Note: ``RulePackPayload.products`` requires ``min_length=1`` at the model
layer (a literally empty product list cannot even be constructed) — the
"no products" case here is therefore modeled as "zero products are ACTIVE
and effective at the query instant" (the realistic shape this actually
takes in production: every product deprecated, or none in force yet), which
is what makes ``evaluate()``'s own product-selection filter yield an empty
list to iterate.
"""

from __future__ import annotations

from datetime import datetime, timezone

from backend.services.visa_engine import ast as ast_module
from backend.services.visa_engine import models as M
from backend.services.visa_engine.compiler import (
    CompiledRule,
    CompiledRulePack,
    build_compiled_pack,
)
from backend.services.visa_engine.enums import (
    DecisionState,
    FactPath,
    TruthValue,
    UnknownReason,
)
from backend.services.visa_engine.evaluator import (
    _MAX_SUBSET_SEARCH_RULES,
    ProductProof,
    ProductProofStatus,
    _conflicting_family_sponsor,
    _has_consistent_covering_subset,
    evaluate,
    evaluate_product,
)
from backend.services.visa_engine.fact_registry import DEFAULT_FACT_REGISTRY
from backend.tests.services.visa_engine import _builders as B
from backend.tests.services.visa_engine.conftest import make_applicant_facts

_EFFECTIVE_AT = datetime(2026, 7, 18, tzinfo=timezone.utc)


def _facts() -> M.ApplicantFacts:
    base = make_applicant_facts()
    data = base.facts.model_dump(by_alias=True, mode="json")
    data["intent.purposes"] = {"status": "KNOWN", "value": ["TOURISM"]}
    return M.ApplicantFacts(
        schema_version="1.0.0",
        assessment_id=base.assessment_id,
        collected_at=base.collected_at,
        facts=data,
    )


class TestNoActiveProducts:
    def test_only_deprecated_product_yields_no_supported_path_with_a_reason(self) -> None:
        source_id = B.new_uuid()
        product_id = B.new_uuid()
        src = B.source_record(source_id=source_id)
        prod = B.product(
            product_id=product_id,
            source_id=source_id,
            covered_purposes=["TOURISM"],
            status="DEPRECATED",
        )
        rule = B.rule(
            rule_id="el.tourism",
            stage="ELIGIBILITY",
            scope="PRODUCTS",
            product_version_ids=[product_id],
            when={"op": "intersects", "fact": "intent.purposes", "values": ["TOURISM"]},
            effect={"type": "SUPPORT", "reason_code": "TOURISM", "covered_purposes": ["TOURISM"]},
            source_id=source_id,
            required_facts=["intent.purposes"],
        )
        payload = B.rule_pack_payload(rules=[rule], products=[prod], source_records=[src])
        pack = M.RulePack.model_validate(B.rule_pack_envelope(payload))
        compiled = build_compiled_pack(pack)

        decision = evaluate(
            _facts(), compiled, effective_at=_EFFECTIVE_AT, observed_at=_EFFECTIVE_AT
        )

        assert decision.state is DecisionState.NO_SUPPORTED_PATH
        assert decision.no_path_reasons  # non-empty — Decision's own invariant
        # Gate round 1 P1 fix (2026-07-19): the fallback code is namespaced
        # OPERATIONAL_* (never a legal conclusion) and must always carry a
        # citation — here derived from the pack's own source_records since
        # zero products were ever ACTIVE/effective to derive from.
        assert (
            decision.no_path_reasons[0].code == "OPERATIONAL_NO_PRODUCT_MATCHES_DECLARED_PURPOSES"
        )
        assert decision.no_path_reasons[0].source_refs, (
            "fallback reason must still carry a citation"
        )
        assert decision.candidates == ()

    def test_product_not_yet_effective_at_query_instant_is_excluded_from_selection(self) -> None:
        source_id = B.new_uuid()
        product_id = B.new_uuid()
        src = B.source_record(source_id=source_id)
        future_period = {"from": "2099-01-01T00:00:00Z", "to": None}
        prod = B.product(
            product_id=product_id,
            source_id=source_id,
            covered_purposes=["TOURISM"],
            valid_period=future_period,
        )
        rule = B.rule(
            rule_id="el.tourism",
            stage="ELIGIBILITY",
            scope="PRODUCTS",
            product_version_ids=[product_id],
            when={"op": "intersects", "fact": "intent.purposes", "values": ["TOURISM"]},
            effect={"type": "SUPPORT", "reason_code": "TOURISM", "covered_purposes": ["TOURISM"]},
            source_id=source_id,
            required_facts=["intent.purposes"],
            valid_period=future_period,
        )
        payload = B.rule_pack_payload(rules=[rule], products=[prod], source_records=[src])
        pack = M.RulePack.model_validate(B.rule_pack_envelope(payload))
        compiled = build_compiled_pack(pack)

        decision = evaluate(
            _facts(), compiled, effective_at=_EFFECTIVE_AT, observed_at=_EFFECTIVE_AT
        )

        assert decision.state is DecisionState.NO_SUPPORTED_PATH
        assert decision.no_path_reasons


class TestAllExcluded:
    def test_every_product_excluded_by_a_named_global_rule(self) -> None:
        source_id = B.new_uuid()
        product_ids = [B.new_uuid(), B.new_uuid()]
        src = B.source_record(source_id=source_id)
        products = [
            B.product(
                product_id=pid,
                source_id=source_id,
                product_code=f"P{i}",
                covered_purposes=["TOURISM"],
            )
            for i, pid in enumerate(product_ids)
        ]
        hard_filter = B.rule(
            rule_id="hf.always",
            stage="HARD_FILTER",
            scope="GLOBAL",
            when={"op": "eq", "fact": "immigration.currently_in_indonesia", "value": False},
            effect={"type": "EXCLUDE", "reason_code": "ALWAYS_EXCLUDED_TEST"},
            source_id=source_id,
            required_facts=["immigration.currently_in_indonesia"],
        )
        # Each product also carries an ELIGIBILITY rule that CLAIMS the
        # applicant's declared purpose. Added 2026-09-06 with the
        # `purpose_feasible` scoping of `no_path_reasons`: without it this
        # pack is degenerate — two products that no ELIGIBILITY rule can ever
        # support, i.e. products this applicant was never shopping for — and
        # the engine now (correctly) withholds their exclusion reason and
        # emits the OPERATIONAL fallback instead. What this test actually
        # pins is the DEDUPE of one GLOBAL rule across two products, so the
        # pack is made non-degenerate rather than the assertion weakened.
        eligibility = [
            B.rule(
                rule_id=f"el.tourism.{i}",
                stage="ELIGIBILITY",
                scope="PRODUCTS",
                product_version_ids=[pid],
                when={"op": "intersects", "fact": "intent.purposes", "values": ["TOURISM"]},
                effect={
                    "type": "SUPPORT",
                    "reason_code": "TOURISM",
                    "covered_purposes": ["TOURISM"],
                },
                source_id=source_id,
                required_facts=["intent.purposes"],
            )
            for i, pid in enumerate(product_ids)
        ]
        payload = B.rule_pack_payload(
            rules=[hard_filter, *eligibility], products=products, source_records=[src]
        )
        pack = M.RulePack.model_validate(B.rule_pack_envelope(payload))
        compiled = build_compiled_pack(pack)

        base = make_applicant_facts()
        data = base.facts.model_dump(by_alias=True, mode="json")
        data["intent.purposes"] = {"status": "KNOWN", "value": ["TOURISM"]}
        data["immigration.currently_in_indonesia"] = {"status": "KNOWN", "value": False}
        facts = M.ApplicantFacts(
            schema_version="1.0.0",
            assessment_id=base.assessment_id,
            collected_at=base.collected_at,
            facts=data,
        )

        decision = evaluate(facts, compiled, effective_at=_EFFECTIVE_AT, observed_at=_EFFECTIVE_AT)

        assert decision.state is DecisionState.NO_SUPPORTED_PATH
        # Deduped: the SAME GLOBAL rule fired identically for both products —
        # one Reason, not two.
        assert [r.code for r in decision.no_path_reasons] == ["ALWAYS_EXCLUDED_TEST"]
        assert decision.candidates == ()


def _medical_unknown_entries(count: int) -> list[tuple[CompiledRule, ast_module.ConditionResult]]:
    source_id = B.new_uuid()
    product_id = B.new_uuid()
    rules = [
        B.rule(
            rule_id=f"el.medical.{i}",
            stage="ELIGIBILITY",
            scope="PRODUCTS",
            product_version_ids=[product_id],
            when={"op": "eq", "fact": "study.admission_confirmed", "value": True},
            effect={"type": "SUPPORT", "reason_code": "MEDICAL", "covered_purposes": ["MEDICAL"]},
            source_id=source_id,
            required_facts=["study.admission_confirmed"],
        )
        for i in range(count)
    ]
    payload = B.rule_pack_payload(
        rules=rules,
        products=[
            B.product(product_id=product_id, source_id=source_id, covered_purposes=["MEDICAL"])
        ],
        source_records=[B.source_record(source_id=source_id)],
    )
    compiled = build_compiled_pack(M.RulePack.model_validate(B.rule_pack_envelope(payload)))
    snapshot = DEFAULT_FACT_REGISTRY.derive(make_applicant_facts(), effective_at=_EFFECTIVE_AT)
    entries = [
        (rule, ast_module.evaluate_condition(rule.when, snapshot)) for rule in compiled.rules
    ]
    assert all(result.truth is TruthValue.UNKNOWN for _, result in entries)
    return entries


def _supported_e31h_family_case(
    relation: dict[str, object],
) -> tuple[tuple[ProductProof, ...], ast_module.FactSnapshot, CompiledRulePack]:
    source_id = B.new_uuid()
    product_id = B.new_uuid()
    hard_filter = B.rule(
        rule_id="hf.e31h.family-reunification-sponsor",
        stage="HARD_FILTER",
        scope="PRODUCTS",
        product_version_ids=[product_id],
        when={"op": "eq", "fact": "family.sponsor_golden_visa_confirmed", "value": True},
        effect={"type": "EXCLUDE", "reason_code": "GOLDEN_VISA_SPONSOR"},
        source_id=source_id,
        required_facts=["family.sponsor_golden_visa_confirmed"],
    )
    eligibility = B.rule(
        rule_id="el.e31h.family",
        stage="ELIGIBILITY",
        scope="PRODUCTS",
        product_version_ids=[product_id],
        when={"op": "intersects", "fact": "intent.purposes", "values": ["FAMILY"]},
        effect={"type": "SUPPORT", "reason_code": "FAMILY", "covered_purposes": ["FAMILY"]},
        source_id=source_id,
        required_facts=["intent.purposes"],
    )
    payload = B.rule_pack_payload(
        rules=[hard_filter, eligibility],
        products=[
            B.product(
                product_id=product_id,
                source_id=source_id,
                product_code="E31H",
                covered_purposes=["FAMILY"],
            )
        ],
        source_records=[B.source_record(source_id=source_id)],
    )
    compiled = build_compiled_pack(M.RulePack.model_validate(B.rule_pack_envelope(payload)))

    base = make_applicant_facts()
    data = base.facts.model_dump(by_alias=True, mode="json")
    data["intent.purposes"] = {"status": "KNOWN", "value": ["FAMILY"]}
    data["family.sponsor_permit_basis"] = {"status": "UNKNOWN", "reason": "CONFLICTING"}
    data["family.relation_to_sponsor"] = relation
    data["family.sponsor_golden_visa_confirmed"] = {"status": "KNOWN", "value": False}
    facts = M.ApplicantFacts(
        schema_version="1.0.0",
        assessment_id=base.assessment_id,
        collected_at=base.collected_at,
        facts=data,
    )
    snapshot = DEFAULT_FACT_REGISTRY.derive(facts, effective_at=_EFFECTIVE_AT)
    assert snapshot.values[FactPath.FAMILY_SPONSOR_PERMIT_BASIS] == ast_module.UnknownFact(
        UnknownReason.CONFLICTING
    )
    (product,) = compiled.products
    proof = evaluate_product(
        product=product,
        rules=compiled.rules_for(product, effective_at=_EFFECTIVE_AT),
        facts=snapshot,
        purposes=frozenset({"FAMILY"}),
    )
    assert proof.status is ProductProofStatus.SUPPORTED
    return (proof,), snapshot, compiled


class TestEvaluatorUncoveredBranches:
    def test_empty_missing_purposes_returns_true_with_and_without_unknown_entries(self) -> None:
        assert _has_consistent_covering_subset(frozenset(), ()) is True
        entries = tuple(_medical_unknown_entries(2))
        assert _has_consistent_covering_subset(frozenset(), entries) is True

    def test_above_subset_search_cap_returns_true_despite_non_covering_rules(self) -> None:
        entries = tuple(_medical_unknown_entries(_MAX_SUBSET_SEARCH_RULES + 1))
        assert len(entries) > _MAX_SUBSET_SEARCH_RULES
        assert _has_consistent_covering_subset(frozenset({"TOURISM", "STUDY"}), entries) is True

    def test_two_non_covering_unknown_entries_below_cap_return_false(self) -> None:
        entries = tuple(_medical_unknown_entries(2))
        assert len(entries) <= _MAX_SUBSET_SEARCH_RULES
        assert _has_consistent_covering_subset(frozenset({"TOURISM", "STUDY"}), entries) is False

    def test_conflicting_family_sponsor_unknown_relation_returns_none(self) -> None:
        proofs, snapshot, compiled = _supported_e31h_family_case(
            {"status": "UNKNOWN", "reason": "NOT_ASKED"}
        )
        assert not isinstance(
            snapshot.values[FactPath.FAMILY_RELATION_TO_SPONSOR], ast_module.KnownFact
        )
        assert _conflicting_family_sponsor(proofs, snapshot, compiled, _EFFECTIVE_AT) is None

    def test_conflicting_family_sponsor_spouse_relation_returns_none(self) -> None:
        proofs, snapshot, compiled = _supported_e31h_family_case(
            {"status": "KNOWN", "value": "SPOUSE"}
        )
        assert _conflicting_family_sponsor(proofs, snapshot, compiled, _EFFECTIVE_AT) is None

    def test_conflicting_family_sponsor_child_relation_flags_supported_e31h(self) -> None:
        proofs, snapshot, compiled = _supported_e31h_family_case(
            {"status": "KNOWN", "value": "CHILD"}
        )
        conflict = _conflicting_family_sponsor(proofs, snapshot, compiled, _EFFECTIVE_AT)
        assert conflict is not None
        proof, reason = conflict
        assert proof is proofs[0]
        assert reason.code == "FAMILY_SPONSOR_PERMIT_BASIS_CONFLICT"
        assert reason.rule_ids == ()
        assert set(reason.source_refs) == set(proof.product.product.source_refs)

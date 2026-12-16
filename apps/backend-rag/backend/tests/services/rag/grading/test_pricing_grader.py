"""Tests for PricingGrader."""

import pytest

from backend.services.rag.grading import (
    GradeDecision,
    GradingContext,
    PricingGrader,
    RetrievedDoc,
    contains_pricing,
)


class TestContainsPricing:
    def test_usd_pattern(self) -> None:
        assert contains_pricing("Cost is USD 2,500")

    def test_dollar_pattern(self) -> None:
        assert contains_pricing("Price: $1,200,000")

    def test_idr_pattern(self) -> None:
        assert contains_pricing("Biaya IDR 10,000,000")

    def test_rupiah_pattern(self) -> None:
        assert contains_pricing("Rp. 5.000.000")

    def test_indonesian_pattern(self) -> None:
        assert contains_pricing("Modal 10 juta rupiah")

    def test_no_pricing(self) -> None:
        assert not contains_pricing("KITAS requires a sponsor company")


class TestPricingGrader:
    def test_no_pricing_na(self) -> None:
        ctx = GradingContext(answer="KITAS requires a sponsor company and RPTKA.")
        result = PricingGrader().grade(ctx)
        assert result.decision == GradeDecision.PASS
        assert result.score == 1.0

    def test_grounded_pricing_pass(self) -> None:
        ctx = GradingContext(
            answer="KITAS costs USD 2,500 for processing.",
            retrieved_documents=[
                RetrievedDoc(content="KITAS processing fee: USD 2,500", score=0.9),
            ],
        )
        result = PricingGrader().grade(ctx)
        assert result.decision == GradeDecision.PASS

    def test_fabricated_pricing_fail(self) -> None:
        ctx = GradingContext(
            answer="KITAS costs USD 50,000 and requires Rp. 999,999,999 deposit.",
            retrieved_documents=[
                RetrievedDoc(content="KITAS is a stay permit for foreign workers.", score=0.5),
            ],
        )
        result = PricingGrader().grade(ctx)
        assert result.decision in (GradeDecision.RETRY, GradeDecision.FAIL)
        assert result.score < 0.9

    def test_strict_threshold(self) -> None:
        """Pricing grader uses 0.9 pass threshold (strictest of all)."""
        assert PricingGrader().pass_threshold == 0.9

    def test_kg_entity_pricing_grounded(self) -> None:
        """Prices found in KG entities should count as grounded."""
        ctx = GradingContext(
            answer="The BPHTB tax is 5 juta rupiah.",
            retrieved_documents=[],
            kg_entities=[{"label": "BPHTB", "cost_range": "5 juta"}],
        )
        result = PricingGrader().grade(ctx)
        # KG grounding should help
        assert result.score > 0.0


@pytest.mark.parametrize("evidence", ["document", "entity"])
@pytest.mark.parametrize(
    ("claim", "source"),
    [
        ("$100", "$1000"),
        ("USD 1", "USD.1.000"),
        ("IDR 1", "750.000 IDR 1 tahun"),
        ("100 dollarnya", "1000 dollars"),
        ("5.000 rupiahnya", "Rp 50.000"),
        ("$100", "$100.50"),
        ("$99.50", "$99.05"),
        ("USD 2", "USD 2 million"),
        ("$2 million", "$2"),
        ("$2 million", "Rp 2 million"),
        ("Rp 100", "Rp 100.000"),
        ("5 juta", "15 juta"),
        ("IDR 1,000", "USD 1,000"),
    ],
)
def test_grader_rejects_partial_amounts(claim: str, source: str, evidence: str) -> None:
    ctx = GradingContext(answer=f"Fee: {claim}.")
    if evidence == "document":
        ctx.retrieved_documents = [RetrievedDoc(content=f"Fee: {source}.")]
    else:
        ctx.kg_entities = [{"cost": source}]
    result = PricingGrader().grade(ctx)
    assert result.decision == GradeDecision.FAIL
    assert result.score == 0


@pytest.mark.parametrize(
    ("claim", "source"),
    [
        ("$100", "USD 100.00"),
        ("$2 million", "USD 2,000,000"),
        ("IDR 5,000,000", "Rp 5 juta"),
        ("Rp. 1.500.000", "1,5 juta"),
        ("USD 2,500.50", "USD 2.500,50"),
    ],
)
def test_grader_recognizes_equivalent_prices(claim: str, source: str) -> None:
    ctx = GradingContext(
        answer=f"Fee: {claim}.", retrieved_documents=[RetrievedDoc(content=source)]
    )
    assert PricingGrader().grade(ctx).decision == GradeDecision.PASS


def test_grader_keeps_document_boundaries() -> None:
    ctx = GradingContext(
        answer="Fee: USD 100",
        retrieved_documents=[RetrievedDoc(content="USD"), RetrievedDoc(content="100")],
    )
    assert PricingGrader().grade(ctx).decision == GradeDecision.FAIL


def test_malformed_evidence_cannot_disable_the_grader() -> None:
    ctx = GradingContext(
        answer="Fee: $100",
        retrieved_documents=[RetrievedDoc(content="Other fee Rp 1.234,567.89. The fee is $1000.")],
    )
    assert PricingGrader().grade(ctx).decision == GradeDecision.FAIL
    ctx.answer = "Fee: $1000"
    assert PricingGrader().grade(ctx).decision == GradeDecision.PASS
    ctx.answer = "Fee: Rp 1.234,567.89"
    assert PricingGrader().grade(ctx).decision == GradeDecision.FAIL


@pytest.mark.parametrize(
    ("claim", "evidence"),
    [
        ("IDR 100", "In 2026 IDR 100 per request"),
        ("IDR 750,000", "750.000 IDR 1 tahun"),
        ("IDR 500,000", "500.000 IDR 30 days"),
        ("USD 100", "100 dollarnya"),
        ("USD 100", "100\ndollars"),
        ("IDR 5,000", "5.000 rupiahnya"),
        ("USD 1000", "USD.1.000"),
        ("USD 1000", "US$.1.000"),
        ("IDR 5000", "Rp .5.000"),
        ("2 million USD", "2,000,000 dollars"),
        ("Rp 5 juta", "Rp 5 jutanya"),
        ("USD 100", "USD 100\nMillion dollar business"),
    ],
)
def test_grader_reads_complete_tokens_in_context(claim: str, evidence: str) -> None:
    assert contains_pricing(claim)
    assert contains_pricing(evidence)
    ctx = GradingContext(answer=claim, retrieved_documents=[RetrievedDoc(content=evidence)])
    assert PricingGrader().grade(ctx).decision == GradeDecision.PASS


def test_ratio_counts_distinct_amounts_without_double_counting_the_unit() -> None:
    ctx = GradingContext(
        answer="Rp 5 juta, IDR 5,000,000 and $100.",
        retrieved_documents=[RetrievedDoc(content="Rp 5 juta and $1000")],
    )
    grade = PricingGrader().grade(ctx)
    assert grade.score == 0.5
    assert grade.decision == GradeDecision.RETRY


@pytest.mark.parametrize("source", ["document", "entity"])
@pytest.mark.parametrize(
    ("scale", "amount"),
    [
        ("ribunya", "5,000"),
        ("ribuan", "5,000"),
        ("jutanya", "5,000,000"),
        ("jutaan", "5,000,000"),
        ("miliarnya", "5,000,000,000"),
        ("miliaran", "5,000,000,000"),
    ],
)
def test_bare_indonesian_scale_uses_the_same_amount_as_rp(
    source: str, scale: str, amount: str
) -> None:
    claim = f"5 {scale}"
    assert contains_pricing(claim)
    for evidence, decision in [
        (f"15 {scale}", GradeDecision.FAIL),
        (f"Rp 5 {scale}", GradeDecision.PASS),
        (f"IDR {amount}", GradeDecision.PASS),
    ]:
        ctx = GradingContext(answer=f"Fee: {claim}.")
        if source == "document":
            ctx.retrieved_documents = [RetrievedDoc(content=evidence)]
        else:
            ctx.kg_entities = [{"cost": evidence}]
        grade = PricingGrader().grade(ctx)
        assert grade.decision == decision
        assert grade.score == (1.0 if decision == GradeDecision.PASS else 0.0)


@pytest.mark.parametrize(
    ("wrapped", "equivalent", "incorrect"),
    [
        ("Rp 5\njuta", "IDR 5,000,000", "Rp 5"),
        ("Rp 500\r\n  ribu", "Rp 500.000", "Rp 500"),
        ("5\njutanya", "5 juta", "Rp 5"),
        ("Rp 2\nmillion", "IDR 2,000,000", "Rp 2"),
    ],
)
def test_grader_preserves_wrapped_rupiah_scales(
    wrapped: str, equivalent: str, incorrect: str
) -> None:
    assert contains_pricing(wrapped)
    ctx = GradingContext(answer=equivalent, retrieved_documents=[RetrievedDoc(content=wrapped)])
    assert PricingGrader().grade(ctx).decision == GradeDecision.PASS
    ctx.answer = incorrect
    assert PricingGrader().grade(ctx).decision == GradeDecision.FAIL
    ctx.answer = wrapped
    ctx.retrieved_documents = [RetrievedDoc(content=incorrect)]
    assert PricingGrader().grade(ctx).decision == GradeDecision.FAIL


@pytest.mark.parametrize(
    ("claim", "text", "expected"),
    [
        ("Rp 5", "Rp 5\njuta", GradeDecision.FAIL),
        ("Rp 5 juta", "Rp 5\njuta", GradeDecision.PASS),
        ("Rp 500", "Rp 500\r\nribu", GradeDecision.FAIL),
        ("IDR 500,000", "Rp 500\r\nribu", GradeDecision.PASS),
        ("5 jutanya", "15\tjutanya", GradeDecision.FAIL),
        ("$100", "$1000", GradeDecision.FAIL),
        ("$2", "USD 2\tmillion", GradeDecision.FAIL),
        ("$2 million", "USD 2\tmillion", GradeDecision.PASS),
        ("$100", "$100.50", GradeDecision.FAIL),
    ],
)
def test_same_price_evidence_in_document_and_entity(
    claim: str, text: str, expected: GradeDecision
) -> None:
    grader = PricingGrader()
    doc = GradingContext(answer=claim, retrieved_documents=[RetrievedDoc(content=text)])
    assert grader.grade(doc).decision == expected
    for entity in ({"fee": text}, {"items": [None, {"fee": text}]}):
        ctx = GradingContext(answer=claim, kg_entities=[entity])
        assert grader.grade(ctx).decision == expected


def test_entity_structure_does_not_invent_prices() -> None:
    ctx = GradingContext(
        answer="Fee: USD 100",
        kg_entities=[{"USD 100": None, "currency": "USD", "amount": "100", "other": 100}],
    )
    assert PricingGrader().grade(ctx).decision == GradeDecision.FAIL


@pytest.mark.parametrize(
    ("text", "correct", "wrong"),
    [
        ("In 2026 USD\n100", "USD 100", "USD 2026"),
        ("In 2026 IDR\n100", "IDR 100", "IDR 2026"),
        ("750.000 IDR 1\ntahun", "IDR 750000", "IDR 1"),
        ("500.000 IDR\n30 days", "IDR 500000", "IDR 30"),
    ],
)
def test_currency_placement_ignores_wrapping(text: str, correct: str, wrong: str) -> None:
    for source in (
        {"retrieved_documents": [RetrievedDoc(content=text)]},
        {"kg_entities": [{"cost": text}]},
    ):
        grader = PricingGrader()
        assert grader.grade(GradingContext(answer=correct, **source)).decision == GradeDecision.PASS
        assert grader.grade(GradingContext(answer=wrong, **source)).decision == GradeDecision.FAIL


@pytest.mark.parametrize(
    ("source", "claim", "position", "wrong"),
    [
        ("2026 IDR\n100", "Rp 100", 5, "Rp 2026"),
        ("750.000 IDR 1 tahun", "IDR 750000", 0, "IDR 1"),
        ("Fee $100 millionaires", "USD 100", 4, "USD 100 million"),
        ("Fee $100.50", "$100.50", 4, "$100"),
        ("Cost Rp 5\njuta", "IDR 5000000", 5, "Rp 5"),
    ],
)
def test_window_changes_eligibility_only_at_price_start(
    source: str, claim: str, position: int, wrong: str
) -> None:
    for cut in range(len(source) + 1):
        grader = PricingGrader(document_limit=cut)
        ctx = GradingContext(answer=claim, retrieved_documents=[RetrievedDoc(content=source)])
        expected = GradeDecision.PASS if cut > position else GradeDecision.FAIL
        assert grader.grade(ctx).decision == expected, cut
        ctx.answer = wrong
        assert grader.grade(ctx).decision == GradeDecision.FAIL, cut

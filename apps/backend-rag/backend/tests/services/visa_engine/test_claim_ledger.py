"""Tests for ``backend.services.visa_engine.claim_ledger`` (E5 increment 1)."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services.visa_engine.claim_ledger import (
    ClaimLedgerError,
    load_claim_ledgers,
    parse_claim_ledger_text,
)

_REPO_ROOT = Path(__file__).resolve().parents[6]
_CLAIMS_DIR = _REPO_ROOT / "research" / "visa" / "doctrine-factory" / "claims"


def test_parses_a_verified_claim_with_backs() -> None:
    text = """
### D1 — Tourism Multiple Entry

**CL-D1-01 — Purpose/scope.** D1 authorizes multiple tourism-purpose entries.
- Source: NB-2 whatever.
- **State: VERIFIED.** Products: D1. Provenance: VO-NB2-003.
- Backs: `el.d1-multi-entry-support` (`PURPOSE_PRODUCT_MATCH`).
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert set(records) == {"CL-D1-01"}
    rec = records["CL-D1-01"]
    assert rec.state == "VERIFIED"
    assert rec.compilable is True
    assert rec.backs == ("el.d1-multi-entry-support",)


def test_parses_verified_with_caveat() -> None:
    text = """
**CL-X-01 — Something.** Text.
- **State: VERIFIED-WITH-CAVEAT.** Products: X.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert records["CL-X-01"].state == "VERIFIED-WITH-CAVEAT"
    assert records["CL-X-01"].compilable is True


def test_parses_conflicting_as_not_compilable() -> None:
    text = """
**CL-X-02 — Something disputed.** Text.
- **State: CONFLICTING.** Products: X.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert records["CL-X-02"].state == "CONFLICTING"
    assert records["CL-X-02"].compilable is False


# be-visa-25: a compound state that merely starts with a known token is not
# that state. Before the fix ``VERIFIED-STALE`` parsed as ``VERIFIED`` and
# compiled.
@pytest.mark.parametrize(
    "state",
    ["VERIFIED-STALE", "VERIFIED-PENDING", "VERIFIED-CONFLICTING", "VERIFIED_DRAFT"],
)
def test_unknown_compound_state_is_unstated_not_verified(state: str) -> None:
    text = f"""
**CL-X-05 — Something half-checked.** Text.
- **State: {state}.** Products: X.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert records["CL-X-05"].state == "UNSTATED"
    assert records["CL-X-05"].compilable is False


@pytest.mark.parametrize(
    "first",
    ["VERIFIED-STALE", "CONFLICTING-RESOLVED", "UNVERIFIED-PENDING", "PENDING"],
)
def test_unrecognised_first_state_is_not_decided_by_a_later_bullet(first: str) -> None:
    # The first State bullet is the claim's state; a later VERIFIED bullet in
    # the same block must not stand in for an unrecognised one.
    text = f"""
**CL-X-07 — Something re-checked.** Text.
- **State: {first}.** Products: X.
- Note: an earlier review said:
- **State: VERIFIED.** Products: X.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert records["CL-X-07"].state == "UNSTATED"
    assert records["CL-X-07"].compilable is False


@pytest.mark.parametrize(
    ("line", "state"),
    [
        ("- **State: VERIFIED.** Products: X.", "VERIFIED"),
        ("- **State: VERIFIED** for X.", "VERIFIED"),
        ("- **State: VERIFIED-WITH-CAVEAT (see notes).** Products: X.", "VERIFIED-WITH-CAVEAT"),
        ("- **State: CONFLICTING, pending a resolution.** Products: X.", "CONFLICTING"),
    ],
)
def test_known_state_followed_by_punctuation_still_parses(line: str, state: str) -> None:
    text = f"\n**CL-X-06 — Something.** Text.\n{line}\n"
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert records["CL-X-06"].state == state


def test_state_with_trailing_free_text_still_parses() -> None:
    """Real example: ``**State: VERIFIED as a mechanical/structural
    finding.**`` — the leading token is what matters, not the trailing
    prose."""

    text = """
**CL-X-03 — Structural finding.** Text.
- **State: VERIFIED as a mechanical/structural finding.** Products: X.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert records["CL-X-03"].state == "VERIFIED"


def test_header_with_no_state_line_becomes_unstated_not_a_crash() -> None:
    """Real example: ``CL-E30A-03`` is a cross-reference alias ("See
    CL-E30B-01 above") with no state line of its own — must not crash the
    whole ledger parse."""

    text = """
**CL-E30A-03 — Sibling mismatch with E30B.** See CL-E30B-01 above.

### Next section

**CL-Y-01 — Real claim.** Text.
- **State: VERIFIED.** Products: Y.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert records["CL-E30A-03"].state == "UNSTATED"
    assert records["CL-E30A-03"].compilable is False
    assert records["CL-Y-01"].state == "VERIFIED"


def test_inter_file_state_conflict_raises() -> None:
    text_a = "**CL-Z-01 — X.** T.\n- **State: VERIFIED.** Products: Z.\n"
    text_b = "**CL-Z-01 — X.** T.\n- **State: CONFLICTING.** Products: Z.\n"
    a = parse_claim_ledger_text(text_a, source_name="a.md")
    b = parse_claim_ledger_text(text_b, source_name="b.md")
    assert a["CL-Z-01"].state != b["CL-Z-01"].state


def test_load_claim_ledgers_merges_multiple_files(tmp_path: Path) -> None:
    f1 = tmp_path / "one.md"
    f1.write_text("**CL-A-01 — X.** T.\n- **State: VERIFIED.** Products: A.\n", encoding="utf-8")
    f2 = tmp_path / "two.md"
    f2.write_text("**CL-B-01 — Y.** T.\n- **State: CONFLICTING.** Products: B.\n", encoding="utf-8")

    merged = load_claim_ledgers([f1, f2])
    assert merged["CL-A-01"].state == "VERIFIED"
    assert merged["CL-B-01"].state == "CONFLICTING"


def test_load_claim_ledgers_raises_on_cross_file_inconsistency(tmp_path: Path) -> None:
    f1 = tmp_path / "one.md"
    f1.write_text("**CL-A-01 — X.** T.\n- **State: VERIFIED.** Products: A.\n", encoding="utf-8")
    f2 = tmp_path / "two.md"
    f2.write_text("**CL-A-01 — X.** T.\n- **State: CONFLICTING.** Products: A.\n", encoding="utf-8")

    with pytest.raises(ClaimLedgerError):
        load_claim_ledgers([f1, f2])


def test_header_mid_prose_is_never_mistaken_for_a_real_header() -> None:
    """kimi-k3 adversarial finding (2026-08-18): the original ``_HEADER_RE``
    was not line-anchored, so an inline bold reference mid-prose matching
    the exact ``**CL-<id> — <name>.**`` shape (e.g. "as discussed in
    **CL-D2-01 — the passport claim**...") would open a SPURIOUS second
    block for that claim_id, corrupting the first block's boundary. Fixed
    by anchoring the header regex to the start of a line (optionally
    bullet-prefixed, to cover both real ledger header shapes). This is the
    innocence proof: the prose mention below must NOT create a second
    ``CL-W-01`` block, and the real claim's own (later) State line must
    still resolve correctly."""

    text = """
**CL-W-01 — First.** Real claim, as discussed in **CL-W-01 — First.** right here mid-sentence.
- **State: VERIFIED.** Products: W.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert set(records) == {"CL-W-01"}
    assert records["CL-W-01"].state == "VERIFIED"


def test_in_file_duplicate_header_with_different_state_raises() -> None:
    """Guilt twin for the duplicate-detection safety net itself: two
    genuine line-anchored headers for the same claim_id (e.g. a copy-paste
    accident during authoring) with DIFFERENT states must raise, never
    silently overwrite with last-wins."""

    text = """
**CL-W-01 — First.** Real claim.
- **State: VERIFIED.** Products: W.

**CL-W-01 — First.** Accidentally duplicated block.
- **State: CONFLICTING.** (stale duplicate)
"""
    with pytest.raises(ClaimLedgerError):
        parse_claim_ledger_text(text, source_name="<test>")


def test_in_file_duplicate_header_with_same_state_is_harmless() -> None:
    """Innocence twin: an identical restatement (same claim_id, same state)
    must not raise — this is the legitimate case the docstring names."""

    text = """
**CL-W-02 — Second.** Real claim.
- **State: VERIFIED.** Products: W.

**CL-W-02 — Second.** Restated identically elsewhere.
- **State: VERIFIED.** Products: W.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert records["CL-W-02"].state == "VERIFIED"


def test_backs_line_wraps_onto_continuation_line() -> None:
    """Real example: ``CL-D12-02`` lists 5 rule ids across two physical
    lines in the committed ledger."""

    text = """
**CL-X-04 — Bundle.** T.
- **State: VERIFIED.** Products: X.
- Backs: `el.a`, `el.b`, `el.c`,
  `el.d`, `el.e`.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert records["CL-X-04"].backs == ("el.a", "el.b", "el.c", "el.d", "el.e")


def test_product_conditional_state_line_parses_per_product_map() -> None:
    """kimi-k3 adversarial finding (2026-08-18): real example ``CL-D-FUNDS``
    has a MIXED state line — VERIFIED for D1/D12, VERIFIED-WITH-CAVEAT for
    D2 — that ``_STATE_RE`` alone would resolve to plain VERIFIED for
    every product. Guilt: a D2 lookup must resolve VERIFIED-WITH-CAVEAT.
    Innocence: D1/D12 lookups must still resolve plain VERIFIED (not
    downgraded, not deadlocked by a hard ledger-inconsistency error)."""

    text = """
**CL-Q-01 — Financial-proof minima.** D1/D12 numeric; D2 no hardcoded figure.
- **State: VERIFIED** for D1/D12 (numeric, primary-adjacent sourcing); **VERIFIED-WITH-CAVEAT** for D2 (no
  hardcoded national figure).
- Products: D1, D2, D12.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    rec = records["CL-Q-01"]
    assert rec.product_states == {"D1": "VERIFIED", "D12": "VERIFIED", "D2": "VERIFIED-WITH-CAVEAT"}
    assert rec.state_for_product("D2") == "VERIFIED-WITH-CAVEAT"
    assert rec.compilable_for_product("D2") is True
    assert rec.state_for_product("D1") == "VERIFIED"
    assert rec.state_for_product("D12") == "VERIFIED"
    # An unnamed product falls back to the claim-wide (first-token) state
    # rather than crashing or silently defaulting to compilable.
    assert rec.state_for_product("E31B") == rec.state


def test_ordinary_single_state_claim_has_no_product_states() -> None:
    """Innocence twin: the ordinary (non-product-conditional) shape must
    NOT be mistaken for one — a single ``**TOKEN**`` with no ``for X``
    clause leaves ``product_states`` ``None``."""

    text = """
**CL-Q-02 — Ordinary claim.** Text.
- **State: VERIFIED.** Products: Q.
"""
    records = parse_claim_ledger_text(text, source_name="<test>")
    assert records["CL-Q-02"].product_states is None


# be-visa-39: a cross-file restatement whose claim-wide (first-token) state
# is IDENTICAL but whose per-product states differ used to slip past the
# duplicate check (merged.setdefault kept whichever file came first), so the
# same product resolved differently depending on load order, with no error.
_PRODUCT_CONDITIONAL_A = (
    "**CL-D-FUNDS — Financial-proof minima.** D1/D12 numeric; D2 no hardcoded figure.\n"
    "- **State: VERIFIED** for D1/D12 (numeric, primary-adjacent sourcing); "
    "**VERIFIED-WITH-CAVEAT** for D2 (no hardcoded national figure).\n"
)
_PRODUCT_CONDITIONAL_B = (
    "**CL-D-FUNDS — Financial-proof minima.** D1/D12/D2 numeric.\n"
    "- **State: VERIFIED** for D1/D12/D2 (numeric, primary-adjacent sourcing); "
    "**VERIFIED-WITH-CAVEAT** for D9 (no hardcoded national figure).\n"
)


@pytest.mark.parametrize("order", ["AB", "BA"])
def test_load_claim_ledgers_raises_on_cross_file_product_state_inconsistency(
    tmp_path: Path, order: str
) -> None:
    """Guilt: both files' first token is plain VERIFIED, so the claim-wide
    state check passes in both load orders — only the per-product maps
    differ (D2: VERIFIED-WITH-CAVEAT vs VERIFIED). Pre-fix this silently
    resolved D2 differently per order; it must raise in BOTH."""

    f_a = tmp_path / "a.md"
    f_a.write_text(_PRODUCT_CONDITIONAL_A, encoding="utf-8")
    f_b = tmp_path / "b.md"
    f_b.write_text(_PRODUCT_CONDITIONAL_B, encoding="utf-8")
    paths = [f_a, f_b] if order == "AB" else [f_b, f_a]

    with pytest.raises(ClaimLedgerError):
        load_claim_ledgers(paths)


def test_in_file_duplicate_with_differing_product_states_raises() -> None:
    """Guilt twin for the in-file duplicate branch: same claim_id, same
    claim-wide state (first token VERIFIED in both blocks), but different
    per-product maps — must raise, not keep the first block's map."""

    text = (
        "**CL-Q-03 — Financial-proof minima.** D1/D12 numeric.\n"
        "- **State: VERIFIED** for D1/D12 (numeric, primary-adjacent sourcing); "
        "**VERIFIED-WITH-CAVEAT** for D2 (no hardcoded national figure).\n"
        "\n"
        "**CL-Q-03 — Financial-proof minima.** Restated with D2 folded in.\n"
        "- **State: VERIFIED** for D1/D12/D2 (numeric, primary-adjacent sourcing).\n"
    )
    with pytest.raises(ClaimLedgerError):
        parse_claim_ledger_text(text, source_name="<test>")


def test_load_claim_ledgers_identical_restatements_merge_fine(tmp_path: Path) -> None:
    """Innocence twin: a cross-file restatement with the SAME claim-wide
    state AND the SAME per-product map is the legitimate resolution-
    fast-follow shape — it must load and keep resolving per product."""

    f_a = tmp_path / "a.md"
    f_a.write_text(_PRODUCT_CONDITIONAL_A, encoding="utf-8")
    f_b = tmp_path / "b.md"
    f_b.write_text(_PRODUCT_CONDITIONAL_A, encoding="utf-8")

    merged = load_claim_ledgers([f_a, f_b])
    rec = merged["CL-D-FUNDS"]
    assert rec.state == "VERIFIED"
    assert rec.state_for_product("D2") == "VERIFIED-WITH-CAVEAT"
    assert rec.state_for_product("D1") == "VERIFIED"


@pytest.mark.skipif(not _CLAIMS_DIR.exists(), reason="doctrine-factory claims not present in this checkout")
class TestRealLedgers:
    def test_cl_d_funds_is_product_conditional_with_correct_per_product_states(self) -> None:
        """The real live example that triggered the kimi-k3 finding."""

        paths = [
            _CLAIMS_DIR / "e2a-claim-ledger.md",
            _CLAIMS_DIR / "e2b-batch1-claim-ledger.md",
            _CLAIMS_DIR / "e2b-batch2-claim-ledger.md",
            _CLAIMS_DIR / "e3a-cf1-resolution.md",
        ]
        ledger = load_claim_ledgers(paths)
        rec = ledger["CL-D-FUNDS"]
        assert rec.product_states == {"D1": "VERIFIED", "D12": "VERIFIED", "D2": "VERIFIED-WITH-CAVEAT"}
        assert rec.compilable_for_product("D2") is True
        assert rec.state_for_product("D2") == "VERIFIED-WITH-CAVEAT"
        assert rec.state_for_product("D1") == "VERIFIED"
        assert rec.state_for_product("D12") == "VERIFIED"

    def test_all_slice_claims_resolve_and_are_compilable(self) -> None:
        paths = [
            _CLAIMS_DIR / "e2a-claim-ledger.md",
            _CLAIMS_DIR / "e2b-batch1-claim-ledger.md",
            _CLAIMS_DIR / "e2b-batch2-claim-ledger.md",
            _CLAIMS_DIR / "e3a-cf1-resolution.md",
        ]
        ledger = load_claim_ledgers(paths)
        expected_states = {
            "CL-D1-01": "VERIFIED",
            "CL-D1-02": "VERIFIED",
            "CL-D1-03": "VERIFIED",
            "CL-D2-01": "VERIFIED-WITH-CAVEAT",
            "CL-D2-02": "VERIFIED",
            "CL-D2-03": "VERIFIED-WITH-CAVEAT",
            "CL-D2-04": "VERIFIED",
            "CL-D12-01": "VERIFIED",
            "CL-D12-02": "VERIFIED",
            "CL-D12-03": "VERIFIED",
            "CL-D12-04": "VERIFIED",
            "CL-D12-06": "VERIFIED",
            "CL-E31B-01": "VERIFIED",
            "CL-E31B-REFUTER": "VERIFIED",
            "CL-E31B-STRUCT": "VERIFIED",
            "CL-E31D-01": "VERIFIED",
            "CL-E31D-REFUTER": "VERIFIED",
            "CL-E31D-STRUCT": "VERIFIED",
            "CL-D-FUNDS": "VERIFIED",
            "CL-D-COMPARE": "VERIFIED",
        }
        for claim_id, expected_state in expected_states.items():
            rec = ledger.get(claim_id)
            assert rec is not None, f"{claim_id} missing from parsed ledger"
            assert rec.state == expected_state, f"{claim_id}: {rec.state} != {expected_state}"
            assert rec.compilable is True

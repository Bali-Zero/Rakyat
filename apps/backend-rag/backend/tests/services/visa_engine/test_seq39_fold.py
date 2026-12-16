"""Pack 39: Guinea on the calling visa list, three extendable permits, and the C12 bound at 360.

The fold (``fold_pack_seq39.build_source``) is fed the real seq-38 ledger, or a copy of it in a
temporary folder with one saved page edited; nothing is written under research/.  Each rule of the
fold has the test that fails when the rule is broken (guilt) and the one that proves it still lets
the right thing through (innocence):

(a) the parent: only the signed 38, by digest;
(b) Guinea: the predicate is the decree's seven, no gap, no extra, no repeat, sorted;
(c) the three policies: exactly the parent's values go in, exactly the one shape comes out, and
    the saved page of each code holds the sentence that proves it;
(d) nothing else changes, field by field; the C12 bound moves from 180 to exactly 360;
(e) the engine model: the two shapes of an allowed VERIFIED policy, and every refused mix;
(f) the client text, before and after, en and id;
(g) the decision: GN alone, GN+FR, FR, NG on 38 and on 39, C12 at 180/181/270/360/361 days, and
    the whole walk census.
"""

from __future__ import annotations

import copy
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from backend.scripts.visa_engine import fold_pack_seq38 as seq38
from backend.scripts.visa_engine import fold_pack_seq39 as fold
from backend.scripts.visa_engine import gold_coverage_eval as replay
from backend.scripts.visa_engine.baseline_ledger import saved_fingerprint
from backend.scripts.visa_engine.compile_pack import compile_pack_source, wrap_as_unsigned_pack
from backend.scripts.visa_engine.fold_pack_generic import canonicalize_json
from backend.scripts.visa_engine.ledger_paths import receipt_text_path
from backend.services.visa_engine import evaluate_path
from backend.services.visa_engine.compiler import build_compiled_pack
from backend.services.visa_engine.models import ExtensionPolicy, ProductNames

PACKS = fold.PACKS
LEDGER = fold.DEFAULT_LEDGER
PARENT = json.loads((PACKS / "rulepack-prod-038.source.json").read_bytes())
WALKS = Path(__file__).parent / "gold_coverage/fixtures/walks"
C12_WALK = WALKS / "offshore_business_exploring_offshore_application.json"
AS_OF = datetime(2026, 12, 16, 12, tzinfo=UTC)
NOT_STATED = {
    "status": "VERIFIED",
    "allowed": True,
    "reason_code": None,
    "days_per_extension": None,
    "maximum_extensions": 0,
}
C12_RULE = "el.c12.single-entry-preinvestment"


@pytest.fixture(scope="module")
def built() -> dict[str, Any]:
    return fold.build_source(LEDGER)


def _rule(pack: dict[str, Any], rule_id: str) -> dict[str, Any]:
    return next(r for r in pack["rules"] if r["rule_id"] == rule_id)


def _product(pack: dict[str, Any], code: str) -> dict[str, Any]:
    return next(p for p in pack["products"] if p["product_code"] == code)


def _bound(pack: dict[str, Any]) -> int:
    (arg,) = [
        a
        for a in _rule(pack, C12_RULE)["when"]["args"]
        if a.get("op") == "lte" and a.get("fact") == "intent.stay_days"
    ]
    return arg["value"]


def _record_id(source_key: str) -> str:
    return next(
        r["source_record_id"] for r in PARENT["source_records"] if r["source_key"] == source_key
    )


def _rewrite_receipts(ledger: Path, record_id: str, change: Any, *, drop: bool = False) -> None:
    for receipts_path in ledger.glob("*-receipts.jsonl"):
        rows = [json.loads(line) for line in receipts_path.read_text().splitlines() if line]
        kept = []
        for row in rows:
            if row["source_record_id"] == record_id:
                if drop:
                    continue
                change(row)
            kept.append(row)
        receipts_path.write_text("".join(json.dumps(r) + "\n" for r in kept), encoding="utf-8")


def _edited_ledger(tmp_path: Path, source_key: str, edit: Any) -> Path:
    """A copy of the seq-38 ledger whose saved page of ``source_key`` went through ``edit``.

    The receipt's fingerprint is recomputed, so the page is "own text" and only the fold's own
    reading of it can refuse it."""
    ledger = tmp_path / "ledger"
    shutil.copytree(LEDGER, ledger)

    def change(row: dict[str, Any]) -> None:
        text_path = receipt_text_path(ledger / "text", row)
        body = edit(text_path.read_text(encoding="utf-8"))
        text_path.write_text(body, encoding="utf-8")
        row["visible_text_sha256"] = saved_fingerprint(body[:-1] if body.endswith("\n") else body)

    _rewrite_receipts(ledger, _record_id(source_key), change)
    return ledger


# --- (a) the parent ----------------------------------------------------------------------------


def test_a_the_fold_is_a_deterministic_successor_of_signed_038(built: dict[str, Any]) -> None:
    assert built["sequence"] == 39
    assert (
        built["previous_payload_sha256"]
        == fold.PARENT_DIGEST
        == "ff91134455fd116cb920e354efaac8947ed08ce6ba8889b0c6dc3824cf385c79"
    )
    assert fold.sha256_hex(canonicalize_json(PARENT)) == fold.PARENT_DIGEST
    assert built["rule_pack_id"] == str(fold._rule_pack_id(39)) != PARENT["rule_pack_id"]
    assert built["rollback_of_payload_sha256"] is None
    assert built["created_by"] == fold.CREATED_BY != PARENT["created_by"]
    assert built["created_at"] == fold.CREATED_AT > PARENT["created_at"]
    assert built["version"] == fold.VERSION != PARENT["version"]
    assert fold.build_source(LEDGER) == built


def test_a_the_source_on_disk_is_the_fold(built: dict[str, Any]) -> None:
    on_disk = (PACKS / "rulepack-prod-039.source.json").read_text(encoding="utf-8")
    assert on_disk == json.dumps(built, ensure_ascii=False, indent=2) + "\n"
    assert fold.main(["--check"]) == 0


def test_a_check_mode_refuses_a_source_that_differs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fold, "VERSION", "2026.12.17")
    with pytest.raises(SystemExit, match="differs from its deterministic fold"):
        fold.main(["--check"])


def test_a_guilt_a_wrong_parent_digest_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fold, "PARENT_DIGEST", "0" * 64)
    with pytest.raises(SystemExit, match="expected signed sequence 38"):
        fold.build_source(LEDGER)


def test_a_guilt_a_wrong_parent_sequence_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fold, "PARENT_SEQUENCE", 37)
    with pytest.raises(SystemExit, match="expected signed sequence 37"):
        fold.build_source(LEDGER)


def test_a_guilt_a_created_at_that_does_not_follow_the_parent_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fold, "CREATED_AT", PARENT["created_at"])
    with pytest.raises(SystemExit, match="created_at does not follow"):
        fold.build_source(LEDGER)


def test_a_the_created_at_follows_the_signature_of_38() -> None:
    signed = json.loads((PACKS / "rulepack-prod-038.signed.json").read_bytes())
    created = datetime.fromisoformat(fold.CREATED_AT)
    assert created > datetime.fromisoformat(signed["protected"]["signed_at"])


def test_a_guilt_a_source_that_is_not_what_the_signature_covers_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    forged = copy.deepcopy(PARENT)
    forged["version"] = "2026.12.99"
    packs = tmp_path / "packs"
    packs.mkdir()
    shutil.copy(PACKS / "rulepack-prod-038.signed.json", packs / "rulepack-prod-038.signed.json")
    (packs / "rulepack-prod-038.source.json").write_text(json.dumps(forged), encoding="utf-8")
    monkeypatch.setattr(fold, "PACKS", packs)
    with pytest.raises(SystemExit, match="anchor source digest"):
        fold.build_source(LEDGER)


# --- (b) Guinea --------------------------------------------------------------------------------


def _decree_calling() -> list[str]:
    decrees = seq38.load_decrees(LEDGER)
    return sorted(c["iso"] for c in decrees["calling"]["countries"])


def test_b_the_calling_predicate_is_the_decrees_seven_sorted(built: dict[str, Any]) -> None:
    values = _rule(built, fold.CALLING_RULE_ID)["when"]["values"]
    assert values == ["AF", "GN", "IL", "KP", "LR", "NG", "SO"] == _decree_calling()
    old = _rule(PARENT, fold.CALLING_RULE_ID)
    assert old["when"]["values"] == ["AF", "IL", "KP", "LR", "NG", "SO"]
    new = _rule(built, fold.CALLING_RULE_ID)
    # nothing but the one list moved in that rule
    assert {**old, "when": {**old["when"], "values": None}} == {
        **new,
        "when": {**new["when"], "values": None},
    }


def test_b_the_voa_lists_and_the_dual_rule_are_untouched(built: dict[str, Any]) -> None:
    for rule_id in ("el.b1.tourism", "hf.b1.not-voa-nationality", "hf.b1.voa-dual-nationality"):
        assert _rule(built, rule_id) == _rule(PARENT, rule_id)
    voa = {c["iso"] for c in seq38.load_decrees(LEDGER)["voa"]["countries"]}
    dual = _rule(built, "hf.b1.voa-dual-nationality")["when"]["args"][0]["values"]
    assert set(dual) == voa and len(dual) == 97


def test_b_innocence_the_seven_pass_the_check(built: dict[str, Any]) -> None:
    fold.assert_calling_list_is_the_decree(built["rules"], seq38.load_decrees(LEDGER))


def _with_calling(pack: dict[str, Any], values: list[str]) -> list[dict[str, Any]]:
    rules = copy.deepcopy(pack["rules"])
    _rule({"rules": rules}, fold.CALLING_RULE_ID)["when"]["values"] = values
    return rules


@pytest.mark.parametrize(
    "values",
    [
        ["AF", "IL", "KP", "LR", "NG", "SO"],  # Guinea missing: the seventh country
        ["AF", "GN", "IL", "KP", "LR", "NG"],  # another one missing
        ["AF", "GN", "IL", "KP", "LR", "NG", "SO", "FR"],  # one too many
        ["AF", "GN", "IL", "KP", "LR", "NG", "FR"],  # one replaced
        ["AF", "GN", "IL", "KP", "LR", "NG", "NG", "SO"],  # a repeat
        ["SO", "NG", "LR", "KP", "IL", "GN", "AF"],  # same set, not sorted
        [],
    ],
)
def test_b_guilt_a_predicate_that_is_not_the_decrees_seven_is_refused(
    built: dict[str, Any], values: list[str]
) -> None:
    rules = _with_calling(built, values)
    with pytest.raises(SystemExit, match="is not the calling visa decree"):
        fold.assert_calling_list_is_the_decree(rules, seq38.load_decrees(LEDGER))


def test_b_guilt_the_parents_six_are_a_gap_now() -> None:
    with pytest.raises(SystemExit, match=r"missing \['GN'\]"):
        fold.assert_calling_list_is_the_decree(PARENT["rules"], seq38.load_decrees(LEDGER))


def test_b_guilt_a_decree_that_does_not_hold_seven_is_refused(built: dict[str, Any]) -> None:
    decrees = copy.deepcopy(seq38.load_decrees(LEDGER))
    decrees["calling"]["countries"] = decrees["calling"]["countries"][:6]
    with pytest.raises(SystemExit, match="must name seven"):
        fold.assert_calling_list_is_the_decree(built["rules"], decrees)


def test_b_guilt_the_fold_refuses_a_parent_that_already_holds_guinea(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fold, "PARENT_CALLING_VALUES", ["AF", "GN", "IL", "KP", "LR", "NG", "SO"])
    with pytest.raises(SystemExit, match="six values this fold expects"):
        fold.build_source(LEDGER)


# --- (c) the three policies and their proof ----------------------------------------------------


def test_c_the_three_products_say_extendable_and_nothing_else_moved(built: dict[str, Any]) -> None:
    for code in ("C12", "E30A", "E30B"):
        assert _product(built, code)["extension_policy"] == NOT_STATED
        before = _product(PARENT, code)
        assert before["extension_policy"]["status"] == "UNKNOWN"
        assert {**before, "extension_policy": None} == {
            **_product(built, code),
            "extension_policy": None,
        }
        # same product version id: the rules cite it, as seq-36 did for D12
        assert _product(built, code)["product_version_id"] == before["product_version_id"]


def test_c_d12_and_every_other_product_are_byte_equal(built: dict[str, Any]) -> None:
    assert _product(built, "D12")["extension_policy"] == {
        "status": "VERIFIED",
        "allowed": True,
        "reason_code": None,
        "days_per_extension": 180,
        "maximum_extensions": 1,
    }
    for old, new in zip(PARENT["products"], built["products"], strict=True):
        if old["product_code"] not in fold.EXTENSION_PRODUCTS:
            assert old == new, old["product_code"]
    changed = [
        o["product_code"]
        for o, n in zip(PARENT["products"], built["products"], strict=True)
        if o != n
    ]
    assert sorted(changed) == ["C12", "E30A", "E30B"]


def test_c_the_first_stay_of_c12_stays_60_to_180(built: dict[str, Any]) -> None:
    assert _product(built, "C12")["stay_policy"] == {
        "kind": "FIXED_DAYS",
        "minimum_days": 60,
        "maximum_days": 180,
    }


@pytest.mark.parametrize("code", sorted(fold.EXTENSION_PRODUCTS))
def test_c_innocence_the_saved_pages_carry_their_sentence(code: str) -> None:
    ledger = fold.load_ledger(LEDGER)
    by_key = {r["source_key"]: r for r in PARENT["source_records"]}
    fold.assert_page_proves_extension(ledger, by_key, code)


@pytest.mark.parametrize("code", sorted(fold.EXTENSION_PRODUCTS))
def test_c_guilt_a_page_without_the_sentence_is_refused(tmp_path: Path, code: str) -> None:
    sentence = fold.EXTENSION_PRODUCTS[code][1]
    ledger = _edited_ledger(
        tmp_path, seq38.visa_page_key(code), lambda t: t.replace(sentence, "Tidak ada.")
    )
    with pytest.raises(SystemExit, match="does not carry the sentence"):
        fold.build_source(ledger)


def test_c_guilt_c12_with_only_the_weaker_page_sentence_is_refused(tmp_path: Path) -> None:
    """«dapat diperpanjang» alone does not say several times, up to 12 months."""
    ledger = _edited_ledger(
        tmp_path,
        seq38.visa_page_key("C12"),
        lambda t: t.replace("beberapa kali hingga maksimal 12 bulan", "satu kali"),
    )
    with pytest.raises(SystemExit, match="does not carry the sentence"):
        fold.build_source(ledger)


@pytest.mark.parametrize("code", sorted(fold.EXTENSION_PRODUCTS))
def test_c_guilt_a_page_changed_elsewhere_is_not_the_text_the_pack_pins(
    tmp_path: Path, code: str
) -> None:
    ledger = _edited_ledger(tmp_path, seq38.visa_page_key(code), lambda t: t + "Tambahan.\n")
    with pytest.raises(SystemExit, match="content_sha256 pins"):
        fold.build_source(ledger)


@pytest.mark.parametrize("code", sorted(fold.EXTENSION_PRODUCTS))
def test_c_guilt_a_ledger_without_a_read_of_the_page_is_refused(tmp_path: Path, code: str) -> None:
    ledger = tmp_path / "ledger"
    shutil.copytree(LEDGER, ledger)
    _rewrite_receipts(ledger, _record_id(seq38.visa_page_key(code)), lambda r: None, drop=True)
    with pytest.raises(SystemExit, match="no successful read"):
        fold.build_source(ledger)


def test_c_guilt_a_saved_page_that_lost_its_fingerprint_is_refused(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger"
    shutil.copytree(LEDGER, ledger)
    _rewrite_receipts(
        ledger,
        _record_id(seq38.visa_page_key("E30A")),
        lambda r: r.__setitem__("visible_text_sha256", "0" * 64),
    )
    with pytest.raises(SystemExit, match="lost its fingerprint"):
        fold.build_source(ledger)


def _complete(child: dict[str, Any]) -> dict[str, Any]:
    """``child`` with the three policies, Guinea and the C12 bound of a real child."""
    out = copy.deepcopy(child)
    for code in fold.EXTENSION_PRODUCTS:
        _product(out, code)["extension_policy"] = dict(NOT_STATED)
    _rule(out, fold.CALLING_RULE_ID)["when"]["values"] = list(fold.CHILD_CALLING_VALUES)
    _set_bound(out, 360)
    return out


def _set_bound(pack: dict[str, Any], value: int) -> None:
    for arg in _rule(pack, C12_RULE)["when"]["args"]:
        if arg.get("op") == "lte" and arg.get("fact") == "intent.stay_days":
            arg["value"] = value


@pytest.mark.parametrize(
    ("code", "policy"),
    [
        ("C12", {"status": "UNKNOWN", "reason_code": "EXTENSION_POLICY_NOT_VERIFIED"}),
        ("C12", {"status": "VERIFIED", "reason_code": None, "allowed": False}),
        ("E30A", {"reason_code": "C12_EXTENSION_SHAPE_NOT_STATED"}),
        ("E30B", {"status": "VERIFIED", "allowed": True, "reason_code": None}),
    ],
)
def test_c_guilt_a_parent_that_does_not_hold_the_expected_policy_is_refused(
    code: str, policy: dict[str, Any]
) -> None:
    parent = copy.deepcopy(PARENT)
    _product(parent, code)["extension_policy"].update(policy)
    with pytest.raises(SystemExit, match="is not the value this fold expects"):
        fold.assert_only_expected_changes(parent, _complete(PARENT))


# --- (d) nothing else changes ------------------------------------------------------------------


def test_d_the_c12_bound_goes_from_180_to_exactly_360(built: dict[str, Any]) -> None:
    assert _bound(PARENT) == 180
    assert _bound(built) == 360 == fold.C12_BOUND_CHILD
    assert fold.C12_BOUND_PARENT == 180
    old, new = _rule(PARENT, C12_RULE), _rule(built, C12_RULE)
    probe = copy.deepcopy(new)
    _set_bound({"rules": [probe]}, 180)
    assert probe == old  # the bound is the only difference of the rule


@pytest.mark.parametrize("wrong", [180, 365])
def test_d_guilt_a_fold_that_writes_180_or_365_does_not_reproduce_the_source(
    monkeypatch: pytest.MonkeyPatch, wrong: int
) -> None:
    monkeypatch.setattr(fold, "C12_BOUND_CHILD", wrong)
    assert _bound(fold.build_source(LEDGER)) == wrong  # the fold is self-consistent...
    with pytest.raises(SystemExit, match="differs from its deterministic fold"):
        fold.main(["--check"])  # ...and the pinned source says no


@pytest.mark.parametrize("value", [180, 181, 359, 361, 365, 720])
def test_d_guilt_a_child_with_any_other_bound_is_refused(built: dict[str, Any], value: int) -> None:
    child = copy.deepcopy(built)
    _set_bound(child, value)
    with pytest.raises(SystemExit, match="changed beyond the one value"):
        fold.assert_only_expected_changes(PARENT, child)


def test_d_guilt_a_parent_whose_bound_is_not_180_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fold, "C12_BOUND_PARENT", 170)
    with pytest.raises(SystemExit, match="bound is not 170"):
        fold.build_source(LEDGER)


def test_d_innocence_the_real_child_passes_the_whole_check(built: dict[str, Any]) -> None:
    fold.assert_only_expected_changes(PARENT, built)


def _mutated(built: dict[str, Any], change: Any) -> dict[str, Any]:
    child = copy.deepcopy(built)
    change(child)
    return child


def _d12_days(c: dict[str, Any]) -> None:
    _product(c, "D12")["extension_policy"]["days_per_extension"] = 90


def _d12_count(c: dict[str, Any]) -> None:
    _product(c, "D12")["extension_policy"]["maximum_extensions"] = 2


def _d12_not_stated(c: dict[str, Any]) -> None:
    _product(c, "D12")["extension_policy"] = dict(NOT_STATED)


def _c12_other_arg(c: dict[str, Any]) -> None:
    for arg in _rule(c, C12_RULE)["when"]["args"]:
        if arg.get("fact") == "family.sponsor_confirmed":
            arg["value"] = False


def _c12_rule_priority(c: dict[str, Any]) -> None:
    _rule(c, C12_RULE)["priority"] += 1


def _c12_rule_products(c: dict[str, Any]) -> None:
    _rule(c, C12_RULE)["product_version_ids"] = None


def _c12_paid_work_rule(c: dict[str, Any]) -> None:
    rule = next(r for r in c["rules"] if "c12" in r["rule_id"] and r["rule_id"] != C12_RULE)
    rule["priority"] += 1


def _other_rule_priority(c: dict[str, Any]) -> None:
    _rule(c, "hf.citizen")["priority"] += 1


def _calling_rule_priority(c: dict[str, Any]) -> None:
    _rule(c, fold.CALLING_RULE_ID)["priority"] += 1


def _calling_rule_source(c: dict[str, Any]) -> None:
    _rule(c, fold.CALLING_RULE_ID)["source_refs"] = []


def _calling_rule_effect(c: dict[str, Any]) -> None:
    _rule(c, fold.CALLING_RULE_ID)["effect"]["reason_code"] = "OTHER"


def _calling_rule_fact(c: dict[str, Any]) -> None:
    _rule(c, fold.CALLING_RULE_ID)["when"]["fact"] = "person.citizenship"


def _voa_list(c: dict[str, Any]) -> None:
    _rule(c, "hf.b1.not-voa-nationality")["when"]["arg"]["values"].append("GN")


def _dual_rule(c: dict[str, Any]) -> None:
    _rule(c, "hf.b1.voa-dual-nationality")["when"]["args"][1]["values"].remove("GN")


def _rule_dropped(c: dict[str, Any]) -> None:
    c["rules"].pop()


def _rules_reordered(c: dict[str, Any]) -> None:
    c["rules"][0], c["rules"][1] = c["rules"][1], c["rules"][0]


def _source_stamp(c: dict[str, Any]) -> None:
    c["source_records"][0]["verified_at"] = "2026-12-16T00:00:00Z"


def _source_url(c: dict[str, Any]) -> None:
    c["source_records"][3]["canonical_url"] += "x"


def _source_freshness(c: dict[str, Any]) -> None:
    for r in c["source_records"]:
        if r["authority_type"] == "OFFICIAL_PORTAL":
            r["freshness_policy"]["max_age_seconds"] += 1


def _source_dropped(c: dict[str, Any]) -> None:
    c["source_records"].pop()


def _source_added(c: dict[str, Any]) -> None:
    c["source_records"].append(copy.deepcopy(c["source_records"][0]))


def _other_product_policy(c: dict[str, Any]) -> None:
    _product(c, "B1")["extension_policy"] = dict(NOT_STATED)


def _other_product_price(c: dict[str, Any]) -> None:
    _product(c, "D12")["pricing_key"] = "x"


def _three_products_other_field(c: dict[str, Any]) -> None:
    _product(c, "E30A")["duration_options"].pop()


def _c12_stay(c: dict[str, Any]) -> None:
    _product(c, "C12")["stay_policy"]["maximum_days"] = 360


def _c12_other_shape(c: dict[str, Any]) -> None:
    _product(c, "C12")["extension_policy"].update(maximum_extensions=1, days_per_extension=360)


def _e30a_shape_half(c: dict[str, Any]) -> None:
    _product(c, "E30A")["extension_policy"]["days_per_extension"] = 365


def _e30b_unchanged(c: dict[str, Any]) -> None:
    _product(c, "E30B")["extension_policy"] = copy.deepcopy(
        _product(PARENT, "E30B")["extension_policy"]
    )


def _product_dropped(c: dict[str, Any]) -> None:
    c["products"].pop()


def _top_level(c: dict[str, Any]) -> None:
    c["valid_period"] = {**c["valid_period"], "to": "2030-01-01T00:00:00Z"}


def _engine_version(c: dict[str, Any]) -> None:
    c["engine_min_version"] = "1.0.1"


def _extra_key(c: dict[str, Any]) -> None:
    c["extra"] = 1


@pytest.mark.parametrize(
    "change",
    [
        _d12_days,
        _d12_count,
        _d12_not_stated,
        _c12_other_arg,
        _c12_rule_priority,
        _c12_rule_products,
        _c12_paid_work_rule,
        _other_rule_priority,
        _calling_rule_priority,
        _calling_rule_source,
        _calling_rule_effect,
        _calling_rule_fact,
        _voa_list,
        _dual_rule,
        _rule_dropped,
        _rules_reordered,
        _source_stamp,
        _source_url,
        _source_freshness,
        _source_dropped,
        _source_added,
        _other_product_policy,
        _other_product_price,
        _three_products_other_field,
        _c12_stay,
        _c12_other_shape,
        _e30a_shape_half,
        _e30b_unchanged,
        _product_dropped,
        _top_level,
        _engine_version,
        _extra_key,
    ],
    ids=lambda f: f.__name__,
)
def test_d_guilt_any_other_difference_is_refused(built: dict[str, Any], change: Any) -> None:
    with pytest.raises(SystemExit, match="fold_pack_seq39"):
        fold.assert_only_expected_changes(PARENT, _mutated(built, change))


def test_d_guilt_a_second_changed_rule_through_the_whole_fold_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The check runs inside ``build_source``, not only when called alone."""
    real = fold.assert_calling_list_is_the_decree

    def tamper(rules: list[dict[str, Any]], decrees: Any) -> None:
        real(rules, decrees)
        _rule({"rules": rules}, "hf.citizen")["priority"] += 1

    monkeypatch.setattr(fold, "assert_calling_list_is_the_decree", tamper)
    with pytest.raises(SystemExit, match="rule hf.citizen changed"):
        fold.build_source(LEDGER)


# --- (e) the engine model ----------------------------------------------------------------------


def _policy(**kw: Any) -> ExtensionPolicy:
    base: dict[str, Any] = {
        "status": "VERIFIED",
        "reason_code": None,
        "allowed": True,
        "maximum_extensions": 0,
        "days_per_extension": None,
    }
    return ExtensionPolicy(**{**base, **kw})


@pytest.mark.parametrize(
    "kw",
    [
        {},  # (b) extendable, count and length not stated
        {"maximum_extensions": 1, "days_per_extension": 180},  # (a)
        {"maximum_extensions": 100, "days_per_extension": 3650},
        {"maximum_extensions": 5, "days_per_extension": 365},
        {"allowed": False},  # VERIFIED, not extendable
        {"status": "UNKNOWN", "allowed": False, "reason_code": "X"},
        {"status": None, "allowed": True, "maximum_extensions": 7, "days_per_extension": None},
    ],
)
def test_e_the_legal_shapes(kw: dict[str, Any]) -> None:
    assert _policy(**kw) is not None


@pytest.mark.parametrize(
    "kw",
    [
        {"maximum_extensions": 1},  # a count without a length
        {"maximum_extensions": 3},
        {"days_per_extension": 30},  # a length without a count
        {"days_per_extension": 365},
        {"reason_code": "ANY"},  # VERIFIED never carries a reason
        {"allowed": False, "maximum_extensions": 1},
        {"allowed": False, "days_per_extension": 30},
        {"allowed": False, "maximum_extensions": 1, "days_per_extension": 30},
        {"allowed": False, "reason_code": "ANY"},
        {"status": "UNKNOWN", "reason_code": "X"},  # UNKNOWN is never allowed
        {"status": "UNKNOWN", "allowed": False, "reason_code": None},
        {"status": "UNKNOWN", "allowed": False, "reason_code": "X", "maximum_extensions": 1},
        {"status": "UNKNOWN", "allowed": False, "reason_code": "X", "days_per_extension": 30},
        {
            "status": "UNKNOWN",
            "allowed": True,
            "reason_code": "X",
            "maximum_extensions": 1,
            "days_per_extension": 30,
        },
        {"maximum_extensions": 0, "days_per_extension": 0},
        {"maximum_extensions": -1},
        {"maximum_extensions": 101, "days_per_extension": 30},
        {"maximum_extensions": 1, "days_per_extension": 3651},
        {"allowed": 1},  # strict bool
        {"maximum_extensions": True, "days_per_extension": 30},
    ],
)
def test_e_the_refused_mixes(kw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _policy(**kw)


def test_e_the_json_contract_is_untouched() -> None:
    schema = ExtensionPolicy.model_json_schema()
    assert set(schema["properties"]) == {
        "status",
        "reason_code",
        "allowed",
        "maximum_extensions",
        "days_per_extension",
    }
    assert "allOf" not in schema and "oneOf" not in schema
    contract = (
        Path(evaluate_path.__file__).parent / "contracts" / "contract.schema.json"
    ).read_text(encoding="utf-8")
    assert "days_per_extension" in contract and "maximum_extensions" in contract


# --- (f) the client text -----------------------------------------------------------------------


def _compile(path: Path) -> Any:
    payload, report = compile_pack_source(path, observed_at=AS_OF)
    assert report.ok, report.errors
    return build_compiled_pack(wrap_as_unsigned_pack(payload, observed_at=AS_OF))


@pytest.fixture(scope="module")
def packs() -> dict[str, Any]:
    return {
        "38": _compile(PACKS / "rulepack-prod-038.source.json"),
        "39": _compile(PACKS / "rulepack-prod-039.source.json"),
    }


def _prod(packs: dict[str, Any], seq: str, code: str) -> Any:
    return next(p for p in packs[seq].source_pack.payload.products if p.product_code == code)


C12_BASE_EN = "The single-entry C12 offers initial stays of 60 or 180 days."
C12_BASE_ID = "C12 berlaku untuk satu kali masuk, dengan masa tinggal awal 60 atau 180 hari."
C12_VISIT_EN = (
    " For your {d}-day visit, your sponsor can request the 180-day option without an extension."
)
C12_VISIT_ID = (
    " Untuk kunjungan {d} hari, penjamin dapat mengajukan opsi 180 hari tanpa perpanjangan."
)
C12_SENTENCE_EN = " It can be extended several times, up to 12 months in all."
C12_SENTENCE_ID = " Izin tinggal ini dapat diperpanjang beberapa kali, hingga paling lama 12 bulan."
C12_LONG_EN = (
    " For your {d}-day visit, the first stay is at most 180 days."
    " A longer visit needs extensions, up to 12 months in all."
)
C12_LONG_ID = (
    " Untuk kunjungan {d} hari, masa tinggal awal paling lama 180 hari."
    " Kunjungan yang lebih lama memerlukan perpanjangan,"
    " hingga paling lama 12 bulan secara keseluruhan."
)
C12_END_EN = " Immigration decides the application."
C12_END_ID = " Imigrasi memutuskan permohonan Anda."


@pytest.mark.parametrize("days", [None, 30, 60, 61, 150, 180, 181, 270, 360])
def test_f_c12_on_pack_38_reads_exactly_as_before(packs: dict[str, Any], days: int | None) -> None:
    visit = days is not None and 60 < days <= 180
    got = evaluate_path._candidate_tagline(_prod(packs, "38", "C12"), days)
    assert got == {
        "en": C12_BASE_EN + (C12_VISIT_EN.format(d=days) if visit else "") + C12_END_EN,
        "id": C12_BASE_ID + (C12_VISIT_ID.format(d=days) if visit else "") + C12_END_ID,
    }


@pytest.mark.parametrize("days", [None, 30, 60])
def test_f_c12_on_pack_39_up_to_60_adds_the_general_sentence_before_the_decision(
    packs: dict[str, Any], days: int | None
) -> None:
    got = evaluate_path._candidate_tagline(_prod(packs, "39", "C12"), days)
    assert got == {
        "en": C12_BASE_EN + C12_SENTENCE_EN + C12_END_EN,
        "id": C12_BASE_ID + C12_SENTENCE_ID + C12_END_ID,
    }
    ProductNames.model_validate(got)


@pytest.mark.parametrize("days", [61, 150, 180])
def test_f_c12_on_pack_39_with_a_visit_sentence_keeps_it_and_adds_nothing(
    packs: dict[str, Any], days: int
) -> None:
    """The texts are capped at 256 characters: the two sentences together do not fit."""
    got = evaluate_path._candidate_tagline(_prod(packs, "39", "C12"), days)
    assert got == evaluate_path._candidate_tagline(_prod(packs, "38", "C12"), days)
    ProductNames.model_validate(got)


@pytest.mark.parametrize("days", [181, 270, 360])
def test_f_c12_on_pack_39_over_180_says_how_the_long_visit_is_made(
    packs: dict[str, Any], days: int
) -> None:
    got = evaluate_path._candidate_tagline(_prod(packs, "39", "C12"), days)
    assert got == {
        "en": C12_LONG_EN.format(d=days).strip() + C12_END_EN,
        "id": C12_LONG_ID.format(d=days).strip() + C12_END_ID,
    }
    ProductNames.model_validate(got)
    for text in (got["en"], got["id"]):
        assert "360" not in text.replace(f"{days}", "")  # never as one stay of 360
        assert "without an extension" not in text and "tanpa perpanjangan" not in text
    # the general sentence is not repeated next to it
    assert C12_SENTENCE_EN.strip() not in got["en"]
    assert C12_SENTENCE_ID.strip() not in got["id"]


def test_f_c12_stay_policy_shows_180_never_360(packs: dict[str, Any]) -> None:
    stay = _prod(packs, "39", "C12").stay_policy
    assert (stay.minimum_days, stay.maximum_days) == (60, 180)


@pytest.mark.parametrize("code", ["E30A", "E30B"])
def test_f_e30_texts_before_and_after(packs: dict[str, Any], code: str) -> None:
    assert evaluate_path._candidate_tagline(_prod(packs, "38", code), 730) is None
    for days in (730, None):
        assert evaluate_path._candidate_tagline(_prod(packs, "39", code), days) == {
            "en": "This permit can be extended.",
            "id": "Izin tinggal ini dapat diperpanjang.",
        }


def test_f_no_other_product_changes_its_tagline(packs: dict[str, Any]) -> None:
    seen = 0
    for product in packs["39"].source_pack.payload.products:
        if product.product_code in fold.EXTENSION_PRODUCTS:
            continue
        seen += 1
        before = evaluate_path._candidate_tagline(_prod(packs, "38", product.product_code), 90)
        after = evaluate_path._candidate_tagline(product, 90)
        assert before == after is None, product.product_code
    assert seen >= 30


def _with_policy(product: Any, **kw: Any) -> Any:
    return product.model_copy(update={"extension_policy": _policy(**kw)})


@pytest.mark.parametrize(
    "kw",
    [
        {"status": "UNKNOWN", "allowed": False, "reason_code": "EXTENSION_POLICY_NOT_VERIFIED"},
        {"allowed": False},
        {"maximum_extensions": 1, "days_per_extension": 365},  # counted shape: another text path
    ],
)
@pytest.mark.parametrize("code", ["C12", "E30A", "E30B"])
@pytest.mark.parametrize("days", [100, 270])
def test_f_the_text_follows_the_policy_shape_and_not_the_code(
    packs: dict[str, Any], code: str, kw: dict[str, Any], days: int
) -> None:
    product = _with_policy(_prod(packs, "39", code), **kw)
    flat = json.dumps(evaluate_path._candidate_tagline(product, days))
    assert "extended" not in flat and "extensions" not in flat and "diperpanjang" not in flat
    assert "perpanjangan," not in flat


def test_f_a_product_of_another_code_in_the_same_shape_gets_no_sentence(
    packs: dict[str, Any],
) -> None:
    for code in ("D12", "E28A", "B1", "E31A"):
        product = _prod(packs, "39", code)
        for days in (None, 100, 270):
            assert evaluate_path._candidate_tagline(_with_policy(product), days) is None, code


def test_f_the_sentences_exist_for_exactly_the_three_codes() -> None:
    assert set(evaluate_path._EXTENSION_SENTENCE_BY_CODE) == {"C12", "E30A", "E30B"}
    for sentences in evaluate_path._EXTENSION_SENTENCE_BY_CODE.values():
        assert set(sentences) == {"en", "id"}


def test_f_c12_has_no_duration_block_so_no_price_or_length_is_shown_at_270(
    packs: dict[str, Any],
) -> None:
    product = _prod(packs, "39", "C12")
    assert not product.duration_options
    assert (
        evaluate_path._duration_display(
            product,
            stay_days=270,
            pricing_catalog=None,
            evaluated_at=AS_OF,  # type: ignore[arg-type]
        )
        == {}
    )


# --- (g) the decision --------------------------------------------------------------------------


def _decide(compiled: Any, walk: str | Path, overrides_edit: Any = None) -> Any:
    path = walk if isinstance(walk, Path) else WALKS / f"{walk}.json"
    overrides = json.loads(path.read_bytes())["overrides"]
    if overrides_edit is not None:
        overrides = overrides_edit(copy.deepcopy(overrides))
    persona = replay.Persona(
        id=0, label="t", overrides=overrides, expected_state=replay.DecisionState.NEEDS_INPUT
    )
    facts = replay.build_persona_request(persona).applicant_facts()
    raw = replay.evaluator.evaluate(
        facts,
        compiled,
        effective_at=AS_OF,
        observed_at=AS_OF,
        identity_provider=replay._offline_identity_provider,
    )
    return replay.evaluate_path.apply_public_policy_adapters(raw, facts, compiled)


def _nationalities(values: list[str]) -> Any:
    def edit(o: dict[str, Any]) -> dict[str, Any]:
        o["person.nationalities"] = {"status": "KNOWN", "value": values}
        return o

    return edit


def _c12_case(days: int) -> Any:
    def edit(o: dict[str, Any]) -> dict[str, Any]:
        o["intent.stay_days"] = {"status": "KNOWN", "value": days}
        o["intent.preinvestment_survey"] = {"status": "KNOWN", "value": True}
        o["intent.entry_pattern"] = {"status": "KNOWN", "value": "SINGLE"}
        o["family.sponsor_confirmed"] = {"status": "KNOWN", "value": True}
        o["immigration.currently_in_indonesia"] = {"status": "KNOWN", "value": False}
        o["work.indonesia_source_compensation"] = {"status": "KNOWN", "value": False}
        return o

    return edit


WALK = "offshore_business_exploring"
CALLING = "CALLING_VISA_NATIONALITY_NOT_ASSESSED"


def _summary(decision: Any) -> tuple[str, list[str], list[str]]:
    return (
        decision.state.value,
        [c.product_code for c in decision.candidates],
        [str(r.code) for r in decision.no_path_reasons],
    )


@pytest.mark.parametrize("days", [60, 150, 180])
def test_g_c12_up_to_180_is_a_candidate_on_both_packs(packs: dict[str, Any], days: int) -> None:
    for seq in ("38", "39"):
        codes = _summary(_decide(packs[seq], C12_WALK, _c12_case(days)))[1]
        assert codes[0] == "C12", (seq, days, codes)


@pytest.mark.parametrize("days", [181, 270, 360])
def test_g_c12_from_181_to_360_is_a_candidate_only_on_39(packs: dict[str, Any], days: int) -> None:
    assert "C12" not in _summary(_decide(packs["38"], C12_WALK, _c12_case(days)))[1]
    codes = _summary(_decide(packs["39"], C12_WALK, _c12_case(days)))[1]
    assert codes[0] == "C12", (days, codes)
    product = _prod(packs, "39", "C12")
    tagline = evaluate_path._candidate_tagline(product, days)
    assert tagline is not None and "up to 12 months in all" in tagline["en"]
    assert "hingga paling lama 12 bulan" in tagline["id"]


@pytest.mark.parametrize("days", [361, 365, 720])
def test_g_guilt_c12_above_360_is_never_a_candidate(packs: dict[str, Any], days: int) -> None:
    for seq in ("38", "39"):
        assert "C12" not in _summary(_decide(packs[seq], C12_WALK, _c12_case(days)))[1]


def test_g_c12_at_270_days_stays_a_single_entry_sponsor_case(packs: dict[str, Any]) -> None:
    """The bound moved and nothing else: without a sponsor, or with several entries, still no C12."""

    def no_sponsor(o: dict[str, Any]) -> dict[str, Any]:
        o = _c12_case(270)(o)
        o["family.sponsor_confirmed"] = {"status": "KNOWN", "value": False}
        return o

    def multiple(o: dict[str, Any]) -> dict[str, Any]:
        o = _c12_case(270)(o)
        o["intent.entry_pattern"] = {"status": "KNOWN", "value": "MULTIPLE"}
        return o

    assert "C12" not in _summary(_decide(packs["39"], C12_WALK, no_sponsor))[1]
    assert "C12" not in _summary(_decide(packs["39"], C12_WALK, multiple))[1]


def test_g_nigeria_is_a_calling_visa_on_both_packs(packs: dict[str, Any]) -> None:
    for seq in ("38", "39"):
        got = _summary(_decide(packs[seq], WALK, _nationalities(["NG"])))
        assert got == ("NO_SUPPORTED_PATH", [], [CALLING])


def test_g_guinea_alone_is_open_on_38_and_a_calling_visa_on_39(packs: dict[str, Any]) -> None:
    before = _summary(_decide(packs["38"], WALK, _nationalities(["GN"])))
    after = _summary(_decide(packs["39"], WALK, _nationalities(["GN"])))
    assert before[0] == "SUPPORTED_CANDIDATES" and before[1]
    assert after == ("NO_SUPPORTED_PATH", [], [CALLING])
    assert after == _summary(_decide(packs["39"], WALK, _nationalities(["NG"])))


def test_g_guinea_with_a_second_nationality_is_a_calling_visa_on_39(packs: dict[str, Any]) -> None:
    for other in ("FR", "IT", "AU"):
        for pair in (["GN", other], [other, "GN"]):
            got = _summary(_decide(packs["39"], WALK, _nationalities(pair)))
            assert got == ("NO_SUPPORTED_PATH", [], [CALLING])
        nigerian = _summary(_decide(packs["39"], WALK, _nationalities(["NG", other])))
        assert nigerian == _summary(_decide(packs["39"], WALK, _nationalities(["GN", other])))
    assert _summary(_decide(packs["38"], WALK, _nationalities(["GN", "FR"])))[0] == (
        "SUPPORTED_CANDIDATES"
    )


def test_g_france_and_the_other_guineas_do_not_change(packs: dict[str, Any]) -> None:
    for nat in (["FR"], ["IT"], ["PG"], ["GW"], ["GQ"], ["AU", "FR"]):
        one = _summary(_decide(packs["38"], WALK, _nationalities(nat)))
        two = _summary(_decide(packs["39"], WALK, _nationalities(nat)))
        assert one == two and two[0] == "SUPPORTED_CANDIDATES", nat


def test_g_over_all_walks_pack_39_answers_as_pack_38(packs: dict[str, Any]) -> None:
    walks = sorted(p.stem for p in WALKS.glob("*.json"))
    assert len(walks) >= 100
    for walk in walks:
        one, two = _decide(packs["38"], walk), _decide(packs["39"], walk)
        assert one.state == two.state, walk
        assert [c.product_code for c in one.candidates] == [c.product_code for c in two.candidates]
        assert [r.code for r in one.review_reasons] == [r.code for r in two.review_reasons]
        assert [str(r.code) for r in one.no_path_reasons] == [
            str(r.code) for r in two.no_path_reasons
        ]


def test_g_no_walk_names_guinea() -> None:
    for path in WALKS.glob("*.json"):
        nat = json.loads(path.read_bytes())["overrides"].get("person.nationalities", {})
        assert "GN" not in (nat.get("value") or []), path.name


def test_g_every_source_of_pack_39_is_current(packs: dict[str, Any]) -> None:
    for record in packs["39"].source_pack.payload.source_records:
        status = evaluate_path._evaluate_source_freshness(record, evaluated_at=AS_OF).status
        assert status.value == "CURRENT", record.source_record_id
    assert packs["39"].source_pack.payload.sequence == 39

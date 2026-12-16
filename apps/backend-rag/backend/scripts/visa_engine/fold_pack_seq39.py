"""Fold seq-39: Guinea on the calling visa list, and three extendable permits said as such.

Two decisions of the owner, nothing else (parent: the signed seq-38, verified by digest):

1. GUINEA.  The calling visa decree (M.HH-05.GR.01.06 Tahun 2023) names seven countries; the
   predicate of ``hf.calling-visa-nationality`` held six.  ``GN`` joins it, so the list is now
   exactly the decree's and ``assert_calling_list_is_the_decree`` allows no gap any more.
2. EXTENSIONS.  The pages of C12, E30A and E30B say the stay can be extended without a number
   of times or a length that fits the pack's count x days shape (C12: «beberapa kali hingga
   maksimal 12 bulan»; E30A/E30B: «dapat diperpanjang»).  Their ``extension_policy`` moves from
   UNKNOWN to VERIFIED, allowed, ``maximum_extensions`` 0, ``days_per_extension`` null: the
   shape ``ExtensionPolicy`` accepts since this change, meaning «extendable, count and length
   not stated».  Before changing it the fold checks that the parent holds exactly the value the
   facts file gives and that the saved page text of the code carries the sentence that proves it.

3. THE C12 BOUND.  ``el.c12.single-entry-preinvestment`` bounds ``intent.stay_days`` at 180; the
   C12 page says «Anda dapat memperpanjang izin tinggal ini beberapa kali hingga maksimal 12
   bulan».  The bound goes from 180 to 360 (decided by the General of the campaign, 2026-12-16);
   the first stay of the product stays 60 to 180 days and the client text says so.

Everything else is refused by ``assert_only_expected_changes``, field by field: D12 included, every source record, read date and freshness window (those of
seq-38; no page is read again here).  The product version ids stay the same, as in seq-36 (D12
changed its ``extension_policy`` under the same id): the id names the product and the rules cite
it; the pack digest, not the id, tells two contents apart.

The fold never signs.  Usage::

    PYTHONPATH=. python -m backend.scripts.visa_engine.fold_pack_seq39 [--ledger-dir DIR] [--check]
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, NoReturn

from backend.scripts.visa_engine.fold_pack_generic import _own_text, verify_anchor
from backend.scripts.visa_engine.fold_pack_seq25 import (
    Ledger,
    _parse_utc,
    _rule_pack_id,
    _successful_receipts,
    load_ledger,
)
from backend.scripts.visa_engine.fold_pack_seq38 import (
    DEFAULT_LEDGER,
    PACKS,
    _canon,
    _text_hash,
    load_decrees,
    visa_page_key,
)
from backend.scripts.visa_engine.gold_replay_driver import _repository_trust_store
from backend.services.visa_engine.models import RulePackPayload

PARENT_SEQUENCE = 38
PARENT_DIGEST = "ff91134455fd116cb920e354efaac8947ed08ce6ba8889b0c6dc3824cf385c79"
CREATED_BY = "visa-oracle.guinea-extensions"
#: Deterministic: after the signature of seq-38 (2026-12-15T20:48:48Z), before any run of the fold.
CREATED_AT = "2026-12-15T23:00:00Z"
VERSION = "2026.12.16"

CALLING_RULE_ID = "hf.calling-visa-nationality"
#: The C12 bound of intent.stay_days, a rule change decided by the General of the campaign on
#: 2026-12-16: the C12 page allows extensions up to 12 months in all.  The first stay stays at
#: most 180 days (stay_policy untouched); the bound is on the whole visit.
C12_RULE_ID = "el.c12.single-entry-preinvestment"
C12_BOUND_PARENT = 180
C12_BOUND_CHILD = 360
GUINEA = "GN"
#: The parent's list (decree order minus Guinea) and the child's: the decree's seven, sorted.
PARENT_CALLING_VALUES = ["AF", "IL", "KP", "LR", "NG", "SO"]
CHILD_CALLING_VALUES = ["AF", "GN", "IL", "KP", "LR", "NG", "SO"]

#: «extendable, count and length not stated» (see ExtensionPolicy._check_status_shape).
EXTENSION_NOT_STATED = {
    "allowed": True,
    "days_per_extension": None,
    "maximum_extensions": 0,
    "reason_code": None,
    "status": "VERIFIED",
}
#: code -> (the parent's extension_policy, the sentence of the saved page that proves the child's).
EXTENSION_PRODUCTS: dict[str, tuple[dict[str, Any], str]] = {
    "C12": (
        {
            "allowed": False,
            "days_per_extension": None,
            "maximum_extensions": 0,
            "reason_code": "C12_EXTENSION_SHAPE_NOT_STATED",
            "status": "UNKNOWN",
        },
        "Anda dapat memperpanjang izin tinggal ini beberapa kali hingga maksimal 12 bulan.",
    ),
    "E30A": (
        {
            "allowed": False,
            "days_per_extension": None,
            "maximum_extensions": 0,
            "reason_code": "EXTENSION_POLICY_NOT_VERIFIED",
            "status": "UNKNOWN",
        },
        "Izin Tinggal ini dapat diperpanjang dan dapat dialihkan menjadi izin tinggal lainnya.",
    ),
    "E30B": (
        {
            "allowed": False,
            "days_per_extension": None,
            "maximum_extensions": 0,
            "reason_code": "EXTENSION_POLICY_NOT_VERIFIED",
            "status": "UNKNOWN",
        },
        "Izin Tinggal ini dapat diperpanjang dan dapat dialihkan menjadi izin tinggal lainnya.",
    ),
}

_ALLOWED_TOP_LEVEL_CHANGES = frozenset(
    {
        "sequence",
        "rule_pack_id",
        "version",
        "created_at",
        "created_by",
        "previous_payload_sha256",
        "rollback_of_payload_sha256",
        "rules",
        "products",
    }
)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _fail(message: str) -> NoReturn:
    raise SystemExit(f"fold_pack_seq39: {message}")


def _squash(text: str) -> str:
    return " ".join(text.replace("￼", " ").split()).lower()


def _c12_bound_arg(rule: dict[str, Any]) -> dict[str, Any]:
    """The one ``lte intent.stay_days`` argument of the C12 rule."""
    found = [
        a
        for a in rule["when"]["args"]
        if a.get("op") == "lte" and a.get("fact") == "intent.stay_days"
    ]
    if len(found) != 1:
        _fail(f"{C12_RULE_ID} must hold exactly one lte intent.stay_days, found {len(found)}")
    return found[0]


def _c12_rule_with_bound(rule: dict[str, Any], bound: int) -> dict[str, Any]:
    out = copy.deepcopy(rule)
    _c12_bound_arg(out)["value"] = bound
    return out


def _calling_values(rule: dict[str, Any]) -> list[str]:
    return list(rule["when"]["values"])


def assert_calling_list_is_the_decree(
    rules: list[dict[str, Any]], decrees: dict[str, dict[str, Any]]
) -> None:
    """The calling predicate against the decree's own seven countries: no gap, no extra, no repeat."""
    by_id = {r["rule_id"]: r for r in rules}
    if CALLING_RULE_ID not in by_id:
        _fail(f"{CALLING_RULE_ID} is not in the pack")
    held = _calling_values(by_id[CALLING_RULE_ID])
    calling = {c["iso"] for c in decrees["calling"]["countries"]}
    if len(calling) != 7:
        _fail(f"the calling visa decree must name seven countries, found {len(calling)}")
    if set(held) != calling or len(held) != len(calling) or held != sorted(held):
        _fail(
            f"{CALLING_RULE_ID} is not the calling visa decree: "
            f"missing {sorted(calling - set(held))}, extra {sorted(set(held) - calling)}, "
            f"{len(held)} values (sorted: {held == sorted(held)})"
        )


def _earliest_text(ledger: Ledger, record: dict[str, Any]) -> str:
    successes = _successful_receipts(ledger, record["source_record_id"])
    label = f"{record['source_record_id'][:8]} ({record['source_key']})"
    if not successes:
        _fail(f"{label}: the ledger holds no successful read")
    first = min(successes, key=lambda r: _parse_utc(r["fetched_at"], what="fetched_at"))
    text = _own_text(ledger, first)
    if text is None:
        _fail(f"{label}: the saved text of the first read is missing or has lost its fingerprint")
    return text


def assert_page_proves_extension(
    ledger: Ledger, parent_by_key: dict[str, dict[str, Any]], code: str
) -> None:
    """The saved page of ``code`` holds its sentence, and is the very text the parent pinned."""
    record = parent_by_key.get(visa_page_key(code))
    if record is None:
        _fail(f"{code}: the parent has no portal record for its page")
    text = _earliest_text(ledger, record)
    sentence = EXTENSION_PRODUCTS[code][1]
    if _squash(sentence) not in _squash(text):
        _fail(f"{code}: the saved page does not carry the sentence that proves it: {sentence!r}")
    if _text_hash(text) != record["content_sha256"]:
        _fail(f"{code}: the saved page is not the text the parent record's content_sha256 pins")


def assert_only_expected_changes(parent: dict[str, Any], child: dict[str, Any]) -> None:
    """Parent and child differ by the metadata, Guinea in one rule and three extension policies."""
    if set(child) != set(parent):
        _fail("the payload's top-level key set changed")
    for key in set(parent) - _ALLOWED_TOP_LEVEL_CHANGES:
        if _canon(child[key]) != _canon(parent[key]):
            _fail(f"{key} changed — this fold adds Guinea and three extension policies only")
    if [r["rule_id"] for r in parent["rules"]] != [r["rule_id"] for r in child["rules"]]:
        _fail("the rule list changed its members or order")
    for old, new in zip(parent["rules"], child["rules"], strict=True):
        if old["rule_id"] == CALLING_RULE_ID:
            if _calling_values(old) != PARENT_CALLING_VALUES:
                _fail(f"the parent's {CALLING_RULE_ID} is not the six values this fold expects")
            wanted = {**old, "when": {**old["when"], "values": list(CHILD_CALLING_VALUES)}}
        elif old["rule_id"] == C12_RULE_ID:
            if _c12_bound_arg(old)["value"] != C12_BOUND_PARENT:
                _fail(f"the parent's {C12_RULE_ID} bound is not {C12_BOUND_PARENT} days")
            wanted = _c12_rule_with_bound(old, C12_BOUND_CHILD)
        else:
            wanted = old
        if _canon(wanted) != _canon(new):
            _fail(f"rule {old['rule_id']} changed beyond the one value this fold edits")
    if [p["product_code"] for p in parent["products"]] != [
        p["product_code"] for p in child["products"]
    ]:
        _fail("the product list changed its members or order")
    seen: set[str] = set()
    for old, new in zip(parent["products"], child["products"], strict=True):
        code = old["product_code"]
        if code in EXTENSION_PRODUCTS:
            seen.add(code)
            if _canon(old["extension_policy"]) != _canon(EXTENSION_PRODUCTS[code][0]):
                _fail(f"the parent's extension_policy of {code} is not the value this fold expects")
            wanted = {**old, "extension_policy": dict(EXTENSION_NOT_STATED)}
        else:
            wanted = old
        if _canon(wanted) != _canon(new):
            _fail(f"product {code} changed beyond the extension_policy this fold edits")
    if seen != set(EXTENSION_PRODUCTS):
        _fail(f"the pack lacks products {sorted(set(EXTENSION_PRODUCTS) - seen)}")


def build_source(ledger_dir: Path = DEFAULT_LEDGER) -> dict[str, Any]:
    """Build the unsigned seq-39 candidate from the signed seq-38 and the seq-38 read ledger."""
    parent = json.loads((PACKS / "rulepack-prod-038.source.json").read_bytes())
    signed = json.loads((PACKS / "rulepack-prod-038.signed.json").read_bytes())
    observed = datetime.fromisoformat(signed["protected"]["signed_at"])
    sequence, digest = verify_anchor(
        parent, signed, trust_store=_repository_trust_store(), observed_at=observed
    )
    if (sequence, digest) != (PARENT_SEQUENCE, PARENT_DIGEST):
        _fail(
            f"expected signed sequence {PARENT_SEQUENCE} {PARENT_DIGEST}, got {sequence} {digest}"
        )
    created = _parse_utc(CREATED_AT, what="CREATED_AT")
    if created <= _parse_utc(parent["created_at"], what="parent created_at"):
        _fail("created_at does not follow the parent's")

    ledger = load_ledger(ledger_dir)
    decrees = load_decrees(ledger_dir)
    parent_by_key = {r["source_key"]: r for r in parent["source_records"]}
    for code in EXTENSION_PRODUCTS:
        assert_page_proves_extension(ledger, parent_by_key, code)

    child = copy.deepcopy(parent)
    for rule in child["rules"]:
        if rule["rule_id"] == CALLING_RULE_ID:
            if _calling_values(rule) != PARENT_CALLING_VALUES:
                _fail(f"the parent's {CALLING_RULE_ID} is not the six values this fold expects")
            rule["when"]["values"] = sorted({*rule["when"]["values"], GUINEA})
        elif rule["rule_id"] == C12_RULE_ID:
            if _c12_bound_arg(rule)["value"] != C12_BOUND_PARENT:
                _fail(f"the parent's {C12_RULE_ID} bound is not {C12_BOUND_PARENT} days")
            _c12_bound_arg(rule)["value"] = C12_BOUND_CHILD
    for product in child["products"]:
        if product["product_code"] in EXTENSION_PRODUCTS:
            if _canon(product["extension_policy"]) != _canon(
                EXTENSION_PRODUCTS[product["product_code"]][0]
            ):
                _fail(
                    f"the parent's extension_policy of {product['product_code']} "
                    "is not the value this fold expects"
                )
            # update in place: the keys keep the order the parent's file has
            product["extension_policy"].update(EXTENSION_NOT_STATED)
    child.update(
        sequence=PARENT_SEQUENCE + 1,
        rule_pack_id=str(_rule_pack_id(PARENT_SEQUENCE + 1)),
        version=VERSION,
        previous_payload_sha256=digest,
        rollback_of_payload_sha256=None,
        created_at=CREATED_AT,
        created_by=CREATED_BY,
    )
    assert_calling_list_is_the_decree(child["rules"], decrees)
    assert_only_expected_changes(parent, child)
    RulePackPayload.model_validate(child)
    return child


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ledger-dir", type=Path, default=DEFAULT_LEDGER)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    rendered = json.dumps(build_source(args.ledger_dir), ensure_ascii=False, indent=2) + "\n"
    target = PACKS / "rulepack-prod-039.source.json"
    if args.check:
        if not target.is_file() or target.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Sequence 39 differs from its deterministic fold")
    else:
        target.write_text(rendered, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

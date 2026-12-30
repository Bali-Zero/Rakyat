"""Verify the reviewed production envelopes and project their source clocks.

Run with --check in a backend Python environment. Only --write regenerates
the table. This describes signed material, never database activation.
"""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

MOUTH = Path(__file__).resolve().parents[2]
TABLE = MOUTH / "src/app/(visa-oracle)/visa-oracle/_lib/source-windows.generated.json"
sys.path.insert(0, str(MOUTH.parent / "backend-rag"))

# File digests identify the reviewed envelopes. Responses use the verified payload digests.
REVIEWED = {
    38: "46ddd6605c8e130d73dd50f9093463b50fbfceef772a880b5db9c8eef2fc96ae",
    39: "acce74ad1db2982679dba14ba51f6e7ca0d57cde7dfcd7561219ae8e2b80803c",
    40: "b0e753a168459a1d9b6b9559bdef4b68bd85d67e1403094bf3b1dca58fcde4f6",
}


def stamp(value: datetime) -> str:
    return (
        value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
    )


def changes_during(period, start: datetime, through: datetime) -> bool:
    """A [from, to) period changes state at an edge in (start, through]."""
    return start < period.from_ <= through or (
        period.to is not None and start < period.to <= through
    )


def generate() -> bytes:
    from backend.scripts.visa_engine.activate_pack import (
        MAX_SIGNED_BUNDLE_BYTES,
        _load_strict_json,
    )
    from backend.scripts.visa_engine.gold_replay_driver import (
        PACKS_DIR,
        _repository_trust_store,
    )
    from backend.services.visa_engine.bundle import verify_rule_pack
    from backend.services.visa_engine.compiler import build_compiled_pack
    from backend.services.visa_engine.evaluate_path import (
        _evaluate_source_freshness,
        _source_is_authoritative_and_applicable,
    )
    from backend.services.visa_engine.models import SourceFreshnessPolicy

    # Keep every production envelope from the first supported sequence.
    # A dormant package is still a release input, never proof of activation.
    if min(REVIEWED, default=0) != 38:
        raise ValueError("Missing historical source window baseline")
    expected_names = {f"rulepack-prod-{n:03}.signed.json" for n in REVIEWED}
    historical = {f"rulepack-prod-{i:03}.signed.json": i for i in range(1, 38)}
    test_name = "rulepack-test-c1-tourism.signed.json"
    for path in PACKS_DIR.glob("*.signed.json"):
        if path.name in expected_names:
            continue
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected a regular signed envelope")
        # Discovery also sees noncanonical filenames. Check the contents of
        # any putative historical or test fixture before excluding it.
        if path.name in historical or path.name == test_name:
            payload = _load_strict_json(path)["payload"]
            environment = payload["environment"]
            seq = payload["sequence"]
            if environment == "TEST" and path.name == test_name:
                continue
            if (
                environment == "PRODUCTION"
                and type(seq) is int
                and historical.get(path.name) == seq
            ):
                continue
        raise ValueError("Signed envelope missing from reviewed source windows")

    rows = []
    observed = datetime.now(UTC)
    trust = _repository_trust_store()
    for seq, expected in REVIEWED.items():
        path = PACKS_DIR / f"rulepack-prod-{seq:03}.signed.json"
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected a regular production envelope {seq}")
        envelope = _load_strict_json(path)
        # Bind the strictly loaded object to the complete file the reviewer saw.
        with path.open("rb") as handle:
            contents = handle.read(MAX_SIGNED_BUNDLE_BYTES + 1)
        if (
            hashlib.sha256(contents).hexdigest() != expected
            or json.loads(contents) != envelope
        ):
            raise ValueError(f"Unreviewed production envelope {seq}")
        verified = verify_rule_pack(
            envelope,
            trust_store=trust,
            observed_at=observed,
            allow_unsigned=False,
        )
        compiled = build_compiled_pack(verified.pack)
        pack = compiled.source_pack
        p = pack.payload
        if (
            verified.unsigned_dev
            or p.environment.value != "PRODUCTION"
            or p.sequence != seq
        ):
            raise ValueError("Unexpected deployment scope")
        if rows and (
            p.sequence != rows[-1]["sequence"] + 1
            or p.previous_payload_sha256 != rows[-1]["payload_sha256"]
        ):
            raise ValueError("The reviewed payloads must be consecutive")

        start = max(p.created_at, p.valid_period.from_, pack.protected.signed_at)
        # Match the global hold on all active safety-critical rules, even if a
        # particular decision cites only a strict subset of the sources.
        required = {
            ref
            for rule in compiled.active_rules(effective_at=start)
            if rule.source_rule.safety_critical
            for ref in rule.source_rule.source_refs
        }
        records = {s.source_record_id: s for s in p.source_records}
        deadlines = [
            records[ref].verified_at + timedelta(seconds=policy.max_age_seconds)
            for ref in required
            if isinstance(
                policy := records[ref].freshness_policy, SourceFreshnessPolicy
            )
        ]
        if not deadlines:
            raise ValueError("No age-based deadline for critical sources")
        through = min(deadlines)
        # Require one stable interval. Stop on rule changes, a closing legal
        # period or any individual citation with an earlier deadline.
        if (
            through <= start
            or (p.valid_period.to is not None and p.valid_period.to <= through)
            or any(changes_during(r.valid_period, start, through) for r in p.rules)
            or any(changes_during(v.valid_period, start, through) for v in p.products)
        ):
            raise ValueError("A single stable interval cannot cover this pack")
        for instant in (start, through):
            clocks = SimpleNamespace(effective_at=instant, observed_at=instant)
            for source in p.source_records:
                if (
                    not _source_is_authoritative_and_applicable(
                        source, decision=clocks, compiled=compiled
                    )
                    or _evaluate_source_freshness(
                        source, evaluated_at=instant
                    ).status.value
                    != "CURRENT"
                ):
                    raise ValueError("Source coverage depends on the decision")
        after = through + timedelta(microseconds=1)
        if not any(
            _evaluate_source_freshness(records[ref], evaluated_at=after).status.value
            == "STALE"
            for ref in required
        ):
            raise ValueError("Unconfirmed common freshness boundary")
        rows.append(
            {
                "rule_pack_id": str(p.rule_pack_id),
                "sequence": p.sequence,
                "version": p.version,
                "payload_sha256": verified.payload_sha256.hex(),
                "from": stamp(start),
                "through": stamp(through),
            }
        )
    return (json.dumps(rows, indent=2, sort_keys=True) + "\n").encode()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = cli.parse_args()
    generated = generate()
    if TABLE.is_symlink():
        raise SystemExit("Expected a regular source window table")
    if args.write:
        TABLE.write_bytes(generated)
    elif not TABLE.is_file() or TABLE.read_bytes() != generated:
        raise SystemExit("Missing or stale source windows. Review before regenerating.")

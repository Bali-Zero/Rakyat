"""Fold seq-38: the official sources on their new addresses.

The rebuilt immigration site moved fifteen visa pages and the change-of-status page, deleted
the press release of 2024-04-24 and turned the VoA and calling visa country lists into scans of
decrees.  Four OFFICIAL_PORTAL records expire on 2026-12-29T09:47:36Z; one stale source cited by
a ``safety_critical`` rule makes ``_apply_safety_critical_source_hold`` turn EVERY conclusive
decision into HUMAN_REVIEW_REQUIRED.  This fold moves the sources, nothing else.

What it does, record by record (parent: the signed seq-37, verified by digest):

1. SIXTEEN MOVED records (the fifteen visa pages D12, E31A-E31H, E31J, D1, D2, E30A, E30B, C12
   and the change-of-status page) keep ``source_record_id``, ``source_key``, title, publisher,
   periods and ``supersedes``.  ``version`` + 1, ``canonical_url`` = the new address,
   ``verified_at`` and ``verified_by`` from the read ledger (``fold_pack_generic.attestation_instant``,
   run on records that already carry the NEW address, so a receipt on the old address is refused),
   ``retrieved_at`` = ``verified_at`` (the earliest successful read of the ledger; a record's
   retrieval cannot postdate its stamp), ``content_sha256`` = sha256 of the visible text saved in
   the ledger for that record (its earliest successful read; no consumer reads it today).  The
   change-of-status record gets two SECTION locators.
2. TWO REPLACED records: the VoA list (38a6cb08) and the calling visa list (bc309fa9) leave the
   pack; two IMPLEMENTING_REGULATION records enter in their place (same position, ``version`` =
   old + 1, ``supersedes_source_record_id`` = old id, freshness 31536000 s like every regulation
   of the pack; id = ``uuid5(NAMESPACE_URL, "visa-oracle/source/<source_key>/seq38")``, the shape
   of the product ids).  Their facts (number, date, address, PDF sha256, countries) come from
   ``decrees.json`` in the ledger folder.  Every rule that cited an old id cites the new one in
   the same place.  No predicate changes.
3. ONE DROPPED record: the press release 3da72c7b (404 now).  The product BRIDGING cites the
   change-of-status page in its place.
4. Nothing else changes: ``assert_only_expected_changes`` compares parent and child field by field.

The fold never signs.  Usage::

    PYTHONPATH=. python -m backend.scripts.visa_engine.fold_pack_seq38 [--ledger-dir DIR] [--check]
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

from backend.scripts.visa_engine.fold_pack_generic import (
    _own_text,
    anchor_portal_stamp,
    attestation_instant,
    latest_evidence,
    verify_anchor,
)
from backend.scripts.visa_engine.fold_pack_seq25 import (
    PORTAL_AUTHORITY,
    UTC_FORMAT,
    Ledger,
    _parse_utc,
    _rule_pack_id,
    _successful_receipts,
    load_ledger,
)
from backend.scripts.visa_engine.gold_replay_driver import _repository_trust_store
from backend.scripts.visa_engine.portal_read_receipt import (
    body_check,
    body_markers,
    key_phrase,
)
from backend.services.visa_engine.models import RulePackPayload

REPO_ROOT = Path(__file__).resolve().parents[5]
PACKS = Path(__file__).resolve().parents[2] / "services/visa_engine/contracts/packs"
DEFAULT_LEDGER = REPO_ROOT / "research/visa/2026-12-16-portal-addresses-seq38"

PARENT_SEQUENCE = 37
PARENT_DIGEST = "35929fa3a65522cb5320c8ea2db355ea613bac754825fde252b2a37b3dd7e6ea"
CREATED_BY = "visa-oracle.portal-addresses"
DECREES_VERIFIED_BY = "agent.visa-engine.pack38-decrees"
REGULATION_MAX_AGE_SECONDS = 31_536_000

OLD_VISA_PAGE = "https://www.imigrasi.go.id/wna/daftar-visa-indonesia/"
OLD_VISA_PAGE_PATH = "/wna/daftar-visa-indonesia/"
NEW_VISA_PAGE = "https://www.imigrasi.go.id/id/detail-visa/"
VISA_PAGE_SLUGS = {
    "D12": "d12-visa-kunjungan-pra-investasi",
    "E31A": "e31a-visa-keluarga-suami-istri-wni",
    "E31B": "e31b-visa-keluarga-suami-istri-pemegang-itas-itap",
    "E31C": "e31c-visa-keluarga-anak-hasil-perkawinan-sah-wna-wni",
    "E31D": "e31d-visa-keluarga-anak-bawaan-wna-perkawinan-sah-wna-wni",
    "E31E": "e31e-visa-keluarga-anak-pemegang-itas-itap",
    "E31F": "e31f-visa-keluarga-anak-dengan-orang-tua-wni",
    "E31G": "e31g-visa-keluarga-orang-tua-dari-anak-wni",
    "E31H": "e31h-visa-keluarga-orang-tua-dari-anak-pemegang-itas-itap",
    "E31J": "e31j-visa-keluarga-anak-yang-bergabung-dengan-saudara-kandung-pemegang-itas-itap",
    "D1": "d1-visa-kunjungan-wisata",
    "D2": "d2-visa-kunjungan-bisnis",
    "E30A": "e30a-visa-pendidikan-dasar-dan-menengah",
    "E30B": "e30b-visa-pendidikan-tinggi",
    "C12": "c12-visa-kunjungan-pra-investasi",
}

ITK_SOURCE_KEY = "imigrasi-alih-status-itk-itas-service-page"
ITK_OLD_URL = (
    "https://www.imigrasi.go.id/wna/izin-tinggal-keimigrasian/"
    "izin-tinggal-kunjungan-menjadi-izin-tinggal-terbatas"
)
ITK_NEW_URL = "https://www.imigrasi.go.id/id/saat-berada-di-indonesia"
ITK_LOCATORS = ("Alih Status ITK ke ITAS", "Izin Tinggal Peralihan (Bridging Visa)")
#: The last sentence of each page's last section; the fifteen visa pages share theirs.
VISA_PAGE_END = "Waktu proses lima hari kerja setelah pembayaran visa diterima."
ITK_PAGE_END = (
    "Kekurangan berkas wajib dilengkapi paling lama 2 (dua) hari sejak pemberitahuan; "
    "apabila tidak dilengkapi, permohonan ditolak."
)

VOA_OLD_ID = "38a6cb08-041f-51e4-86e4-9e73243acd3a"
CALLING_OLD_ID = "bc309fa9-d14e-5625-b914-72fe4a68c19d"
PRESS_ID = "3da72c7b-783e-51e3-9168-6c54bce709ed"
ITK_ID = "dcf08e19-fbc3-5f96-93fa-0325b1ffe91d"
BRIDGING_PRODUCT_CODE = "BRIDGING"
VOA_RULES = ("el.b1.tourism", "hf.b1.not-voa-nationality", "hf.b1.voa-dual-nationality")
CALLING_RULES = ("hf.calling-visa-nationality", "hf.b1.voa-dual-nationality")
#: OWNER 14 is open: the calling visa decree names Guinea, the pack's predicate does not.  The
#: predicate is NOT edited here; when the owner answers, this constant goes away with the edit.
CALLING_VISA_PREDICATE_GAP = frozenset({"GN"})

SOURCE_KEY_VOA = "kepmenimipas-mip-02-gr-01-01-2024-voa-country-list"
SOURCE_KEY_CALLING = "kepmenkumham-mhh-05-gr-01-06-2023-calling-visa-list"

_ALLOWED_TOP_LEVEL_CHANGES = frozenset(
    {
        "sequence",
        "rule_pack_id",
        "version",
        "created_at",
        "created_by",
        "previous_payload_sha256",
        "rollback_of_payload_sha256",
        "source_records",
        "rules",
        "products",
    }
)
_MOVED_RECORD_FIELDS = frozenset(
    {"canonical_url", "version", "verified_at", "verified_by", "retrieved_at", "content_sha256"}
)


def _fail(message: str) -> NoReturn:
    raise SystemExit(f"fold_pack_seq38: {message}")


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _fmt(instant: datetime) -> str:
    return instant.strftime(UTC_FORMAT)


def visa_page_key(code: str) -> str:
    return f"imigrasi.go.id.{code.lower()}.daftar-visa-indonesia"


def moved_addresses() -> dict[str, tuple[str, str]]:
    """source_key -> (old canonical_url, new canonical_url) of the sixteen moved records."""
    table = {
        visa_page_key(code): (f"{OLD_VISA_PAGE}{code}", f"{NEW_VISA_PAGE}{slug}")
        for code, slug in VISA_PAGE_SLUGS.items()
    }
    table[ITK_SOURCE_KEY] = (ITK_OLD_URL, ITK_NEW_URL)
    return table


def _record_id(source_key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"visa-oracle/source/{source_key}/seq38"))


def _text_hash(text: str) -> str:
    body = text[:-1] if text.endswith("\n") else text
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def load_decrees(ledger_dir: Path) -> dict[str, dict[str, Any]]:
    path = ledger_dir / "decrees.json"
    if not path.is_file():
        _fail(f"{path} does not exist: the two decrees are the ledger's data")
    data = json.loads(path.read_text(encoding="utf-8"))
    decrees = {row["key"]: row for row in data["decrees"]}
    if set(decrees) != {"voa", "calling"}:
        _fail(
            f"decrees.json must hold exactly the 'voa' and 'calling' decrees, found {sorted(decrees)}"
        )
    for key, expected in (("voa", 97), ("calling", 7)):
        row = decrees[key]
        isos = [c["iso"] for c in row["countries"]]
        if row["count"] != expected or len(isos) != expected or len(set(isos)) != expected:
            _fail(
                f"decree {key!r}: {len(isos)} countries, {len(set(isos))} distinct, expected {expected}"
            )
        if not re.fullmatch(r"[0-9a-f]{64}", row["pdf_sha256"]):
            _fail(f"decree {key!r}: pdf_sha256 is not a sha256")
    return decrees


def _predicate_values(rule: dict[str, Any], index: int | None) -> list[str]:
    when = rule["when"]
    if rule["rule_id"] == "hf.b1.not-voa-nationality":
        return list(when["arg"]["values"])
    if rule["rule_id"] == "hf.calling-visa-nationality":
        return list(when["values"])
    node = when["args"][index] if index is not None else when
    return list(node["values"])


def assert_decree_lists_agree(
    rules: list[dict[str, Any]], decrees: dict[str, dict[str, Any]]
) -> None:
    """The unchanged predicates against the decrees' own country lists."""
    by_id = {r["rule_id"]: r for r in rules}
    voa = {c["iso"] for c in decrees["voa"]["countries"]}
    for rule_id, index in (
        ("el.b1.tourism", 2),
        ("hf.b1.not-voa-nationality", None),
        ("hf.b1.voa-dual-nationality", 0),
    ):
        values = _predicate_values(by_id[rule_id], index)
        if set(values) != voa or len(values) != len(voa):
            _fail(f"{rule_id}: its VoA codes are not the {len(voa)} of the decree")
    calling = {c["iso"] for c in decrees["calling"]["countries"]}
    held = set(_predicate_values(by_id["hf.calling-visa-nationality"], None))
    if calling - held != set(CALLING_VISA_PREDICATE_GAP) or held - calling:
        _fail(
            "hf.calling-visa-nationality differs from the calling visa decree by "
            f"{sorted(calling - held)} / {sorted(held - calling)}, not by the open Guinea question"
        )


def _moved_receipt_text(ledger: Ledger, record: dict[str, Any]) -> tuple[str, str]:
    """(earliest successful read instant, its saved text) of a moved record."""
    successes = _successful_receipts(ledger, record["source_record_id"])
    first = min(successes, key=lambda r: _parse_utc(r["fetched_at"], what="fetched_at"))
    text = _own_text(ledger, first)
    label = f"{record['source_record_id'][:8]} ({record['source_key']})"
    if text is None:
        _fail(f"{label}: the saved text of the first read is missing or has lost its fingerprint")
    phrase = key_phrase(record)
    if phrase not in text:
        _fail(f"{label}: the saved page does not carry its key phrase {phrase!r}")
    # The reader's own rule, on the saved text: a visa code is also in the menu, the body is not.
    missing = body_check(text, body_markers(record))
    if missing is not None:
        _fail(f"{label}: the saved page lacks its body: {missing}")
    # A heading can survive a cut that its section does not: the text must also end where the page
    # ends. A hole in the middle changes content_sha256, so the pack digest and --check see it.
    end = ITK_PAGE_END if record["source_key"] == ITK_SOURCE_KEY else VISA_PAGE_END
    if not " ".join(text.replace("\ufffc", " ").split()).lower().endswith(end.lower()):
        _fail(f"{label}: the saved page does not end with its last sentence {end!r}")
    if record["source_key"] == ITK_SOURCE_KEY:
        absent = [w for w in ITK_LOCATORS if " ".join(w.split()) not in " ".join(text.split())]
        if absent:
            _fail(
                f"{label}: the saved page lacks {absent}; the locators and the BRIDGING claim rest on them"
            )
    return first["fetched_at"], text


def _regulation(
    old: dict[str, Any],
    decree: dict[str, Any],
    *,
    source_key: str,
    title: str,
    publisher: str,
    locators: list[dict[str, str]],
) -> dict[str, Any]:
    retrieved = decree["retrieved_at"]
    row = {
        "source_record_id": _record_id(source_key),
        "source_key": source_key,
        "canonical_url": decree["official_address"],
        "status": "VERIFIED",
        "version": int(old["version"]) + 1,
        "language": "id",
        "locators": locators,
        "title": title,
        "publisher": publisher,
        "authority_type": "IMPLEMENTING_REGULATION",
        "document_number": decree["number"],
        "verified_by": DECREES_VERIFIED_BY,
        "jurisdiction": "ID",
        "legal_period": {"from": f"{decree['date']}T00:00:00Z", "to": None},
        "recorded_period": {"from": retrieved, "to": None},
        "content_sha256": decree["pdf_sha256"],
        "retrieved_at": retrieved,
        "verified_at": retrieved,
        "freshness_policy": {
            "kind": "MAX_AGE_SINCE_VERIFIED_AT",
            "max_age_seconds": REGULATION_MAX_AGE_SECONDS,
        },
        "supersedes_source_record_id": old["source_record_id"],
    }
    return dict(sorted(row.items()))


def assert_integrity(pack: dict[str, Any]) -> None:
    """Every citation lands inside the pack; no portal record keeps an address of the old site."""
    ids = {r["source_record_id"] for r in pack["source_records"]}
    if len(ids) != len(pack["source_records"]):
        _fail("two source records share an id")
    for kind, rows, key in (
        ("rule", pack["rules"], "rule_id"),
        ("product", pack["products"], "product_code"),
    ):
        for row in rows:
            missing = [ref for ref in row["source_refs"] if ref not in ids]
            if missing:
                _fail(f"{kind} {row[key]} cites {missing}, which are not in the pack")
    for record in pack["source_records"]:
        if (
            OLD_VISA_PAGE_PATH in record["canonical_url"]
            and record["authority_type"] == PORTAL_AUTHORITY
        ):
            _fail(f"{record['source_record_id'][:8]} still points to {record['canonical_url']}")


def assert_only_expected_changes(parent: dict[str, Any], child: dict[str, Any]) -> None:
    """Parent and child differ by the moves, the two replacements, the drop and the citations."""
    if set(child) != set(parent):
        _fail("the payload's top-level key set changed")
    for key in set(parent) - _ALLOWED_TOP_LEVEL_CHANGES:
        if _canon(child[key]) != _canon(parent[key]):
            _fail(f"{key} changed — this fold moves sources and nothing else")
    moved = moved_addresses()
    by_key = {r["source_key"]: r for r in parent["source_records"]}
    new_by_old = {VOA_OLD_ID: SOURCE_KEY_VOA, CALLING_OLD_ID: SOURCE_KEY_CALLING}
    expected: list[str] = []
    for record in parent["source_records"]:
        rid = record["source_record_id"]
        if rid == PRESS_ID:
            continue
        expected.append(_record_id(new_by_old[rid]) if rid in new_by_old else rid)
    if [r["source_record_id"] for r in child["source_records"]] != expected:
        _fail(
            "the child's source records are not the parent's, with the press release dropped and two replaced"
        )
    for new, old in zip(
        child["source_records"],
        [r for r in parent["source_records"] if r["source_record_id"] != PRESS_ID],
        strict=True,
    ):
        if old["source_record_id"] in new_by_old:
            if (
                new["supersedes_source_record_id"] != old["source_record_id"]
                or new["authority_type"] != "IMPLEMENTING_REGULATION"
                or new["version"] != int(old["version"]) + 1
            ):
                _fail(
                    f"{new['source_key']} does not replace {old['source_record_id'][:8]} as specified"
                )
            continue
        allowed = _MOVED_RECORD_FIELDS if old["source_key"] in moved else frozenset()
        extra = {"locators"} if old["source_key"] == ITK_SOURCE_KEY else frozenset()
        if set(new) != set(old):
            _fail(f"{old['source_record_id'][:8]}: the field set changed")
        for name in set(old) - allowed - extra:
            if _canon(new[name]) != _canon(old[name]):
                _fail(f"source record {old['source_record_id'][:8]} changed field {name!r}")
        if old["source_key"] in moved:
            if (
                new["canonical_url"] != moved[old["source_key"]][1]
                or new["version"] != int(old["version"]) + 1
            ):
                _fail(f"{old['source_record_id'][:8]}: not on its new address with version + 1")
    if set(by_key) >= {SOURCE_KEY_VOA, SOURCE_KEY_CALLING}:
        _fail("the parent already carries the decrees")
    remap = {VOA_OLD_ID: _record_id(SOURCE_KEY_VOA), CALLING_OLD_ID: _record_id(SOURCE_KEY_CALLING)}
    for kind, before, after, key in (
        ("rule", parent["rules"], child["rules"], "rule_id"),
        ("product", parent["products"], child["products"], "product_code"),
    ):
        if [r[key] for r in before] != [r[key] for r in after]:
            _fail(f"the {kind} list changed its members or order")
        for old, new in zip(before, after, strict=True):
            mapping = dict(remap)
            if kind == "product" and old["product_code"] == BRIDGING_PRODUCT_CODE:
                mapping[PRESS_ID] = ITK_ID
            wanted = [mapping.get(ref, ref) for ref in old["source_refs"]]
            if _canon({**old, "source_refs": wanted}) != _canon(new):
                _fail(f"{kind} {old[key]} changed beyond the replaced citations")
    if any(PRESS_ID in r["source_refs"] for r in child["products"] + child["rules"]):
        _fail("the dropped press release is still cited")


def build_source(
    ledger_dir: Path = DEFAULT_LEDGER,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build the unsigned seq-38 candidate from the signed seq-37 and a read ledger folder."""
    real_now = now or datetime.now(timezone.utc)
    parent = json.loads((PACKS / "rulepack-prod-037.source.json").read_bytes())
    signed = json.loads((PACKS / "rulepack-prod-037.signed.json").read_bytes())
    observed = datetime.fromisoformat(signed["protected"]["signed_at"])
    sequence, digest = verify_anchor(
        parent, signed, trust_store=_repository_trust_store(), observed_at=observed
    )
    if (sequence, digest) != (PARENT_SEQUENCE, PARENT_DIGEST):
        _fail(
            f"expected signed sequence {PARENT_SEQUENCE} {PARENT_DIGEST}, got {sequence} {digest}"
        )

    ledger = load_ledger(ledger_dir)
    decrees = load_decrees(ledger_dir)
    fakes = sorted(
        {str(j.get("reader")) for j in ledger.judgements if str(j.get("reader")).startswith("fake")}
    )
    if fakes:
        _fail(f"judgements by a rehearsal reader {fakes} cannot stamp a pack")

    moved = moved_addresses()
    parent_by_key = {r["source_key"]: r for r in parent["source_records"]}
    missing = sorted(set(moved) - set(parent_by_key))
    if missing:
        _fail(f"the parent has no record for {missing}")
    for key, (old_url, _new) in moved.items():
        if parent_by_key[key]["canonical_url"] != old_url:
            _fail(
                f"{key}: the parent's address is {parent_by_key[key]['canonical_url']!r}, not {old_url!r}"
            )

    # The ledger is judged against records that ALREADY carry the new address.
    candidates = []
    for key, (_old, new_url) in moved.items():
        record = copy.deepcopy(parent_by_key[key])
        record["canonical_url"] = new_url
        candidates.append(record)
    previous_stamp = anchor_portal_stamp(
        [r for r in parent["source_records"] if r["authority_type"] == PORTAL_AUTHORITY]
    )
    verified_at = attestation_instant(
        ledger, candidates, previous_stamp=previous_stamp, now=real_now
    )
    created = latest_evidence(ledger, candidates)
    if created > real_now:
        _fail("the ledger's latest evidence is in the future")
    created_at = _fmt(created)
    readers = sorted({str(j.get("reader")) for j in ledger.judgements})
    verified_by = f"agent.fold-pack.live-recheck:{'+'.join(readers)}"

    child = copy.deepcopy(parent)
    old_records = {r["source_record_id"]: r for r in parent["source_records"]}
    records: list[dict[str, Any]] = []
    for record in child["source_records"]:
        rid = record["source_record_id"]
        key = record["source_key"]
        if rid == PRESS_ID:
            continue
        if rid == VOA_OLD_ID:
            decree = decrees["voa"]
            records.append(
                _regulation(
                    old_records[rid],
                    decree,
                    source_key=SOURCE_KEY_VOA,
                    title=(f"Kepmenimipas {decree['number']} — {decree['title']}"),
                    publisher="Kementerian Imigrasi dan Pemasyarakatan (Kemenimipas)",
                    locators=[
                        {"kind": "ARTICLE", "value": decree["number"]},
                        {
                            "kind": "SECTION",
                            "value": f"{decree['annex']} ({decree['count']} entries)",
                        },
                        {"kind": "ANCHOR", "value": decree["item_slug"]},
                    ],
                )
            )
            continue
        if rid == CALLING_OLD_ID:
            decree = decrees["calling"]
            records.append(
                _regulation(
                    old_records[rid],
                    decree,
                    source_key=SOURCE_KEY_CALLING,
                    title=f"Kepmenkumham {decree['number']} — {decree['title']}",
                    publisher="Kementerian Hukum dan Hak Asasi Manusia (Kemenkumham)",
                    locators=[
                        {"kind": "ARTICLE", "value": decree["number"]},
                        {
                            "kind": "SECTION",
                            "value": f"{decree['annex']} ({decree['count']} countries)",
                        },
                        {"kind": "ANCHOR", "value": decree["item_slug"]},
                    ],
                )
            )
            continue
        if key in moved:
            _read_at, text = _moved_receipt_text(ledger, record)
            record["canonical_url"] = moved[key][1]
            record["version"] = int(record["version"]) + 1
            record["verified_at"] = verified_at
            record["verified_by"] = verified_by
            record["retrieved_at"] = verified_at
            record["content_sha256"] = _text_hash(text)
            if key == ITK_SOURCE_KEY:
                record["locators"] = [{"kind": "SECTION", "value": v} for v in ITK_LOCATORS]
        records.append(record)
    child["source_records"] = records

    remap = {VOA_OLD_ID: _record_id(SOURCE_KEY_VOA), CALLING_OLD_ID: _record_id(SOURCE_KEY_CALLING)}
    for rule in child["rules"]:
        rule["source_refs"] = [remap.get(ref, ref) for ref in rule["source_refs"]]
    for product in child["products"]:
        refs = [remap.get(ref, ref) for ref in product["source_refs"]]
        if product["product_code"] == BRIDGING_PRODUCT_CODE:
            refs = [ITK_ID if ref == PRESS_ID else ref for ref in refs]
        product["source_refs"] = refs

    child.update(
        sequence=PARENT_SEQUENCE + 1,
        rule_pack_id=str(_rule_pack_id(PARENT_SEQUENCE + 1)),
        version=f"{created.year}.{created.month}.{created.day}",
        previous_payload_sha256=digest,
        rollback_of_payload_sha256=None,
        created_at=created_at,
        created_by=CREATED_BY,
    )
    for decree in decrees.values():
        if _parse_utc(decree["retrieved_at"], what="decree retrieved_at") > created:
            _fail("a decree was retrieved after the pack's created_at")
    assert_decree_lists_agree(child["rules"], decrees)
    assert_only_expected_changes(parent, child)
    assert_integrity(child)
    for record in child["source_records"]:
        if _parse_utc(record["verified_at"], what="verified_at") > created:
            _fail(f"{record['source_record_id'][:8]}: verified_at is after created_at")
    RulePackPayload.model_validate(child)
    return child


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ledger-dir", type=Path, default=DEFAULT_LEDGER)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    rendered = json.dumps(build_source(args.ledger_dir), ensure_ascii=False, indent=2) + "\n"
    target = PACKS / "rulepack-prod-038.source.json"
    if args.check:
        if not target.is_file() or target.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Sequence 38 differs from its deterministic fold")
    else:
        target.write_text(rendered, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

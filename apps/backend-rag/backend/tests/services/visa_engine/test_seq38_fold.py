"""Pack 38 moves the official sources to their new addresses, and every guard says why.

The fold (``fold_pack_seq38.build_source``) is fed a synthetic ledger built in a temporary folder
from saved public pages; nothing is written under research/.  Guilt tests carry the lettering of
the order that asked for them: (a) an address changed without a proof, (b) a ledger that does not
prove the move, (c) a record or a citation left behind, (d) the decree's countries against the
rules, (e) the engine on 2026-12-29T09:47:37Z with pack 37 against pack 38.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from backend.scripts.visa_engine import fold_pack_seq38 as fold
from backend.scripts.visa_engine import gold_coverage_eval as replay
from backend.scripts.visa_engine.baseline_ledger import _rows, is_success
from backend.scripts.visa_engine.compile_pack import compile_pack_source, wrap_as_unsigned_pack
from backend.scripts.visa_engine.portal_read_receipt import VISA_BODY_HEADINGS
from backend.services.visa_engine.compiler import build_compiled_pack
from backend.tests.services.visa_engine import _pack38_ledger as ledgers
from backend.tests.services.visa_engine.test_portal_stamp_census import (
    PACKS_DIR,
    _aware,
    _tracked_ledgers,
)

PARENT = ledgers.PARENT
NOW = ledgers.NOW
STAMP = "2026-12-16T01:00:00Z"
DECREES = json.loads((ledgers.REAL_LEDGER / "decrees.json").read_text(encoding="utf-8"))["decrees"]
VOA_DECREE = {c["iso"] for c in DECREES[0]["countries"]}
WALKS = Path(__file__).parent / "gold_coverage/fixtures/walks"
STALE_AT = datetime(2026, 12, 29, 9, 47, 37, tzinfo=UTC)
EARLY = datetime(2026, 12, 16, 12, tzinfo=UTC)


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("seq38")
    return fold.build_source(ledgers.make_ledger(root), now=NOW)


def _build(tmp_path: Path, **kw: Any) -> dict[str, Any]:
    return fold.build_source(ledgers.make_ledger(tmp_path, **kw), now=NOW)


def _by_key(pack: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["source_key"]: r for r in pack["source_records"]}


def _rule(pack: dict[str, Any], rule_id: str) -> dict[str, Any]:
    return next(r for r in pack["rules"] if r["rule_id"] == rule_id)


# --- the fold, record by record ----------------------------------------------------------------


def test_the_fold_is_a_deterministic_successor_of_signed_037(
    built: dict[str, Any], tmp_path: Path
) -> None:
    assert built["sequence"] == 38
    assert built["previous_payload_sha256"] == fold.PARENT_DIGEST
    assert built["rule_pack_id"] == str(fold._rule_pack_id(38))
    assert built["created_at"] == "2026-12-16T01:10:15Z"  # the ledger's latest evidence
    assert _build(tmp_path) == built
    assert len(built["source_records"]) == len(PARENT["source_records"]) - 1


def test_sixteen_records_move_and_keep_their_identity(built: dict[str, Any]) -> None:
    old, new = _by_key(PARENT), _by_key(built)
    moved = fold.moved_addresses()
    assert len(moved) == 16
    for key, (old_url, new_url) in moved.items():
        before, after = old[key], new[key]
        assert before["canonical_url"] == old_url
        assert after["canonical_url"] == new_url
        assert after["version"] == before["version"] + 1
        assert after["verified_at"] == after["retrieved_at"] == STAMP
        assert after["verified_by"] == "agent.fold-pack.live-recheck:test-reader"
        for field in ("source_record_id", "source_key", "title", "publisher", "legal_period"):
            assert after[field] == before[field]
        assert after["recorded_period"] == before["recorded_period"]
        assert after["supersedes_source_record_id"] == before["supersedes_source_record_id"]
        page = (ledgers.PAGES / ledgers.fixture_name(key)).read_text(encoding="utf-8")
        assert after["content_sha256"] == hashlib.sha256(page.rstrip("\n").encode()).hexdigest()
    itk = new[fold.ITK_SOURCE_KEY]
    assert [loc["value"] for loc in itk["locators"]] == list(fold.ITK_LOCATORS)
    assert {loc["kind"] for loc in itk["locators"]} == {"SECTION"}


def test_the_voa_and_calling_lists_are_replaced_by_their_decrees(built: dict[str, Any]) -> None:
    old = {r["source_record_id"]: r for r in PARENT["source_records"]}
    new = _by_key(built)
    for source_key, old_id, number in (
        (fold.SOURCE_KEY_VOA, fold.VOA_OLD_ID, "M.IP-02.GR.01.01 Tahun 2024"),
        (fold.SOURCE_KEY_CALLING, fold.CALLING_OLD_ID, "M.HH-05.GR.01.06 Tahun 2023"),
    ):
        record = new[source_key]
        assert record["authority_type"] == "IMPLEMENTING_REGULATION"
        assert record["supersedes_source_record_id"] == old_id
        assert record["version"] == old[old_id]["version"] + 1
        assert record["freshness_policy"] == {
            "kind": "MAX_AGE_SINCE_VERIFIED_AT",
            "max_age_seconds": 31_536_000,
        }
        assert record["document_number"] == number
        assert record["canonical_url"] == "https://www.imigrasi.go.id/id/informasi?produk-hukum"
        assert record["source_record_id"] == fold._record_id(source_key)
    ids = {r["source_record_id"] for r in built["source_records"]}
    assert not {fold.VOA_OLD_ID, fold.CALLING_OLD_ID, fold.PRESS_ID} & ids
    voa_sha = {d["key"]: d["pdf_sha256"] for d in DECREES}
    assert new[fold.SOURCE_KEY_VOA]["content_sha256"] == voa_sha["voa"]
    assert new[fold.SOURCE_KEY_VOA]["legal_period"]["from"] == "2024-11-14T00:00:00Z"
    assert new[fold.SOURCE_KEY_CALLING]["legal_period"]["from"] == "2023-11-23T00:00:00Z"


def test_citations_follow_the_replaced_records_in_the_same_order(built: dict[str, Any]) -> None:
    voa, calling = fold._record_id(fold.SOURCE_KEY_VOA), fold._record_id(fold.SOURCE_KEY_CALLING)
    expected = {
        "el.b1.tourism": ["6f5135f2-1f77-571f-88ed-26d1d2b9efba", voa],
        "hf.b1.not-voa-nationality": [voa],
        "hf.b1.voa-dual-nationality": [voa, calling],
        "hf.calling-visa-nationality": [calling],
    }
    for rule_id, refs in expected.items():
        assert _rule(built, rule_id)["source_refs"] == refs
        assert _rule(PARENT, rule_id)["when"] == _rule(built, rule_id)["when"]  # no predicate moves
    bridging = next(p for p in built["products"] if p["product_code"] == "BRIDGING")
    assert bridging["source_refs"] == [
        "9248b1d7-9172-54d9-ad61-251e83a2285b",
        fold.ITK_ID,
        "2eabe49e-b71b-575a-b2e8-2be3f8e5b718",
    ]


def test_nothing_else_changes(built: dict[str, Any]) -> None:
    fold.assert_only_expected_changes(PARENT, built)
    tampered = copy.deepcopy(built)
    tampered["rules"][0]["priority"] += 1
    with pytest.raises(SystemExit, match="changed beyond the replaced citations"):
        fold.assert_only_expected_changes(PARENT, tampered)
    tampered = copy.deepcopy(built)
    _by_key(tampered)["imigrasi.go.id.d1.daftar-visa-indonesia"]["title"] = "x"
    with pytest.raises(SystemExit, match="changed field 'title'"):
        fold.assert_only_expected_changes(PARENT, tampered)


# --- (a) an address changed without its proof ---------------------------------------------------


def _unproven_moves(
    parent: dict[str, Any], child: dict[str, Any], ledger_set: list[tuple[list, list]]
) -> list[str]:
    """Portal records whose address differs from the parent's without the proof the order asks for.

    Proof: a verified_at newer than the parent's AND, in ONE tracked ledger, a successful read of
    that record on the NEW address (url and final_url) not before the stamp AND a judgement of it.
    """
    before = {r["source_record_id"]: r for r in parent["source_records"]}
    bad: list[str] = []
    for record in child["source_records"]:
        old = before.get(record["source_record_id"])
        if record["authority_type"] != "OFFICIAL_PORTAL" or old is None:
            continue
        if old["canonical_url"] == record["canonical_url"]:
            continue
        stamp, previous = _aware(record["verified_at"]), _aware(old["verified_at"])
        rid = record["source_record_id"]
        if stamp is None or previous is None or stamp <= previous:
            bad.append(f"{rid}: verified_at is not newer than the parent's")
            continue
        proven = any(
            any(
                r.get("source_record_id") == rid
                and is_success(r)
                and r.get("canonical_url") == record["canonical_url"]
                and r.get("final_url", record["canonical_url"]) == record["canonical_url"]
                and (at := _aware(r["fetched_at"])) is not None
                and at >= stamp
                for r in receipts
            )
            and any(j.get("source_record_id") == rid for j in judgements)
            for receipts, judgements in ledger_set
        )
        if not proven:
            bad.append(f"{rid}: no receipt and judgement on {record['canonical_url']}")
    return bad


def _disk_packs_after_037() -> list[tuple[Path, Path]]:
    pairs = []
    for path in sorted(PACKS_DIR.glob("rulepack-prod-*.source.json")):
        number = int(path.name.split("-")[2].split(".")[0])
        if number > 37:
            pairs.append((PACKS_DIR / f"rulepack-prod-{number - 1:03d}.source.json", path))
    return pairs


def test_a_every_pack_after_037_on_disk_proves_its_address_moves() -> None:
    tracked = _tracked_ledgers()
    for parent_path, child_path in _disk_packs_after_037():
        parent = json.loads(parent_path.read_text(encoding="utf-8"))
        child = json.loads(child_path.read_text(encoding="utf-8"))
        assert _unproven_moves(parent, child, tracked) == [], child_path.name


def test_a_innocence_the_fold_with_its_ledger_is_proven(
    built: dict[str, Any], tmp_path: Path
) -> None:
    root = tmp_path / "led"
    root.mkdir()
    folder = ledgers.make_ledger(root)
    pair = [(_rows(folder, "*-receipts.jsonl"), _rows(folder, "*-judgements.jsonl"))]
    assert _unproven_moves(PARENT, built, pair) == []


def test_a_guilt_037_with_only_one_canonical_url_changed_is_red(built: dict[str, Any]) -> None:
    child = copy.deepcopy(PARENT)
    child["source_records"][13]["canonical_url"] = fold.moved_addresses()[
        child["source_records"][13]["source_key"]
    ][1]
    bad = _unproven_moves(PARENT, child, [])
    assert len(bad) == 1 and "not newer" in bad[0]


def test_a_guilt_the_address_plus_a_typed_verified_at_without_a_ledger_is_red() -> None:
    child = copy.deepcopy(PARENT)
    record = child["source_records"][13]
    record["canonical_url"] = fold.moved_addresses()[record["source_key"]][1]
    record["verified_at"] = "2026-12-16T00:00:00Z"
    bad = _unproven_moves(PARENT, child, [])
    assert len(bad) == 1 and "no receipt and judgement" in bad[0]


def test_a_guilt_a_ledger_on_the_old_address_does_not_prove_the_new_one(
    built: dict[str, Any], tmp_path: Path
) -> None:
    folder = ledgers.make_ledger(tmp_path, address="old")
    pair = [(_rows(folder, "*-receipts.jsonl"), _rows(folder, "*-judgements.jsonl"))]
    assert len(_unproven_moves(PARENT, built, pair)) == 16


# --- (b) the fold refuses a ledger that does not prove the move -----------------------------


def test_b_guilt_receipts_on_the_old_addresses_are_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="not the record's canonical_url"):
        _build(tmp_path, address="old")


def test_b_guilt_a_receipt_that_finished_elsewhere_is_refused(tmp_path: Path) -> None:
    key = fold.visa_page_key("D1")
    old_url = fold.moved_addresses()[key][0]
    with pytest.raises(SystemExit, match="finished at"):
        _build(tmp_path, final_url_override={key: old_url})


@pytest.mark.parametrize("code", ["D12", "E31A", "C12", "E30B"])
def test_b_guilt_a_ledger_that_misses_one_of_the_sixteen_is_refused(
    tmp_path: Path, code: str
) -> None:
    with pytest.raises(SystemExit, match="no receipt with HTTP 200"):
        _build(tmp_path, skip_key=fold.visa_page_key(code))


def test_b_guilt_the_change_of_status_page_may_not_be_missing(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no receipt with HTTP 200"):
        _build(tmp_path, skip_key=fold.ITK_SOURCE_KEY)


def test_b_guilt_a_page_read_but_never_judged_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="fetched but never judged"):
        _build(tmp_path, unjudged_key=fold.visa_page_key("D2"))


def test_b_guilt_the_change_of_status_page_must_carry_what_the_locators_name(
    tmp_path: Path,
) -> None:
    page = (ledgers.PAGES / ledgers.fixture_name(fold.ITK_SOURCE_KEY)).read_text(encoding="utf-8")
    assert "Izin Tinggal Peralihan (Bridging Visa)" in page
    cut = page.replace("Izin Tinggal Peralihan (Bridging Visa)", "Izin Tinggal Peralihan")
    with pytest.raises(SystemExit, match="saved page lacks"):
        _build(tmp_path, text_override={fold.ITK_SOURCE_KEY: cut})


def test_b_guilt_the_change_of_status_page_cut_before_its_last_section_is_refused(
    tmp_path: Path,
) -> None:
    page = (ledgers.PAGES / ledgers.fixture_name(fold.ITK_SOURCE_KEY)).read_text(encoding="utf-8")
    cut = page[: page.index("Waktu Penyelesaian")]
    with pytest.raises(SystemExit, match="saved page lacks"):
        _build(tmp_path, text_override={fold.ITK_SOURCE_KEY: cut})


@pytest.mark.parametrize("heading", VISA_BODY_HEADINGS)
@pytest.mark.parametrize(
    "key", sorted(k for k in fold.moved_addresses() if k != fold.ITK_SOURCE_KEY)
)
def test_b_guilt_a_visa_page_cut_before_a_heading_of_its_body_is_refused(
    tmp_path: Path, key: str, heading: str
) -> None:
    page = (ledgers.PAGES / ledgers.fixture_name(key)).read_text(encoding="utf-8")
    cut = page[: page.index(heading)]
    with pytest.raises(SystemExit, match="saved page lacks its body"):
        _build(tmp_path, text_override={key: cut})


@pytest.mark.parametrize("key", sorted(fold.moved_addresses()))
def test_b_guilt_a_page_cut_after_its_last_heading_is_refused(tmp_path: Path, key: str) -> None:
    page = (ledgers.PAGES / ledgers.fixture_name(key)).read_text(encoding="utf-8")
    itk = key == fold.ITK_SOURCE_KEY
    heading = "Kekurangan berkas wajib" if itk else "Ketentuan lain"
    after_heading = page[: page.index(heading) + len(heading)]
    before_last_words = page[: page.rindex("permohonan ditolak" if itk else "diterima.")]
    for i, cut in enumerate((after_heading, before_last_words)):
        with pytest.raises(SystemExit, match="lacks its body|does not end with its last sentence"):
            _build(tmp_path / str(i), text_override={key: cut})


def test_b_every_real_page_ends_with_its_last_sentence_and_the_candidate_pins_its_text() -> None:
    ledger = fold.load_ledger(ledgers.REAL_LEDGER)
    candidate = json.loads((PACKS_DIR / "rulepack-prod-038.source.json").read_text("utf-8"))
    moved = [r for r in candidate["source_records"] if r["source_key"] in fold.moved_addresses()]
    assert len(moved) == 16
    for record in moved:
        _read_at, text = fold._moved_receipt_text(ledger, record)
        assert record["content_sha256"] == fold._text_hash(text)


def test_b_guilt_a_line_lost_in_the_middle_of_a_page_changes_the_pack(
    tmp_path: Path, built: dict[str, Any]
) -> None:
    key = fold.visa_page_key("D1")
    lines = (ledgers.PAGES / ledgers.fixture_name(key)).read_text(encoding="utf-8").split("\n")
    ban = next(i for i, line in enumerate(lines) if "dilarang menjual barang atau jasa" in line)
    holed = _build(tmp_path, text_override={key: "\n".join(lines[:ban] + lines[ban + 1 :])})
    assert _by_key(holed)[key]["content_sha256"] != _by_key(built)[key]["content_sha256"]


def test_b_guilt_a_page_without_its_key_phrase_is_refused(tmp_path: Path) -> None:
    key = fold.visa_page_key("E31B")
    with pytest.raises(SystemExit, match="does not carry its key phrase"):
        _build(tmp_path, text_override={key: "Halaman tanpa kode visa. " * 10})


def test_b_guilt_a_rehearsal_reader_cannot_stamp_the_pack(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="rehearsal reader"):
        _build(tmp_path, reader="fake-reader")


def _doubted_ledger(tmp_path: Path, disposition: dict[str, Any] | None) -> tuple[Path, str]:
    """A whole ledger in which the judge of the E31B page is unsure, with the given disposition."""
    ledger = ledgers.make_ledger(tmp_path)
    key = fold.visa_page_key("E31B")
    victim = next(
        r["source_record_id"] for r in ledgers.PARENT["source_records"] if r["source_key"] == key
    )
    path = ledger / f"{ledgers.READER}-judgements.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        if row["source_record_id"] == victim:
            row["semantic_change"] = "unsure"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    if disposition is not None:
        named = {k: {victim: v} if isinstance(v, str) else v for k, v in disposition.items()}
        (ledger / "disposition.json").write_text(json.dumps(named), encoding="utf-8")
    return ledger, victim


@pytest.mark.parametrize(
    "disposition",
    [
        None,
        {"accepted_changed": "a doubt is not a change"},
        {"resolved_unsure": {"another-record": "resolved for another page"}},
    ],
    ids=["no disposition", "only accepted as changed", "resolved for another record"],
)
def test_b_guilt_a_doubt_not_resolved_by_id_stops_the_fold(
    tmp_path: Path, disposition: dict[str, Any] | None
) -> None:
    ledger, _ = _doubted_ledger(tmp_path, disposition)
    with pytest.raises(SystemExit, match="a reader is unsure"):
        fold.build_source(ledger, now=ledgers.NOW)


def test_b_guilt_a_doubt_resolved_without_a_reason_is_refused(tmp_path: Path) -> None:
    ledger, _ = _doubted_ledger(tmp_path, {"resolved_unsure": "  "})
    with pytest.raises(SystemExit, match="resolved_unsure must map"):
        fold.build_source(ledger, now=ledgers.NOW)


def test_b_innocence_a_doubt_resolved_by_id_with_its_source_folds(tmp_path: Path) -> None:
    ledger, victim = _doubted_ledger(
        tmp_path, {"resolved_unsure": "the classification decree names the sponsor"}
    )
    pack = fold.build_source(ledger, now=ledgers.NOW)
    moved = next(r for r in pack["source_records"] if r["source_record_id"] == victim)
    assert moved["canonical_url"] == fold.moved_addresses()[fold.visa_page_key("E31B")][1]


def test_b_guilt_a_ledger_dated_after_now_is_refused(tmp_path: Path) -> None:
    folder = ledgers.make_ledger(tmp_path)
    early = datetime(2026, 12, 16, 0, 30, tzinfo=UTC)
    with pytest.raises(SystemExit, match="is in the future"):
        fold.build_source(folder, now=early)


# --- (c) nothing left behind -----------------------------------------------------------------


def test_c_no_record_keeps_an_old_visa_page_address_and_every_citation_lands(
    built: dict[str, Any],
) -> None:
    fold.assert_integrity(built)
    assert not [
        r
        for r in built["source_records"]
        if fold.OLD_VISA_PAGE_PATH in r["canonical_url"]
        and r["authority_type"] == "OFFICIAL_PORTAL"
    ]


def test_c_guilt_a_portal_record_on_the_old_address_is_red(built: dict[str, Any]) -> None:
    bad = copy.deepcopy(built)
    record = _by_key(bad)["imigrasi.go.id.d1.daftar-visa-indonesia"]
    record["canonical_url"] = f"{fold.OLD_VISA_PAGE}D1"
    with pytest.raises(SystemExit, match="still points to"):
        fold.assert_integrity(bad)


def test_c_guilt_a_rule_citing_a_record_that_left_the_pack_is_red(built: dict[str, Any]) -> None:
    bad = copy.deepcopy(built)
    _rule(bad, "hf.calling-visa-nationality")["source_refs"] = [fold.CALLING_OLD_ID]
    with pytest.raises(SystemExit, match="which are not in the pack"):
        fold.assert_integrity(bad)


def test_c_guilt_a_product_citing_the_dropped_press_release_is_red(built: dict[str, Any]) -> None:
    bad = copy.deepcopy(built)
    next(p for p in bad["products"] if p["product_code"] == "BRIDGING")["source_refs"].append(
        fold.PRESS_ID
    )
    with pytest.raises(SystemExit, match="which are not in the pack"):
        fold.assert_integrity(bad)


def test_c_every_pack_after_037_on_disk_is_clean() -> None:
    for _parent, path in _disk_packs_after_037():
        fold.assert_integrity(json.loads(path.read_text(encoding="utf-8")))


# --- (d) the decree's countries against the rules ---------------------------------------------


def test_d_the_voa_codes_of_the_three_rules_are_the_97_of_the_decree(built: dict[str, Any]) -> None:
    assert len(VOA_DECREE) == 97 == DECREES[0]["count"]
    assert len({c["name"] for c in DECREES[0]["countries"]}) == 97
    for pack in (PARENT, built):
        by_id = {r["rule_id"]: r for r in pack["rules"]}
        lists = [
            by_id["el.b1.tourism"]["when"]["args"][2]["values"],
            by_id["hf.b1.not-voa-nationality"]["when"]["arg"]["values"],
            by_id["hf.b1.voa-dual-nationality"]["when"]["args"][0]["values"],
        ]
        for values in lists:
            assert len(values) == 97 and set(values) == VOA_DECREE


def test_d_the_calling_decree_has_seven_and_the_rule_six_by_the_open_guinea_question(
    built: dict[str, Any],
) -> None:
    calling = {c["iso"] for c in DECREES[1]["countries"]}
    assert len(calling) == 7 == DECREES[1]["count"]
    held = set(_rule(built, "hf.calling-visa-nationality")["when"]["values"])
    assert held == calling - fold.CALLING_VISA_PREDICATE_GAP == {"AF", "IL", "KP", "LR", "NG", "SO"}


@pytest.mark.parametrize(
    "rule_id", ["el.b1.tourism", "hf.b1.not-voa-nationality", "hf.b1.voa-dual-nationality"]
)
def test_d_guilt_a_code_missing_from_a_voa_list_is_red(built: dict[str, Any], rule_id: str) -> None:
    bad = copy.deepcopy(built)
    rule = _rule(bad, rule_id)
    when = rule["when"]
    node = (
        when["arg"]
        if rule_id == "hf.b1.not-voa-nationality"
        else when["args"][2 if rule_id == "el.b1.tourism" else 0]
    )
    node["values"] = node["values"][:-1]
    with pytest.raises(SystemExit, match="are not the 97 of the decree"):
        fold.assert_decree_lists_agree(bad["rules"], fold.load_decrees(ledgers.REAL_LEDGER))


def test_d_guilt_an_extra_calling_country_other_than_guinea_is_red(built: dict[str, Any]) -> None:
    bad = copy.deepcopy(built)
    _rule(bad, "hf.calling-visa-nationality")["when"]["values"].append(
        "GN"
    )  # answered yes: constant stale
    with pytest.raises(SystemExit, match="not by the open Guinea question"):
        fold.assert_decree_lists_agree(bad["rules"], fold.load_decrees(ledgers.REAL_LEDGER))


def test_d_guilt_a_decree_file_that_does_not_hold_97_is_refused(tmp_path: Path) -> None:
    folder = ledgers.make_ledger(tmp_path)
    data = json.loads((folder / "decrees.json").read_text(encoding="utf-8"))
    data["decrees"][0]["countries"] = data["decrees"][0]["countries"][:-1]
    (folder / "decrees.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit, match="expected 97"):
        fold.build_source(folder, now=NOW)


# --- (e) the engine, with each pack, on the day the four portal records go stale ----------------


def _compile(path: Path, at: datetime) -> Any:
    payload, report = compile_pack_source(path, observed_at=at)
    assert report.ok, report.errors
    return build_compiled_pack(wrap_as_unsigned_pack(payload, observed_at=at))


@pytest.fixture(scope="module")
def engine(built: dict[str, Any], tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("seq38-engine")
    source38 = root / "rulepack-prod-038.source.json"
    source38.write_text(json.dumps(built, ensure_ascii=False), encoding="utf-8")
    return {
        "37": _compile(PACKS_DIR / "rulepack-prod-037.source.json", STALE_AT),
        "38": _compile(source38, STALE_AT),
    }


def _decide(compiled: Any, walk: str, as_of: datetime) -> Any:
    overrides = json.loads((WALKS / f"{walk}.json").read_bytes())["overrides"]
    persona = replay.Persona(
        id=0, label=walk, overrides=overrides, expected_state=replay.DecisionState.NEEDS_INPUT
    )
    facts = replay.build_persona_request(persona).applicant_facts()
    raw = replay.evaluator.evaluate(
        facts,
        compiled,
        effective_at=as_of,
        observed_at=as_of,
        identity_provider=replay._offline_identity_provider,
    )
    return replay.evaluate_path.apply_public_policy_adapters(raw, facts, compiled)


CONCLUSIVE = ("offshore_business_conference_no_local_compensation", "offshore_business_exploring")


@pytest.mark.parametrize("walk", CONCLUSIVE)
def test_e_with_pack_38_a_conclusive_case_stays_conclusive_after_the_four_expire(
    engine: dict[str, Any], walk: str
) -> None:
    before = _decide(engine["38"], walk, EARLY)
    after = _decide(engine["38"], walk, STALE_AT)
    assert before.state.value == after.state.value == "SUPPORTED_CANDIDATES"
    assert [c.product_code for c in after.candidates] == [c.product_code for c in before.candidates]
    assert not after.review_reasons


@pytest.mark.parametrize("walk", CONCLUSIVE)
def test_e_guilt_with_pack_37_the_same_case_needs_human_review(
    engine: dict[str, Any], walk: str
) -> None:
    assert _decide(engine["37"], walk, EARLY).state.value == "SUPPORTED_CANDIDATES"
    after = _decide(engine["37"], walk, STALE_AT)
    assert after.state.value == "HUMAN_REVIEW_REQUIRED"
    assert [r.code for r in after.review_reasons] == ["SAFETY_CRITICAL_SOURCE_STALE"]
    assert not after.candidates
    stale = {str(ref) for r in after.review_reasons for ref in r.source_refs}
    portals = {
        r["source_record_id"]
        for r in PARENT["source_records"]
        if r["authority_type"] == "OFFICIAL_PORTAL"
    }
    cited = {ref for r in PARENT["rules"] if r["safety_critical"] for ref in r["source_refs"]}
    # nine portal records are cited by the safety_critical rules, and every one of them is stale
    assert stale == cited & portals and len(stale) == 9
    assert {fold.VOA_OLD_ID, fold.CALLING_OLD_ID, fold.ITK_ID} <= stale


def test_e_a_definitive_no_path_is_held_by_the_decisive_source_in_pack_37_only(
    engine: dict[str, Any],
) -> None:
    walk = "offshore_business"
    assert _decide(engine["37"], walk, EARLY).state.value == "NO_SUPPORTED_PATH"
    assert _decide(engine["37"], walk, STALE_AT).state.value == "HUMAN_REVIEW_REQUIRED"
    assert _decide(engine["38"], walk, STALE_AT).state.value == "NO_SUPPORTED_PATH"


def test_e_over_all_walks_pack_38_after_the_expiry_answers_as_before_and_pack_37_does_not(
    engine: dict[str, Any],
) -> None:
    walks = sorted(p.stem for p in WALKS.glob("*.json"))
    assert len(walks) >= 100
    conclusive = {"SUPPORTED_CANDIDATES", "NO_SUPPORTED_PATH"}
    held = 0
    for walk in walks:
        early = _decide(engine["37"], walk, EARLY)
        late38 = _decide(engine["38"], walk, STALE_AT)
        late37 = _decide(engine["37"], walk, STALE_AT)
        assert late38.state == early.state, walk
        assert [c.product_code for c in late38.candidates] == [
            c.product_code for c in early.candidates
        ]
        if early.state.value in conclusive:
            assert late37.state.value == "HUMAN_REVIEW_REQUIRED", walk
            held += 1
    assert held > 100


def test_e_the_source_records_of_pack_38_are_all_current_at_that_instant(
    built: dict[str, Any],
) -> None:
    from backend.services.visa_engine import evaluate_path
    from backend.services.visa_engine.models import SourceRecord

    stale = []
    for raw in built["source_records"]:
        record = SourceRecord.model_validate(raw)
        status = evaluate_path._evaluate_source_freshness(record, evaluated_at=STALE_AT).status
        if status.value != "CURRENT":
            stale.append(raw["source_record_id"])
    assert stale == []
    assert re.fullmatch(r"\d{4}\.\d+\.\d+", built["version"])

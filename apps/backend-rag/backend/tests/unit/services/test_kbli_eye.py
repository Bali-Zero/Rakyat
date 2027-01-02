"""Tests for KBLIEye — the deterministic KBLI audit matrix.

This service shipped with ZERO direct tests (only downstream mocks), which is
how two defects survived in it:

1. `max_foreign_ownership` was `100 if TERBUKA else 0` — a BINARY derived from a
   TERNARY status. `TERBATAS` ("limited") spans 0%, 49%, 100% and a
   non-percentage "special" regime, so 9 of the 10 TERBATAS codes were served a
   figure the dataset itself contradicts — 8 of them in the direction that
   DENIES a lawful foreign stake.
2. `is_umkm_reserved` was `not is_open_pma` — asserting "reserved for micro and
   small enterprise" on all 71 non-TERBUKA codes, while the data names such a
   reservation on exactly 2. A code can be closed for defence, environment,
   culture or cabotage; inferring UMKM from closure is plausible-but-unfounded.

Both are the same disease: deriving a CAUSE or a LIMIT from a flag that does not
carry it. The dataset already holds the adjudicated answer per code
(`pma_max_asing` + `pma_official_basis` citing the Perpres 10/2021 lampiran);
the code threw it away.

Every guilt test below is paired with an innocence test, so a future "tidy-up"
back to the binary fails loudly instead of silently.
"""

import json
from pathlib import Path

import pytest

from backend.services.kbli_eye import KBLIEye

# apps/backend-rag/backend/tests/unit/services/ -> repo root
REPO_ROOT = Path(__file__).resolve().parents[6]
DATASET = REPO_ROOT / "data" / "source_documents" / "KBLI_2025_FINAL_CLEAN.json"


@pytest.fixture(scope="module")
def eye() -> KBLIEye:
    # Deliberately NOT skipped when absent: the dataset is tracked in git, so a
    # missing file is a real failure, not a reason to pass vacuously.
    assert DATASET.exists(), f"canonical KBLI dataset missing at {DATASET}"
    instance = KBLIEye(db_path=str(DATASET))
    assert instance.data, "KBLIEye loaded an empty dataset"
    return instance


@pytest.fixture(scope="module")
def records(eye: KBLIEye) -> list[dict]:
    return eye.data


def _located(record: dict) -> bool:
    return bool(
        record.get("pma_verification_status") == "located"
        and record.get("pma_official_basis")
        and record.get("pma_source_vintage")
    )


# --------------------------------------------------------------------------
# GUILT — the defect, on real records
# --------------------------------------------------------------------------


def test_sea_cabotage_is_limited_not_rejected(eye: KBLIEye) -> None:
    """50111 allows 49% foreign. The binary called it REJECTED."""
    out = eye.get_decision("50111", is_pma=True)
    assert out["pma_logic"]["max_foreign_ownership"] == 49
    assert out["audit"]["state"] == "WARNING"
    assert out["audit"]["reason_code"] == "PERPRES_10_2021_FOREIGN_CAP"


def test_travel_agency_declared_gap_withholds_raw_cap(eye: KBLIEye) -> None:
    """79110 still has a working 100% value, but no located source tuple."""
    out = eye.get_decision("79110", is_pma=True)
    assert out["pma_logic"]["max_foreign_ownership"] is None
    assert out["pma_logic"]["pma_status"] == "NOT_VERIFIED"
    assert out["pma_logic"]["pma_verification_status"] == "declared_gap"
    assert out["audit"]["reason_code"] == "PMA_NOT_VERIFIED"
    assert out["audit"]["state"] != "REJECTED"


def test_special_regime_asserts_no_percentage(eye: KBLIEye) -> None:
    """47221's lampiran row carries a condition, not a %. None, not 0."""
    out = eye.get_decision("47221", is_pma=True)
    assert out["pma_logic"]["max_foreign_ownership"] is None
    assert out["audit"]["state"] == "WARNING"


def test_umkm_reservation_is_not_inferred_from_closure(eye: KBLIEye, records: list[dict]) -> None:
    """A code closed to foreigners is not thereby 'reserved for UMKM'."""
    closed_without_marker = next(
        r
        for r in records
        if r.get("pma_status") == "TERTUTUP"
        and not (r.get("pma_kondisi") or "")
        and "DIALOKASIKAN" not in (r.get("pma_official_basis") or "")
    )
    out = eye.get_decision(closed_without_marker["kode_kbli_2025"], is_pma=True)
    assert out["pma_logic"]["is_umkm_reserved"] is None, "closure must not imply UMKM reservation"


def test_partnership_requirement_is_not_a_reservation(eye: KBLIEye) -> None:
    """'Kemitraan dengan UMKM/Koperasi' is a partnership duty, not a reservation.

    47221 names UMKM in its condition but its lampiran basis does NOT allocate
    the activity to K-UMKM — a bare substring match on 'UMKM' would over-match
    here (scar family #3).
    """
    out = eye.get_decision("47221", is_pma=True)
    assert out["pma_logic"]["is_umkm_reserved"] is None
    assert "UMKM" in (out["pma_logic"]["pma_condition"] or ""), "condition still surfaced verbatim"


# --------------------------------------------------------------------------
# INNOCENCE — what must NOT change
# --------------------------------------------------------------------------


def test_open_code_unchanged(eye: KBLIEye, records: list[dict]) -> None:
    # Derived from the catalogue, never hardcoded: a guessed code silently
    # resolves to CODE_NOT_FOUND and the assertions below stop testing anything.
    plain_open = next(
        r
        for r in records
        if _located(r)
        and r.get("pma_status") == "TERBUKA"
        and r["kode_kbli_2025"] not in KBLIEye.BALI_GOV_LETTER_CODES
        and r["kode_kbli_2025"] not in KBLIEye.BALI_MORATORIUM_RETAIL
    )
    out = eye.get_decision(plain_open["kode_kbli_2025"], is_pma=True, location="Jakarta")
    assert out["pma_logic"]["max_foreign_ownership"] == 100
    assert out["pma_logic"]["is_umkm_reserved"] is False
    assert out["audit"]["state"] == "APPROVED"


def test_unverified_closed_code_is_not_published_as_rejected(
    eye: KBLIEye, records: list[dict]
) -> None:
    # 2026-09-18 naso PR-3 located 59 of the 60 TERTUTUP records; 20119 (a
    # segment over-claim, dossier §6) is the one still unverified.
    closed = next(r for r in records if r.get("pma_status") == "TERTUTUP" and not _located(r))
    assert closed["kode_kbli_2025"] == "20119"
    out = eye.get_decision(closed["kode_kbli_2025"], is_pma=True)
    assert out["pma_logic"]["max_foreign_ownership"] is None
    assert out["pma_logic"]["pma_status"] == "NOT_VERIFIED"
    assert out["audit"]["state"] == "WARNING"
    assert out["audit"]["reason_code"] == "PMA_NOT_VERIFIED"


def test_located_zero_cap_is_still_rejected(eye: KBLIEye) -> None:
    out = eye.get_decision("47111", is_pma=True, location="Jakarta")
    assert out["pma_logic"]["max_foreign_ownership"] == 0
    assert out["audit"]["state"] == "REJECTED"
    assert out["audit"]["reason_code"] == "PERPRES_10_2021_RESERVATION"


def test_located_zero_cap_dominates_bali_advisory(eye: KBLIEye) -> None:
    out = eye.get_decision("47111", is_pma=True, location="Bali")
    assert out["pma_logic"]["max_foreign_ownership"] == 0
    assert out["audit"]["state"] == "REJECTED"
    assert out["audit"]["reason_code"] == "PERPRES_10_2021_RESERVATION"


def test_named_umkm_reservation_still_true(eye: KBLIEye) -> None:
    """The 2 codes the lampiran genuinely allocates to K-UMKM keep the flag."""
    assert eye.get_decision("47111", is_pma=True)["pma_logic"]["is_umkm_reserved"] is True
    assert eye.get_decision("47222", is_pma=True)["pma_logic"]["is_umkm_reserved"] is True


def test_unverified_bali_letter_code_fails_closed(eye: KBLIEye) -> None:
    """70209 carries a Bali Gov letter marker but no located national PMA tuple."""
    out = eye.get_decision("70209", is_pma=True, location="Bali")
    assert out["audit"]["state"] == "WARNING"
    assert out["audit"]["reason_code"] == "PMA_NOT_VERIFIED"


def test_bali_gov_letter_branch_survives_once_national_tuple_is_located(
    eye: KBLIEye, records: list[dict]
) -> None:
    """The local advisory fires directly on located 68111 and in synthetic isolation."""
    direct = eye.get_decision("68111", is_pma=True, location="Bali")
    assert direct["audit"]["state"] == "WARNING"
    assert direct["audit"]["reason_code"] == "BALI_GOV_LETTER_9_CODES"

    record = next(r for r in records if r["kode_kbli_2025"] == "68111")
    synthetic = KBLIEye(db_path=str(DATASET))
    synthetic.data = [
        {
            **record,
            "pma_status": "TERBUKA",
            "pma_max_asing": 100,
            "pma_verification_status": "located",
            "pma_official_basis": "Synthetic located basis for branch isolation",
            "pma_source_vintage": "2021-05-25",
        }
    ]

    out = synthetic.get_decision("68111", is_pma=True, location="Bali")
    assert out["audit"]["state"] == "WARNING"
    assert out["audit"]["reason_code"] == "BALI_GOV_LETTER_9_CODES"


def test_non_pma_applicant_is_not_rejected_for_a_foreign_cap(eye: KBLIEye) -> None:
    """A domestic (PMDN) applicant is unaffected by the foreign-ownership cap."""
    out = eye.get_decision("50111", is_pma=False, location="Jakarta")
    assert out["audit"]["state"] != "REJECTED"


def test_unknown_code_still_errors(eye: KBLIEye) -> None:
    assert eye.get_decision("00000")["reason_code"] == "CODE_NOT_FOUND"


@pytest.mark.parametrize("query, expected", [("10219", "10219"), (" 01111 ", "01111")])
def test_current_lookup_preserves_digits_and_wins_over_earlier_alias(
    eye: KBLIEye, query: str, expected: str
) -> None:
    # The earlier 10218 record has the alias 10219 in the actual catalogue.
    decision = eye.get_decision(query)
    assert decision["kbli_2025"] == expected
    assert decision["resolution"]["vintage"] == "2025"
    assert decision["resolution"]["basis"] == "EXACT_2025"


@pytest.mark.parametrize("step", [1, -1])
def test_current_lookup_is_independent_of_record_order(tmp_path: Path, step: int) -> None:
    rows = [
        {"kode_kbli_2025": "90001", "judul": "Former alias holder", "kbli_2020_source": "90002"},
        {"kode_kbli_2025": "90002", "judul": "Current activity"},
    ]
    path = tmp_path / "catalogue.json"
    path.write_text(json.dumps(rows[::step]))
    decision = KBLIEye(db_path=str(path)).get_decision("90002")
    assert decision["kbli_2025"] == "90002"


@pytest.mark.parametrize("options", [{}, {"vintage": "2020"}])
def test_historical_lookup_uses_bps_despite_three_conflicting_aliases(
    eye: KBLIEye, options: dict
) -> None:
    decision = eye.get_decision(" 80100 ", **options)
    assert decision["kbli_2025"] == "80110"
    assert "state" in decision["audit"] and "pma_logic" in decision
    resolution = decision["resolution"]
    assert resolution["input_code"] == "80100"
    assert resolution["vintage"] == "2020"
    assert resolution["inferred"] is ("vintage" not in options)
    assert resolution["basis"] == "UNIQUE_BPS_2020"
    assert resolution["source_locator"] == {"lampiran": 10, "pdf_page": 426, "printed_page": 412}


@pytest.mark.parametrize("options", [{}, {"vintage": "2020"}])
def test_historical_56109_lists_all_candidates_without_an_audit(
    eye: KBLIEye, options: dict
) -> None:
    decision = eye.get_decision("56109", **options)
    assert decision["state"] == "ERROR"
    assert decision["reason_code"] == "AMBIGUOUS_KBLI_TRANSITION"
    assert decision["candidates"] == ["56101", "56102", "56400"]
    assert "audit" not in decision and "pma_logic" not in decision


def test_same_number_with_explicit_vintages(eye: KBLIEye) -> None:
    implicit = eye.get_decision("56102")
    explicit = eye.get_decision("56102", vintage="2025")
    assert implicit["kbli_2025"] == explicit["kbli_2025"] == "56102"
    assert implicit["resolution"]["inferred"] is True
    assert explicit["resolution"]["inferred"] is False
    assert explicit["kbli_2020_ref"] is None  # three parents, no scalar
    assert eye.get_decision("55201")["kbli_2020_ref"] == "55130"
    old = eye.get_decision("56102", vintage="2020")
    assert old["reason_code"] == "AMBIGUOUS_KBLI_TRANSITION"
    assert old["candidates"] == ["56101", "56400"]


def test_explicit_vintage_never_falls_back_to_another_edition(eye: KBLIEye) -> None:
    assert eye.get_decision("80100", vintage="2025")["reason_code"] == "CODE_NOT_FOUND"
    assert eye.get_decision("56102", vintage="2017")["reason_code"] == "UNSUPPORTED_VINTAGE"
    assert eye.get_decision("00000", vintage="2020")["reason_code"] == "CODE_NOT_FOUND"


def test_historical_lookup_distinguishes_missing_source_from_missing_code(
    tmp_path: Path,
) -> None:
    path = tmp_path / "legacy.json"
    path.write_text(
        json.dumps([{"kode_kbli_2025": "55201", "judul": "Synthetic", "kbli_2020_source": "80100"}])
    )
    instance = KBLIEye(db_path=str(path))

    # Legacy records still support exact current lookup but cannot certify a 2020 answer.
    current = instance.get_decision("55201")
    assert current["kbli_2025"] == "55201" and current["kbli_2020_ref"] is None
    assert instance.get_decision("00000", vintage="2025")["reason_code"] == "CODE_NOT_FOUND"
    for query in ("80100", "00000"):
        assert instance.get_decision(query)["reason_code"] == "CROSSWALK_UNAVAILABLE"
        assert (
            instance.get_decision(query, vintage="2020")["reason_code"] == "CROSSWALK_UNAVAILABLE"
        )


@pytest.mark.parametrize("damage", ["missing_row", "changed_parent", "wrong_stamp", "duplicate"])
def test_incomplete_or_tampered_relation_refuses_historical_lookup(
    eye: KBLIEye, tmp_path: Path, damage: str
) -> None:
    # Mutate only the serialized fixture. Every intact record retains the real source stamp.
    rows = [
        {
            "kode_kbli_2025": row["kode_kbli_2025"],
            "judul": row["judul"],
            "bps_2020_ancestors": dict(row["bps_2020_ancestors"]),
        }
        for row in eye.data
    ]
    if damage == "missing_row":
        rows.pop()
    elif damage == "changed_parent":
        rows[0]["bps_2020_ancestors"]["codes"] = ["99998"]
    elif damage == "wrong_stamp":
        rows[0]["bps_2020_ancestors"]["parser_run_digest"] = "0" * 64
    else:
        rows.append(rows[0])
    path = tmp_path / "damaged.json"
    path.write_text(json.dumps({"data": rows}))
    instance = KBLIEye(db_path=str(path))
    assert instance.get_decision("56109", vintage="2020")["reason_code"] == "CROSSWALK_UNAVAILABLE"
    assert instance.get_decision("56102")["kbli_2025"] == "56102"


# --------------------------------------------------------------------------
# POPULATION PINS — measured on the whole catalogue, not on samples
# --------------------------------------------------------------------------


def test_cap_never_contradicts_the_dataset(records: list[dict]) -> None:
    """Every numeric cap we serve equals the adjudicated figure on the record."""
    mismatches = [
        r["kode_kbli_2025"]
        for r in records
        if _located(r)
        and isinstance(r.get("pma_max_asing"), int)
        and not isinstance(r.get("pma_max_asing"), bool)
        and KBLIEye._foreign_cap(r)[0] != r["pma_max_asing"]
    ]
    assert mismatches == []


def test_cap_is_always_a_percentage_or_a_declared_gap(records: list[dict]) -> None:
    for r in records:
        cap, _basis, _verified = KBLIEye._foreign_cap(r)
        assert cap is None or 0 <= cap <= 100, f"{r['kode_kbli_2025']} -> {cap!r}"


def test_every_unlocated_record_withholds_cap_and_condition(records: list[dict]) -> None:
    """All 1,428 declared gaps fail closed, not just a hand-picked sample."""
    unlocated = [r for r in records if not _located(r)]
    # SAETTA-20260915 W-H PR-3a: 55201/55203/79903 moved declared_gap→located (Perpres 49/2021 Lampiran II allocation), 1505→1502.
    # W-H PR-3b: 8 more codes (47241 47242 47244 47245 47246 47249 47712
    # 47722) moved declared_gap→located under Perpres 49/2021 Lampiran II
    # entry 46 (Koperasi/UMKM reservation), 1502→1494.
    # 2026-09-18 naso lot: 6 coextensive codes (10307 10308 16291 16293 32201
    # 55106) moved declared_gap→located under Lampiran II, 1494→1488.
    # 2026-09-18 naso PR-2: 13133 closed by the union of Lampiran II item 11 +
    # Lampiran III entry #2, 1488→1487.
    # 2026-09-18 naso PR-3: 59 statutory closures (TERTUTUP/0 unchanged)
    # relabelled declared_gap→located, 1487→1428.
    # 2026-09-18 naso PR-4 (residual lot 1): 329 codes the Perpres partition
    # leaves RESIDUAL — no Lampiran I/II/III row, no body article, no Pasal
    # 11(2) carve-out — relabelled declared_gap→located under Pasal 3(1)(d) +
    # 3(2), TERBUKA/100 unchanged. The rule reaches 507; 178 are withheld (61
    # finance/banking under Pasal 11(2), 67 in sectors whose own statute this
    # lane never read, 29 with an adjudicated 4-digit sibling, 19 body-stated
    # categories, 2 whose 2025 judul IS the activity a Lampiran III row caps
    # under a different number).
    # 1428→1099 unlocated.
    # 2026-09-21 naso PR-5 (residual lot 2): 260 codes the Perpres partition
    # leaves RESIDUAL and whose Bali overlay reads ATTENZIONE_FASCIA_BALI —
    # identical rule to lot 1, Bali axis only — relabelled declared_gap→located
    # under the same Pasal 3(1)(d) + 3(2) basis. 1099→839 unlocated.
    # 2026-09-23 (#7136 OSS refresh ADOPT carry): 93113/93193 reached by lot
    # 1/lot 2's own rule (real OSS RBA 2025 per_skala rows, nothing
    # withholding them) but not yet listed — carried into both lot specs and
    # relabelled declared_gap→located the same way, 839→837 unlocated.
    # 2027-01-02 (agy-pro Top-100 primary-source pass): 14 codes promoted
    # declared_gap->located (46333 body Pasal 6(3a)a, 4 Lampiran I priority,
    # 9 clean residual-besar-observed). 837->823 unlocated.
    assert len(unlocated) == 823
    for record in unlocated:
        cap, basis, verified = KBLIEye._foreign_cap(record)
        assert (cap, basis, verified) == (None, None, False)
        assert KBLIEye._umkm_reserved(record) is None


def test_umkm_reserved_is_tri_state_and_provenance_gated(records: list[dict]) -> None:
    """Only the 131 located tuples may emit either a positive or negative claim."""
    # W-H PR-3b: 8 more codes (47241 47242 47244 47245 47246 47249 47712
    # 47722) are all located and UMKM-reserved (Perpres 49/2021 Lampiran II
    # entry 46), 57→65 located / 18→26 True / 1538→1530 None.
    # 2026-09-18 naso lot: +6 located, all UMKM-reserved, 65→71 / 26→32 / 1530→1524.
    # 2026-09-18 naso PR-2: 13133 (union Lampiran II + III, kondisi names the
    # Koperasi/UMKM allocation), 71→72 / 32→33 / 1524→1523.
    verdicts = [KBLIEye._umkm_reserved(r) for r in records]
    # W-H PR-3a: the 3 Lampiran II allocations are named by pma_official_basis, 15→18 / 1541→1538.
    # 2026-09-18 naso PR-4 (residual lot 1): 329 codes the Perpres partition
    # leaves RESIDUAL — no Lampiran I/II/III row, no body article, no Pasal
    # 11(2) carve-out — relabelled declared_gap→located under Pasal 3(1)(d) +
    # 3(2), TERBUKA/100 unchanged. The rule reaches 507; 178 are withheld (61
    # finance/banking under Pasal 11(2), 67 in sectors whose own statute this
    # lane never read, 29 with an adjudicated 4-digit sibling, 19 body-stated
    # categories, 2 whose 2025 judul IS the activity a Lampiran III row caps
    # under a different number).
    # Each of the 329 is located + TERBUKA and named by no Lampiran II row, so
    # the tri-state moves from "unknown" to an explicit NOT-reserved verdict —
    # which is exactly what the residual basis asserts: 3→332 False / 1523→1194
    # None. True stays 33: no new record is UMKM-reserved.
    # 2026-09-21 naso PR-5 (residual lot 2): same reasoning, 260 more codes
    # (the ATTENZIONE_FASCIA_BALI band) located + TERBUKA + named by no
    # Lampiran II row: 332→592 False / 1194→934 None. True stays 33.
    # 2026-09-23 (#7136 OSS refresh ADOPT carry): 93113/93193 carried into
    # lot 1/lot 2 the same way — located + TERBUKA + named by no Lampiran II
    # row, so both move from "unknown" to explicit NOT-reserved: 592→594
    # False / 934→932 None. True stays 33.
    # 2027-01-02 (agy-pro Top-100 primary-source pass): 14 codes promoted
    # (13 TERBUKA + 1 TERBATAS 46333), none UMKM-reserved: 594->607 False /
    # 932->919 None. True stays 33.
    assert verdicts.count(True) == 33
    assert verdicts.count(False) == 607
    assert verdicts.count(None) == 919
    named = {r["kode_kbli_2025"] for r in records if KBLIEye._umkm_reserved(r) is True}
    terbuka = {
        r["kode_kbli_2025"] for r in records if _located(r) and r.get("pma_status") == "TERBUKA"
    }
    assert verdicts.count(False) == len(terbuka - named)


def test_every_umkm_true_is_named_by_the_data(records: list[dict]) -> None:
    """No record may be flagged 'reserved' without the data saying so."""
    for r in records:
        if KBLIEye._umkm_reserved(r) is True:
            named = (r.get("pma_kondisi") or "").strip() in KBLIEye.UMKM_RESERVED_KONDISI
            allocated = KBLIEye.UMKM_ALLOCATION_MARKER in (r.get("pma_official_basis") or "")
            assert named or allocated, f"{r['kode_kbli_2025']} flagged with no basis"


def test_only_located_zero_caps_enter_the_rejected_bucket(records: list[dict]) -> None:
    """A raw 0% working value is not rejection evidence without provenance."""
    # 57 -> 65 located / 22 -> 30 rejected: W-H PR-3b's 8 codes (47241 47242
    # 47244 47245 47246 47249 47712 47722) are located with a cap of 0
    # (Perpres 49/2021 Lampiran II entry 46).
    located = {r["kode_kbli_2025"] for r in records if _located(r)}
    new_rejected = {r["kode_kbli_2025"] for r in records if KBLIEye._foreign_cap(r)[0] == 0}
    # W-H PR-3a: +3 located 0% tuples (55201/55203/79903), 54→57 / 19→22.
    # 2026-09-18 naso lot: +6 located 0% tuples, 65→71 / 30→36.
    # 2026-09-18 naso PR-2: 13133 located 0% (union), 71→72 / 36→37.
    # 2026-09-18 naso PR-3: 59 TERTUTUP/0 statutory closures located, 72→131 / 37→96.
    # 2026-09-18 naso PR-4 (residual lot 1): 329 codes the Perpres partition
    # leaves RESIDUAL — no Lampiran I/II/III row, no body article, no Pasal
    # 11(2) carve-out — relabelled declared_gap→located under Pasal 3(1)(d) +
    # 3(2), TERBUKA/100 unchanged. The rule reaches 507; 178 are withheld (61
    # finance/banking under Pasal 11(2), 67 in sectors whose own statute this
    # lane never read, 29 with an adjudicated 4-digit sibling, 19 body-stated
    # categories, 2 whose 2025 judul IS the activity a Lampiran III row caps
    # under a different number).
    # The 329 are all 100%, so the rejected (cap == 0) bucket is untouched:
    # 131→460 located / 96 rejected unchanged.
    # 2026-09-21 naso PR-5 (residual lot 2): 260 more codes located, all
    # 100% (rule pin requires pma_max_asing == 100), so the rejected bucket
    # is untouched again: 460→720 located / 96 rejected unchanged.
    # 2026-09-23 (#7136 OSS refresh ADOPT carry): 93113/93193 carried into
    # lot 1/lot 2, both 100% (same rule pin), so rejected is untouched again:
    # 720→722 located / 96 rejected unchanged.
    # 2027-01-02 (agy-pro Top-100 primary-source pass): 14 codes promoted
    # (none 0% cap): 722->736 located / 96 rejected unchanged.
    assert len(located) == 736
    assert len(new_rejected) == 96
    assert new_rejected <= located


def test_missing_cap_and_declared_gap_do_not_fall_back_to_status(records: list[dict]) -> None:
    """01122 has neither a cap nor a located tuple: no 100% inference."""
    no_cap = [r for r in records if "pma_max_asing" not in r]
    assert len(no_cap) == 1
    cap, basis, verified = KBLIEye._foreign_cap(no_cap[0])
    assert cap is None
    assert verified is False
    assert basis is None


# --------------------------------------------------------------------------
# TYPE TRAPS
# --------------------------------------------------------------------------


def test_boolean_cap_is_not_read_as_a_percentage() -> None:
    """`bool` subclasses `int` in Python: True must not become 1%."""
    cap, _basis, _verified = KBLIEye._foreign_cap(
        {
            "pma_max_asing": True,
            "pma_status": "TERBUKA",
            "pma_verification_status": "located",
            "pma_official_basis": "fixture",
            "pma_source_vintage": "2021-05-25",
        }
    )
    assert cap is None, "a boolean must not become 1% or a status-derived 100%"


def test_numeric_string_cap_is_rejected_without_status_fallback() -> None:
    cap, _basis, _verified = KBLIEye._foreign_cap(
        {
            "pma_max_asing": " 67 ",
            "pma_status": "TERBATAS",
            "pma_verification_status": "located",
            "pma_official_basis": "fixture",
            "pma_source_vintage": "2021-05-25",
        }
    )
    assert cap is None


def test_missing_located_cap_is_not_synthesized_from_status() -> None:
    cap, basis, verified = KBLIEye._foreign_cap(
        {
            "pma_status": "TERBUKA",
            "pma_max_asing": None,
            "pma_verification_status": "located",
            "pma_official_basis": "fixture",
            "pma_source_vintage": "2021-05-25",
            "pma_cap_verified": True,
        }
    )
    assert (cap, basis, verified) == (None, None, False)


def test_unloaded_database_reports_itself(tmp_path: Path) -> None:
    """The silent-death path: absent dataset must still answer honestly."""
    instance = KBLIEye(db_path=str(tmp_path / "nope.json"))
    assert instance.data == []
    assert instance.get_decision("62011")["reason_code"] == "DATABASE_NOT_LOADED"


def test_default_loader_uses_tracked_canonical_without_a_relative_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    instance = KBLIEye()
    assert instance.db_path.samefile(DATASET)
    assert instance.get_decision("80100", vintage="2020")["kbli_2025"] == "80110"


def test_runtime_relative_dataset_retains_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    deployed = tmp_path / "source_documents" / DATASET.name
    deployed.parent.mkdir()
    deployed.write_text(json.dumps([{"kode_kbli_2025": "90001", "judul": "Runtime fixture"}]))
    instance = KBLIEye()
    assert instance.db_path.samefile(deployed)
    assert instance.get_decision("90001")["title"] == "Runtime fixture"
    assert instance.get_decision("80100", vintage="2020")["reason_code"] == "CROSSWALK_UNAVAILABLE"


@pytest.mark.parametrize("content", ["{", json.dumps({"data": {}})])
def test_invalid_explicit_dataset_remains_unloaded(tmp_path: Path, content: str) -> None:
    path = tmp_path / "explicit.json"
    path.write_text(content)
    instance = KBLIEye(db_path=str(path))
    assert instance.get_decision("56102") == {
        "state": "ERROR",
        "reason_code": "DATABASE_NOT_LOADED",
    }


@pytest.mark.parametrize("reverse", [False, True])
def test_duplicate_current_code_refuses_only_that_exact_identity(
    tmp_path: Path, reverse: bool
) -> None:
    records = [
        {"kode_kbli_2025": "55106", "judul": "First conflicting record"},
        {"kode_kbli_2025": "55106", "judul": "Second conflicting record"},
        {"kode_kbli_2025": "55201", "judul": "Unique current record"},
    ]
    path = tmp_path / "duplicate.json"
    path.write_text(json.dumps(list(reversed(records)) if reverse else records))
    service = KBLIEye(str(path))
    for vintage in ("2025", None):
        assert service.get_decision("55106", vintage=vintage) == {
            "state": "ERROR",
            "reason_code": "DUPLICATE_CURRENT_CODE",
            "input_code": "55106",
            "vintage": "2025",
            "inferred": vintage is None,
        }
        assert service.get_decision("55201", vintage=vintage)["kbli_2025"] == "55201"
    assert service.get_decision("55106", vintage="2020")["reason_code"] == "CROSSWALK_UNAVAILABLE"


# --------------------------------------------------------------------------
# BALI L4 GUARD — closed/scope-dependent Bali postures must never return APPROVED
# --------------------------------------------------------------------------


def _locate_clone(record: dict) -> dict:
    return {
        **record,
        "pma_status": "TERBUKA",
        "pma_max_asing": 100,
        "pma_verification_status": "located",
        "pma_official_basis": "Synthetic located basis for Bali L4 guard test",
        "pma_source_vintage": "2021-05-25",
        "pma_cap_verified": True,
    }


def test_bali_l4_blocked_codes_warn_when_located(records: list[dict]) -> None:
    """GUILT: CHIUSO_BALI records promoted to located must never return APPROVED in Bali."""
    by_code = {r["kode_kbli_2025"]: r for r in records}
    targets = ("55901", "56303", "56400", "93116")
    service = KBLIEye(db_path=str(DATASET))
    service.data = [_locate_clone(by_code[c]) for c in targets]

    for code in targets:
        for loc in ("Bali", "bali", " Bali "):
            out = service.get_decision(code, is_pma=True, location=loc)
            assert out["audit"]["state"] == "WARNING", f"{code} ({loc}) must warn"
            assert out["audit"]["reason_code"] == "BALI_L4_PMA_BLOCKED"


def test_bali_l4_scope_and_non_classifiable_warn_when_located(records: list[dict]) -> None:
    """GUILT: BLOCCATO_DIPENDE_SCOPE and NON_CLASSIFICABILE must warn for Bali PT PMA."""
    by_code = {r["kode_kbli_2025"]: r for r in records}
    scope_codes = ("46100", "47901", "93114")
    non_class = next(
        r
        for r in records
        if (r.get("l4_bali") or {}).get("status") == "NON_CLASSIFICABILE"
        and r["kode_kbli_2025"] not in KBLIEye.BALI_GOV_LETTER_CODES
        and r["kode_kbli_2025"] not in KBLIEye.BALI_MORATORIUM_RETAIL
    )
    service = KBLIEye(db_path=str(DATASET))
    service.data = [_locate_clone(by_code[c]) for c in scope_codes] + [_locate_clone(non_class)]

    for code in (*scope_codes, non_class["kode_kbli_2025"]):
        out = service.get_decision(code, is_pma=True, location="Bali")
        assert out["audit"]["state"] == "WARNING", f"{code} must warn"
        assert out["audit"]["reason_code"] == "BALI_L4_SCOPE_REVIEW"


def test_no_bali_blocked_or_scope_record_is_ever_approved_for_bali_pma(
    eye: KBLIEye, records: list[dict]
) -> None:
    """Full-dataset invariant (live canonical AND synthetic all-located sweep)."""
    guarded_statuses = {"BLOCCATO_DIPENDE_SCOPE", "NON_CLASSIFICABILE"}
    synthetic = KBLIEye(db_path=str(DATASET))
    synthetic.data = [_locate_clone(r) for r in records]

    checked = 0
    for r in records:
        code = r["kode_kbli_2025"]
        l4 = r.get("l4_bali") if isinstance(r.get("l4_bali"), dict) else {}
        if not (l4.get("blocked") is True or l4.get("status") in guarded_statuses):
            continue
        checked += 1
        assert eye.get_decision(code, is_pma=True, location="Bali")["audit"]["state"] != "APPROVED"
        assert (
            synthetic.get_decision(code, is_pma=True, location="Bali")["audit"]["state"]
            != "APPROVED"
        )
    assert checked > 0


def test_bali_l4_guard_innocence_twins(eye: KBLIEye, records: list[dict]) -> None:
    """INNOCENCE: guard stays scoped to located Bali PT PMA and leaves safe paths alone."""
    by_code = {r["kode_kbli_2025"]: r for r in records}
    chiuso = by_code["56303"]

    # 56303 is now located + CHIUSO_BALI in canonical v3: guarded directly.
    blocked_live = eye.get_decision("56303", is_pma=True, location="Bali")
    assert blocked_live["audit"]["state"] == "WARNING"
    assert blocked_live["audit"]["reason_code"] == "BALI_L4_PMA_BLOCKED"

    # Unlocated declared_gap stays PMA_NOT_VERIFIED (disclosure gate stays first).
    unlocated = eye.get_decision("70209", is_pma=True, location="Bali")
    assert unlocated["audit"]["state"] == "WARNING"
    assert unlocated["audit"]["reason_code"] == "PMA_NOT_VERIFIED"

    service = KBLIEye(db_path=str(DATASET))
    clear_ok = next(
        r
        for r in records
        if _located(r)
        and r.get("pma_status") == "TERBUKA"
        and (r.get("l4_bali") or {}).get("status") == "OK_or_HIGHER_RISK"
        and r["kode_kbli_2025"] not in KBLIEye.BALI_GOV_LETTER_CODES
        and r["kode_kbli_2025"] not in KBLIEye.BALI_MORATORIUM_RETAIL
    )
    clear_attn = next(
        r
        for r in records
        if _located(r)
        and r.get("pma_status") == "TERBUKA"
        and (r.get("l4_bali") or {}).get("status") == "ATTENZIONE_FASCIA_BALI"
        and r["kode_kbli_2025"] not in KBLIEye.BALI_GOV_LETTER_CODES
        and r["kode_kbli_2025"] not in KBLIEye.BALI_MORATORIUM_RETAIL
    )
    service.data = [_locate_clone(chiuso), clear_ok, clear_attn]

    # Outside Bali: closure does not leak to Jakarta.
    jk = service.get_decision("56303", is_pma=True, location="Jakarta")
    assert jk["audit"]["state"] == "APPROVED"
    assert jk["audit"]["reason_code"] == "STANDARD_COMPLIANCE"

    # Domestic PMDN in Bali (outside moratorium retail): unaffected by PT PMA closure.
    pmdn = service.get_decision("56303", is_pma=False, location="Bali")
    assert pmdn["audit"]["state"] == "APPROVED"
    assert pmdn["audit"]["reason_code"] == "STANDARD_COMPLIANCE"

    # Located TERBUKA with clear / attention-only Bali status stays APPROVED.
    for safe in (clear_ok, clear_attn):
        out = service.get_decision(safe["kode_kbli_2025"], is_pma=True, location="Bali")
        assert out["audit"]["state"] == "APPROVED"
        assert out["audit"]["reason_code"] == "STANDARD_COMPLIANCE"

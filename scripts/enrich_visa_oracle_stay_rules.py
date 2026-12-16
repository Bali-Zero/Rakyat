"""Enrich visa_oracle Qdrant collection with NB-2-validated stay/extension rules.

For each target visa code (C1, C2, C6, C7, C7A, C7B, C7C), fetch the existing
point, append a "Stay Permit & Extensions" section with verified durations,
re-embed the DENSE vector only (text-embedding-3-small) and upsert with the SAME
id. Every other vector of the point (e.g. the sparse one) is carried over
unchanged and is NOT re-embedded: this script has no BM25 code. Payload keys it
does not own are preserved; a code with no point in the collection is an error
(counted as failed, non-zero exit), never a silent skip.

Source of truth: NB-2 query 2026-04-16 (Permenkumham 22/2023 Pasal 81(5) +
Permenkumham 11/2024 Pasal 95(3)).

Run from repo root:
    cd apps/backend-rag && source .venv/bin/activate
    PYTHONPATH=. python ../../scripts/enrich_visa_oracle_stay_rules.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import sys
from dataclasses import dataclass
from typing import Any

import httpx

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("enrich_visa_oracle")


def _keys_module() -> Any:
    """The shared loader of the keys (scripts/visa_oracle_keys.py), taken by path: scripts/ is no package."""
    name = "_visa_oracle_keys"
    if name not in sys.modules:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "visa_oracle_keys.py")
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return sys.modules[name]


# --- Config ---
QDRANT_URL = os.environ.get(
    "QDRANT_URL",
    "https://5575d2b7-d895-4697-86e5-5c7ceae3ca74.us-east4-0.gcp.cloud.qdrant.io:6333",
)
# name -> Secret, filled by main(): importing this module (fix_visa_oracle_stay_points.py does, for RULES) reads no key
KEYS: dict[str, Any] = {}
COLLECTION = "visa_oracle"
EMBEDDING_MODEL = "text-embedding-3-small"  # 1536 dims, FROZEN per CLAUDE.md


@dataclass
class StayRule:
    code: str
    visa_family: str  # "visit_single" | "visit_multi" | "kitas" | "visa_free" | "voa"
    initial_days: int | None
    extension_days: int | None  # None = the source does not state it (UNKNOWN, never 0)
    max_extensions: int | str  # int, "0 (non-extendable...)" or descriptive string (count unknown)
    max_total_days: int | None  # None = no fixed total or not stated (UNKNOWN, never 0)
    legal_basis: str
    # Multi-entry visas: visa validity window (e.g. "1, 2, or 5 years")
    visa_validity: str | None = None
    # KITAS/KITAP path. None = the source does not state it (no claim is made).
    kitap_eligible: bool | None = False
    kitap_years_required: int | None = None
    # Exact KITAP conversion line; when set it replaces the generated one.
    kitap_note: str | None = None
    # Optional extras
    bali_warning: str | None = None
    notes: str | None = None
    # Free-text initial-stay wording for products with several tiers (E28B-F: 5 or 10 years)
    initial_stay_text: str | None = None
    # Stay length tiers in days (E28B-F: 5 years = 1825, 10 years = 3650)
    tier_days: list[int] | None = None
    # Overrides the NB-2 provenance stamp (E28 rows are validated against the official page)
    validated_by: str | None = None
    # Words that follow the total in the "Max total stay" line when the total holds only for a first stay under 5 years
    max_total_condition: str | None = None
    # The immigration guarantee (Jaminan Keimigrasian): its amount is read only here, beside what confirms or disputes it
    guarantee: str | None = None


# --- General rule shortcut (Permen 11/2024 Pasal 95(3) — 60+60×2=180) ---
def _c_standard(code: str, notes: str | None = None) -> StayRule:
    return StayRule(
        code=code,
        visa_family="visit_single",
        initial_days=60,
        extension_days=60,
        max_extensions=2,
        max_total_days=180,
        legal_basis="Permenkumham 22/2023 Pasal 81(5); Permenkumham 11/2024 Pasal 95(3)",
        notes=notes,
    )


def _d_standard(code: str, notes: str | None = None) -> StayRule:
    """D-series standard: 60d per entry, NON-extendable (unless noted)."""
    return StayRule(
        code=code,
        visa_family="visit_multi",
        visa_validity="1 or 2 years (multi-entry)",
        initial_days=60,
        extension_days=0,
        max_extensions="0 (non-extendable per entry)",
        max_total_days=60,
        legal_basis="Permenkumham 11/2024 Pasal 16(1)",
        notes=notes or "Multi-entry visa: unlimited entries within validity window, but each stay is non-extendable.",
    )


# E28 wording shared by the entries below (official Imigrasi pages, fetched 2026-10-15).
_E28_LEGAL_BASIS = (
    "Permenkumham 22/2023 and 11/2024; Kepmen Imipas M.IP-08.GR.01.01/2025 "
    "(official Imigrasi page, fetched 2026-10-15)"
)
_E28_VALIDATED_BY = "Imigrasi official page 2026-10-15"
# Every E28 page: "Masa berlaku visa adalah 90 hari sejak diterbitkan" (the ENTRY window, not the stay).
_E28_ENTRY_WINDOW = "90 days from issuance"
_E28_A_EXTENSIONS = "extendable (filed online by the sponsor); length not stated"
_E28_GOLDEN_EXTENSIONS = "extendable ('Dapat diperpanjang'); length not stated"
_E28_TIERED_STAY = "5 years or 10 years from Tanda Masuk (date of entry), depending on the tier"

# Family reunification and repatriation KITAS: Permenkumham 22/2023 Pasal 179(2) lets the
# KITAP be asked as soon as the KITAS is given, so these rows wait no 3 years.
_KITAP_NO_WAIT = "no 3-year wait: the request can be made as soon as the KITAS is given (Permenkumham 22/2023 Pasal 179(2))"
# Permenkumham 11/2024 Pasal 120(6): numbers 2, 5, 8 and 9 of Pasal 120(1)(d) cannot convert
# when the permit they join is itself a family reunification one. The law names a relative
# with KITAS or KITAP; the official page (line 148 and the family cases) names only KITAP, and it
# never names brothers or sisters: for E31J the right comes from the law alone (number 9).
# Pasal 33(7) puts the same bar on the visa itself, for the same four cases.
_KITAP_BAR = "; not possible if the relative joined holds a family reunification permit, and in that case the visa itself cannot be asked either (Permenkumham 11/2024 Pasal 120(6) and 33(7))"
_KITAP_FAMILY_BAR = _KITAP_BAR + "; the law names a relative with KITAS or KITAP, the official KITAP page a relative with KITAP: confirm with the immigration office"
_KITAP_SIBLING_BAR = _KITAP_BAR + "; the law names brothers and sisters (Pasal 120(1)(d) number 9), the official KITAP page does not: confirm with the immigration office"
# Permenkumham 22/2023 Pasal 178 (official KITAP page, "Pemenuhan Komitmen"): a KITAS given on a commitment
# cannot convert before the commitment is fulfilled. The pages of E32A, E32B and E32D ask one within 90 days;
# for E31B, E31E, E31H and E31J the relative's immigration guarantee can stand in for a sponsor
# (Pasal 44, 47, 50 and 50A (1)(b)), and Pasal 196(5)(a) checks the commitments of family reunification.
# E32A, E32B, E32D: the page asks less than Permenkumham 22/2023, whose Pasal 54, 53 and 55, 52 let the Director General
# change the amount; that act was not found. Ruled 2026-12-16: both sources, and nobody moves money before a check.
_GUARANTEE = (
    "at least {page}, official page read 2026-12-16. Permenkumham 22/2023 {pasal} set {law}; the act that changed it was "
    "not found. Confirm the amount with us before moving money"
)
# These three visas always carry a guarantee, so the condition of Pasal 178 needs no "if".
_KITAP_GUARANTEE = "; the guarantee must be fulfilled first (Pasal 178)"
_KITAP_COMMITMENT = "; if the KITAS was given on a commitment (investment or immigration guarantee), that commitment must be fulfilled first (Pasal 178)"

# Family and one or two year repatriation stays. The official pages say the stay "dapat diperpanjang" and give no
# number; Permenkumham 22/2023 Pasal 113(1), not changed by 11/2024: a first stay under 5 years is extended each
# time for no longer than the first stay, and the KITAS lasts 6 years in all.
_EXT_FIRST_STAY_UNDER_5Y = "can be extended, each time for no longer than the first stay; a first stay under 5 years gives 6 years in all; the official page gives no number of extensions"
_TOTAL_FIRST_STAY_UNDER_5Y = 2190
_BASIS_113_1 = "; Permenkumham 22/2023 Pasal 113(1)"
# Cards whose own notes name stays of 5 or 10 years (Pasal 105(8)): the 6 years are for a first stay under 5 years,
# the official KITAP page gives 10 years in all for a first stay of 5 years or more (KITAP page, ITAS lines).
_TOTAL_IF_UNDER_5Y = (
    "for a first stay under 5 years; 10 years in all for a first stay of 5 years or more "
    "(Permenkumham 22/2023 Pasal 113(1) and (2))"
)


def _e31_stay(code: str, letter: str = "", limit: str = "") -> str:
    """The stay of an E31 page: the client chooses 1 or 2 years. Pasal 105(8) lists longer stays for four codes."""
    text = f"1 or 2 years from arrival, as you choose (official page {code})"
    if limit:
        text += f"; the law also lists 5 and 10 years (Permenkumham 11/2024 Pasal 105(8)({letter})); never longer than {limit}"
    return text


# NB-2 validated 2026-04-16. All 86 visa codes.
RULES: dict[str, StayRule] = {
    # ========================================================================
    # A-series: Visa-Free (Bebas Visa)
    # ========================================================================
    "A1": StayRule(
        code="A1", visa_family="visa_free",
        initial_days=30, extension_days=0, max_extensions="0 (non-extendable)",
        max_total_days=30,
        legal_basis="Permenkumham 22/2023 Pasal 84",
        notes="Visa-free tourism for eligible nationalities (list set by Menteri). Post-pandemic list reduced in favor of paid VoA (B1).",
    ),
    "A4": StayRule(
        code="A4", visa_family="visa_free",
        initial_days=30, extension_days=0, max_extensions="0 (non-extendable)",
        max_total_days=30,
        legal_basis="Permenkumham 22/2023 Pasal 84",
        notes="Visa-free government duty. Requires official assignment documentation.",
    ),
    "A36": StayRule(
        code="A36", visa_family="visa_free",
        initial_days=60, extension_days=0, max_extensions="0 (non-extendable)",
        max_total_days=60,
        legal_basis="Permenkumham 11/2024 Pasal 85(1)",
        notes="Visa-free for pilots/crew ON DUTY on transport vehicles. Must be in Crew List or General Declaration. NOTE: previous DB records showed 30 days — CORRECTED to 60 days per Permen 11/2024.",
    ),
    "A37": StayRule(
        code="A37", visa_family="visa_free",
        initial_days=60, extension_days=0, max_extensions="0 (non-extendable)",
        max_total_days=60,
        legal_basis="Permenkumham 11/2024 Pasal 85(2)",
        notes="Visa-free for sea crew/experts on vessels in Indonesian waters (archipelagic, territorial, EEZ). NOTE: previous DB records showed 30 days — CORRECTED to 60 days.",
    ),
    # ========================================================================
    # B-series & F-series: Visa on Arrival (VoA)
    # ========================================================================
    "B1": StayRule(
        code="B1", visa_family="voa",
        initial_days=30, extension_days=30, max_extensions=1,
        max_total_days=60,
        legal_basis="Permenkumham 11/2024 Pasal 95(7)",
        notes="Standard VoA tourism for ~170 eligible nationalities. Available as eVoA (online) or at airport. NOT convertible to KITAS (Pasal 163(2)) — exit required for KITAS.",
    ),
    "B4": StayRule(
        code="B4", visa_family="voa",
        initial_days=30, extension_days=30, max_extensions=1,
        max_total_days=60,
        legal_basis="Permenkumham 11/2024 Pasal 95(7)",
        notes="VoA for government assignment officials. NOT convertible to KITAS.",
    ),
    "F1": StayRule(
        code="F1", visa_family="voa",
        initial_days=7, extension_days=0, max_extensions="0 (non-extendable)",
        max_total_days=7,
        legal_basis="Permenkumham 11/2024 Pasal 82(2)",
        notes="VoA for Riau Islands ONLY (Batam, Bintan, Karimun seaports). NOT available at Bali Ngurah Rai airport. Used for border runs from Singapore/Malaysia.",
    ),
    "F4": StayRule(
        code="F4", visa_family="voa",
        initial_days=7, extension_days=0, max_extensions="0 (non-extendable)",
        max_total_days=7,
        legal_basis="Permenkumham 11/2024 Pasal 82(2)",
        notes="VoA government duty Riau Islands ONLY (Batam/Bintan/Karimun). NOT Bali.",
    ),
    # ========================================================================
    # C-series: Visit Visa single-entry (already enriched C1/C2/C6/C7/C7A/C7B/C7C)
    # ========================================================================
    "C1": StayRule(
        code="C1", visa_family="visit_single",
        initial_days=60, extension_days=60, max_extensions=2, max_total_days=180,
        legal_basis="Permenkumham 22/2023 Pasal 81(5); Permenkumham 11/2024 Pasal 95(3)",
        bali_warning=(
            "Kanim Denpasar + Ngurah Rai (Circolare 31 March 2026): if the foreigner is "
            "a shareholder, director or commissioner of an Indonesian PT PMA, C1 extension "
            "applications are LOCALLY REJECTED. Effective max stay in Bali for PMA "
            "shareholders/directors = 60 days, no extension. Must do alih status to E28A or exit."
        ),
    ),
    "C2": _c_standard("C2", "Business visits, meetings, negotiations. Cannot generate income from Indonesia."),
    "C3": _c_standard("C3", "Medical care/treatment."),
    "C4": StayRule(
        code="C4", visa_family="visit_single",
        initial_days=60, extension_days=60, max_extensions="up to 12 months total",
        max_total_days=365,
        legal_basis="Permenkumham 11/2024 Pasal 95(5)",
        notes="Government duty — EXCEPTION: total max extended to 12 MONTHS (not 180 days like standard).",
    ),
    "C5": _c_standard("C5", "Media and press activities."),
    "C6": _c_standard("C6", "Social activities (Kegiatan Sosial)."),
    "C7": _c_standard("C7", "Art and culture activities."),
    "C7A": StayRule(
        code="C7A", visa_family="visit_single",
        initial_days=30, extension_days=0, max_extensions="0 (non-extendable)",
        max_total_days=30,
        legal_basis="Permenkumham 22/2023 (music performance visa)",
        notes="Music performance. Strict 30 days, NON-EXTENDABLE. Compensation allowed with sponsor.",
    ),
    "C7B": StayRule(
        code="C7B", visa_family="visit_single",
        initial_days=30, extension_days=0, max_extensions="0 (non-extendable)",
        max_total_days=30,
        legal_basis="Permenkumham 22/2023 (music crew visa)",
        notes="Music performance crew (technicians, roadies). Strict 30 days, NON-EXTENDABLE.",
    ),
    "C7C": _c_standard("C7C", "Art performance (pertunjukan seni) — non-music."),
    "C8A": _c_standard("C8A", "Sports athlete. For tournaments and competitions on calendar."),
    "C8B": _c_standard("C8B", "Sports officials."),
    "C9": _c_standard("C9", "Study visit, short course, short training."),
    "C9A": _c_standard("C9A", "Short course (religious field)."),
    "C9B": _c_standard("C9B", "Short course (Bahasa Indonesia language)."),
    "C10": _c_standard("C10", "Business meeting."),
    "C10A": _c_standard("C10A", "Religious speaker (pemuka agama). Extendable contrary to common belief."),
    "C11": _c_standard("C11", "Business exhibition (pameran)."),
    "C11A": _c_standard("C11A", "Exhibition for Calling Visa country nationals. Requires Dirjen approval first."),
    "C12": StayRule(
        code="C12", visa_family="visit_single",
        initial_days=180, extension_days=180, max_extensions=1,
        max_total_days=360,
        legal_basis="Permenkumham 11/2024 Pasal 81(4) + Pasal 95(4)",
        notes="Pre-investment — EXCEPTION: 180 days per entry, extendable once for 180 more = 12 months total. Natural path to E28A KITAS after PT PMA setup. Cannot generate income or conduct business transactions.",
    ),
    "C13": _c_standard("C13", "Transport crew (single-entry variant)."),
    "C14": _c_standard("C14", "Film production activity."),
    "C15": _c_standard("C15", "Emergency work."),
    "C16": _c_standard("C16", "Trainer/instructor."),
    "C17": _c_standard("C17", "Business audit/inspection. NOTE: DB previously showed 'extendable to 180' which matches standard rule."),
    "C18": StayRule(
        code="C18", visa_family="visit_single",
        initial_days=90, extension_days=0, max_extensions="0 (non-extendable)",
        max_total_days=90,
        legal_basis="SE Ditjen Imigrasi IMI-453.GR.01.01 (27 May 2025), effective 14 June 2025 00:01 WIB; Permenkumham 11/2024 (rewrote Pasal 95, removed the 60+60=120 day derogation of Permen 22/2023 Pasal 95(7))",
        notes="Work trial (uji coba keahlian TKA). 90 days NON-EXTENDABLE per SE Ditjen Imigrasi IMI-453.GR.01.01 (27 May 2025, effective 14 June 2025). Visa validity (masa berlaku visa): 90 days from issuance. SAME-SPONSOR PROHIBITION: 'orang asing dilarang menggunakan Visa C18 dengan penjamin perusahaan yang sama lebih dari satu kali' — cannot use C18 twice with the same Indonesian sponsor company. GRANDFATHER: applications filed before 14 June 2025 00:01 WIB retain the old 60-day extendable regime (120d max). Pre-step to E23 Working KITAS — can be converted onshore (dapat dikonversikan menjadi Izin Tinggal Terbatas dengan penjamin yang sama) with RPTKA approval from Kemnaker.",
    ),
    "C19": _c_standard("C19", "After-sales service."),
    "C20": _c_standard("C20", "Machinery installation and repair."),
    "C21": _c_standard("C21", "Judicial process."),
    "C22": StayRule(
        code="C22", visa_family="visit_single",
        initial_days=180, extension_days=180, max_extensions=1,
        max_total_days=360,
        legal_basis="Permenkumham 11/2024 Pasal 81(4) + Pasal 95(6)",
        notes="Internship (pemagangan) generic — EXCEPTION: 180 days initial, extendable once for 180 days = 12 months total. Sub-categories C22A/C22B follow standard 60+60+60=180 rule.",
    ),
    "C22A": _c_standard("C22A", "Academic internship (university exchange, research). Sub-category follows standard rule."),
    "C22B": _c_standard("C22B", "Industrial internship / skills development. Sub-category follows standard rule."),
    # ========================================================================
    # D-series: Multi-entry (Visa Kunjungan Beberapa Kali Perjalanan)
    # ========================================================================
    "D1": StayRule(
        code="D1", visa_family="visit_multi",
        visa_validity="1, 2, or 5 years (10 years possible if prior 5y visa used within last 3 years — Pasal 16(2))",
        initial_days=60, extension_days=60, max_extensions=2, max_total_days=180,
        legal_basis="Permenkumham 11/2024 Pasal 16(1) + Pasal 95(3)",
        notes="Multi-entry tourism. 10-year variant requires proof of prior 5-year D-visa use in last 3 years. Each stay extendable via standard rule.",
    ),
    "D2": StayRule(
        code="D2", visa_family="visit_multi",
        visa_validity="1, 2, or 5 years",
        initial_days=60, extension_days=60, max_extensions=2, max_total_days=180,
        legal_basis="Permenkumham 11/2024 Pasal 16(1) + Pasal 95(3)",
        notes="Multi-entry business. Each stay extendable.",
    ),
    "D3": _d_standard("D3", "Multi-entry medical treatment. Each stay NON-extendable per entry."),
    "D7": _d_standard("D7", "Multi-entry art/culture. Each stay NON-extendable."),
    "D7A": _d_standard("D7A", "Multi-entry music performance. Each stay NON-extendable (but 60d per entry vs C7A 30d)."),
    "D7B": _d_standard("D7B", "Multi-entry music crew. Each stay NON-extendable."),
    "D8A": _d_standard("D8A", "Multi-entry athletes."),
    "D8B": _d_standard("D8B", "Multi-entry sports officials."),
    "D12": StayRule(
        code="D12", visa_family="visit_multi",
        visa_validity="1 or 2 years",
        initial_days=180, extension_days=180, max_extensions=1, max_total_days=360,
        legal_basis="Permenkumham 11/2024 Pasal 81(4) + Pasal 95(4)",
        notes="Multi-entry pre-investment — SPECIAL: 180 days per entry, extendable once onshore to 360d total (12 months continuous). Longer per-entry stay than D1/D2.",
    ),
    "D14": _d_standard("D14", "Multi-entry film production."),
    "D17": _d_standard("D17", "Multi-entry audit/inspection."),
    # ========================================================================
    # E-series: KITAS / ITAS (long-stay)
    # ========================================================================
    # E28 — Investor. Wording below is limited to what the official Imigrasi pages
    # (imigrasi.go.id/wna/daftar-visa-indonesia/E28x, fetched 2026-10-15, saved under
    # research/visa/2026-10-15-e28-pages/) say. Anything the page does not state is
    # left neutral (extension length, KITAP path). There is no E28G entry: it is not a current visa.
    "E28A": StayRule(
        code="E28A", visa_family="kitas",
        visa_validity=_E28_ENTRY_WINDOW,
        initial_days=730, extension_days=None,
        max_extensions=_E28_A_EXTENSIONS,
        max_total_days=None,
        legal_basis=_E28_LEGAL_BASIS,
        kitap_eligible=None,
        validated_by=_E28_VALIDATED_BY,
        notes=(
            "Investor in an existing PT PMA; a sponsor is required. Special requirement (official page): "
            "the applicant's own shareholding of at least Rp10.000.000.000 in the sponsoring company "
            "registered with the Ministry of Investment/BKPM; with less, and holding a director or "
            "commissioner position, a work visa for that position applies instead. The extension is "
            "filed online by the sponsor; the page states no extension length."
        ),
    ),
    "E28B": StayRule(
        code="E28B", visa_family="kitas",
        visa_validity=_E28_ENTRY_WINDOW,
        initial_days=None, extension_days=None, tier_days=[1825, 3650],
        max_extensions=_E28_GOLDEN_EXTENSIONS,
        max_total_days=None,
        legal_basis=_E28_LEGAL_BASIS,
        kitap_eligible=None,
        validated_by=_E28_VALIDATED_BY,
        initial_stay_text=_E28_TIERED_STAY,
        notes=(
            "Golden Visa, company establishment (official title: Visa Investor Pendirian Perusahaan). "
            "No sponsor needed. Commitment to establish an Indonesian company with issued capital "
            "(shares) or investment value of at least USD 2,500,000 (5-year stay) or USD 5,000,000 "
            "(10-year stay), met within 90 days of the entry date; proof of shares in a foreign company "
            "(international-standard audited statements) and audited turnover."
        ),
    ),
    "E28C": StayRule(
        code="E28C", visa_family="kitas",
        visa_validity=_E28_ENTRY_WINDOW,
        initial_days=None, extension_days=None, tier_days=[1825, 3650],
        max_extensions=_E28_GOLDEN_EXTENSIONS,
        max_total_days=None,
        legal_basis=_E28_LEGAL_BASIS,
        kitap_eligible=None,
        validated_by=_E28_VALIDATED_BY,
        initial_stay_text=_E28_TIERED_STAY,
        notes=(
            "Golden Visa, capital market (official title: Visa Investor Pasar Modal); no company setup. "
            "No sponsor needed. Proof of Indonesian government bonds, listed-company shares or mutual "
            "funds of at least USD 350,000 (5-year stay); at least USD 700,000, or an apartment worth at "
            "least USD 1,000,000 (10-year stay)."
        ),
    ),
    "E28D": StayRule(
        code="E28D", visa_family="kitas",
        visa_validity=_E28_ENTRY_WINDOW,
        initial_days=None, extension_days=None, tier_days=[1825, 3650],
        max_extensions=_E28_GOLDEN_EXTENSIONS,
        max_total_days=None,
        legal_basis=_E28_LEGAL_BASIS,
        kitap_eligible=None,
        validated_by=_E28_VALIDATED_BY,
        initial_stay_text=_E28_TIERED_STAY,
        notes=(
            "Golden Visa for a director or commissioner of a company to be established in Indonesia that "
            "is a branch or subsidiary of a foreign company. No sponsor needed. Commitment that the "
            "foreign company invests at least USD 25,000,000 (5-year stay) or USD 50,000,000 (10-year "
            "stay), met within 90 days of the entry date."
        ),
    ),
    "E28F": StayRule(
        code="E28F", visa_family="kitas",
        visa_validity=_E28_ENTRY_WINDOW,
        initial_days=None, extension_days=None, tier_days=[1825, 3650],
        max_extensions=_E28_GOLDEN_EXTENSIONS,
        max_total_days=None,
        legal_basis=_E28_LEGAL_BASIS,
        kitap_eligible=None,
        validated_by=_E28_VALIDATED_BY,
        initial_stay_text=_E28_TIERED_STAY,
        notes=(
            "Golden Visa for a director or commissioner of a company to be established in Ibu Kota "
            "Nusantara (IKN) that is a branch or subsidiary of a foreign company. No sponsor needed. "
            "Commitment that the foreign company invests at least USD 5,000,000 (5-year stay) or "
            "USD 10,000,000 (10-year stay), met within 90 days of the entry date."
        ),
    ),
    # E29 — Research
    "E29": StayRule(
        code="E29", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=365,
        extension_days=None,
        max_extensions="can be extended; the official page gives no number of extensions",
        max_total_days=None,  # the official page gives no total
        legal_basis="Permenkumham 11/2024 Pasal 105",
        kitap_eligible=None,
        validated_by="official E29 page, read 2026-12-15",
        notes="Research visa (official page E29). Sponsor (penjamin) required: an institution linked to scientific research; permit of the Badan Riset dan Inovasi Nasional. The official page says this stay permit can be changed to another stay permit.",
    ),
    # E30 — Education
    "E30A": StayRule(
        code="E30A", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None,
        extension_days=None,
        tier_days=[365, 730],
        max_extensions="can be extended; the official page gives no number of extensions",
        initial_stay_text="1 or 2 years from arrival (official page E30A)",
        max_total_days=None,
        legal_basis="Permenkumham 11/2024 Pasal 105",
        kitap_eligible=None,
        validated_by="official E30A page (law sheet E30A.json, read 2026-10-17)",
        notes="Student visa (school). The official page says this stay permit can be changed to another stay permit.",
    ),
    "E30B": StayRule(
        code="E30B", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None,
        extension_days=None,
        tier_days=[365, 730, 1460],
        max_extensions="can be extended; the official page gives no number of extensions",
        initial_stay_text="1, 2 or 4 years from arrival (official page E30B)",
        max_total_days=None,
        legal_basis="Permenkumham 11/2024 Pasal 105",
        kitap_eligible=None,
        validated_by="official E30B page (law sheet E30B.json, read 2026-10-17)",
        notes="Education visa (general/university). The official page says this stay permit can be changed to another stay permit.",
    ),
    # E31 — Family
    "E31A": StayRule(
        code="E31A", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[365, 730],
        max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        initial_stay_text=_e31_stay("E31A"),
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(8)(a)" + _BASIS_113_1,
        kitap_eligible=True,
        kitap_note=_KITAP_NO_WAIT + "; the marriage to the Indonesian must be at least 2 years old (Pasal 179(3))",
        notes="Husband or wife of an Indonesian citizen. The official page asks for a sponsor; the law exempts a foreigner legally married to an Indonesian (Permenkumham 11/2024 Pasal 191(4)(a)): confirm with the immigration office. The application needs a request letter from the husband or wife. KITAP without the 3-year wait (Pasal 179(2)); the marriage must be at least 2 years old (Pasal 179(3)).",
    ),
    "E31B": StayRule(
        code="E31B", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[365, 730],
        max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        initial_stay_text=_e31_stay("E31B", "b", "the KITAS or KITAP of the husband or wife"),
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y, max_total_condition=_TOTAL_IF_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(8)(b)" + _BASIS_113_1,
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT + _KITAP_COMMITMENT + _KITAP_FAMILY_BAR,
        notes="Husband or wife of a KITAS or KITAP holder. The official page says you need a sponsor.",
    ),
    "E31C": StayRule(
        code="E31C", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[365, 730],
        max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        initial_stay_text=_e31_stay("E31C"),
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(8)(c)" + _BASIS_113_1,
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT,
        notes="Child of Indonesian parent (WNI) — from legal marriage between foreigner and WNI. The official page says you need a sponsor.",
    ),
    "E31D": StayRule(
        code="E31D", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[365, 730],
        max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        initial_stay_text=_e31_stay("E31D"),
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(8)(d)" + _BASIS_113_1,
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT,
        notes="Child of a foreigner legally married to an Indonesian citizen. The official page says you need a sponsor.",
    ),
    "E31E": StayRule(
        code="E31E", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[365, 730],
        max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        initial_stay_text=_e31_stay("E31E", "e", "the parent's KITAS or KITAP, nor past the child's 18th birthday"),
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y, max_total_condition=_TOTAL_IF_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(8)(e)" + _BASIS_113_1,
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT + _KITAP_COMMITMENT + _KITAP_FAMILY_BAR,
        notes="Biological child under 18 and not married, joining a parent who holds a KITAS or KITAP. The official page says you need a sponsor: a guarantee from an Indonesian sponsor, or a commitment statement from the child's foreign parent.",
    ),
    "E31F": StayRule(
        code="E31F", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[365, 730],
        max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        initial_stay_text=_e31_stay("E31F"),
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(8)(f)" + _BASIS_113_1,
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT,
        notes="Child joining WNI parent (alternative variant). Subcategory of family reunion. The official page says you need a sponsor.",
    ),
    "E31G": StayRule(
        code="E31G", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[365, 730],
        max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        initial_stay_text=_e31_stay("E31G"),
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(8)(g)" + _BASIS_113_1,
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT,
        notes="Parent joining Indonesian child (WNI) — WNI child must be age 21+. The official page says you need a sponsor.",
    ),
    "E31H": StayRule(
        code="E31H", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[365, 730],
        max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        initial_stay_text=_e31_stay("E31H", "h", "the child's KITAS or KITAP"),
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y, max_total_condition=_TOTAL_IF_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(8)(h)" + _BASIS_113_1,
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT + _KITAP_COMMITMENT + _KITAP_FAMILY_BAR,
        notes="Parent joining KITAS/KITAP holder child. The official page says you need a sponsor: a guarantee from a sponsor, or a commitment statement from the parent.",
    ),
    "E31J": StayRule(
        code="E31J", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[365, 730],
        max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        initial_stay_text=_e31_stay("E31J", "i", "the KITAS or KITAP of the brother or sister"),
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y, max_total_condition=_TOTAL_IF_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(8)(i)" + _BASIS_113_1,
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT + _KITAP_COMMITMENT + _KITAP_SIBLING_BAR,
        notes="Brother or sister of a KITAS or KITAP holder: the applicant must be under 18 and not married. Category added by Permenkumham 11/2024. The official page says you need a sponsor: a guarantee from a sponsor, or a commitment statement from the brother or sister.",
    ),
    # E32 — Ex-WNI and descendants
    "E32A": StayRule(
        code="E32A", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=1825, extension_days=None, max_extensions="renewable",
        max_total_days=3650,
        legal_basis="Permenkumham 11/2024 Pasal 105(9)(b)",
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT + _KITAP_GUARANTEE,
        guarantee=_GUARANTEE.format(page="USD 25,000", pasal="Pasal 54", law="USD 35,000"),
        notes="Former Indonesian citizen (proof needed), first stay up to 5 years, no sponsor needed. Guarantee (government bonds, listed shares, mutual funds or a state-bank deposit), met and reported within 90 days of entry, kept while the stay permit is valid. Not for: citizens of a country once part of Indonesia; who works or worked abroad as civil servant, law enforcement, intelligence or military; who was in a separatist group; who acted against the national interest (page E32A).",
    ),
    "E32B": StayRule(
        code="E32B", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[1825, 3650],
        max_extensions="renewable",
        max_total_days=3650,
        legal_basis="Permenkumham 11/2024 Pasal 105(9)(c)",
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT + _KITAP_GUARANTEE,
        guarantee=_GUARANTEE.format(
            page="USD 30,000 (5 years) or USD 60,000 (10 years)", pasal="Pasal 53 and 55", law="USD 50,000 and 100,000"
        ),
        initial_stay_text="5 years or 10 years from the date of entry, as you choose",
        notes="Child or grandchild of a former Indonesian citizen, no sponsor needed. Guarantee met and reported within 90 days of entry. Not for: citizens of a country once part of Indonesia; who works or worked abroad as civil servant, law enforcement, intelligence or military; who was in a separatist group; who acted against the national interest.",
    ),
    "E32C": StayRule(
        code="E32C", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=730, extension_days=None, max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(9)(a)" + _BASIS_113_1,
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT + _KITAP_COMMITMENT,
        notes="Former Indonesian citizen, stay up to 2 years, sponsor needed. Bank statements of the last 3 months with at least USD 2,000, in the applicant's or the sponsor's name. Proof of former citizenship (official page E32C).",
    ),
    "E32D": StayRule(
        code="E32D", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=365, extension_days=None, max_extensions=_EXT_FIRST_STAY_UNDER_5Y,
        max_total_days=_TOTAL_FIRST_STAY_UNDER_5Y,
        legal_basis="Permenkumham 11/2024 Pasal 105(9)(b)" + _BASIS_113_1,
        kitap_eligible=True, kitap_note=_KITAP_NO_WAIT + _KITAP_GUARANTEE,
        guarantee=_GUARANTEE.format(page="USD 10,000", pasal="Pasal 52", law="USD 15,000"),
        notes="Repatriation visa (ex-WNI), stay up to 1 year, no sponsor needed; extendable and convertible to another stay permit. Guarantee met within 90 days of entry. Bank statements of the last 3 months with at least USD 2,000 (official page E32D, Visa Repatriasi 1 Tahun).",
    ),
    # E33 — Long-stay specials
    "E33": StayRule(
        code="E33", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=1825, extension_days=None, max_extensions="renewable",
        max_total_days=3650,
        legal_basis="Permenkumham 11/2024 Pasal 33; PP 40/2023",
        kitap_eligible=True, kitap_years_required=3,
        notes="Second Home Visa. Immigration guarantee (Jaminan Keimigrasian), met and reported within 90 days: USD 130,000 in an own-name account at a state-owned bank, OR an apartment (rumah susun) in Indonesia worth at least USD 1,000,000 (official page E33).",
    ),
    "E33A": StayRule(
        code="E33A", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[1825, 3650], max_extensions="renewable",
        max_total_days=3650,
        legal_basis="Permenkumham 11/2024 Pasal 33",
        kitap_eligible=True, kitap_years_required=3,
        initial_stay_text="5 or 10 years from Tanda Masuk (date of entry), as chosen at application",
        notes="Special Skills with sponsor (penjamin required).",
    ),
    "E33B": StayRule(
        code="E33B", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[1825, 3650], max_extensions="renewable",
        max_total_days=3650,
        legal_basis="Permenkumham 11/2024 Pasal 33",
        kitap_eligible=True, kitap_years_required=3,
        initial_stay_text="5 or 10 years from Tanda Masuk (date of entry), as chosen at application",
        notes="Special Skills WITHOUT sponsor. Requires top-100 university degree or equivalent + government cooperation agreement, documented within 90 days.",
    ),
    "E33C": StayRule(
        code="E33C", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=None, extension_days=None, tier_days=[1825, 3650], max_extensions="renewable",
        max_total_days=3650,
        legal_basis="Permenkumham 11/2024 Pasal 33",
        kitap_eligible=True, kitap_years_required=3,
        initial_stay_text="5 or 10 years from Tanda Masuk (date of entry), as chosen at application",
        notes="World Figure (Tokoh Dunia) — exclusively on formal Indonesian government invitation.",
    ),
    "E33E": StayRule(
        code="E33E", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=1825, extension_days=None, max_extensions="renewable",
        max_total_days=3650,
        legal_basis="Permenkumham 11/2024 Pasal 33",
        kitap_eligible=True, kitap_years_required=3,
        notes="Second Home for seniors (Lansia). Age 55+. No sponsor (penjamin) required. Immigration guarantee: USD 50,000 in an own-name account at a state-owned bank, plus proof of income or pension of at least USD 3,000 a month (official page E33E).",
    ),
    "E33F": StayRule(
        code="E33F", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=365,
        extension_days=None,
        max_extensions="each extension up to 1 year (not longer than the first grant), renewable up to the 6-year total; the regulation sets no number of extensions",
        max_total_days=2190,
        legal_basis="Permenkumham 22/2023 Pasal 113(1); Pasal 173 letter f item 4 (as amended by Permenkumham 11/2024), Pasal 178 and Pasal 179(1) for the ITAP",
        kitap_eligible=True, kitap_years_required=3,
        validated_by="official E33F page and ITAS extension table + Permenkumham 22/2023, 2026-12-15",
        notes="Second Home for seniors (Lansia), 1 year. Age 55+. Sponsor (penjamin) required. Proof of income or allowance of at least USD 3,000 a month (official page E33F). Not allowed: work that does not match the stay permit; selling goods or services unless the work requires it.",
    ),
    "E33G": StayRule(
        code="E33G", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=365, extension_days=None,
        max_extensions="each extension up to 1 year (not longer than the first grant), renewable up to the 6-year total; the regulation sets no number of extensions",
        max_total_days=2190,
        legal_basis="Permenkumham 22/2023 Pasal 105(10)(e) and Pasal 113(1); Pasal 173 as amended by Permenkumham 11/2024 (activities that can convert to ITAP)",
        kitap_eligible=False,
        kitap_note="remote worker is not in the list of activities that can convert to KITAP (Permenkumham 22/2023 Pasal 173, as amended by 11/2024); confirm with the immigration office",
        validated_by="Permenkumham 22/2023 + official E33G page and ITAS extension table, 2026-12-14",
        notes="Remote Worker (Digital Nomad). Stay 1 year; each extension up to 1 year, total ITAS up to 6 years (Permenkumham 22/2023 Pasal 113(1)). The official page says this stay permit can be converted into another one. KITAP: remote worker is not listed in Pasal 173 (as amended by Permenkumham 11/2024); confirm with the immigration office. Requires foreign employment contract + minimum USD 60,000/year foreign income. STRICTLY FORBIDDEN to earn local Indonesian income.",
    ),
    # E35 — Working Holiday
    "E35": StayRule(
        code="E35", visa_family="kitas",
        visa_validity="90 days from issuance",
        initial_days=365,
        extension_days=None,
        max_extensions="can be extended; the official page gives no number of extensions",
        max_total_days=None,  # the official page gives no total
        legal_basis="Permenkumham 11/2024 (Working Holiday Visa)",
        kitap_eligible=None,
        validated_by="official E35 page, read 2026-12-15",
        notes="Working Holiday Visa (official page E35). Holiday with certain work for at most 6 months, under the agreement between Indonesia and Australia. Sponsor (penjamin) required. Age and other countries: confirm before advising. The official page says this stay permit can be changed to another stay permit.",
    ),
}


def _format_days(days: int) -> str:
    """Human-friendly day/year formatting."""
    if days == 0:
        return "not applicable"
    if days >= 365 and days % 365 == 0:
        y = days // 365
        return f"{days} days ({y} year{'s' if y > 1 else ''})"
    if days >= 30 and days % 30 == 0 and days < 365:
        m = days // 30
        return f"{days} days ({m} month{'s' if m > 1 else ''})"
    return f"{days} days"


def build_stay_section(rule: StayRule) -> str:
    """Build the canonical Stay Permit & Extensions block per visa family."""
    fam = rule.visa_family
    heading_map = {
        "visit_single": "## Stay Permit & Extensions (Izin Tinggal Kunjungan)",
        "visit_multi": "## Stay Permit per Entry (Multi-entry Visa)",
        "kitas": "## KITAS Duration, Renewal & KITAP Path",
        "visa_free": "## Stay Duration (Visa-Free / Bebas Visa)",
        "voa": "## Stay Permit & Extensions (Visa on Arrival)",
    }
    lines = ["", heading_map.get(fam, "## Stay Permit & Extensions"), ""]

    # Multi-entry visas show visa validity (entry window)
    if rule.visa_validity:
        lines.append(f"- **Visa validity (entry window)**: {rule.visa_validity}")

    if rule.initial_stay_text:
        lines.append(f"- **Initial stay**: {rule.initial_stay_text}")
    else:
        lines.append(
            f"- **Initial stay**: {_format_days(rule.initial_days)} from Tanda Masuk (date of entry)"
        )

    is_extendable = isinstance(rule.max_extensions, int) and rule.max_extensions > 0
    non_ext_str = isinstance(rule.max_extensions, str)

    if is_extendable:
        lines.append(f"- **Extension duration**: {_format_days(rule.extension_days)} per extension")
        lines.append(f"- **Max extensions**: {rule.max_extensions}")
    elif non_ext_str and "renewable" in str(rule.max_extensions).lower():
        lines.append(f"- **Renewal**: {rule.max_extensions}")
    elif non_ext_str:
        lines.append(f"- **Extensions**: {rule.max_extensions}")
    else:
        lines.append("- **Extensions**: none (non-extendable)")

    if rule.max_total_days:
        total = f"- **Max total stay (cumulative)**: {_format_days(rule.max_total_days)}"
        if rule.max_total_condition:
            total += f", {rule.max_total_condition}"
        lines.append(total)

    if rule.guarantee:
        lines.append(f"- **Immigration guarantee**: {rule.guarantee}")

    # KITAP path
    if fam == "kitas":
        if rule.kitap_note is not None:
            lines.append(f"- **KITAP conversion**: {rule.kitap_note}")
        elif rule.kitap_eligible is None:
            lines.append(
                "- **KITAP conversion**: not stated on the official Imigrasi page (confirm before advising)"
            )
        elif rule.kitap_eligible and rule.kitap_years_required:
            lines.append(
                f"- **KITAP conversion**: eligible after {rule.kitap_years_required} consecutive years on this KITAS"
            )
        elif rule.kitap_eligible:
            lines.append("- **KITAP conversion**: eligible (standard 3 consecutive years)")
        else:
            lines.append(
                "- **KITAP conversion**: no direct conversion: this activity is not in the list of Permenkumham 22/2023 Pasal 173 (as amended by 11/2024). The stay permit can be changed to another stay permit; a KITAP then follows the rules of that category"
            )

    lines.append("")

    # Distinction reminder (visit/VoA/visa-free only)
    if fam in ("visit_single", "visit_multi", "voa", "visa_free"):
        lines.append("**Important distinction — visa validity vs stay permit**:")
        lines.append(
            "- *Visa validity (masa berlaku visa)*: window to ENTER Indonesia (not how long you can remain)"
        )
        lines.append(
            "- *Stay permit (izin tinggal)*: how long you can REMAIN in Indonesia after entering"
        )
        lines.append("- Example: a 90-day visa validity means you have 90 days to ENTER; once stamped in, your stay duration is what's listed above.")
        lines.append("")

    lines.append(f"**Legal basis**: {rule.legal_basis}")

    if rule.notes:
        lines.append("")
        lines.append(f"**Operational notes**: {rule.notes}")

    if rule.bali_warning:
        lines.append("")
        lines.append(f"**⚠️ Bali-specific warning**: {rule.bali_warning}")

    lines.append("")
    return "\n".join(lines)


# --- Global Procedural Notes (appended to every visa document) ---
PROCEDURAL_NOTES_BLOCK = """
## Procedural Notes (Indonesia Immigration 2024-2026)

### Extension procedure (2025-2026, applies to all Visit Visa extensions at Bali Kanim)
- **When to apply**: max 14 days before expiry (Permenkumham 11/2024 Pasal 97(2)).
- **Where**: online via eVisa portal (evisa.imigrasi.go.id), followed by mandatory in-person appointment at Kanim of declared domicile (for Bali: Kanim Denpasar or Kanim Ngurah Rai).
- **Physical presence MANDATORY**: 1-5 days after online submission, foreigner is summoned for biometric capture, photo, and interview. Do NOT travel outside the Kanim jurisdiction during this process.
- **Processing time**: 3 working days from PNBP payment (Pasal 99(2)).
- **Output**: e-ITK / e-ITAS (virtual document, legally binding per Pasal 161), delivered by email.

### MERP (Multiple Exit Re-entry Permit) — ABOLISHED
As of UU 63/2024, MERP is NO LONGER a separate document. Re-entry permission is automatically integrated into KITAS and KITAP from issuance date. No separate procedure, no extra fee, no office visit required.

### Overstay and deportation
- **≤60 days overstay**: administrative fine (Biaya Beban) Rp 1.000.000/day (PP 45/2024 Sec VI.A).
- **>60 days overstay**: MANDATORY deportation + blacklist (Penangkalan).
- **Blacklist removal fee**: Rp 90.000.000 per request (PP 45/2024 Sec VI.E).
- **UU 63/2024 escalation**: serious violations or crimes → blacklist up to 10 years or LIFE.

### Bali enforcement (Tim PORA)
Tim Pengawasan Orang Asing operates surprise inspections (Sidak) and joint operations with Polda Bali, Satpol PP, BNN, Bea Cukai. Primary zones: Canggu (digital nomads), Seminyak (hospitality), Ubud (wellness), Sanur (long-stay), Denpasar (offices).

Most common violations detected: (1) working on visit visa (C1/VoA/eVoA) — #1 violation, (2) overstay, (3) commercial activity without NIB, (4) teaching yoga/surf without E23 KITAS, (5) digital nomad (E33G) serving Indonesian clients (forbidden).

Hotel/villa/accommodation operators are LEGALLY OBLIGED (PP 31/2013 Pasal 187) to report foreign guest data. Citizen complaints trigger field investigations.
"""


# The "Alternative names" footer (apps/backend-rag/scripts/visa_alias_map.py, FOOTER_LABEL; a test ties the two) is
# a block of its own: a block this file rewrites ends where a heading, a "---" footer or that line begins, so the
# footer is kept in place, once, whichever of the two tools wrote its block last.
ALIAS_FOOTER_LABEL = "Alternative names: "
BLOCK_ENDS = ("\n## ", "\n---", "\n" + ALIAS_FOOTER_LABEL)


def _block_end(text: str, start: int, markers: tuple[str, ...] = BLOCK_ENDS) -> int | None:
    """Index where the block that runs from ``start`` ends: the earliest of ``markers``, None if none follows."""
    ends = [i for i in (text.find(marker, start) for marker in markers) if i != -1]
    return min(ends) if ends else None


def _text_follows_the_footer(inner: str) -> bool:
    """``inner`` runs from the alias footer to the natural end of the block: is there more than footers in it?"""
    return any(ln.strip() and not ln.startswith(ALIAS_FOOTER_LABEL) for ln in inner.split("\n"))


def _footers_if_the_rest_is_ours(inner: str, ours: str, block: str) -> list[str]:
    """The footer lines of ``inner``, or a refusal when another line of it is not one that ``ours`` holds."""
    lines = inner.split("\n")
    footers = [ln for ln in lines if ln.startswith(ALIAS_FOOTER_LABEL)]
    mine = set(ours.splitlines())
    if any(ln.strip() and ln not in footers and ln not in mine for ln in lines):
        raise ValueError(
            f"the {block} holds an alias footer followed by a line this script did not write; "
            "refused, nothing guessed"
        )
    return footers


def _procedural_notes_with_a_footer_inside(text: str, idx: int, cut: int, natural: int) -> str:
    """Rebuild the notes block when an alias footer stands in the MIDDLE of it (notes text follows the footer).

    The block runs to its natural end (heading, "---" or the end of the text), whatever stands in it. What is ours is
    the notes, rebuilt once; the footer lines are not ours and are kept, right after the rebuilt block. The text
    that follows the footer must be notes lines this script writes: anything else cannot be told from an old copy
    of ours and is refused, not guessed.
    """
    footers = _footers_if_the_rest_is_ours(text[cut:natural], PROCEDURAL_NOTES_BLOCK, "procedural notes block")
    rest = text[natural:]
    return text[:idx] + PROCEDURAL_NOTES_BLOCK.lstrip("\n") + "\n" + "\n".join(footers) + ("\n" if rest else "") + rest


def replace_stay_block(original_text: str, rule: StayRule) -> str:
    """Replace (or insert) ONLY the stay block of a visa document; every byte outside it is kept."""
    text = original_text
    # replace if exists, else insert before Base Legale / ---
    stay_block = build_stay_section(rule).lstrip("\n")
    stay_headings = [
        "## Stay Permit & Extensions",
        "## Stay Permit per Entry",
        "## KITAS Duration, Renewal",
        "## Stay Duration (Visa-Free",
    ]
    found_heading = None
    for h in stay_headings:
        if h in text:
            found_heading = h
            break
    if found_heading:
        before = text.split(found_heading, 1)[0].rstrip()
        rest = text.split(found_heading, 1)[1]
        # the block ends at the earliest "\n## " heading or "\n---" footer (as the procedural block does)
        # or at the alias footer, which stays where it is
        end = _block_end(rest, 1)
        after = rest[end:] if end is not None else ""
        natural = _block_end(rest, 1, BLOCK_ENDS[:2])
        natural = len(rest) if natural is None else natural
        inner = rest[end:natural] if end is not None else ""
        if _text_follows_the_footer(inner):  # the footer stands INSIDE the block: one block, then the footer
            footers = _footers_if_the_rest_is_ours(inner, stay_block, "stay block")
            after = "\n" + "\n".join(footers) + ("\n" if rest[natural:] else "") + rest[natural:]
        text = f"{before}\n\n{stay_block}{after}"
    else:
        # insert before Base Legale or ---
        inserted = False
        for anchor in ("## Base Legale", "\n---\n"):
            idx = text.find(anchor)
            if idx != -1:
                # same shape the replace branch yields, so a second pass changes nothing
                tail = text[idx:]
                text = text[:idx].rstrip() + "\n\n" + stay_block + ("" if tail.startswith("\n") else "\n") + tail
                inserted = True
                break
        if not inserted:
            text = text + "\n" + stay_block

    return text


def build_full_enriched_text(original_text: str, rule: StayRule) -> str:
    """Replace or insert stay block AND append procedural notes (idempotent)."""
    text = original_text

    text = replace_stay_block(text, rule)

    # 2) Procedural notes — append once, replace if exists
    pnotes_header = "## Procedural Notes (Indonesia Immigration 2024-2026)"
    if pnotes_header in text:
        idx = text.find(pnotes_header)
        cut = _block_end(text, idx + 1)  # the earliest terminator
        cut = len(text) if cut is None else cut
        natural = _block_end(text, idx + 1, BLOCK_ENDS[:2])  # where the notes end, an alias footer or not
        natural = len(text) if natural is None else natural
        if _text_follows_the_footer(text[cut:natural]):  # the footer stands inside the notes
            text = _procedural_notes_with_a_footer_inside(text, idx, cut, natural)
        else:
            text = text[:idx] + PROCEDURAL_NOTES_BLOCK.lstrip("\n") + text[cut:]
    else:
        text = text.rstrip() + "\n\n" + PROCEDURAL_NOTES_BLOCK.lstrip("\n")

    return text


async def fetch_point(client: httpx.AsyncClient, point_id: str) -> dict[str, Any]:
    r = await client.post(
        f"{QDRANT_URL}/collections/{COLLECTION}/points",
        json={"ids": [point_id], "with_payload": True, "with_vector": True},
        headers={"api-key": KEYS["QDRANT_API_KEY"].reveal()},
        timeout=30.0,
    )
    r.raise_for_status()
    points = r.json()["result"]
    if not points:
        raise RuntimeError(f"point {point_id} not found")
    return points[0]


async def find_point_id_by_code(client: httpx.AsyncClient, code: str) -> str | None:
    r = await client.post(
        f"{QDRANT_URL}/collections/{COLLECTION}/points/scroll",
        json={
            "limit": 1,
            "with_payload": False,
            "with_vector": False,
            "filter": {"must": [{"key": "metadata.code", "match": {"value": code}}]},
        },
        headers={"api-key": KEYS["QDRANT_API_KEY"].reveal()},
        timeout=30.0,
    )
    r.raise_for_status()
    pts = r.json()["result"]["points"]
    return pts[0]["id"] if pts else None


async def embed_dense(client: httpx.AsyncClient, text: str) -> list[float]:
    r = await client.post(
        "https://api.openai.com/v1/embeddings",
        json={"model": EMBEDDING_MODEL, "input": text},
        headers={"Authorization": f"Bearer {KEYS['OPENAI_API_KEY'].reveal()}"},
        timeout=30.0,
    )
    r.raise_for_status()
    return r.json()["data"][0]["embedding"]


async def upsert_point(
    client: httpx.AsyncClient,
    point_id: str,
    vector_dict: dict[str, Any],
    payload: dict[str, Any],
) -> None:
    body = {
        "points": [
            {
                "id": point_id,
                "vector": vector_dict,
                "payload": payload,
            }
        ]
    }
    r = await client.put(
        f"{QDRANT_URL}/collections/{COLLECTION}/points?wait=true",
        json=body,
        headers={"api-key": KEYS["QDRANT_API_KEY"].reveal()},
        timeout=60.0,
    )
    if r.status_code >= 400:
        logger.error("upsert failed: %s", r.text)
    r.raise_for_status()


def _set_or_pop(md: dict[str, Any], key: str, value: Any) -> None:
    """None means UNKNOWN: the key is removed, never written as 0."""
    if value is None:
        md.pop(key, None)
    else:
        md[key] = value


def build_metadata(existing: dict[str, Any], rule: StayRule) -> dict[str, Any]:
    """Return the point metadata with the stay fields of ``rule`` applied (pure)."""
    metadata = dict(existing)
    metadata["visa_family"] = rule.visa_family
    _set_or_pop(metadata, "stay_initial_days", rule.initial_days)
    _set_or_pop(metadata, "stay_extension_days", rule.extension_days)
    _set_or_pop(metadata, "stay_max_total_days", rule.max_total_days)
    _set_or_pop(metadata, "stay_tier_days", rule.tier_days)
    if isinstance(rule.max_extensions, int):
        metadata["stay_max_extensions"] = rule.max_extensions
    elif rule.max_extensions.startswith("0"):
        metadata["stay_max_extensions"] = 0
    else:
        metadata.pop("stay_max_extensions", None)  # unknown count, not 0
    metadata["stay_max_extensions_desc"] = str(rule.max_extensions)
    metadata["stay_rules_validated"] = rule.validated_by or "NB-2 2026-04-17"
    metadata["stay_legal_basis"] = rule.legal_basis
    if rule.visa_validity:
        metadata["visa_validity"] = rule.visa_validity
    if rule.kitap_eligible is None:
        # The source does not state it: make no claim, and drop any stale one.
        metadata.pop("kitap_eligible", None)
        metadata.pop("kitap_years_required", None)
    else:
        metadata["kitap_eligible"] = bool(rule.kitap_eligible)
        _set_or_pop(metadata, "kitap_years_required", rule.kitap_years_required)
    if rule.bali_warning:
        metadata["bali_extension_restriction"] = "PMA shareholders/directors: extension rejected in Bali"
    if rule.notes:
        metadata["operational_notes"] = rule.notes[:500]
    return metadata


async def enrich_one(client: httpx.AsyncClient, code: str, rule: StayRule) -> None:
    point_id = await find_point_id_by_code(client, code)
    if not point_id:
        raise LookupError(f"[{code}] no existing point in {COLLECTION}: nothing enriched")
    point = await fetch_point(client, point_id)
    payload = point["payload"]
    text = payload.get("text", "")
    metadata = payload.get("metadata", {}) or {}

    new_text = build_full_enriched_text(text, rule)

    metadata = build_metadata(metadata, rule)

    # Merge into the fetched payload: keys this script does not own survive the upsert.
    new_payload = {**payload, "text": new_text, "metadata": metadata}

    logger.info("[%s] re-embedding %d chars (was %d)", code, len(new_text), len(text))
    dense = await embed_dense(client, new_text)

    existing_vec = point.get("vector")
    if isinstance(existing_vec, dict):
        new_vec: dict[str, Any] = dict(existing_vec)
        new_vec["dense"] = dense
    else:
        new_vec = {"dense": dense}

    await upsert_point(client, point_id, new_vec, new_payload)
    logger.info("[%s] upserted id=%s", code, point_id)


# --- Standalone concept nodes (not tied to a single visa code) ---
# These are injected as separate points so that queries like "bridging visa"
# or "overstay rules" return a dedicated authoritative answer without needing
# to match a visa-code document.

CONCEPT_DOCS: list[dict[str, Any]] = [
    {
        "concept_id": "nb2-bridging-visa",
        "title": "Bridging Visa — Izin Tinggal Peralihan",
        "text": """[CONTEXT: Indonesia Immigration 2024-2026 — Concept: Bridging Visa]

# Bridging Visa (Izin Tinggal Peralihan)

## What it is
A transitional stay permit introduced (re-formalized) by Permenkumham 11/2024 Pasal 86A and Pasal 94A. Serves as a bridge when a foreigner's current stay permit (ITK, ITB/KITAS, or ITP/KITAP) is about to expire and a new permit is pending approval.

## Who can apply
Per Pasal 94A(2):
- Holders of Izin Tinggal Kunjungan from Visa Kunjungan Saat Kedatangan (B1 VoA)
- Holders of Izin Tinggal Terbatas (KITAS)
- Holders of Izin Tinggal Tetap (KITAP)

## Duration and extension
- **Duration**: max 60 days from issuance
- **Extension**: NOT extendable

## How to apply
- Submit online via eVisa portal
- Maximum 3 days before current permit expires (Pasal 94A(4))
- Required documents: valid passport, existing permit, guarantor proof (if applicable), statement of purpose

## Overstay protection
Per Pasal 94A(5), if the application is submitted and PNBP paid BEFORE expiry, any processing delay does NOT count as overstay.

## Replaces previous practice
Before Permen 11/2024, bridging was done informally via new B211A visa runs. The "Izin Tinggal Peralihan" is now the ONLY legal onshore bridging mechanism.

## Common use cases
- Waiting for RPTKA approval from Kemnaker before KITAS E23 issuance
- Pending PT PMA setup (OSS/NIB) before E28A KITAS
- Sponsor change (alih penjamin) processing
- Any alih status in progress where old permit expires before new one is issued
""",
    },
    {
        "concept_id": "nb2-alih-status",
        "title": "Alih Status — Visa/KITAS/KITAP conversion",
        "text": """[CONTEXT: Indonesia Immigration 2024-2026 — Concept: Alih Status]

# Alih Status (Permit Conversion) — Onshore vs Offshore

## Visit Visa → KITAS (Permenkumham 11/2024 Pasal 163-172)

### NOT convertible to KITAS (Pasal 163(2)) — exit always required
- **B1 Visa on Arrival** (also B2/B3/B4)
- **A1/A4 Bebas Visa** (visa-free)
- **A36/A37 crew permits**

### Convertible onshore (no exit required)
- **C1 Tourism** → E28A (investor), E33G (remote worker), E31A (spouse WNI), others
- **C2 Business** → E23 (work, if RPTKA approved) or E28A
- **C12 Pre-investment** → E28A natural path (after PT PMA setup)
- **C18 Work Trial** → E23 (requires RPTKA approval from Kemnaker first, NOT automatic)
- **C22 Internship** → E30 student or E23 work
- **D1/D2 Multi-entry** → KITAS if visa still valid and requirements met

## Onshore (Alih Status) advantages (Pasal 168(2))
- NO 6-month minimum passport residual required
- NO biaya hidup (living funds) proof required
- NO overstay charge if application and payment completed before expiry (Pasal 169)

## Onshore processing timeline (~11-14 working days)
1. Kanim verification: 3 working days
2. Kanwil (regional office) review: 3 working days
3. Direktur Jenderal Imigrasi approval: 5 working days
4. Kanim issuance of new e-ITAS: 3 working days

## Offshore (exit + reenter) — required scenarios
1. Current visa is VoA/Bebas Visa/crew (Pasal 163(2))
2. Current visa expires BEFORE RPTKA/NIB approval is complete
3. **One Sponsor Policy violation** (SE Kemnaker 3/836/2026): if new RPTKA sponsor differs from ITK sponsor AND no corporate affiliation, alih status is REJECTED by system → foreigner must exit to Singapore/Malaysia, obtain new VITAS Telex, reenter

## Offshore wait times abroad
- Scenario A (RPTKA almost done): 3-7 working days
- Scenario B (RPTKA mid-process): 10-20 calendar days
- Scenario C (process just started): 3-6 weeks

## KITAS → KITAS (category change or sponsor change)
- Change of guarantor (alih penjamin) requires pernyataan pelepasan from previous sponsor (Pasal 167(3))
- Change of activity type (peralihan jenis kegiatan, e.g. E33G → E28A) allowed under Pasal 101(5)
- Approval: Dirjen in max 5 working days; new e-ITAS issued in 3 days

## Cost comparison
- Offshore: VITAS Telex USD 150 + KITAS Rp 2.5-3jt
- Onshore: Verifikasi Visa Cat I Rp 1jt OR Cat II Rp 2jt + KITAS fee

## Important: MERP is abolished (UU 63/2024)
Multiple Exit Re-entry Permit is now automatically integrated in KITAS and KITAP from issuance date. No separate procedure, no fee, no office visit needed.
""",
    },
    {
        "concept_id": "nb2-kitap-conversion",
        "title": "KITAP Conversion — Izin Tinggal Tetap",
        "text": """[CONTEXT: Indonesia Immigration 2024-2026 — Concept: KITAS to KITAP Alih Status]

# KITAS → KITAP Conversion (Permanent Residence)

## Activities that can convert
A KITAS converts to a KITAP only for these activities: worker, religious figure, foreign investment, family reunification, repatriation, second home (also special skills, world figure, age 55 or older).
Any other KITAS activity is not in this list; confirm with the office.
A KITAP can be given directly, without a KITAS, to a former dual-citizenship child who chose foreign citizenship or made no choice by 21 in Indonesia, a child born in Indonesia to a KITAP holder, and an Indonesian who lost citizenship in Indonesia (Permenkumham 11/2024 Pasal 120(2) and (4)). The filing deadlines are short: see the page.

## Time and filing
Worker, religious figure, investor and second home need 3 years in a row in Indonesia since the first KITAS, not broken by an EPO or deportation.
Family reunification and repatriation do not need the 3 years: they can ask once the KITAS is given (Permenkumham 22/2023 Pasal 179(2)).
A worker married to an Indonesian for more than 2 years is exempt too (Pasal 179(4)).
The page allows filing until the KITAS ends; Pasal 174(2) says at most 30 days before it ends. Confirm the date with the office.

## Conditions by activity
Worker: only the highest position in a company, or chief of a foreign representative office.
Religious figure: letter from the government religious-affairs body.
Investor: the page asks every investor shares of at least Rp 15 billion; Pasal 176(2)(c) as amended asks them of investors with a stay of up to 2 years: confirm with the office.
Second home: commit to deposit at least US$130,000 in an own-name state-bank account, or buy an apartment worth at least US$1,000,000.
Special skills or world figure: invitation or statement from the central government.
Age 55 or older: income or allowance of at least US$3,000 a month.
Spouse of a WNI: legal marriage of at least 2 years, shown by marriage documents (married abroad: translated, with proof it was reported).
A foreigner who joins a KITAS or KITAP holder (spouse, parent, child or sibling) cannot ask for a KITAP if that holder's own permit is a family reunification one (11/2024 Pasal 120(6)). The family of an Indonesian and the child of a foreigner married to an Indonesian are not barred.
Repatriation and other family cases: own proofs, see the page.
A KITAS with a commitment (investment or Jaminan Keimigrasian) cannot convert before it is met.

## Documents
Valid passport; no minimum validity, no proof of living funds.
Signed Pernyataan Integrasi, except an unmarried child under 18. No language test is named.
The current KITAS, guarantor papers with KTP or KK if any, and updated proof for the purpose of stay. Who joins a KITAP holder attaches the relative's KITAP (Pasal 175(f)); for the minor child of a foreigner the page names a parent with KITAP.

## Fees (PP 45/2024) and time
KITAP 5 years: Rp 7,000,000.
KITAP 10 years: Rp 12,000,000.
KITAP unlimited: Rp 15,000,000.
The page gives no processing time. Permenkumham 22/2023 Pasal 182: 3 working days at the office, then 5 at the Director General; confirm.

## KITAP validity and cancellation
A KITAP is given for 5 years and can be extended for an unlimited period. For family it follows the relative's KITAP when the relative holds one, at most 5 years.
An unlimited KITAP must be reported every 5 years, free.
The Director General can cancel a KITAP, e.g. for a crime against the state, danger to state security, employing foreign workers without a work permit, breach of the Pernyataan Integrasi, or false data.
Divorce from a WNI spouse also allows it, unless the marriage is 10 years old or more.
A KITAP ends if the holder leaves Indonesia for over 1 year or does not intend to return.

Source: https://www.imigrasi.go.id/id/saat-berada-di-indonesia, read on 2026-12-16; Permenkumham 22/2023 and 11/2024.
""",
    },
    {
        "concept_id": "nb2-overstay-deportation",
        "title": "Overstay, Deportation, Blacklist (Penangkalan)",
        "text": """[CONTEXT: Indonesia Immigration 2024-2026 — Concept: Overstay & Deportation]

# Overstay, Deportation, and Blacklist (Penangkalan)

## Overstay fine (Biaya Beban) — PP 45/2024 Section VI.A
- **Rate**: Rp 1,000,000 per day of overstay
- **Maximum allowed before deportation**: 60 days
- **Payable onshore**: at Kanim Imigrasi before exit

## ≤60 days overstay
Administrative fine only. Foreigner pays Biaya Beban at any Kanim Imigrasi, can leave Indonesia normally, and may re-enter in the future (no automatic blacklist for fine-paid overstay).

## >60 days overstay — MANDATORY consequences
- Deportation (deportasi) — forced removal from Indonesian territory
- Blacklist (penangkalan) — prohibition of future entry
- Possible administrative detention at Rumah Detensi Imigrasi (Rudenim) before deportation flight
- Repatriation cost borne by foreigner OR sponsor's immigration guarantee deposit

## Blacklist (Penangkalan) durations — UU 63/2024
- Standard administrative: 6 months renewable (historical practice)
- Serious violations or crimes in Indonesia: up to 10 years
- Most serious cases (major crime, national security threat): LIFETIME ban

## Blacklist removal (Pencabutan Penangkalan) — PP 45/2024 Section VI.E
- **Fee for removal after >60 days overstay or unpaid Biaya Beban**: Rp 90,000,000
- **Fee for removal due to lost/damaged KPP APEC card**: Rp 1,000,000
- Procedure: formal application to Direktur Jenderal Imigrasi with justification

## Other administrative actions (Permen 11/2024)
Imigrasi officials can impose (outside criminal proceedings):
- **Prevention (Pencegahan)**: temporary prohibition to leave Indonesia
- **Refusal (Penolakan)**: denial of entry at border
- **Deportation (Deportasi)**: forced removal
- **Cekal/exit ban**: during criminal proceedings
- **Administrative detention (Rudenim)**: pending removal

## Bali enforcement (Tim PORA operations)
Tim Pengawasan Orang Asing operates across Bali with surprise inspections (Sidak) and joint operations with Polda Bali, Satpol PP, BNN, Bea Cukai.

### Primary hotspot zones
- **Canggu** (Pererenan, Berawa, Echo Beach): digital nomads, remote workers
- **Seminyak/Kerobokan**: tourism, hospitality
- **Ubud** (Penestanan, Sayan): wellness, yoga retreats, artists
- **Sanur**: long-stay retirees
- **Denpasar**: offices, institutional
- **Kuta Selatan** (Nusa Dua): hospitality hubs

### Top violations detected
1. Working on visit visa (C1/VoA/eVoA) — #1 most common violation
2. Overstay
3. Commercial activity without NIB (business license)
4. Teaching yoga/surf/fitness/language without E23 Working KITAS
5. Digital nomads on E33G serving Indonesian clients (forbidden — E33G is foreign income only)
6. Expired KITAS without timely renewal
7. Failure to report address change (wajib lapor)

### Recent high-profile cases (2025-2026)
- 28 March 2025: British national SL (45) with Interpol Red Notice arrested at TPI Ngurah Rai
- 7 March 2026: Russian clandestine narcotics laboratory dismantled in Gianyar by Imigrasi + BNN + Bea Cukai
- Iraqi family intercepted attempting entry with fake Belgian passports

## Citizen surveillance network
Hotel, villa, and accommodation operators are LEGALLY OBLIGED (PP 31/2013 Pasal 187) to report foreign guest data on request. Required data includes full name, DOB, gender, phone, nationality, and passport number. Citizen complaints (competitors, neighbors) frequently trigger Tim PORA investigations.

## Bali Tourist Levy — NOT immigration enforcement
Perda Bali 2/2025 imposes Rp 150,000 per foreign tourist (payable at lovebali.baliprov.go.id). This is a PROVINCIAL tax for cultural/environmental preservation, NOT a national immigration fee and NOT an enforcement tool. KITAS/KITAP holders likely exempt (confirm via "Apply Exemption" on official portal).
""",
    },
]


async def upsert_concept_doc(client: httpx.AsyncClient, doc: dict[str, Any]) -> None:
    """Upsert a standalone concept document. ID is deterministic from concept_id."""
    import uuid
    point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"nb2-concept:{doc['concept_id']}"))
    text = doc["text"].strip()

    dense = await embed_dense(client, text)

    payload = {
        "text": text,
        "metadata": {
            "code": doc["concept_id"].upper(),
            "title": doc["title"],
            "category": "Concept Note",
            "doc_type": "concept",
            "version": "2026-04-17",
            "source": f"NB-2 Concept: {doc['title']}",
            "is_concept": True,
            "stay_rules_validated": "NB-2 2026-04-17",
        },
    }

    body = {"points": [{"id": point_id, "vector": {"dense": dense}, "payload": payload}]}
    r = await client.put(
        f"{QDRANT_URL}/collections/{COLLECTION}/points?wait=true",
        json=body,
        headers={"api-key": KEYS["QDRANT_API_KEY"].reveal()},
        timeout=60.0,
    )
    if r.status_code >= 400:
        logger.error("[concept:%s] upsert failed: %s", doc["concept_id"], r.text)
    r.raise_for_status()
    logger.info("[concept:%s] upserted id=%s (%d chars)", doc["concept_id"], point_id, len(text))


async def main() -> int:
    keys = _keys_module()
    KEYS.update(keys.load_keys(("QDRANT_API_KEY", "OPENAI_API_KEY")))
    lacking = keys.missing(KEYS)
    if lacking:
        logger.error("%s missing or not usable", ", ".join(lacking))
        return 1

    success = 0
    failed = 0
    async with httpx.AsyncClient() as client:
        # 1) Enrich all visa-code documents
        for code, rule in RULES.items():
            try:
                await enrich_one(client, code, rule)
                success += 1
            except Exception:
                logger.exception("[%s] failed", code)
                failed += 1

        # 2) Upsert standalone concept documents
        for doc in CONCEPT_DOCS:
            try:
                await upsert_concept_doc(client, doc)
                success += 1
            except Exception:
                logger.exception("[concept:%s] failed", doc["concept_id"])
                failed += 1

    logger.info("DONE: %d success, %d failed", success, failed)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

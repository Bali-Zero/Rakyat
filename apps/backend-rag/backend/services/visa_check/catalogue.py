"""Visa catalogue — the finite set of visa types our app knows about.

Single source of truth: VISA_META. DEFAULT_DURATION_DAYS and
EXTENSION_POLICY are derived for backwards compatibility with clock.py.

Every entry is traceable:
- name_en / name_id / category: seed_visa_types_complete_2026.py
- duration_days / extensions: MEMORY.md reference_visa_c_duration_rules.md
  for C-series; NB-2 NotebookLM for the rest (duration_source field)
- purposes: match_tree.Purpose tags — which branches surface this code
- min_budget_idr: Bali Zero commercial judgement, not a legal threshold
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

# NOTE: match_tree.Purpose is imported lazily inside a TYPE_CHECKING block
# below to avoid a circular import (match_tree imports from this module).
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.services.visa_check.match_tree import Purpose


class VisaType(str, Enum):
    # ── Visa on Arrival (B-series) ───────────────────────────
    B1 = "B1"  # Visa on Arrival (VOA) — 30d + 30d extension
    # ── Visit Visa (single entry, C-series) ──────────────────
    C1 = "C1"  # Tourism
    C2 = "C2"  # Business
    C6 = "C6"  # Social activity
    C7 = "C7"  # Art & culture performance
    C7A = "C7A"  # Music performance
    C7B = "C7B"  # Music crew
    C18 = "C18"  # Work trial
    C22A = "C22A"  # Academic internship: 180d first stay, one 180d extension, 12 months total
    # ── Multiple Entry (D-series) ────────────────────────────
    D2 = "D2"  # Multiple-entry business
    D12 = "D12"  # Pre-investment multiple-entry (180d per stay; one 180d extension if approved)
    # ── KITAS (E-series) ─────────────────────────────────────
    E23 = "E23"  # Working KITAS
    E23_FREELANCE = "E23-FREELANCE"  # Impresariat KITAS (E23, 180 days, temporary RPTKA)
    E28A = "E28A"  # Investor KITAS 2y
    E30A = "E30A"  # Education (basic & secondary)
    E31 = "E31"  # Family KITAS
    E33 = "E33"  # Second Home (base, 5y) — bank deposit / property route
    E33E = "E33E"  # Second Home Elder 5y (golden)
    E33F = "E33F"  # Second Home Elder 1y
    E33G = "E33G"  # Second Home Remote Worker / Digital Nomad


@dataclass(frozen=True)
class VisaMeta:
    name_en: str
    name_id: str
    category: str
    purposes: frozenset[Purpose]
    duration_days: int
    extensions: tuple[int, int]  # (count, days_each); (0, 0) = non-extendable
    min_budget_idr: int | None  # None = no budget gate
    notes: str
    seed_source: str  # "seed" | "seed+NB2"
    duration_source: str  # human-readable citation
    fit_tags: frozenset[str] = field(default_factory=frozenset)
    # True when min_budget_idr is an internal budget-band boundary used for ranking only, not a
    # requirement; the user-facing reason then prints nothing about budget for this visa.
    budget_gate_is_ranking_only: bool = False
    # True when a budget band below min_budget_idr must NEVER remove the visa from the results:
    # it only loses the budget-fit bonus, so it ranks below budget-fitting options (owner decision
    # on E33G: the real condition is the applicant's income, not a budget).
    budget_never_excludes: bool = False
    # True when sources state the stay and the per-extension length but no maximum total, so the
    # reason text must not print a computed "Covers N days total".
    coverage_total_unstated: bool = False


class FitTag:
    """String constants for VisaMeta.fit_tags values. Single source of truth
    shared with match_tree.py so string renames are mechanical (grep + replace)
    rather than silent drift. Not an Enum because fit_tags values are used in
    plain-string comparisons inside frozensets and serialised to clients.
    """

    SHORT_TERM = "short_term"
    NO_BUDGET_GATE = "no_budget_gate"
    MIXED_PURPOSE = "mixed_purpose"
    SOCIAL_VISIT = "social_visit"
    MULTI_ENTRY = "multi_entry"
    FREQUENT_TRAVEL = "frequent_travel"
    PRE_PMA = "pre_pma"
    IMPRESARIO_SPONSORED = "impresario_sponsored"
    GOLDEN_VISA = "golden_visa"
    FOREIGN_EMPLOYER_SALARY = "foreign_employer_salary"


def _build_meta() -> dict[VisaType, VisaMeta]:
    """Construct VISA_META. Deferred to avoid circular import at module load."""
    from backend.services.visa_check.match_tree import Purpose

    SEED = "seed"
    SEED_NB2 = "seed+NB2"
    C_RULES = "MEMORY.md reference_visa_c_duration_rules.md"
    NB2 = "NB-2 NotebookLM immigration notebook"
    E33F_SOURCE = (
        "imigrasi.go.id E33F page (1 year; online extension) + Permenkumham 22/2023 Pasal 113(1) "
        "(extensions not above the first grant, ITAS total not above 6 years)"
    )
    C22A_OFFICIAL = (
        "imigrasi.go.id/wna/daftar-visa-indonesia/C22A, retrieved 2026-10-17 "
        "(law/C/C22A.json, VERIFIED_FROM_SOURCE); activity basis Permenkumham 22/2023 Pasal 13 ayat (1) "
        "huruf z (law/C/C22.json, which marks the code-to-activity link TO_VERIFY); the sheet names no article for the stay and extension lengths"
    )

    return {
        # ── B-series (Visa on Arrival) ───────────────────────
        VisaType.B1: VisaMeta(
            name_en="Visit Visa Tourism",
            name_id="Visa Kunjungan Wisata",
            category="VOA",
            purposes=frozenset({Purpose.LONG_TOURISM}),
            duration_days=30,
            extensions=(1, 30),  # 30 + 1×30 = 60 max
            min_budget_idr=None,
            notes="Airport pickup. Tourism / family / short business only — no work. "
            "Extendable once ×30d = 60d max.",
            seed_source=SEED,
            duration_source=C_RULES,
            fit_tags=frozenset({FitTag.SHORT_TERM, FitTag.NO_BUDGET_GATE}),
        ),
        # ── C-series (Visit Visa, single entry) ──────────────
        VisaType.C1: VisaMeta(
            name_en="Visit Visa Tourism",
            name_id="Visa Kunjungan Wisata",
            category="Visit Visa",
            purposes=frozenset({Purpose.LONG_TOURISM}),
            duration_days=60,
            extensions=(2, 60),  # 60 + 2×60 = 180 max
            min_budget_idr=None,
            notes="Pure tourism single entry. Extendable twice ×60d = 180d max.",
            seed_source=SEED,
            duration_source=C_RULES,
            fit_tags=frozenset({FitTag.SHORT_TERM, FitTag.NO_BUDGET_GATE}),
        ),
        # NOTE: C2 and D2 share name/name_id in the seed; disambiguated by `category`.
        VisaType.C2: VisaMeta(
            name_en="Visit Visa Business",
            name_id="Visa Kunjungan Bisnis",
            category="Visit Visa",
            purposes=frozenset({Purpose.LONG_TOURISM}),
            duration_days=60,
            extensions=(2, 60),
            min_budget_idr=None,
            notes="Business meetings, no paid work. Extendable ×2.",
            seed_source=SEED,
            duration_source=C_RULES,
            fit_tags=frozenset({FitTag.MIXED_PURPOSE}),
        ),
        VisaType.C6: VisaMeta(
            name_en="Visit Visa Social Activity",
            name_id="Visa Kunjungan Kegiatan Sosial",
            category="Visit Visa",
            purposes=frozenset({Purpose.LONG_TOURISM}),
            duration_days=60,
            extensions=(2, 60),
            min_budget_idr=None,
            notes="Family visit / NGO / religious activity. Non-commercial.",
            seed_source=SEED,
            duration_source=C_RULES,
            fit_tags=frozenset({FitTag.SOCIAL_VISIT}),
        ),
        VisaType.C7: VisaMeta(
            name_en="Visit Visa Penampilan Seni dan Budaya",
            name_id="Visa Kunjungan Penampilan Seni dan Budaya",
            category="Visit Visa",
            purposes=frozenset({Purpose.WORK_EMPLOYEE}),
            duration_days=30,
            extensions=(0, 0),
            min_budget_idr=None,
            notes="Art / cultural performance. Single event, non-extendable.",
            seed_source=SEED,
            duration_source=C_RULES,
        ),
        VisaType.C7A: VisaMeta(
            name_en="Visit Visa Music Performance",
            name_id="Visa Kunjungan Penampilan Musik",
            category="Visit Visa",
            purposes=frozenset({Purpose.WORK_EMPLOYEE}),
            duration_days=30,
            extensions=(0, 0),
            min_budget_idr=None,
            notes="Single music event. Non-extendable.",
            seed_source=SEED,
            duration_source=C_RULES,
        ),
        VisaType.C7B: VisaMeta(
            name_en="Visit Visa Kru Music Performance",
            name_id="Visa Kunjungan Kru Penampilan Musik",
            category="Visit Visa",
            purposes=frozenset({Purpose.WORK_EMPLOYEE}),
            duration_days=30,
            extensions=(0, 0),
            min_budget_idr=None,
            notes="Music crew accompanying C7A performer. Non-extendable.",
            seed_source=SEED,
            duration_source=C_RULES,
        ),
        VisaType.C18: VisaMeta(
            name_en="Visit Visa Foreign Worker Competency Test",
            name_id="Visa Kunjungan Uji Kemampuan Tenaga Kerja Asing",
            category="Visit Visa",
            purposes=frozenset({Purpose.WORK_EMPLOYEE}),
            duration_days=90,
            extensions=(0, 0),
            min_budget_idr=None,
            notes="90-day work trial before committing to E23 KITAS.",
            seed_source=SEED_NB2,
            duration_source=NB2,
        ),
        VisaType.C22A: VisaMeta(
            name_en="Visit Visa Internship Akademik",
            name_id="Visa Kunjungan Pemagangan Akademik",
            category="Visit Visa",
            # Not WORK_EMPLOYEE: the official sheet bars selling goods/services and taking pay or
            # any consideration for work in Indonesia, so it is an internship route, not a work route.
            purposes=frozenset({Purpose.STUDENT}),
            duration_days=180,
            # Official sheet: first stay up to 180 days; extendable by 180 days each time, the whole
            # stay in Indonesia not more than 12 months. 180 + 180 = 360 days fits in 12 months, a
            # second 180-day extension would not, so the sheet allows exactly one extension.
            extensions=(1, 180),
            min_budget_idr=None,
            notes=(
                "Internship at an Indonesian host to meet a foreign academic requirement; sponsor required. "
                "Up to 180 days on first arrival, one 180-day extension, never more than 12 months in all. "
                "Can be converted to a KITAS (ITAS) with the same sponsor. No paid work."
            ),
            seed_source=SEED_NB2,
            duration_source=C22A_OFFICIAL,
        ),
        # ── D-series (Multiple Entry) ─────────────────────────
        # NOTE: see C2 above — D2 shares the same name/name_id (Multiple Entry variant).
        VisaType.D2: VisaMeta(
            name_en="Visit Visa Business",
            name_id="Visa Kunjungan Bisnis",
            category="Multiple Entry",
            purposes=frozenset({Purpose.INVESTOR}),
            duration_days=60,  # per entry
            extensions=(2, 60),  # 60 days per stay; extendable several times up to 180 days in total, official page D2; signed pack: 2 x 60 VERIFIED
            min_budget_idr=None,
            notes="1- or 2-year multiple-entry business. Users who travel in/out.",
            seed_source=SEED_NB2,
            duration_source=NB2,
            fit_tags=frozenset({FitTag.MULTI_ENTRY, FitTag.FREQUENT_TRAVEL}),
        ),
        VisaType.D12: VisaMeta(
            name_en="Visit Visa Pre-Investment",
            name_id="Visa Kunjungan Pra-Investasi",
            category="Multiple Entry",
            purposes=frozenset({Purpose.INVESTOR}),
            duration_days=180,
            extensions=(1, 180),  # one 180-day extension (ruling 2026-11-23)
            min_budget_idr=None,
            notes="Scouting visa: evaluate market before committing to PT PMA. Up to 180 days per entry. One approved extension adds up to 180 days, for up to 360 consecutive days.",
            seed_source=SEED_NB2,
            duration_source=NB2,
            fit_tags=frozenset({FitTag.PRE_PMA, FitTag.MULTI_ENTRY}),
        ),
        # ── E-series (KITAS / Limited Stay) ───────────────────
        VisaType.E23: VisaMeta(
            name_en="Working Visa",
            name_id="Visa Kerja",
            category="KITAS/Limited Stay",
            purposes=frozenset({Purpose.WORK_EMPLOYEE}),
            duration_days=365,
            extensions=(1, 365),
            min_budget_idr=None,
            notes="Employer-sponsored. Requires RPTKA before application.",
            seed_source=SEED,
            duration_source=NB2,
        ),
        # Internal id E23-FREELANCE is stable (DB rows, seeds, pricing keys); the product is
        # commercially called "Impresariat" (owner ruling 2026-10-19). It is an E23 working
        # KITAS, 180-day tier, with a temporary RPTKA, where an IMPRESARIO COMPANY is the
        # sponsor/employer (Permenkumham 22/2023 Pasal 34(1)(b); UU 13/2003 Pasal 42(4)).
        # `purposes` is empty on purpose: it is never ranked from the generic purpose list,
        # only through `recommend_visa(..., activity=WorkActivity.SEMI_INDEPENDENT_ARTS_SPORTS)`.
        VisaType.E23_FREELANCE: VisaMeta(
            name_en="Impresariat KITAS (E23, 180 days, impresario-sponsored)",
            name_id="KITAS Impresariat (E23, 180 hari, disponsori perusahaan impresariat)",
            category="KITAS/Limited Stay",
            purposes=frozenset(),
            duration_days=180,
            extensions=(0, 0),  # machine semantics: no extension planned; the stay is capped by the temporary RPTKA, a further stay is a new application (owner ruling 2026-10-19)
            min_budget_idr=25_800_000,  # Offshore fee lower bound
            notes=(
                "Work/performing arts & sports (DJ, coach, dancer, performer). Sponsored by "
                "Bali Zero acting as impresario company and employer; temporary RPTKA for the specific role. "
                "180-day stay tied to a temporary RPTKA (max 6 months, not extendable); a further stay needs a new application. Not for freelancers invoicing Indonesian clients."
            ),
            seed_source=SEED_NB2,
            duration_source=NB2,
            fit_tags=frozenset({FitTag.IMPRESARIO_SPONSORED}),
        ),
        VisaType.E28A: VisaMeta(
            name_en="Investor Visa",
            name_id="Visa Investor",
            category="KITAS/Limited Stay",
            purposes=frozenset({Purpose.INVESTOR}),
            duration_days=365 * 2,
            # Signed pack seq-29: stay 730 days, extension allowed 365 days each (VERIFIED).
            extensions=(1, 365),
            # Internal budget-band boundary for RANKING only, not a legal threshold: it keeps E28A
            # out of the bands below OVER_500M. The only IDR figure on the official E28A page is
            # the applicant's OWN shareholding of at least Rp10.000.000.000 in the sponsoring
            # company (stated in `notes`); the reason text never prints this boundary.
            min_budget_idr=500_000_000,
            budget_gate_is_ranking_only=True,
            coverage_total_unstated=True,
            notes=(
                "Requires a PT PMA sponsor and your own shareholding of at least IDR 10 billion "
                "in it (official E28A page)."
            ),
            seed_source=SEED,
            duration_source=NB2,
        ),
        VisaType.E30A: VisaMeta(
            name_en="E30A - Student KITAS (Primary & Secondary Education)",
            name_id="Visa Pendidikan Dasar dan Menengah",
            category="KITAS/Limited Stay",
            purposes=frozenset({Purpose.STUDENT}),
            duration_days=365,
            extensions=(1, 365),
            min_budget_idr=None,
            notes=(
                "School-sponsored primary & secondary education "
                "(for university higher education, E30B applies). Valid for programme duration."
            ),
            seed_source=SEED,
            duration_source=NB2,
        ),
        VisaType.E31: VisaMeta(
            name_en="Family Visa",
            name_id="Visa Keluarga",
            category="KITAS/Limited Stay",
            purposes=frozenset({Purpose.FAMILY}),
            duration_days=365,
            extensions=(1, 365),
            min_budget_idr=None,
            notes="Spouse/dependent of KITAS/KITAP holder.",
            seed_source=SEED,
            duration_source=NB2,
        ),
        VisaType.E33: VisaMeta(
            name_en="Second Home Visa",
            name_id="Visa Rumah Kedua",
            category="KITAS/Limited Stay",
            # Empty on purpose: the match wizard has no second-home branch
            # (match_tree.Purpose has no SECOND_HOME tag), so base E33 is
            # never surfaced by recommend_visa — it exists here for the
            # pricing bridge and catalogue completeness only.
            purposes=frozenset(),
            duration_days=365 * 5,
            extensions=(
                1,
                365 * 5,
            ),  # Permenkumham 22/2023 Pasal 113: >=5y first grant -> 10y cumulative cap
            min_budget_idr=500_000_000,  # commercial tier flag, not the legal USD 130k deposit threshold
            notes="Base Second Home (bank route): USD 130,000 own-name deposit at a "
            "state-owned (BUMN) bank, or USD 1,000,000 qualifying completed "
            "strata-title property. First stay permit of up to 5 years, no sponsor; "
            "work or study only after rangkap kegiatan (dual-activity) reporting to "
            "the immigration office that issued the stay permit.",
            seed_source=SEED,
            duration_source=NB2,
            fit_tags=frozenset({FitTag.GOLDEN_VISA}),
        ),
        VisaType.E33E: VisaMeta(
            name_en="Second Home Visa Elderly for 5 Years Golden Visa",
            name_id="Visa Rumah Kedua Lansia Untuk 5 Tahun Golden Visa",
            category="KITAS/Limited Stay",
            purposes=frozenset({Purpose.RETIREMENT}),
            duration_days=365 * 5,
            extensions=(1, 365 * 5),
            min_budget_idr=500_000_000,
            budget_gate_is_ranking_only=True,
            notes=(
                "Golden visa for 55+ retirees (USD 50,000 state-owned BUMN bank deposit "
                "and >= USD 3,000/mo income or allowance). 5-year initial stay, extendable."
            ),
            seed_source=SEED,
            duration_source=NB2,
            fit_tags=frozenset({FitTag.GOLDEN_VISA}),
        ),
        VisaType.E33F: VisaMeta(
            name_en="Second Home Visa Elderly for 1 Year",
            name_id="Visa Rumah Kedua Lansia Untuk 1 Tahun",
            category="KITAS/Limited Stay",
            purposes=frozenset({Purpose.RETIREMENT}),
            duration_days=365,
            extensions=(5, 365),  # 1-year extensions up to the 6-year ITAS total (Permenkumham 22/2023 Pasal 113(1)); the regulation caps the total, not the count; signed pack: 5 x 365
            min_budget_idr=None,
            notes="Standard 55+ retirement (sponsor required). >= USD 3,000/mo income or allowance.",
            seed_source=SEED,
            duration_source=E33F_SOURCE,
        ),
        VisaType.E33G: VisaMeta(
            name_en="Second Home Visa Remote Worker / Digital Nomad Golden Visa",
            name_id="Visa Rumah Kedua Pekerja Jarak Jauh Golden Visa",
            category="KITAS/Limited Stay",
            purposes=frozenset({Purpose.WORK_REMOTE}),
            duration_days=365,
            extensions=(5, 365),  # 1-year extensions up to the 6-year ITAS total (Permenkumham 22/2023 Pasal 113(1)); the regulation caps the total, not the count; signed pack: 5 x 365
            # Band boundary for RANKING only: below it E33G stays listed, ranked lower. The legal
            # condition is the applicant's foreign income (see `notes`), never a budget.
            min_budget_idr=50_000_000,
            budget_gate_is_ranking_only=True,
            budget_never_excludes=True,
            notes="Remote worker employed by a company outside Indonesia. "
            "Bank proof of salary or income of at least USD 60,000 a year.",
            seed_source=SEED,
            duration_source=NB2,
            fit_tags=frozenset({FitTag.FOREIGN_EMPLOYER_SALARY}),
        ),
    }


# VISA_META is built via a function so the Purpose import can be deferred
# (match_tree.py imports from this module → circular import otherwise).
VISA_META: dict[VisaType, VisaMeta] = _build_meta()


# ── Derived dicts — kept for clock.py backwards compatibility ────

DEFAULT_DURATION_DAYS: dict[VisaType, int] = {
    vt: meta.duration_days for vt, meta in VISA_META.items()
}

EXTENSION_POLICY: dict[VisaType, tuple[int, int]] = {
    vt: meta.extensions for vt, meta in VISA_META.items()
}


__all__ = [
    "DEFAULT_DURATION_DAYS",
    "EXTENSION_POLICY",
    "VISA_META",
    "FitTag",
    "VisaMeta",
    "VisaType",
]

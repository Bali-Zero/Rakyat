"""The manpower side of hiring a foreign worker says what PP 34/2021, Permenaker 8/2021 and the pages say.

Sources (saved 2026-12-16): PP 34/2021 (OCR) and Permenaker 8/2021 full texts, the official E23 page
(imigrasi.go.id), the KITAP page for the transition permit. The words IMTA and SPKP appear in neither
regulation; the permit is the Pengesahan RPTKA, asked online on TKA Online.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.rag.kg_enhanced_retrieval import KGEnhancedRetrieval
from backend.services.rag.kg_subgraph_visa import (
    _FALLBACK_RPTKA_STEPS,
    _official_steps,
    check_rptka_requirements_node,
)

ROUTES = KGEnhancedRetrieval.GOLDEN_ROUTES
MANPOWER_ROUTES = ("hire_foreign_worker", "tech_company_digital", "restaurant_foreigner")


def _route_text(route_id: str) -> str:
    r = ROUTES[route_id]
    return "\n".join([r.name, r.description, *r.path, *r.key_conditions])


def _manpower_text() -> str:
    return "\n".join(_route_text(rid) for rid in MANPOWER_ROUTES)


class _Ctx:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *args):
        return None


def _empty_kg_pool():
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.fetch = AsyncMock(return_value=[])
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=_Ctx(conn))
    return pool


def _kitas_state() -> dict:
    return {
        "query": "KITAS work",
        "user_context": {},
        "visa_type": "kitas",
        "purpose": "work",
        "requires_rptka": True,
        "current_entities": [],
        "visited_entities": set(),
        "relationship_chains": [],
        "workflow": None,
    }


async def _rptka_req_with_empty_kg() -> dict:
    state = await check_rptka_requirements_node(_kitas_state(), _empty_kg_pool())
    return state["visa_requirements"][0]


# 1. PP 34/2021 and Permenaker 8/2021: zero hits for "IMTA" and "SPKP" in the full text of both;
# the system is TKA Online (PM art. 1(7)).
def test_no_manpower_text_names_imta_or_spkp():
    text = _manpower_text()
    assert "IMTA" not in text
    assert "SPKP" not in text


# 2. PP art. 2(1) (Indonesians have priority) and art. 12(2)(h) (yearly absorption plan):
# no ratio exists; zero hits for "rasio"/"perbandingan" in PP or PM.
def test_no_ratio_of_indonesian_employees():
    text = _manpower_text()
    assert "10 Indonesian" not in text
    assert "minimum ratio" not in text
    assert "per 1 TKA" not in text


# 3. PP art. 17(1)-(3): 6 months not extendable (temporary), 2 years extendable, 5 years only in a KEK.
@pytest.mark.asyncio
async def test_rptka_term_is_never_five_years_outside_a_kek():
    assert "max 5 years" not in _manpower_text()
    req = await _rptka_req_with_empty_kg()
    assert "max 5 years" not in req["validity"]
    assert "6 months" in req["validity"]
    assert "2 years" in req["validity"]


# 4. PP art. 14(5) and 23(5): the DKPTKA is paid before the approval is issued; the name is
# DKPTKA (PP art. 1(7)), not DKP-TKA.
@pytest.mark.asyncio
async def test_fund_is_paid_before_the_approval():
    for steps in (ROUTES["hire_foreign_worker"].path, list(_FALLBACK_RPTKA_STEPS)):
        pay = [i for i, s in enumerate(steps) if "DKPTKA" in s]
        approval = [i for i, s in enumerate(steps) if "Pengesahan RPTKA" in s]
        assert pay and approval, "the steps must name the fund and the approval"
        assert max(pay) < min(approval)
        assert "DKP-TKA" not in "\n".join(steps)


# 5. PM art. 35(1) ("US$100 ... per jabatan per orang per bulan") and art. 36(1) ("dibayarkan di muka").
def test_fund_amount_and_basis():
    conditions = "\n".join(ROUTES["hire_foreign_worker"].key_conditions)
    assert "USD 100 per position per person per month" in conditions
    assert "in advance" in conditions


# 6. E23 page: the sponsor applies at evisa.imigrasi.go.id (E23:85) with the work authorization
# (E23:92); the ITAS and re-entry permit are issued automatically at the checkpoint (E23:96).
def test_sponsor_applies_for_the_visa_and_the_stay_permit_is_issued_at_the_checkpoint():
    path = "\n".join(ROUTES["hire_foreign_worker"].path)
    assert "as sponsor" in path
    assert "evisa.imigrasi.go.id" in path
    assert "issued automatically" in path
    assert "Worker applies" not in path
    assert "converts" not in path


# 7. PP art. 7(3): the counterpart rule does not apply to directors and commissioners, heads of a
# representative office, foundation boards and temporary work.
def test_pendamping_has_its_exceptions():
    counterparts = [
        c
        for c in ROUTES["hire_foreign_worker"].key_conditions
        if "pendamping" in c or "counterpart" in c
    ]
    assert counterparts, "a condition must name the Indonesian counterpart"
    assert any("except" in c and "temporary work" in c for c in counterparts)


# 8. No "replaces IMTA" attribution (the revoked Perpres 20/2018 art. 9 already made the approval
# the permit), no OSS portal (no text names it), no "2-4 weeks" (no article states a total time;
# PP art. 13(2) and 14(4) give 2 working days per check).
@pytest.mark.asyncio
async def test_fallback_steps_do_not_say_rptka_replaces_imta_and_have_no_oss_or_weeks():
    joined = "\n".join(_FALLBACK_RPTKA_STEPS)
    assert "IMTA" not in joined
    assert "OSS" not in joined
    assert "2-4 weeks" not in joined
    req = await _rptka_req_with_empty_kg()
    assert "2-4 weeks" not in req["duration"]


# _official_steps: the first step rests on PP 34/2021 art. 6(1) (every employer of a foreign worker
# needs the approved plan) and art. 19(1) (exemptions), so it must cover every work KITAS, not E23 only.
def test_work_permit_step_speaks_to_every_work_kitas():
    permit = dict(_official_steps("kitas"))["work_permit"]
    assert "for an employer (E23)" in permit
    assert "commissioner or director (E25A, E25B)" in permit
    assert "crew (E26)" in permit
    assert "religious worker (E27)" in permit


def test_work_permit_step_names_the_exemptions_of_article_19():
    # PP art. 19(1)(a) with Permenaker 8/2021 art. 30 and 31(1): directors/commissioners whose
    # shareholding meets the investment rules; (b) diplomatic and consular staff.
    permit = dict(_official_steps("kitas"))["work_permit"]
    assert "exempt" in permit
    assert "shareholding meets the investment rules" in permit
    assert "art. 19(1)" in permit
    # and the pages say the non-work KITAS do not go through it
    assert "visas do not ask for it" in permit


def test_transition_permit_is_named_for_a_visa_on_arrival():
    # KITAP page: a VoA-based visit permit cannot be changed directly, but its holder can use the
    # "Izin Tinggal Kunjungan dalam rangka Peralihan" (bridging visa), which can be changed to an ITAS.
    inside = dict(_official_steps("kitas"))["kitas_from_visit"]
    assert "Not directly from a visa on arrival" in inside
    assert "from a visa on arrival the way is the transition permit" in inside
    assert "Peralihan" in inside


def test_evisa_step_does_not_promise_a_page_for_every_code():
    # Codes without an official page (E25A, E25B, E26, E27) cannot "say" who applies.
    visa = dict(_official_steps("kitas"))["evisa_kitas"]
    assert "evisa.imigrasi.go.id" in visa
    assert "where the code has an official page" in visa


# PP art. 8(1), 10, 11(1), 12(1) and (2), 17(2)-(3), 25 to 27; PM art. 35(3): the sentences a client acts on.
def test_the_hire_route_keeps_the_limits_the_law_writes():
    route = ROUTES["hire_foreign_worker"]
    path, conditions = "\n".join(route.path), "\n".join(route.key_conditions)
    assert "how many workers, for which positions and for how long" in path
    assert "BPJS Ketenagakerjaan) if the work lasts more than 6 months" in path
    assert "insurance policy if it lasts less" in path
    assert "at least 30 working days before it ends" in path
    assert "unless the worker is on the exempt list below" in path
    assert "personnel (HR) positions and two positions in one company are banned" in conditions
    assert "Indonesian workers come first in every position" in conditions
    assert "under one month pays one full month" in conditions
    # PM art. 35(2)
    assert "not owed by government bodies, foreign missions, international bodies" in conditions
    assert "social and religious institutions and some education posts" in conditions
    assert "up to 6 months and cannot be extended for temporary work" in conditions
    assert "up to 2 years, extendable, for work over 6 months" in conditions
    assert "up to 5 years only in a special economic zone (KEK)" in conditions


# PP art. 12(2)(d): the plan states the number of workers, so one plan can cover several.
def test_one_plan_covers_more_than_one_worker():
    assert "for each foreign" not in _manpower_text()


# PP art. 19(1)(a) and art. 13(2), 14(4).
@pytest.mark.asyncio
async def test_the_rptka_requirement_names_who_is_exempt_and_the_two_terms_of_the_ministry():
    req = await _rptka_req_with_empty_kg()
    assert "whose shareholding meets the investment rules" in req["exemption"]
    assert "2 working days" in req["duration"]
    assert "no total time" in req["duration"]

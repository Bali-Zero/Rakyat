"""What the journeys and the renewal rules say about hiring a foreigner.

1. The permit of today is the approved RPTKA (PP 34/2021 art. 1 no. 5; before it Perpres 20/2018 art. 9): no text asks for an
   IMTA. The ids of steps, rules and document types keep their old names: other code reads them.
2. A director or commissioner is never told to be exempt without the condition of PP 34/2021 art. 19(1)(a), and no
   threshold in figures is given: the law has none there.
3. A step whose duration has no source has none, and a total that needs it is not known: never a partial sum.
4. No text says that the RPTKA is usually renewed together with the KITAS.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest

from backend.services.compliance.renewal_rules import RENEWAL_RULES
from backend.services.journey.journey_templates import JourneyTemplatesService
from backend.services.misc.client_journey_orchestrator import ClientJourneyOrchestrator

TEMPLATES = {
    "service": JourneyTemplatesService.JOURNEY_TEMPLATES,
    "orchestrator": ClientJourneyOrchestrator.JOURNEY_TEMPLATES,
}
NO_KNOWN_DURATION = {
    "director_kitas",
    "imta_application",
    "kitas_application",
    "visa_approval",
    "kitas_card",
}
SOURCES = sorted(TEMPLATES)


def _steps(source: str) -> list[dict]:
    return [s for t in TEMPLATES[source].values() for s in t["steps"]]


def _shown(step: dict) -> str:
    return " | ".join([step["title"], step["description"], *step["required_documents"]])


@pytest.mark.parametrize("source", SOURCES)
def test_no_shown_text_of_a_journey_asks_for_an_imta(source):
    assert not [_shown(s) for s in _steps(source) if re.search(r"\bimta\b", _shown(s), re.I)]


@pytest.mark.parametrize("source", SOURCES)
def test_the_permit_step_keeps_its_id_and_names_the_rptka(source):
    step = next(s for s in _steps(source) if s["step_id"] == "imta_application")
    assert step["title"] == "RPTKA Approval" and "(RPTKA)" in step["description"]


@pytest.mark.parametrize("source", SOURCES)
def test_the_director_is_told_the_condition_and_no_figure(source):
    step = next(s for s in _steps(source) if s["step_id"] == "director_kitas")
    line = next(d for d in step["required_documents"] if "RPTKA" in d)
    assert "may be exempt when they hold the shareholding the law requires" in line
    assert "PP 34/2021 art. 19" in line and "we check the case" in line
    assert not re.search(r"%|percent|IDR|Rp|billion|miliar", line)


@pytest.mark.parametrize("source", SOURCES)
def test_the_steps_without_a_source_have_no_duration_and_the_others_keep_theirs(source):
    for step in _steps(source):
        if step["step_id"] in NO_KNOWN_DURATION:
            assert "estimated_duration_days" not in step, step["step_id"]
        else:
            assert step["estimated_duration_days"] > 0, step["step_id"]


@pytest.mark.parametrize("template", ["pt_pma_setup", "kitas_application"])
def test_a_journey_with_a_step_of_unknown_duration_gives_no_days_and_no_date(template):
    orchestrator = ClientJourneyOrchestrator()
    journey = orchestrator.create_journey(template, "client-1")
    assert journey.estimated_completion is None
    assert orchestrator.get_progress(journey.journey_id)["estimated_days_remaining"] is None


def test_a_journey_whose_durations_are_all_known_still_gives_the_sum_and_the_date():
    orchestrator = ClientJourneyOrchestrator()
    journey = orchestrator.create_journey("property_purchase", "client-1")
    days = sum(s.estimated_duration_days for s in journey.steps)
    assert orchestrator.get_progress(journey.journey_id)["estimated_days_remaining"] == days > 0
    end = datetime.fromisoformat(journey.estimated_completion)
    assert abs(end - datetime.now(tz=timezone.utc) - timedelta(days=days)) < timedelta(minutes=5)


def test_the_days_left_come_back_once_the_step_of_unknown_duration_is_done():
    orchestrator = ClientJourneyOrchestrator()
    steps = [
        {"step_id": "permit", "title": "Permit"},
        {"step_id": "visit", "title": "Visit", "estimated_duration_days": 3},
    ]
    journey = orchestrator.create_journey("custom", "client-1", custom_steps=steps)
    assert orchestrator.get_progress(journey.journey_id)["estimated_days_remaining"] is None
    orchestrator.start_step(journey.journey_id, "permit")
    orchestrator.complete_step(journey.journey_id, "permit")
    assert orchestrator.get_progress(journey.journey_id)["estimated_days_remaining"] == 3


@pytest.mark.parametrize(
    ("rule", "words"),
    [
        ("kitas_working_extend", "check the approved RPTKA of the employer too"),
        ("imta_annual_renewal", "the employer's permit to employ a foreign worker"),
    ],
)
def test_the_note_of_a_work_rule_has_no_bundle_no_days_and_no_imta(rule, words):
    note = RENEWAL_RULES[rule].notes
    assert words in note
    assert not re.search(r"bundle|\bimta\b|annual|\d+ (working )?days|usually", note, re.I)

import inspect
import re

from backend.tests.unit.services.crm.pilot_payload import (
    COMPANY_NAME,
    PERSON_A,
    PERSON_B,
    TAX_MEMBER_NAME,
    synthetic_payload,
)


def _build():
    from backend.services.crm.tax_company_pilot import TaxCompanyPilotMap

    return TaxCompanyPilotMap.model_validate(synthetic_payload())


def test_map_validates_a_synthetic_payload() -> None:
    pilot_map = _build()

    assert pilot_map.company.name == COMPANY_NAME
    assert pilot_map.tax_member.name == TAX_MEMBER_NAME
    assert pilot_map.read_only is True
    assert pilot_map.primary_entry == "person"
    assert pilot_map.workspace_mode == "team_read_only"
    assert {person.name for person in pilot_map.persons} == {PERSON_A, PERSON_B}


def test_person_dossiers_are_built_from_the_payload() -> None:
    pilot_map = _build()

    assert {dossier.person_name for dossier in pilot_map.person_dossiers} == {PERSON_A, PERSON_B}
    assert all(dossier.company_name == COMPANY_NAME for dossier in pilot_map.person_dossiers)
    unconfirmed = next(d for d in pilot_map.person_dossiers if d.person_name == PERSON_B)
    assert unconfirmed.next_action == (
        "Confirm the family or business relationship before nesting files."
    )


def test_evidence_stories_are_built_from_the_payload() -> None:
    pilot_map = _build()

    assert len(pilot_map.evidence_stories) == len(pilot_map.persons)
    story = next(item for item in pilot_map.evidence_stories if item.person_name == PERSON_A)
    assert story.relationship_path == [PERSON_A, COMPANY_NAME, f"Tax: {TAX_MEMBER_NAME}"]
    assert story.portal_rule == "Client portal: download approved documents only."
    assert story.team_rule == "Team workspace: open Drive evidence and shortcuts from kita."
    assert any(
        item.label == "Person file"
        and item.source_url == "https://drive.google.com/drive/folders/folder-alpha"
        for item in story.evidence_items
    )
    assert all(item.audience == "team" for item in story.evidence_items)


def test_readiness_actions_and_business_story_are_built() -> None:
    pilot_map = _build()

    assert pilot_map.next_best_actions
    assert pilot_map.readiness is not None
    assert pilot_map.readiness.status in {"ready", "needs_review", "blocked"}
    assert 0 <= pilot_map.readiness.score <= 100
    assert PERSON_A in pilot_map.business_story[0]
    assert pilot_map.business_story[-1] == (
        "Client portal access stays document-download only; Drive review remains a team workflow."
    )


def test_module_carries_no_embedded_pilot_data() -> None:
    from backend.services.crm import tax_company_pilot

    assert not hasattr(tax_company_pilot, "PILOT_MAPS")
    source = inspect.getsource(tax_company_pilot)
    literals = re.findall(r"\"([^\"\n]*)\"|'([^'\n]*)'", source)
    google_id_shaped = [
        text for pair in literals for text in pair if re.search(r"[A-Za-z0-9_-]{25,}", text)
    ]
    assert google_id_shaped == []

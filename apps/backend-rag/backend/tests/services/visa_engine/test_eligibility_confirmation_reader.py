"""Public request compatibility during the staged eligibility interview rollout."""

import pytest
from pydantic import ValidationError

from backend.services.visa_engine.api_models import VisaOracleEvaluateRequest
from backend.tests.services.visa_engine import _gold_fixtures as fixtures

FIELDS = ("work.foreign_employment_agreement_confirmed", "family.sponsor_golden_visa_confirmed")


def test_old_requests_preserve_unasked_status():
    body = fixtures.applicant_facts().model_dump(mode="json", by_alias=True)
    for field in FIELDS:
        body["facts"].pop(field)
    request = VisaOracleEvaluateRequest.model_validate(body)
    values = request.applicant_facts().facts.model_dump(mode="json", by_alias=True)
    for field in FIELDS:
        assert values[field] == {"status": "UNKNOWN", "reason": "NOT_ASKED"}


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("value", [False, True])
def test_explicit_answers_survive_the_public_reader(field, value):
    body = fixtures.applicant_facts().model_dump(mode="json", by_alias=True)
    body["facts"][field] = {"status": "KNOWN", "value": value}
    request = VisaOracleEvaluateRequest.model_validate(body)
    assert (
        request.applicant_facts().facts.model_dump(mode="json", by_alias=True)[field]
        == body["facts"][field]
    )


@pytest.mark.parametrize("field", FIELDS)
def test_known_answers_require_a_value(field):
    body = fixtures.applicant_facts().model_dump(mode="json", by_alias=True)
    body["facts"][field] = {"status": "KNOWN"}
    with pytest.raises(ValidationError):
        VisaOracleEvaluateRequest.model_validate(body)

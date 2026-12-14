"""Negative tests for ``VisaOracleEvaluateResponse._check_projection_integrity``.

Each guilt case starts from the real ``offshore_work`` walk over the highest signed
production pack (E23 quoted AVAILABLE, E33B unpriced CONTACT_REQUIRED with no quote)
and changes one thing so only one projection guard fails.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import json
import re
import uuid
from datetime import datetime
from typing import Any

import pytest
from pydantic import ValidationError

from backend.scripts.visa_engine.gold_replay_driver import (
    _REPOSITORY_PRODUCTION_SIGNING_KEYS,
    build_persona_request,
)
from backend.services.visa_engine import evaluate_path, shadow
from backend.services.visa_engine.api_models import VisaOracleEvaluateResponse
from backend.services.visa_engine.enums import DecisionState
from backend.tests.services.visa_engine.test_e23_family_pricing import (  # noqa: F401
    _WALK_OFFSHORE_WORK,
    _read_json,
    _SignedPack,
    signed,
)
from backend.tests.services.visa_engine.test_evaluator_gold import Persona


@pytest.fixture(scope="module")
def evaluate_body(signed: _SignedPack) -> dict[str, Any]:
    """One valid ``run_evaluation`` body on the real pack, catalogue and pricing service."""

    async def _binding(
        pool: object, *, environment: str, effective_at: datetime, observed_at: datetime
    ) -> shadow._PackBinding:
        return shadow._PackBinding(
            rule_pack_id=uuid.uuid5(uuid.NAMESPACE_URL, signed.path.name),
            ruleset_activation_id=uuid.uuid4(),
            environment="PRODUCTION",
            raw_envelope=signed.envelope,
        )

    async def _save(pool: object, **kwargs: Any) -> None:
        pass

    async def _retention(*args: object, **kwargs: object) -> bool:
        return True

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(evaluate_path.EVALUATE_MODE_ENV, "ENFORCE")
        patch.setenv(evaluate_path.EVALUATE_ENVIRONMENT_ENV, "PRODUCTION")
        patch.setenv(
            "VISA_ENGINE_TRUST_STORE_KEYS_JSON",
            json.dumps(list(_REPOSITORY_PRODUCTION_SIGNING_KEYS)),
        )
        # Throwaway, test-only HMAC key (not a credential) for the PRODUCTION sealing path.
        patch.setenv(
            "VISA_ENGINE_FACTS_FINGERPRINT_KEYS_JSON",
            json.dumps(
                [
                    {
                        "kid": "projection-integrity-throwaway",
                        "secret": base64.urlsafe_b64encode(b"\x07" * 32).rstrip(b"=").decode(),
                        "environment": "PRODUCTION",
                        "valid_from": "2020-01-01T00:00:00+00:00",
                    }
                ]
            ),
        )
        patch.setattr(evaluate_path, "_resolve_active_pack_binding", _binding)
        patch.setattr(evaluate_path, "_save_evaluate_decision", _save)
        patch.setattr(evaluate_path, "active_retention_policy_available", _retention)

        walk = _read_json(_WALK_OFFSHORE_WORK)
        persona = Persona(
            id=0,
            label=walk["label"],
            overrides=walk["overrides"],
            expected_state=DecisionState.NEEDS_INPUT,
        )
        return asyncio.run(
            evaluate_path.run_evaluation(
                object(),
                facts=build_persona_request(persona).applicant_facts(),
                traffic_source="real",
                request_category_hint=None,
                request_trace="trace-projection-integrity",
                evaluation_time=signed.signed_at,
            )
        )


@pytest.fixture
def body(evaluate_body: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(evaluate_body)


def _assert_only_projection_error(
    excinfo: pytest.ExceptionInfo[ValidationError], message: str
) -> None:
    errors = excinfo.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == ()
    assert errors[0]["msg"] == f"Value error, {message}"


def test_untouched_evaluate_body_validates(body: dict[str, Any]) -> None:
    response = VisaOracleEvaluateResponse.model_validate(body)
    assert [str(c.product_code) for c in response.decision.candidates] == ["E23", "E33B"]
    assert [str(q.product_code) for q in response.decision.quotes] == ["E23"]


def test_display_candidates_out_of_decision_order_are_refused(body: dict[str, Any]) -> None:
    body["display"]["candidates"].reverse()
    message = "display candidates must exactly match decision candidate order"
    with pytest.raises(ValidationError, match=re.escape(message)) as excinfo:
        VisaOracleEvaluateResponse.model_validate(body)
    _assert_only_projection_error(excinfo, message)


def test_duplicate_source_record_ids_are_refused(body: dict[str, Any]) -> None:
    body["sources"].append(copy.deepcopy(body["sources"][0]))
    message = "sources must have unique source_record_id values"
    with pytest.raises(ValidationError, match=re.escape(message)) as excinfo:
        VisaOracleEvaluateResponse.model_validate(body)
    _assert_only_projection_error(excinfo, message)


def test_duplicate_decision_quote_product_version_ids_are_refused(body: dict[str, Any]) -> None:
    body["decision"]["quotes"].append(copy.deepcopy(body["decision"]["quotes"][0]))
    message = "decision quotes must have unique product_version_id values"
    with pytest.raises(ValidationError, match=re.escape(message)) as excinfo:
        VisaOracleEvaluateResponse.model_validate(body)
    _assert_only_projection_error(excinfo, message)


def test_unquoted_candidate_claiming_a_price_is_refused(body: dict[str, Any]) -> None:
    # E33B already has no decision quote; UNAVAILABLE needs no catalogue hashes on CandidatePricingDTO.
    e33b = next(c for c in body["display"]["candidates"] if c["product_code"] == "E33B")
    e33b["pricing"]["status"] = "UNAVAILABLE"
    message = "a candidate without a quote cannot claim a price"
    with pytest.raises(ValidationError, match=re.escape(message)) as excinfo:
        VisaOracleEvaluateResponse.model_validate(body)
    _assert_only_projection_error(excinfo, message)


def test_display_pricing_status_disagreeing_with_quote_is_refused(body: dict[str, Any]) -> None:
    e23 = next(c for c in body["display"]["candidates"] if c["product_code"] == "E23")
    e23["pricing"]["status"] = "UNKNOWN"
    message = "display pricing status must match the decision quote"
    with pytest.raises(ValidationError, match=re.escape(message)) as excinfo:
        VisaOracleEvaluateResponse.model_validate(body)
    _assert_only_projection_error(excinfo, message)


def test_display_pricing_reason_disagreeing_with_quote_is_refused(body: dict[str, Any]) -> None:
    e23 = next(c for c in body["display"]["candidates"] if c["product_code"] == "E23")
    e23["pricing"]["reason_code"] = "PRICING_ROW_MISSING"
    message = "display pricing reason must match the decision quote"
    with pytest.raises(ValidationError, match=re.escape(message)) as excinfo:
        VisaOracleEvaluateResponse.model_validate(body)
    _assert_only_projection_error(excinfo, message)

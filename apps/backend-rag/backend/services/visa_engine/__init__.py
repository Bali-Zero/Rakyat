"""Visa Oracle v2 rule engine: the deterministic recommendation authority.

Qdrant and LLMs may explain a persisted decision; they never determine
eligibility, candidates, rank, or price (spec §0 binding decision #2).
Design sources: ``research/visa/2026-07-17-visa-oracle-v2-round2-codex-engine-
concretization.md`` and ``docs/plans/2026-07-17-visa-oracle-v2/00-product-
design.md``.

Live surfaces. This package is not dormant: it backs the public
``POST /api/visa-oracle/evaluate`` endpoint (``app/routers/visa_oracle_evaluate.py``,
listed in ``app/auth/public_endpoints.py``, with its own bucket in
``middleware/rate_limiter.py``), which the mouth calls from
``visa-oracle/_lib/evaluation-client.ts``. ``evaluate_path.py`` is the backing
read-path, and its docstring is the reference for the rollout switch
``VISA_ENGINE_EVALUATE_MODE`` (OFF, SHADOW or ENFORCE): which mode a deployment
runs is an environment setting, not something this docstring can state.
``shadow.py`` is the MATCH-surface audit twin, whose response is never rendered.

Where things live:

- contracts and vocabulary: ``models.py``, ``api_models.py``, ``enums.py``,
  ``ast.py``, ``errors.py``, ``schema_export.py``;
- facts: ``fact_registry.py``;
- the Law projection of visa products: ``families/`` and its in-process view
  ``law_projection.py``;
- rule packs: ``compiler.py`` (static validation), ``bundle.py`` (signing and
  verification), ``claim_ledger.py`` and ``source_read_ledger.py``
  (doctrine evidence);
- evaluation: ``evaluator.py``, ``trace.py``, ``decision_seal.py``;
- pricing, catalogue and durations: ``pricing_adapter.py``,
  ``documentation_catalog.py``, ``processing_times.py``, ``sold_durations.py``,
  ``holiday_coverage.py``;
- request path and persistence: ``evaluate_path.py``, ``idempotency.py``,
  ``crypto.py``, ``repository.py``;
- privacy and retention: ``privacy_policy.py``, ``retention.py``;
- shadow audit and promotion evidence: ``shadow.py``, ``shadow_evidence.py``.

Each module's own docstring says what it guarantees and what it defers.
"""

from __future__ import annotations

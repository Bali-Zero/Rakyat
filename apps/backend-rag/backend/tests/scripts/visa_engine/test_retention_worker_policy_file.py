"""The retention worker takes ``--policy-file`` and fails clearly without one.

Mirrors ``register_privacy_policy._parse_args``: the default policy path is
resolved lazily, only for the VISA_DECISION scope, because in the deployed
image ``default_policy_path()`` raises ``IndexError`` (``docs/`` is not copied).
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.scripts.visa_engine import retention_worker
from backend.services.visa_engine import retention


def _raise_index_error() -> Path:
    raise IndexError("no such ancestor")


def test_visa_decision_scope_without_policy_file_names_the_flag_on_index_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(retention_worker, "default_policy_path", _raise_index_error)
    with pytest.raises(SystemExit) as excinfo:
        retention_worker._parse_args([])
    assert excinfo.value.code == 2
    err = capsys.readouterr().err
    assert "--policy-file" in err
    assert "Traceback" not in err


def test_visa_decision_scope_without_policy_file_names_the_flag_on_missing_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(retention_worker, "default_policy_path", lambda: tmp_path / "absent.json")
    with pytest.raises(SystemExit) as excinfo:
        retention_worker._parse_args([])
    assert excinfo.value.code == 2
    assert "--policy-file" in capsys.readouterr().err


def test_garuda_only_scope_never_needs_a_policy_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(retention_worker, "default_policy_path", _raise_index_error)
    scope = next(iter(retention_worker.SCOPE_PURGE_FUNCTIONS))
    args = retention_worker._parse_args(["--scope", scope])
    assert args.scope == [scope]
    assert args.policy_file is None


def test_explicit_policy_file_skips_the_default_resolution(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(retention_worker, "default_policy_path", _raise_index_error)
    policy = tmp_path / "policy.json"
    policy.write_text("{}")
    args = retention_worker._parse_args(["--policy-file", str(policy)])
    assert args.policy_file == str(policy)


@pytest.mark.asyncio
async def test_run_retention_cycle_threads_the_policy_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    policy = tmp_path / "policy.json"
    approved = SimpleNamespace(
        policy_id="visa-oracle-privacy-v1",
        decision_retention_days=30,
        idempotency_retention_hours=24,
        legal_hold_review_interval_days=30,
        retention_anchor="EVALUATED_AT",
        approved_by="zero",
    )
    loader = MagicMock(return_value=approved)
    monkeypatch.setattr(retention_worker, "load_approved_privacy_policy", loader)
    monkeypatch.setattr(
        retention_worker,
        "_active_policy",
        AsyncMock(
            return_value=retention_worker.ActiveRetentionPolicy(
                policy_version="visa-oracle-privacy-v1",
                retention_interval=timedelta(days=30),
                idempotency_retention_interval=timedelta(hours=24),
                legal_hold_review_interval=timedelta(days=30),
                retention_anchor="EVALUATED_AT",
                approved_by="zero",
            )
        ),
    )
    evidence = SimpleNamespace(expired_rows=0, expired_held_rows=0, max_lag_seconds=0)
    monkeypatch.setattr(retention, "decision_retention_evidence", AsyncMock(return_value=evidence))
    monkeypatch.setattr(
        retention, "idempotency_retention_evidence", AsyncMock(return_value=evidence)
    )

    await retention_worker.run_retention_cycle(
        object(),  # type: ignore[arg-type]
        apply=False,
        limit=1_000,
        max_batches=1,
        requested_by="synthetic-policy-file-test",
        max_lag_seconds=3_600,
        policy_path=policy,
    )

    loader.assert_called_once_with(policy)

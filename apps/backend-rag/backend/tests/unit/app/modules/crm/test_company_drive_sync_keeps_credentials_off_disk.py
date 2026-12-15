"""The company Drive sync keeps the service-account key in memory.

The handler used to write ``GOOGLE_CREDENTIALS_JSON`` to a ``delete=False``
temporary file on every call and never unlink it: one key file per call, left
on disk. Here the credentials are built from the parsed JSON, so nothing
touches the disk; every tempfile the run might create is redirected into
``tmp_path`` and asserted empty. Synthetic values only.
"""

from __future__ import annotations

import tempfile
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from backend.app.modules.crm import company_router
from backend.tests.unit.app.modules.crm.test_the_company_drive_sync_does_not_hold_the_loop import (
    COMPANY,
    _Database,
    _Drive,
)

pytestmark = pytest.mark.asyncio

SA_JSON = '{"type": "service_account", "project_id": "synthetic"}'
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


class _Credentials:
    """Stands in for google.oauth2.service_account.Credentials and records calls."""

    def __init__(self) -> None:
        self.info_calls: list[tuple[dict[str, Any], list[str]]] = []
        self.file_calls: list[tuple[str, list[str]]] = []

    def from_service_account_info(self, info: dict[str, Any], scopes: list[str]) -> MagicMock:
        self.info_calls.append((info, scopes))
        return MagicMock(name="credentials")

    def from_service_account_file(self, path: str, scopes: list[str]) -> MagicMock:
        self.file_calls.append((path, scopes))
        return MagicMock(name="credentials")


@pytest.fixture
def creds(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> _Credentials:
    from google.oauth2 import service_account
    from googleapiclient import discovery

    # Any tempfile the run creates lands in tmp_path, so the leak is observable.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setenv("GOOGLE_CREDENTIALS_JSON", SA_JSON)
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    stand_in = _Credentials()
    monkeypatch.setattr(
        service_account.Credentials, "from_service_account_info", stand_in.from_service_account_info
    )
    monkeypatch.setattr(
        service_account.Credentials, "from_service_account_file", stand_in.from_service_account_file
    )
    monkeypatch.setattr(discovery, "build", _Drive(hold=0.0).build)
    monkeypatch.setattr(company_router, "_require_company_editor", AsyncMock())
    return stand_in


async def _sync() -> dict[str, Any]:
    return await company_router.sync_company_drive_folder(
        company_id=COMPANY, db=_Database(), current_user={"email": "staff@example.test"}
    )


async def test_three_successive_syncs_leave_no_key_file_on_disk(
    creds: _Credentials, tmp_path: Any
) -> None:
    for _ in range(3):
        await _sync()

    assert list(tmp_path.iterdir()) == []
    assert len(creds.info_calls) == 3
    for info, scopes in creds.info_calls:
        assert info == {"type": "service_account", "project_id": "synthetic"}
        assert scopes == SCOPES
    assert creds.file_calls == []


async def test_a_listing_that_fails_still_leaves_no_key_file_on_disk(
    creds: _Credentials, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    drive = _Drive(hold=0.0, fail_on_list=True)
    from googleapiclient import discovery

    monkeypatch.setattr(discovery, "build", drive.build)

    with pytest.raises(HTTPException) as refused:
        await _sync()

    assert refused.value.status_code == 503
    assert list(tmp_path.iterdir()) == []


async def test_malformed_credentials_json_is_a_503_and_leaves_no_key_file_on_disk(
    creds: _Credentials, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOOGLE_CREDENTIALS_JSON", "{not json")
    drive = _Drive(hold=0.0)
    from googleapiclient import discovery

    monkeypatch.setattr(discovery, "build", drive.build)

    with pytest.raises(HTTPException) as refused:
        await _sync()

    assert refused.value.status_code == 503
    assert refused.value.detail.startswith("Drive auth error:")
    assert list(tmp_path.iterdir()) == []


async def test_a_credentials_path_variable_still_builds_from_that_file(
    creds: _Credentials, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GOOGLE_CREDENTIALS_JSON", raising=False)
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/nonexistent/zz-credentials.json")
    drive = _Drive(hold=0.0)
    from googleapiclient import discovery

    monkeypatch.setattr(discovery, "build", drive.build)

    await _sync()

    assert creds.file_calls == [("/nonexistent/zz-credentials.json", SCOPES)]
    assert creds.info_calls == []
    assert list(tmp_path.iterdir()) == []

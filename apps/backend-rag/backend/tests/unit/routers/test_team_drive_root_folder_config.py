"""GET /api/drive/status takes its root folder and quota label from configuration.

No network: the drive object is a fake and the settings object is patched.
"""

from __future__ import annotations

from typing import Any

import pytest

from backend.app.core.config import settings
from backend.app.routers.team_drive import drive_status

FAKE_ROOT_ID = "FAKE_ROOT_FOLDER_0001"
USER = {"email": "team@example.test", "role": "admin"}


class _Drive:
    service_account_available = True

    def __init__(self, *, generic_fails: bool, root_ok: bool = True) -> None:
        self.generic_fails = generic_fails
        self.root_ok = root_ok
        self.calls: list[str | None] = []

    async def list_files(
        self, user_email: str | None = None, folder_id: str | None = None, page_size: int = 50
    ) -> dict[str, Any]:
        self.calls.append(folder_id)
        if folder_id is None and self.generic_fails:
            raise RuntimeError("no access to the implicit root")
        if folder_id is not None and not self.root_ok:
            raise RuntimeError("no access to the configured root")
        return {"files": [{"id": "f1"}]}


@pytest.mark.asyncio
async def test_root_folder_set_is_probed_and_reported(monkeypatch) -> None:
    monkeypatch.setattr(settings, "team_drive_root_folder_id", FAKE_ROOT_ID)
    drive = _Drive(generic_fails=True)

    result = await drive_status(current_user=USER, drive=drive)

    assert drive.calls == [None, FAKE_ROOT_ID]
    assert result["root_folder_id"] == FAKE_ROOT_ID
    assert result["files_accessible"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("unset", [None, "", "   "])
async def test_root_folder_unset_skips_probe_and_reports_null(monkeypatch, unset) -> None:
    monkeypatch.setattr(settings, "team_drive_root_folder_id", unset)
    drive = _Drive(generic_fails=True)

    result = await drive_status(current_user=USER, drive=drive)

    assert drive.calls == [None]
    assert result["root_folder_id"] is None
    assert result["files_accessible"] is False
    assert result["status"] == "connected"


@pytest.mark.asyncio
async def test_quota_label_comes_from_settings_and_default_names_no_mailbox(monkeypatch) -> None:
    drive = _Drive(generic_fails=False)

    monkeypatch.setattr(settings, "team_drive_quota_label", "Workspace quota (label from env)")
    result = await drive_status(current_user=USER, drive=drive)
    assert result["quota_info"] == "Workspace quota (label from env)"

    default = type(settings).model_fields["team_drive_quota_label"].default
    assert default == "Workspace quota"
    assert "@" not in default

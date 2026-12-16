"""The NotebookLM backup job takes its Drive root folder from the environment.

Unset or malformed fails closed before any NLM or Drive call.
"""

from __future__ import annotations

import pytest

from backend.services.backup import nlm_drive_backup as mod

ENV = "NLM_BACKUP_ROOT_FOLDER_ID"
FAKE_ROOT_ID = "FAKE_BACKUP_ROOT_0001"


def test_valid_env_value_is_returned(monkeypatch) -> None:
    monkeypatch.setenv(ENV, FAKE_ROOT_ID)
    assert mod._backup_root_folder_id() == FAKE_ROOT_ID


@pytest.mark.parametrize("bad", ["", "short", "../about", "a" * 129, FAKE_ROOT_ID + "\n", "has space 00001"])
def test_invalid_env_value_raises(monkeypatch, bad) -> None:
    monkeypatch.setenv(ENV, bad)
    with pytest.raises(mod.BackupError):
        mod._backup_root_folder_id()


def test_unset_env_raises(monkeypatch) -> None:
    monkeypatch.delenv(ENV, raising=False)
    with pytest.raises(mod.BackupError):
        mod._backup_root_folder_id()


@pytest.mark.parametrize("value", [None, "short"])
def test_run_backup_fails_closed_before_any_call(monkeypatch, value) -> None:
    if value is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, value)

    def _boom(*args, **kwargs):
        raise AssertionError("no credential, Drive or NLM call before the root id is valid")

    for name in ("_load_oauth_credentials", "_mint_access_token", "_nlm_list_notebooks", "_drive_get"):
        monkeypatch.setattr(mod, name, _boom)

    with pytest.raises(mod.BackupError):
        mod.run_backup(apply=False)

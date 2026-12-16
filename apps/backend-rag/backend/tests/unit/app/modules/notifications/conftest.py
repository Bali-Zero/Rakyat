"""The tests of this folder exercise the sending path, so the switch is on unless a test says otherwise."""

import pytest


@pytest.fixture(autouse=True)
def _client_expiry_emails_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLIENT_EXPIRY_EMAILS_ENABLED", "true")

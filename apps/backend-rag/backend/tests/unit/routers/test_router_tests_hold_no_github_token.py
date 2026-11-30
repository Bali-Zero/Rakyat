from __future__ import annotations

import pytest


def test_router_tests_hold_no_github_token(request: pytest.FixtureRequest) -> None:
    from backend.app.core.config import settings
    from backend.services.integrations import github_publisher

    assert "_no_real_github_token" in request.fixturenames
    assert settings.github_token is None
    assert github_publisher.github_publisher.is_configured is False
    assert github_publisher.GitHubPublisher().is_configured is False

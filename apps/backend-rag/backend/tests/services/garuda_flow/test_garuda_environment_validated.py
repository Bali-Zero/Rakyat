"""GARUDA_ENVIRONMENT is validated when read, not at the first customer request."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from backend.app.setup.service_initializer import initialize_garuda_services
from backend.services.garuda_flow.check_store import PostgresCheckStore
from backend.services.garuda_flow.retention import garuda_environment_from_env


def test_unset_and_blank_default_to_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GARUDA_ENVIRONMENT", raising=False)
    assert garuda_environment_from_env() == "PRODUCTION"
    monkeypatch.setenv("GARUDA_ENVIRONMENT", "   ")
    assert garuda_environment_from_env() == "PRODUCTION"


@pytest.mark.parametrize("value", ["TEST", "STAGING", "PRODUCTION"])
def test_valid_values_are_returned_as_is(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("GARUDA_ENVIRONMENT", value)
    assert garuda_environment_from_env() == value


@pytest.mark.parametrize("value", ["production", "PROD", "Production ", "SANDBOX", "Staging"])
def test_near_misses_are_refused_not_corrected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("GARUDA_ENVIRONMENT", value)
    with pytest.raises(ValueError, match="PRODUCTION, STAGING, TEST"):
        garuda_environment_from_env()


def test_check_store_refuses_a_bad_environment_at_construction() -> None:
    pool = object()
    for bad in ("production", "", "PROD"):
        with pytest.raises(ValueError):
            PostgresCheckStore(pool, environment=bad)  # type: ignore[arg-type]
    assert PostgresCheckStore(pool, environment="PRODUCTION")  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_wiring_leaves_stores_unwired_on_a_bad_value(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("GARUDA_ENVIRONMENT", "production")
    app = SimpleNamespace(state=SimpleNamespace())
    with caplog.at_level(logging.WARNING):
        await initialize_garuda_services(app, object())  # type: ignore[arg-type]
    assert not hasattr(app.state, "garuda_check_store")
    assert not hasattr(app.state, "garuda_magic_link_store")
    assert not hasattr(app.state, "garuda_magic_session_verifier")
    assert "GARUDA_ENVIRONMENT must be exactly one of" in caplog.text


@pytest.mark.asyncio
async def test_bad_value_still_serves_the_staff_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    """The staff routes never read GARUDA_ENVIRONMENT: get_pool must not 503."""
    from backend.app.routers.garuda_staff_router import get_pool

    monkeypatch.setenv("GARUDA_ENVIRONMENT", "production")
    pool = object()
    app = SimpleNamespace(state=SimpleNamespace())
    await initialize_garuda_services(app, pool)  # type: ignore[arg-type]
    assert app.state.garuda_db_pool is pool
    assert get_pool(SimpleNamespace(app=app)) is pool  # type: ignore[arg-type]
    assert not hasattr(app.state, "garuda_check_store")
    assert not hasattr(app.state, "garuda_magic_link_store")
    assert not hasattr(app.state, "garuda_magic_session_verifier")


@pytest.mark.asyncio
async def test_wiring_still_wires_with_a_valid_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GARUDA_ENVIRONMENT", "STAGING")
    pool = object()
    app = SimpleNamespace(state=SimpleNamespace())
    await initialize_garuda_services(app, pool)  # type: ignore[arg-type]
    assert app.state.garuda_check_store._environment == "STAGING"
    assert app.state.garuda_magic_link_store is not None
    assert app.state.garuda_db_pool is pool

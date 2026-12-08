"""fly.toml gives every Machine a stop time that covers the app's bounded shutdown.

Fly reads kill_timeout only at the top level of fly.toml. Inside [http_service] the key
applies to nothing, and a Machine without one is killed 5 s after the stop signal.
"""

import inspect
import tomllib
from pathlib import Path

from backend.app.setup import app_factory
from backend.services.crm.practice_status_listener import STOP_BUDGET_S

FLY_DEFAULT_KILL_TIMEOUT_S = 5


def _fly_config() -> dict:
    path = Path(__file__).resolve().parents[5] / "fly.toml"
    return tomllib.loads(path.read_text(encoding="utf-8"))


def test_kill_timeout_is_set_where_fly_reads_it():
    kill_timeout = _fly_config().get("kill_timeout")
    assert isinstance(kill_timeout, int)
    assert kill_timeout > FLY_DEFAULT_KILL_TIMEOUT_S


def test_no_service_section_carries_a_kill_timeout_fly_ignores():
    config = _fly_config()
    sections = [config.get("http_service", {}), *config.get("services", [])]
    assert all("kill_timeout" not in section for section in sections)


def test_the_bounded_stops_of_the_shutdown_fit_the_kill_timeout():
    stops = inspect.getsource(app_factory.lifespan).count("await _safe_stop(")
    assert stops > 1
    # The practice listener's stop has its own budget; every other stop gets SHUTDOWN_TIMEOUT.
    bounded_s = STOP_BUDGET_S + (stops - 1) * app_factory.SHUTDOWN_TIMEOUT
    assert bounded_s < _fly_config()["kill_timeout"]

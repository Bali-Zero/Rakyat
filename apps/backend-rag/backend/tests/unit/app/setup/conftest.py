"""
Conftest for backend/tests/unit/app/setup/ tests.

Mocks optional dependencies not installed in the test venv
so service_initializer tests can import analytics modules.
"""

import importlib.util
import sys
from unittest.mock import MagicMock

import pytest

# aiosmtplib IS installed in the test venv (and in CI). Stub it only when it truly cannot be
# found: an unconditional stub replaced the real module for every later test of the process.
# (weekly_email_reporter imports it at module level)
if "aiosmtplib" not in sys.modules and importlib.util.find_spec("aiosmtplib") is None:
    sys.modules["aiosmtplib"] = MagicMock()


# The helper and its autouse per-test reset live in backend/tests/conftest.py (every test
# gets them); re-exported here for test_sentry_client_reset.py.
from backend.tests.conftest import leave_no_sentry_client_behind  # noqa: E402,F401


@pytest.fixture(autouse=True)
def _restore_crm_singleton_pools():
    """service_initializer hands its (mock) pool to the process-wide CRM
    singletons and nothing took it back. Any later test in the same xdist
    worker then found a "working" audit logger: with a pool it writes the
    audit row and logs the change set, without one it fails fast. The PII log
    regression in test_log_pii_regressions.py passed or failed depending on
    which files shared its worker.
    """
    from backend.app.services.crm.audit_logger import audit_logger
    from backend.app.services.crm.metrics import metrics_collector

    before = (audit_logger.pool, metrics_collector.pool)
    yield
    audit_logger.pool, metrics_collector.pool = before

"""
Conftest for backend/tests/services/analytics/ tests.

Mocks optional dependencies not installed in the test venv.
"""

import importlib.util
import sys
from unittest.mock import MagicMock

# aiosmtplib IS installed in the test venv (and in CI). Stub it only when it truly cannot be
# found: an unconditional stub replaced the real module for every later test of the process.
# (weekly_email_reporter imports it at module level)
if "aiosmtplib" not in sys.modules and importlib.util.find_spec("aiosmtplib") is None:
    sys.modules["aiosmtplib"] = MagicMock()

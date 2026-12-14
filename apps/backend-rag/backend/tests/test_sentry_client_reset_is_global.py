"""The per-test Sentry reset covers every directory, not only unit/app/setup.

A client bound by one test (`sentry_sdk.init()`, even with no DSN) reads the next test's
request bodies in the same xdist worker; that is what pulled all 50292 bytes in the garuda
upload 413 test. The unbinding itself is proven in unit/app/setup/test_sentry_client_reset.py;
this test lives OUTSIDE that directory and proves the autouse reset applies here too, which
does not depend on test order.
"""

from __future__ import annotations


def test_the_root_autouse_reset_applies_to_a_test_outside_unit_app_setup(request):
    assert "_no_sentry_client_survives_a_test" in request.fixturenames, (
        "backend/tests/conftest.py must keep an autouse fixture that unbinds the Sentry "
        "client after every test; without it a leaked client breaks later tests in the worker"
    )

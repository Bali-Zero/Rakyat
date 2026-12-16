"""Guard for this directory: a patch on an HR router module ends with its test.

The HR route tests here patch `backend.app.routers.hr` and `hr_people` with
`patch.object(...).start()`. A mock left in one of those modules answers every later test on
the same xdist worker that calls the real route, in another file and with no hint of why (the
story is in `backend/tests/fixtures/patch_leaks.py`). These two hooks make the test that leaves
the mock fail at its own teardown, with the attribute's name.

Hooks and not an autouse fixture, on purpose: the check has to run after EVERY fixture of the
test is torn down. `monkeypatch` is created by an autouse fixture of the root conftest, so it is
undone after any fixture of this file would be, and a fixture here reported every
`monkeypatch.setattr` on these modules as a leak (measured: 26 false reports in one file).

A fixture of a wider scope that keeps a mock in these modules across tests is reported too, at
its first test. None exists; keep such patches function-scoped.

WHAT THE GUARD DOES NOT SEE, beside what `patch_leaks.mocked_attributes` does not:
  * a mock left in these modules by a test OUTSIDE this directory: the hooks of a conftest run
    only for the tests below it, and other directories import the same routers;
  * the leak of a test whose own teardown raises: that error is the one reported, and the next
    test finds the mock already there and takes it for its starting state;
  * a new mock on an attribute that already held a leaked one: names are compared, not objects.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest

from backend.tests.fixtures.patch_leaks import mocked_attributes

HR_ROUTER_MODULES = ("backend.app.routers.hr", "backend.app.routers.hr_people")
_MOCKS_BEFORE = pytest.StashKey[set[str]]()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item: pytest.Item) -> Generator[None, Any, Any]:
    item.stash[_MOCKS_BEFORE] = mocked_attributes(HR_ROUTER_MODULES)
    return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item: pytest.Item) -> Generator[None, Any, Any]:
    result = yield  # every fixture of this test is torn down in here
    before = item.stash.get(_MOCKS_BEFORE, set())
    left = sorted(mocked_attributes(HR_ROUTER_MODULES) - before)
    assert not left, (
        f"this test left a mock in a router module: {left}. A patch ends with the test that "
        "starts it: stop the patches of one attribute in reverse order "
        "(`for p in reversed(patchers)`), or use `with patch(...)` or `monkeypatch`."
    )
    return result

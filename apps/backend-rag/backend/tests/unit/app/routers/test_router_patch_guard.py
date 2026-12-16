"""Guilt and innocence of this directory's guard: `mocked_attributes` and the two hooks.

On a module of its own, so these cases do not depend on what another test did to a router.
The hooks are driven by hand, as pytest drives a hook wrapper: up to its `yield`, then on.
"""

from __future__ import annotations

import importlib
import re
import sys
import types
from collections.abc import Callable, Iterator
from typing import Any
from unittest.mock import patch

import pytest

from backend.tests.fixtures.patch_leaks import mocked_attributes
from backend.tests.unit.app.routers import conftest as guard

SCRATCH = "backend.tests.fixtures.patch_leaks_scratch_module"
NAME = f"{SCRATCH}.factory"


def _real_factory() -> str:
    return "real"


@pytest.fixture
def scratch() -> Iterator[types.ModuleType]:
    module = types.ModuleType(SCRATCH)
    module.factory = _real_factory  # type: ignore[attr-defined]
    sys.modules[SCRATCH] = module
    yield module
    del sys.modules[SCRATCH]


def _two_patches_of_one_attribute(module: types.ModuleType) -> list[Any]:
    return [patch.object(module, "factory", return_value="fake") for _ in range(2)]


def test_two_patches_stopped_in_the_order_they_started_leave_the_first_mock(scratch):
    patchers = _two_patches_of_one_attribute(scratch)
    for p in patchers:
        p.start()
    for p in patchers:  # first in, first out: the second stop puts the first mock back
        p.stop()
    assert mocked_attributes((SCRATCH,)) == {NAME}
    assert scratch.factory is not _real_factory and scratch.factory() == "fake"


def test_the_same_patches_stopped_in_reverse_leave_nothing(scratch):
    patchers = _two_patches_of_one_attribute(scratch)
    for p in patchers:
        p.start()
    assert mocked_attributes((SCRATCH,)) == {NAME}  # seen while the patches are live
    for p in reversed(patchers):
        p.stop()
    assert mocked_attributes((SCRATCH,)) == set() and scratch.factory is _real_factory


def test_a_plain_function_is_not_reported(scratch):
    assert mocked_attributes((SCRATCH,)) == set()


def test_a_module_that_was_never_imported_is_not_imported_by_the_check():
    name = "backend.tests.fixtures.no_such_module_for_the_patch_guard"
    assert mocked_attributes((name,)) == set() and name not in sys.modules


# ─── the two hooks ───


@pytest.fixture
def guarded_scratch(scratch, monkeypatch) -> types.ModuleType:
    """The hooks, pointed at the scratch module instead of the routers."""
    monkeypatch.setattr(guard, "HR_ROUTER_MODULES", (SCRATCH,))
    return scratch


def _item() -> Any:
    """What the hooks read of a test: its stash."""
    return types.SimpleNamespace(stash=pytest.Stash())


def _drive(hook: Any, during: Callable[[], Any] | None, wrapped_result: str) -> Any:
    """Run one hook wrapper around `during`, which stands for what pytest runs inside it."""
    next(hook)
    if during is not None:
        during()
    with pytest.raises(StopIteration) as done:
        hook.send(wrapped_result)
    return done.value.value


def _setup(item: Any, during: Callable[[], Any] | None = None) -> Any:
    return _drive(guard.pytest_runtest_setup(item), during, "what setup returned")


def _teardown(item: Any, during: Callable[[], Any] | None = None) -> Any:
    return _drive(guard.pytest_runtest_teardown(item), during, "what teardown returned")


def test_the_hooks_fail_a_test_that_leaves_a_mock_its_own_fixtures_started(guarded_scratch):
    item = _item()
    left = patch.object(guarded_scratch, "factory", return_value="fake")
    try:
        _setup(item, during=left.start)  # a fixture of the test starts a patch
        with pytest.raises(AssertionError, match=re.escape(NAME)):
            _teardown(item)  # and its teardown does not stop it
    finally:
        left.stop()


def test_the_hooks_pass_a_test_that_stops_what_it_started(guarded_scratch):
    item = _item()
    own = patch.object(guarded_scratch, "factory", return_value="fake")
    assert _setup(item, during=own.start) == "what setup returned"
    assert _teardown(item, during=own.stop) == "what teardown returned"


def test_a_mock_that_was_there_before_the_test_is_not_its_leak(guarded_scratch):
    earlier = patch.object(guarded_scratch, "factory", return_value="fake")
    earlier.start()  # left by an earlier test, or held by a fixture of a wider scope
    try:
        item = _item()
        _setup(item)
        _teardown(item)
    finally:
        earlier.stop()


@pytest.mark.parametrize(
    ("module_name", "attribute"),
    [
        ("backend.app.routers.hr", "_get_hr_service"),
        ("backend.app.routers.hr_people", "_get_people_service"),
    ],
)
def test_the_guard_watches_each_hr_router_module(module_name: str, attribute: str):
    module = importlib.import_module(module_name)
    with patch.object(module, attribute):
        assert f"{module_name}.{attribute}" in mocked_attributes(guard.HR_ROUTER_MODULES)

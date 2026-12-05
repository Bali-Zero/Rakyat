"""Guilt and innocence of `mocked_attributes`, the check behind this directory's guard.

On a module of its own, so these cases do not depend on what another test did to a router.
"""

from __future__ import annotations

import sys
import types
from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import pytest

from backend.tests.fixtures.patch_leaks import mocked_attributes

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

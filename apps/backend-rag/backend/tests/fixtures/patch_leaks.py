"""Find a mock that a test left in a module after its patches were stopped.

WHY THIS EXISTS. On 2026-12-05 hosted Backend Shard 1 failed three times out of four on a
test nobody had changed (`test_migration_354_hr_employees_profile.py`: a card read back with
no `unit`). The cause was another file on the same xdist worker. Its fixture started one
`patch.object(hr_router, "_get_hr_service", ...)` per request and stopped the patches in the
order it had started them. A patch that stops puts back what it SAW when it started, so with
two patches of ONE attribute that order restores the real function first and the first mock
last: the mock stayed in the router module for the rest of the worker, and every later test
that called the real route was answered by a fake service.

Patches of one attribute unwind last in, first out, like the context managers they are.
`mocked_attributes` is what a guard compares before and after a test (the two hooks in
`backend/tests/unit/app/routers/conftest.py`), so the test that leaves a mock behind fails
itself instead of a stranger in another file.

WHAT IT DOES NOT SEE: a leaked replacement that is not a mock, that is
`patch.object(m, "f", plain)` and an `autospec` of a function (a plain function object).
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from unittest.mock import NonCallableMock


def mocked_attributes(module_names: Iterable[str]) -> set[str]:
    """`module.attribute` for every module-level name that holds a mock right now.

    Only modules that are already imported are read: a guard must not import a router for a
    test that never touched it.
    """
    found: set[str] = set()
    for module_name in module_names:
        module = sys.modules.get(module_name)
        if module is None:
            continue
        for name, value in list(vars(module).items()):
            if isinstance(value, NonCallableMock):  # the base of Mock, MagicMock and AsyncMock
                found.add(f"{module_name}.{name}")
    return found

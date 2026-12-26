"""One stub of the scheduler library for every test that imports the notification scheduler.

apscheduler is in requirements-prod only, so a test environment may lack it. `install_if_missing()`
stubs it only when the real package cannot be imported; the names below are what scheduler.py
imports, so the next import added there breaks in this one place.
"""

from __future__ import annotations

import sys
import types

_NAMES = {
    "apscheduler": {},
    "apscheduler.events": {"EVENT_JOB_MISSED": 1 << 7},
    "apscheduler.schedulers": {},
    "apscheduler.schedulers.asyncio": {"AsyncIOScheduler": object},
    "apscheduler.triggers": {},
    "apscheduler.triggers.cron": {"CronTrigger": object},
    "apscheduler.triggers.date": {"DateTrigger": object},
}


def install_if_missing() -> bool:
    """Return True when the stub was installed (the real library is absent)."""
    try:
        import apscheduler  # noqa: F401
    except ImportError:
        for name, attrs in _NAMES.items():
            mod = sys.modules.setdefault(name, types.ModuleType(name))
            mod.__path__ = []  # a package, so "apscheduler.events" can be imported from it
            for key, value in attrs.items():
                setattr(mod, key, value)
        return True
    return False

"""The settings already live must keep their fingerprints when a measure is added.

The two hex values were computed once, by a separate script, from the fingerprint formula as it
stood before the December package. A change of formula, of rules version or of the cohort shape
turns them red: that would invalidate a confirmation the owner already set.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from backend.app.services.hr import impact

LAUNCH = date(2026, 12, 15)
IDS = ["owner-1", "member-1"]
GOLDEN = {
    "usage": (
        "74d060a8c4d42bbc47007277c6466004767b3ae1614a17d2ff523eea077883e0",  # pragma: allowlist secret
        [0, 2000],
        {"service": "portal_upload", "minimum": 2, "baseline": "2026-11-28"},
    ),
    "completion": (
        "65db32c5a1270583eaa6cf60f440d75789a5a476cfd1e43d81ce533ff886c0f0",  # pragma: allowlist secret
        [8485, 9000],
        {"minimum": 10, "baseline": "2026-10-15"},
    ),
}


@pytest.mark.parametrize("name", sorted(GOLDEN))
def test_existing_confirmations_keep_their_fingerprints(monkeypatch, name):
    fingerprint, goal, shape = GOLDEN[name]
    cohort = {"benefit": "SIGNUP0001", "approved": "2026-12-16", "max_age_hours": 48, **shape}
    env = {
        "KITA_IMPACT_START": "2026-12-15",
        "KITA_IMPACT_TARGETS": json.dumps({"2026-12": {name: goal}}),
        "KITA_IMPACT_COHORTS": json.dumps({"2026-12": {name: cohort}}),
        f"KITA_IMPACT_{name.upper()}_CONFIRMATION": fingerprint,
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(impact, "today", lambda: date(2026, 12, 16))
    got = impact._configuration(IDS, "50000", False)
    assert got is not None and set(got[2]["2026-12"]) == {name}
    monkeypatch.setenv(f"KITA_IMPACT_{name.upper()}_CONFIRMATION", "0" * 64)
    assert impact._configuration(IDS, "50000", False) is None


def test_the_feed_takes_replies_and_nothing_unassigned():
    from pydantic import ValidationError

    from backend.app.services.hr.impact_feed import Feed

    body = {
        "month": "2026-12",
        "metric": "replies",
        "watermark": "2026-12-20T12:00:00+08:00",
        "expected": 1,
        "events": [
            {"code": "ASK0000001", "at": "2026-12-19T12:00:00+08:00", "data": {"late": False}}
        ],
    }
    assert Feed.model_validate(body).metric == "replies"
    with pytest.raises(ValidationError):
        Feed.model_validate({**body, "metric": "passports"})

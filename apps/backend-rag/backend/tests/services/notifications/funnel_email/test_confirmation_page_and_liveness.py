"""What the Visa Clock confirmation page and e-mail say, and when a run is a sign of life.

No database and no mail: the pool is a double and every sender is absent.
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.app.routers import funnel_email as mail_router
from backend.services.notifications.funnel_email import liveness, templates


class _Pool:
    """``acquire()`` double: records executes; ``fail`` makes every read raise."""

    def __init__(self, *, alive: bool | None = None, fail: bool = False) -> None:
        self.conn = MagicMock()
        self.conn.execute = AsyncMock()
        self.conn.fetchval = AsyncMock(return_value=alive)
        self.fail = fail

    def acquire(self):
        pool = self

        class _Ctx:
            async def __aenter__(self):
                if pool.fail:
                    raise OSError("synthetic")
                return pool.conn

            async def __aexit__(self, *exc):
                return False

        return _Ctx()


def _stats(**kw: int) -> dict[str, int]:
    return {"due": 0, "sent": 0, "skipped_render": 0, "failed": 0, "missed": 0, **kw}


@pytest.mark.asyncio
async def test_page_does_not_promise_reminders_while_none_are_sent():
    page = await mail_router.confirm_page(token="t" * 16, db_pool=_Pool(alive=False))
    assert b"Press the button to confirm your e-mail address." in page.body
    assert b"Email reminders are not active at the moment." in page.body
    assert b"start your Visa Clock reminder" not in page.body
    assert (
        b'<form method="post"><button type="submit">Confirm reminders</button></form>' in page.body
    )


@pytest.mark.asyncio
async def test_page_promises_reminders_while_the_job_is_alive():
    page = await mail_router.confirm_page(token="t" * 16, db_pool=_Pool(alive=True))
    assert b"Press the button to start your Visa Clock reminder e-mails." in page.body
    assert b"not active" not in page.body
    assert b'<form method="post">' in page.body


@pytest.mark.asyncio
async def test_page_with_an_unreadable_database_shows_the_honest_text_and_the_button():
    page = await mail_router.confirm_page(token="t" * 16, db_pool=_Pool(fail=True))
    assert b"not active at the moment" in page.body
    assert b"<button" in page.body


@pytest.mark.asyncio
async def test_the_get_page_changes_nothing():
    pool = _Pool(alive=True)
    await mail_router.confirm_page(token="t" * 16, db_pool=pool)
    pool.conn.execute.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stats", "recorded"),
    [
        (_stats(), True),  # nothing due: the job ran and had nothing to do
        (_stats(due=2, sent=2), True),
        (_stats(due=3, sent=1, failed=1, missed=1), True),
        (_stats(due=3, missed=3), False),  # only retired late rows: nobody got a mail
        (_stats(due=3, failed=3), False),
        (_stats(due=4, failed=1, missed=3), False),
    ],
)
async def test_which_runs_are_a_sign_of_life(stats, recorded):
    pool = _Pool()
    await liveness.record_run(pool, stats)
    assert pool.conn.execute.await_count == (1 if recorded else 0)


def test_the_window_of_life_is_26_hours():
    assert liveness.ALIVE_FOR == timedelta(hours=26)


def test_the_footer_office_is_the_one_of_the_website():
    html = templates.render_clock_confirmation(confirm_url="https://example.test/c").html
    mouth = Path(__file__).resolve().parents[6] / "mouth" / "src"
    sources = [
        mouth / "components" / "r19" / "home" / "office.ts",
        mouth / "app" / "(blog)" / "contact" / "page.tsx",
    ]
    if not all(p.exists() for p in sources):
        pytest.skip("apps/mouth is not in this checkout")
    for source in sources:
        address = re.search(r'"(Jalan Raya Anyar[^"]*)"', source.read_text(encoding="utf-8"))
        assert address, f"no office address in {source.name}"
        assert address.group(1) in html
    assert "Hanoman" not in html

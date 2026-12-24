"""Cross-language drift tripwire for the reason written on a held client expiry e-mail.

`apps/mouth/src/app/(workspace)/notifications/page.tsx` hand-copies the sentence that
`backend/app/modules/notifications/service.py::EMAILS_OFF_REASON` stores on an alert it holds
back, and the page compares the two exactly. Change one side and every test on both sides stays
green while the page stops recognising the held alerts and reads them as cancelled.

Same pattern as test_service_accounts_ts_sync.py: the TS source is read as plain text.
"""

from __future__ import annotations

import re
from pathlib import Path

from backend.app.modules.notifications.service import EMAILS_OFF_REASON

_PAGE = (
    Path(__file__).resolve().parents[6]
    / "apps"
    / "mouth"
    / "src"
    / "app"
    / "(workspace)"
    / "notifications"
    / "page.tsx"
)

_TS_REASON_RE = re.compile(
    r"""^const\s+EMAILS_OFF_REASON\s*=\s*(["'])(?P<text>[^"'\r\n]+)\1[ \t]*;[ \t]*$""",
    re.MULTILINE,
)


def test_the_page_looks_for_the_sentence_the_backend_stores() -> None:
    source = _PAGE.read_text(encoding="utf-8")
    # A stale commented copy or the first literal in a concatenation must not pass.
    match = _TS_REASON_RE.search(re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL))
    assert match is not None, (
        'Could not find `const EMAILS_OFF_REASON = "..."` in the notifications page; '
        "if it was renamed or moved, update this tripwire instead of letting it pass empty"
    )
    assert EMAILS_OFF_REASON, "the backend sentence must not be empty"
    assert match.group("text") == EMAILS_OFF_REASON, (
        "the staff page and the backend disagree on the held-alert sentence: keep them identical"
    )

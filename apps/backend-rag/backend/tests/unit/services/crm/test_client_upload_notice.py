from unittest.mock import AsyncMock, Mock

import pytest

from backend.services.crm import client_upload_notice as notice


class Connection:
    def __init__(self):
        self.row = {
            "label": "Zz paper",
            "status": "uploaded",
            "practice_owner": "one@example.test",
            "client_id": 3,
            "client_name": "Zz <b>Co</b>",
            "client_owner": "two@example.test",
            "service": "Zz service",
            "uploaded_source": "client",
            "document_live": True,
        }
        self.throttled = False

    async def fetchrow(self, *args):
        return self.row

    async def fetchval(self, *args):
        return self.throttled

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass


class Pool:
    def __init__(self):
        self.conn = Connection()

    def acquire(self):
        return self.conn


@pytest.fixture
def setup(monkeypatch):
    pool = Pool()
    send = AsyncMock()
    branding = Mock(return_value="<p>content</p>\n")
    monkeypatch.setattr(notice, "_send_with_brevo_fallback", send)
    monkeypatch.setattr(notice, "team_email_html", branding)
    return pool, send, branding


@pytest.mark.asyncio
async def test_sent_escapes_branding_and_uses_practice_owner(setup):
    pool, send, branding = setup
    assert await notice.notify_consultant_of_client_upload(pool, practice_id=5, slot_id=9) == "sent"
    assert send.await_args.args[1] == "one@example.test"
    assert ("Client", "Zz &lt;b&gt;Co&lt;/b&gt;") in branding.call_args.kwargs["meta_rows"]
    assert branding.call_args.kwargs["cta_url"] == "https://kita.balizero.com/process/5"
    assert "\n" not in send.await_args.args[3]


@pytest.mark.asyncio
async def test_label_and_service_are_escaped_in_the_body_and_flattened_in_the_subject(setup):
    pool, send, branding = setup
    pool.conn.row.update(label="Zz <i>paper</i>\nA", service="Zz <u>svc</u>\u2028B")
    assert await notice.notify_consultant_of_client_upload(pool, practice_id=5, slot_id=9) == "sent"
    kwargs = branding.call_args.kwargs
    assert kwargs["title"] == "📄 Zz &lt;b&gt;Co&lt;/b&gt; sent a document"
    assert ("Document", "Zz &lt;i&gt;paper&lt;/i&gt;\nA") in kwargs["meta_rows"]
    assert ("Service", "Zz &lt;u&gt;svc&lt;/u&gt;\u2028B") in kwargs["meta_rows"]
    assert (
        send.await_args.args[2] == "[TEAM] 📄 Zz <b>Co</b> sent Zz <i>paper</i> A — Zz <u>svc</u> B"
    )


@pytest.mark.asyncio
async def test_the_attempt_is_logged_under_the_type_and_practice_the_throttle_reads(setup):
    pool, send, _ = setup
    assert await notice.notify_consultant_of_client_upload(pool, practice_id=5, slot_id=9) == "sent"
    assert send.await_args.args[0] is pool
    assert send.await_args.kwargs == {
        "email_type": "client_upload_team",
        "practice_id": 5,
        "client_id": 3,
        "prebuilt_html": True,  # team_email_html is built and escaped here
    }


@pytest.mark.asyncio
async def test_subject_line_breaks_and_fallback_owner(setup):
    pool, send, _ = setup
    pool.conn.row.update(practice_owner="", client_name="Zz\r\nX\u2028Y\u2029Z")
    assert await notice.notify_consultant_of_client_upload(pool, practice_id=5, slot_id=9) == "sent"
    assert send.await_args.args[1] == "two@example.test"
    assert send.await_args.args[2] == "[TEAM] 📄 Zz  X Y Z sent Zz paper — Zz service"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change,expected",
    [
        ({"practice_owner": "", "client_owner": ""}, "no_recipient"),
        ({"status": "verified"}, "not_client"),
        ({"uploaded_source": "team"}, "not_client"),
        ({"document_live": False}, "not_client"),
    ],
)
async def test_no_send_results(setup, change, expected):
    pool, send, _ = setup
    pool.conn.row.update(change)
    assert (
        await notice.notify_consultant_of_client_upload(pool, practice_id=5, slot_id=9) == expected
    )
    send.assert_not_awaited()


@pytest.mark.asyncio
async def test_throttled_and_exception(setup):
    pool, send, _ = setup
    pool.conn.throttled = True
    assert (
        await notice.notify_consultant_of_client_upload(pool, practice_id=5, slot_id=9)
        == "throttled"
    )
    pool.conn.throttled = False
    send.side_effect = ValueError("Zz private")
    assert (
        await notice.notify_consultant_of_client_upload(pool, practice_id=5, slot_id=9) == "failed"
    )


@pytest.mark.asyncio
async def test_missing_slot_is_not_client(setup):
    pool, send, _ = setup
    pool.conn.row = None
    assert (
        await notice.notify_consultant_of_client_upload(pool, practice_id=5, slot_id=9)
        == "not_client"
    )
    send.assert_not_awaited()


@pytest.mark.asyncio
async def test_failure_log_names_ids_and_error_type_only(setup, caplog):
    pool, send, _ = setup
    send.side_effect = ValueError("Zz private")
    with caplog.at_level("WARNING", logger=notice.__name__):
        assert (
            await notice.notify_consultant_of_client_upload(pool, practice_id=5, slot_id=9)
            == "failed"
        )
    text = caplog.text
    assert "practice 5 slot 9: ValueError" in text
    assert "Zz" not in text and "example.test" not in text


@pytest.mark.asyncio
async def test_a_blank_practice_owner_falls_back_to_the_client_owner(setup):
    pool, send, _ = setup
    pool.conn.row.update(practice_owner="   ")
    assert await notice.notify_consultant_of_client_upload(pool, practice_id=5, slot_id=9) == "sent"
    assert send.await_args.args[1] == "two@example.test"

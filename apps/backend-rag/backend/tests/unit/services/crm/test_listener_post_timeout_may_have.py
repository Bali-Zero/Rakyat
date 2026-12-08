"""A send POST that failed after its request left may have gone out: the audit row says so.

httpx gives up at 30 s while the router's provider chain can take longer. A ReadTimeout stored as a
definite 'failed' made a payment_client email that may have gone out read "not told", and a later
Yes link sent it again. Synthetic data only; no network, no database (PG side: the link_asks_emails
integration file).
"""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.services.crm import practice_status_listener as mod

ADDR = "gate.synthetic@example.invalid"
REQ = httpx.Request("POST", "https://mail.invalid/send")


async def _send_failing_with(exc: BaseException, kind: str = "payment_client"):
    listener = mod.PracticeStatusListener("unused", MagicMock())
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.post.side_effect = exc
    with (
        patch.object(mod, "log_email_attempt", AsyncMock(return_value=7)),
        patch.object(mod, "record_email_result", AsyncMock()) as result,
        patch.object(mod, "notify_email_failure_critical") as page,
        patch.object(mod.httpx, "AsyncClient", return_value=client),
        pytest.raises(type(exc)),
    ):
        await listener._send_logged(kind, 1, 1, ADDR, "synthetic", "body")
    return result.await_args.kwargs, page


def _status_error(code: int) -> httpx.HTTPStatusError:
    return httpx.HTTPStatusError(
        "boom", request=REQ, response=httpx.Response(code, request=REQ, text="PRIVATE BODY")
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [307, 429, 500, 502, 503, 504])
async def test_a_5xx_answer_may_have_gone_out_and_stores_no_body(code):
    written, _ = await _send_failing_with(_status_error(code))
    assert written["error_message"] == (
        f"stale_sending: may_have_gone_out: HTTPStatusError status={code}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc",
    [
        httpx.ReadTimeout("", request=REQ),
        httpx.WriteTimeout("", request=REQ),
        httpx.ReadError("", request=REQ),
        httpx.RemoteProtocolError("Server disconnected without sending a response.", request=REQ),
        httpx.WriteError("", request=REQ),
        httpx.DecodingError("", request=REQ),
    ],
)
async def test_a_post_that_failed_after_the_request_left_is_recorded_as_may_have_gone_out(exc):
    written, page = await _send_failing_with(exc)
    assert written["status"] == "failed"
    assert written["error_message"] == f"stale_sending: may_have_gone_out: {type(exc).__name__}"
    page.assert_called_once()  # the owner checks by hand


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc",
    [
        httpx.ConnectError("", request=REQ),
        httpx.ConnectTimeout("", request=REQ),
        httpx.PoolTimeout("", request=REQ),
        _status_error(400),
        _status_error(401),
        _status_error(422),
        mod.EmailNotDelivered("200 with success=false"),  # keyed, no delivery_uncertain
    ],
)
async def test_a_definite_failure_stays_a_plain_failed_row(exc):
    written, _ = await _send_failing_with(exc)
    assert written["status"] == "failed"
    assert not written["error_message"].startswith("stale_sending:")


async def _send_answering(answer: dict, kind: str, row: int = 7):
    """The real _send_via_internal_api against a fake router answer; returns (post kwargs, result)."""
    listener = mod.PracticeStatusListener("unused", MagicMock())
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.post.return_value = httpx.Response(200, json=answer, request=REQ)
    with (
        patch.object(mod, "log_email_attempt", AsyncMock(return_value=row)),
        patch.object(mod, "record_email_result", AsyncMock()) as result,
        patch.object(mod, "notify_email_failure_critical"),
        patch.object(mod.httpx, "AsyncClient", return_value=client),
    ):
        try:
            await listener._send_logged(kind, 1, 1, ADDR, "synthetic", "body")
        except mod.EmailNotDelivered:
            pass
    return client.post.await_args.kwargs["json"], result.await_args.kwargs


@pytest.mark.asyncio
async def test_the_key_is_sent_for_payment_client_only_and_is_stable_per_row():
    ok = {"success": True, "message": "Email accepted"}
    sent, _ = await _send_answering(ok, "payment_client")
    again, _ = await _send_answering(ok, "payment_client")
    assert sent["idempotency_key"] == again["idempotency_key"]  # same row 7: same key
    new_row, _ = await _send_answering(ok, "payment_client", row=8)
    assert new_row["idempotency_key"] != sent["idempotency_key"]  # a new row: a new key
    for kind in ("payment_team", "welcome", "status_update"):
        unkeyed, _ = await _send_answering(ok, kind)
        assert "idempotency_key" not in unkeyed


@pytest.mark.asyncio
async def test_a_keyed_delivery_uncertain_answer_may_have_gone_out_and_reads_told():
    uncertain = {"success": False, "message": "PRIVATE BODY", "delivery_uncertain": True}
    _, written = await _send_answering(uncertain, "payment_client")
    assert written["status"] == "failed"
    assert written["error_message"] == (
        "stale_sending: may_have_gone_out: EmailNotDelivered delivery_uncertain"
    )


@pytest.mark.asyncio
async def test_a_keyed_delivery_uncertain_answer_is_posted_exactly_once():
    """One POST per keyed send: the keyed path tries one provider, Brevo, so the listener never repeats.

    The router forwards the key as Brevo's idempotencyKey and reads Brevo's duplicate_parameter 400
    as uncertain; it has no dedup of its own. A repeat with the same key is answered uncertain only
    if the first request reached Brevo, and one without the key could send a second email. Either
    way the send is one POST and the row reads may-have.
    """
    listener = mod.PracticeStatusListener("unused", MagicMock())
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.post.return_value = httpx.Response(
        200,
        json={"success": False, "message": "PRIVATE BODY", "delivery_uncertain": True},
        request=REQ,
    )
    with (
        patch.object(mod, "log_email_attempt", AsyncMock(return_value=7)),
        patch.object(mod, "record_email_result", AsyncMock()) as result,
        patch.object(mod, "notify_email_failure_critical"),
        patch.object(mod.httpx, "AsyncClient", return_value=client) as factory,
        pytest.raises(mod.EmailNotDelivered),
    ):
        await listener._send_logged("payment_client", 1, 1, ADDR, "synthetic", "body")
    assert client.post.await_count == 1  # no second POST, with or without the key
    assert factory.call_count == 1  # no second AsyncClient (a client is not a provider)
    assert "idempotency_key" in client.post.await_args.kwargs["json"]
    assert result.await_count == 1
    assert result.await_args.kwargs["error_message"].startswith("stale_sending: may_have_gone_out:")


@pytest.mark.asyncio
async def test_a_keyed_success_false_without_delivery_uncertain_is_definite():
    _, written = await _send_answering(
        {"success": False, "message": "Email not accepted"}, "payment_client"
    )
    assert not written["error_message"].startswith("stale_sending:")


@pytest.mark.asyncio
async def test_an_unkeyed_payment_team_success_false_stays_definite():
    sent, written = await _send_answering(
        {"success": False, "message": "All providers failed", "delivery_uncertain": True},
        "payment_team",
    )
    assert "idempotency_key" not in sent
    assert not written["error_message"].startswith("stale_sending:")


@pytest.mark.asyncio
async def test_a_may_have_payment_client_row_gets_no_retry_after():
    """The real record_email_result: a payment_client row gets no retry_after, so no retry."""
    from backend.services.notifications import email_audit

    conn = AsyncMock()
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    await email_audit.record_email_result(
        pool, 7, status="failed", error_message="stale_sending: may_have_gone_out: ReadTimeout"
    )
    # The one UPDATE computes retry_after itself and is told payment_client never gets one.
    assert conn.execute.await_count == 1
    assert "payment_client" in conn.execute.await_args.args[6]


@pytest.mark.asyncio
async def test_a_may_have_payment_team_row_keeps_the_prefix_and_gets_a_retry_after():
    """The team email is retry-safe: told at once by the prefix, retried later by the monitor."""
    from backend.services.notifications import email_audit

    written, _ = await _send_failing_with(httpx.ReadTimeout("", request=REQ), "payment_team")
    assert written["error_message"].startswith("stale_sending: may_have_gone_out:")
    conn = AsyncMock()
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    await email_audit.record_email_result(pool, 7, **written)
    # payment_team is outside the set the UPDATE never retries, so it is retried by the backoff.
    assert conn.execute.await_count == 1
    assert "payment_team" not in conn.execute.await_args.args[6]
    assert conn.execute.await_args.args[7] == list(email_audit._RETRY_BACKOFF)

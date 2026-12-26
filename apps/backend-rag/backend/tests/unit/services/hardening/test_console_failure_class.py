"""What is written when a Console call fails: the class of the failure, and never its text."""

from __future__ import annotations

import logging

import pytest

from backend.llm import claude_oauth_client as client
from backend.services.hardening import llm_credit_sentinel as sentinel

PRIVATE_TEXT = "cannot reach host=db user=u with s3cr3t-value"


async def test_the_sentinel_writes_the_class_and_never_the_text(caplog):
    async def broken():
        raise RuntimeError(f"cannot connect to {PRIVATE_TEXT}")

    async def dead_channel(_text):
        raise RuntimeError(PRIVATE_TEXT)

    async def depleted():
        raise client.ClaudeOAuthError(
            "Claude Console seats failed after 3 attempt(s). Last error class: console_3: quota"
        )

    with caplog.at_level(logging.DEBUG):
        unknown = await sentinel.LLMCreditSentinel(broken, {}).check()
        known = await sentinel.LLMCreditSentinel(depleted, {"x": dead_channel}).check()
    assert (unknown.state, unknown.detail) == (sentinel.CreditState.UNKNOWN, "RuntimeError")
    assert (known.state, known.detail) == (
        sentinel.CreditState.DEPLETED,
        "ClaudeOAuthError: quota",
    )
    assert "s3cr3t" not in caplog.text and "fallito: RuntimeError" in caplog.text


@pytest.mark.parametrize(
    ("tail", "seen"),
    [
        ("console_3: cli_exit_1", "ClaudeOAuthError: cli_exit_1"),
        ("console_1: rate limited", "ClaudeOAuthError: rate_limited"),
        ("global_deadline", "ClaudeOAuthError: global_deadline"),
        (f"console_1: {PRIVATE_TEXT}", "ClaudeOAuthError: unknown"),
        ("john smith", "ClaudeOAuthError: unknown"),
        ("console_1: sk_live_secret", "ClaudeOAuthError: unknown"),
    ],
)
def test_only_a_class_is_taken_from_the_sentence_of_the_client(tail, seen):
    error = client.ClaudeOAuthError(f"failed after 1 attempt(s). Last error class: {tail}")
    assert sentinel.safe_detail(error) == seen
    assert sentinel.safe_detail(RuntimeError(str(error))) == "RuntimeError"


@pytest.mark.parametrize(
    ("last_error", "recorded"),
    [
        ("console_3: cli_exit_1", "cli_exit_1"),
        ("console_3: cli_exit_-9", "cli_exit_-9"),
        ("console_1: rate limited", "rate_limited"),
        ("console_2: authentication", "authentication"),
        ("console_2: envelope_error", "envelope_error"),
        ("console_3: cli_exit_s3cr3t-value", "unknown"),
        ("console_3: cli_exit_1234", "unknown"),
        ("global_deadline", "global_deadline"),
        ("", "unknown"),
        (f"console_1: {PRIVATE_TEXT}", "unknown"),
    ],
)
def test_the_ledger_keeps_a_class_from_a_closed_list(last_error, recorded):
    assert client._recorded_class(last_error) == recorded


def test_every_class_that_the_client_writes_is_in_the_closed_list():
    """A new way to fail must be added to the list, or the ledger calls it unknown."""
    import inspect
    import re

    source = inspect.getsource(client._complete_on_seats)
    written = set(re.findall(r'last_error = f?"(?:\{label\}: )?([a-z_ ]+)"', source))
    classes = {name for _pattern, name in client._CONSOLE_DIAGNOSTICS} | {"quota", "rate_limit"}
    classes |= set(re.findall(r'"((?:structured|envelope)_error)"', source))
    assert len(written) >= 4
    assert {w.replace(" ", "_") for w in written} | classes == client._RECORDED_CLASSES


def test_the_shape_of_an_unknown_exit_holds_sizes_kind_and_status_only():
    shape = client._failure_shape
    assert shape(PRIVATE_TEXT, "", None) == f"stdout={len(PRIVATE_TEXT)} stderr=0 json=no"
    envelope = {"subtype": "success", "is_error": True, "result": f"API Error: 400 {PRIVATE_TEXT}"}
    assert shape("x" * 900, PRIVATE_TEXT, envelope) == (
        f"stdout=900 stderr={len(PRIVATE_TEXT)} json=yes subtype=success is_error=True api_status=400"
    )
    odd = {"subtype": PRIVATE_TEXT, "is_error": PRIVATE_TEXT, "result": [PRIVATE_TEXT]}
    assert shape("", "API Error 529", odd) == (
        "stdout=0 stderr=13 json=yes subtype=other is_error=False api_status=529"
    )


def test_only_the_failure_of_a_call_and_a_missing_seat_have_a_class():
    missing = client.ClaudeOAuthNotAvailable(f"no Console seat configured {PRIVATE_TEXT}")
    assert client.failure_class(missing) == "not_available"
    assert sentinel.safe_detail(missing) == "ClaudeOAuthNotAvailable"
    assert client.failure_class(RuntimeError("Last error class: console_1: quota")) == "unknown"


@pytest.mark.parametrize(
    ("text", "state"),
    [
        (f"rate limited {PRIVATE_TEXT}", sentinel.CreditState.RATE_LIMITED),
        (f"RESOURCE_EXHAUSTED {PRIVATE_TEXT}", sentinel.CreditState.RATE_LIMITED),
    ],
)
def test_the_verdict_of_a_rate_limit_does_not_hold_its_text(text, state):
    verdict = sentinel.classify_probe_error(RuntimeError(text))
    assert (verdict.state, verdict.detail) == (state, "RuntimeError")


@pytest.mark.parametrize(("reply", "detail"), [(PRIVATE_TEXT, "answered"), ("", "empty answer")])
async def test_an_answer_is_not_copied_into_the_verdict(reply, detail):
    async def answers():
        return reply

    verdict = await sentinel.LLMCreditSentinel(answers, {}).check()
    assert (verdict.state, verdict.detail) == (sentinel.CreditState.OK, detail)


async def test_a_failed_recording_names_the_type_of_the_error_and_not_its_text(monkeypatch, caplog):
    import backend.services.observability as observability

    def broken(*_a, **_k):
        raise RuntimeError(PRIVATE_TEXT)

    monkeypatch.setattr(observability, "record_llm_call", broken)
    with caplog.at_level(logging.DEBUG):
        await client._record_claude_oauth_call(
            model="claude-sonnet-5-6",
            input_tokens=1,
            output_tokens=1,
            success=False,
            latency_ms=1,
            endpoint="hardening.credit_sentinel",
            request_id=None,
            error_class="quota",
        )
    assert "recorder failed" in caplog.text and "RuntimeError" in caplog.text
    assert "s3cr3t" not in caplog.text

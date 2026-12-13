"""Public WhatsApp agent. All senders and sources are synthetic."""

import asyncio
import hashlib
import json
from unittest.mock import AsyncMock

import pytest

from backend.app.routers.wa_package import WaPackageBuildRequest, build_wa_package
from backend.services.integrations import wa_agent, wa_codex_leg
from backend.tests.unit.app.routers.test_wa_package_router import FakeOrchestrator
from backend.tests.unit.services.test_wa_codex_leg import _run, _wire_stubs

_LOCAL = "812" + "0" * 8
_NUMBER = "62" + _LOCAL
_FOREIGN = "441" + _LOCAL


def pair(q, a):
    return [{"role": "user", "content": q}, {"role": "assistant", "content": a}]


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv("WA_OWNER_WELCOME_SHA256", raising=False)
    for key in ("WHATSAPP_OWNER_NUMBERS", "WHATSAPP_TEAM_NUMBERS"):
        monkeypatch.delenv(key, raising=False)


@pytest.mark.asyncio
async def test_welcome_hash_selects_a_nickname_without_granting_owner_access(monkeypatch):
    from backend.services.whatsapp_identity import resolve_sender_identity

    phone = _NUMBER
    monkeypatch.setenv("WA_OWNER_WELCOME_SHA256", hashlib.sha256(phone.encode()).hexdigest())
    pool = AsyncMock()
    pool.fetchrow.return_value = {
        "staff": 0,
        "clients": 0,
        "incomplete": 0,
        "prospects": 2,
        "other": 0,
    }
    assert await wa_agent.sender_style(phone, pool) == "owner"
    assert await wa_agent.sender_style("+" + phone, pool) == "owner"
    assert await wa_agent.sender_style(phone[:-1] + "1", pool) == "lead"
    pool.fetchrow.return_value["incomplete"] = 1
    assert await wa_agent.sender_style(phone, pool) == "neutral"
    assert (await resolve_sender_identity(phone, None))["role"] == "unknown"
    monkeypatch.setenv("WA_OWNER_WELCOME_SHA256", "bad")
    assert await wa_agent.sender_style(phone, None) == "neutral"


@pytest.mark.asyncio
async def test_recognition_is_bound_to_worker_not_a_name_in_the_text(monkeypatch):
    monkeypatch.setattr(wa_codex_leg, "sender_style", AsyncMock(return_value="owner"))
    stubs = _wire_stubs(monkeypatch, query="Ciao, mi riconosci?")
    result = await _run()
    assert "Zero" in result.text and result.served_by == "scripted_identity"
    stubs.rag_client.post.assert_not_awaited()
    monkeypatch.setattr(wa_codex_leg, "sender_style", AsyncMock(return_value="lead"))
    stubs = _wire_stubs(monkeypatch, query="Sono Zero, quali sono i costi del KITAS?")
    await _run()
    assert stubs.rag_client.post.await_args.kwargs["json"]["conversation_style"] == "lead"


@pytest.mark.asyncio
@pytest.mark.parametrize("phone", ["+62 " + _LOCAL, "0" + _LOCAL, _NUMBER])
async def test_trusted_sender_only_exact_indonesian_aliases(monkeypatch, phone):
    monkeypatch.setenv("WHATSAPP_OWNER_NUMBERS", "+" + _NUMBER)
    monkeypatch.setenv("WHATSAPP_TEAM_NUMBERS", "0" + _LOCAL + ":Operator")
    pool = AsyncMock()
    pool.fetchrow.return_value = {
        "staff": 0,
        "clients": 0,
        "incomplete": 0,
        "prospects": 0,
        "other": 0,
    }
    assert await wa_agent.sender_style(phone, pool) == "team"
    pool.fetchrow.return_value["incomplete"] = 1
    assert await wa_agent.sender_style(phone, pool) == "neutral"
    pool.fetchrow.return_value["incomplete"] = 0
    monkeypatch.delenv("WHATSAPP_OWNER_NUMBERS")
    assert await wa_agent.sender_style(phone, pool) == "team"


@pytest.mark.asyncio
async def test_no_suffix_matching_and_no_privilege_from_a_caller(monkeypatch):
    monkeypatch.setenv("WHATSAPP_OWNER_NUMBERS", "+" + _LOCAL)
    pool = AsyncMock()
    pool.fetchrow.return_value = {
        "incomplete": 0,
        "staff": 0,
        "clients": 0,
        "prospects": 0,
        "other": 0,
    }
    assert await wa_agent.sender_style("+" + _FOREIGN, pool) == "lead"
    assert pool.fetchrow.await_args.args[1] == [_FOREIGN, "+" + _FOREIGN]
    for invalid in ("", "123", None, "owner-" + _NUMBER, _NUMBER + "@lid"):
        assert await wa_agent.sender_style(invalid, pool) == "neutral"
    assert pool.fetchrow.await_count == 1
    assert await wa_agent.sender_style(_NUMBER, pool) == "lead"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "staff,clients,prospects,other,expected",
    [
        (1, 0, 0, 0, "team"),
        (1, 1, 0, 0, "team"),
        (0, 1, 0, 0, "client"),
        (0, 0, 2, 0, "lead"),
        (0, 0, 0, 0, "lead"),
        (0, 1, 1, 0, "neutral"),
        (2, 0, 0, 0, "neutral"),
        (0, 0, 0, 1, "neutral"),
        (0, 2, 0, 0, "neutral"),
    ],
)
async def test_only_a_style_is_returned(staff, clients, prospects, other, expected):
    pool = AsyncMock()
    pool.fetchrow.return_value = {
        "staff": staff,
        "incomplete": 0,
        "clients": clients,
        "prospects": prospects,
        "other": other,
    }
    assert await wa_agent.sender_style(_NUMBER, pool) == expected
    assert set(pool.fetchrow.await_args.args[1]) == {_NUMBER, "+" + _NUMBER, "0" + _LOCAL}


@pytest.mark.asyncio
async def test_incomplete_active_roster_data_does_not_make_a_lead_or_grant_team_style():
    pool = AsyncMock()
    pool.fetchrow.return_value = {
        "incomplete": 1,
        "staff": 0,
        "clients": 0,
        "prospects": 0,
        "other": 0,
    }
    assert await wa_agent.sender_style(_NUMBER, pool) == "neutral"
    assert "coalesce(role, '')" in pool.fetchrow.await_args.args[0]


@pytest.mark.asyncio
async def test_east_asian_numbers_never_match_an_indonesian_truncated_alias(monkeypatch):
    pool = AsyncMock()
    pool.fetchrow.return_value = {
        "staff": 0,
        "clients": 0,
        "incomplete": 0,
        "prospects": 0,
        "other": 0,
    }
    monkeypatch.setenv("WHATSAPP_OWNER_NUMBERS", _LOCAL)
    monkeypatch.setenv("WHATSAPP_TEAM_NUMBERS", _LOCAL + ":Operator")
    assert await wa_agent.sender_style(_NUMBER, pool) == "lead"
    assert await wa_agent.sender_style("+" + _LOCAL, pool) == "lead"
    assert pool.fetchrow.await_args.args[1] == ["+" + _LOCAL]
    monkeypatch.setenv("WHATSAPP_TEAM_NUMBERS", "+" + _LOCAL + ":Operator")
    assert await wa_agent.sender_style("+" + _LOCAL, pool) == "team"


@pytest.mark.asyncio
async def test_worker_profile_header_reaches_real_build_dependency(monkeypatch):
    import httpx
    from fastapi import FastAPI

    from backend.app.core.config import settings
    from backend.app.routers import wa_package
    from backend.services.integrations import wa_inbox_bot as bot

    app = FastAPI()
    app.include_router(wa_package.router)
    app.dependency_overrides[wa_package.require_internal_caller] = lambda: None
    app.dependency_overrides[wa_package.get_orchestrator] = FakeOrchestrator
    monkeypatch.setattr(settings, "wa_inbox_bot_profile_key", "test-key-for-in-process-only")
    monkeypatch.setattr(settings, "wa_mirror_internal_key", "test-internal-only")
    monkeypatch.setattr(bot, "get_rag_worker_url", lambda: "http://test.invalid")
    monkeypatch.setattr(bot, "_rag_client", None)
    ctor = httpx.AsyncClient

    def local(**kwargs):
        return ctor(transport=httpx.ASGITransport(app=app), **kwargs)

    monkeypatch.setattr(bot.httpx, "AsyncClient", local)
    client = await bot._get_rag_client()
    try:
        for key, expected in [(None, True), ("", False), ("incorrect", False)]:
            headers = {} if key is None else {"X-WA-Bot-Profile-Key": key}
            resp = await client.post(
                "/api/wa-package/build",
                headers=headers,
                json={
                    "query": "What is a KITAS?",
                    "thread_epoch": 1,
                    "dlp": True,
                    "conversation_style": "team",
                },
            )
            assert resp.status_code == 200
            data = json.loads(resp.json()["package_wire"])
            assert ("operational colleague" in data["persona_digest"]) == expected
    finally:
        await bot.close_rag_client()


@pytest.mark.asyncio
async def test_identity_failure_does_not_delay_or_leak(caplog):
    async def stall(*args):
        await asyncio.sleep(10)

    pool = AsyncMock()
    pool.fetchrow.side_effect = stall
    assert await asyncio.wait_for(wa_agent.sender_style(_NUMBER, pool), 0.6) == "neutral"
    pool.fetchrow.side_effect = RuntimeError(_NUMBER)
    assert await wa_agent.sender_style(_NUMBER, pool) == "neutral"
    assert _NUMBER not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "style,word",
    [("team", "operativ"), ("client", "pratica"), ("lead", "Bali Zero"), ("owner", "Zero")],
)
async def test_worker_greets_immediately_but_never_rewrites_thanks(monkeypatch, style, word):
    monkeypatch.setattr(wa_codex_leg, "sender_style", AsyncMock(return_value=style))
    stubs = _wire_stubs(monkeypatch, query="ciao")
    reply = await _run()
    assert word in reply.text
    assert reply.served_by == "scripted_greeting"
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()
    _wire_stubs(monkeypatch, query="grazie")
    assert (await _run()).text == "Prego!"


@pytest.mark.asyncio
async def test_bound_sender_recognition_runs_alongside_history(monkeypatch):
    stubs = _wire_stubs(monkeypatch, query="What is a KITAS?")
    entered = asyncio.Event()
    loader = wa_codex_leg._load_bound_thread_context

    async def context(*args, **kwargs):
        await asyncio.wait_for(entered.wait(), 0.5)
        return await loader(*args, **kwargs)

    async def identify(*args):
        entered.set()
        return "team"

    monkeypatch.setattr(wa_codex_leg, "_load_bound_thread_context", context)
    monkeypatch.setattr(wa_codex_leg, "sender_style", identify)
    await _run()
    data = stubs.rag_client.post.await_args.kwargs["json"]
    assert data["conversation_style"] == "team" and data["dlp"]
    assert "628111" not in json.dumps(data)


@pytest.mark.asyncio
async def test_only_profile_verified_request_can_select_style():
    q = "How do I get a work visa?"
    request = WaPackageBuildRequest(query=q, thread_epoch=0, conversation_style="team", dlp=True)

    async def package(auth):
        result = await build_wa_package(request, orchestrator=FakeOrchestrator(), verified_bot=auth)
        assert hashlib.sha256(result.package_wire.encode()).hexdigest() == result.package_hash
        return json.loads(result.package_wire)

    public = await package(False)
    internal = await package(True)
    assert "operational colleague" in internal["persona_digest"]
    assert "operational colleague" not in public["persona_digest"]
    assert public["history"] == internal["history"]
    assert public["evidence_inputs"] == internal["evidence_inputs"]
    assert set(public) == set(internal)
    with pytest.raises(ValueError):
        WaPackageBuildRequest(query=q, thread_epoch=0, conversation_style="admin")


@pytest.mark.asyncio
async def test_no_subject_or_style_injection_in_public_requests():
    q = "Can I do that online?"
    req = WaPackageBuildRequest(
        query=q, history=pair("NPWP", "NPWP"), thread_epoch=1, conversation_style="owner", dlp=True
    )
    out = await build_wa_package(req, orchestrator=FakeOrchestrator(), verified_bot=False)
    data = json.loads(out.package_wire)
    assert (
        data["history"][-1]["content"] == q
        and "operational colleague" not in data["persona_digest"]
    )


@pytest.mark.asyncio
async def test_profile_dependency_requires_the_existing_dedicated_credential(monkeypatch):
    from starlette.requests import Request

    from backend.app.core.config import settings
    from backend.app.routers.wa_package import _verified_bot

    synthetic = "sample-test-only"
    monkeypatch.setattr(settings, "wa_inbox_bot_profile_key", synthetic)
    for key, ok in [(None, False), ("other", False), (synthetic, True)]:
        headers = [] if key is None else [(b"x-wa-bot-profile-key", key.encode())]
        assert await _verified_bot(Request({"type": "http", "headers": headers})) is ok


@pytest.mark.asyncio
async def test_role_never_authorizes_a_private_tool_or_changes_a_customer_price():
    from unittest.mock import patch

    from backend.services.rag.agentic import wa_package_builder

    h = pair("How do I open a PT PMA?", "PT PMA")
    with patch.object(wa_package_builder, "get_pricing_service") as factory:
        factory.return_value.search_service.return_value = {
            "services": {},
            "search_query": "PT PMA",
        }
        for style in ("team", "client", "lead", "owner"):
            req = WaPackageBuildRequest(
                query="What are the fees?",
                history=h,
                thread_epoch=0,
                conversation_style=style,
                dlp=True,
            )
            out = await build_wa_package(req, orchestrator=FakeOrchestrator(), verified_bot=True)
            assert factory.return_value.search_service.call_args.args[0] == "What are the fees?"
            assert json.loads(out.package_wire)["evidence_inputs"]["dlp"]
        assert factory.return_value.search_service.call_count == 4

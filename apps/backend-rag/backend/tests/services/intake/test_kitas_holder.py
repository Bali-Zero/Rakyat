"""Synthetic holder evidence across the shared intake entry point."""

import pytest

from backend.services.intake import extract


@pytest.mark.parametrize("source", ["drive", "whatsapp"])
@pytest.mark.parametrize("layout", ["lines", "inline", "portal"])
async def test_holder_pair_through_worker_input(monkeypatch, source, layout):
    async def no_model(*args, **kwargs):
        pytest.fail("labeled evidence should be deterministic")

    monkeypatch.setattr(extract, "_ollama_generate", no_model)
    if layout == "portal":
        page = (
            "Informasi Izin Tinggal\nValid From Valid Until\nPersonal Information "
            "Passport (or other travel document) Information Residence Information\n"
            "Passport No. Address\nT12345678 SAMPLE STREET\nFull name Date of Issue\n"
            "HOLDER EXAMPLE 01/01/2020 City\nDate of Expiry\n01/01/2030"
        )
    elif layout == "inline":
        page = "Permit No: 2C11XY12345\nFull name: HOLDER EXAMPLE\nPassport Number: T12345678\nValid Until: 2028-03-12"
    else:
        page = (
            "KITAS\nNama lengkap\nHOLDER EXAMPLE\nNomor Paspor\nT12345678\nValid Until: 2028-03-12"
        )
    result = await extract.extract_stage(
        {
            "source": source,
            "stage_output": {
                "classify": {"doc_type": "itas", "ocr_text_per_page": [{"page": 0, "text": page}]}
            },
        },
        "extract",
    )
    fields = result["fields"]
    assert fields["name"]["value"].upper() == "HOLDER EXAMPLE"
    assert fields["passport_no"]["value"] == "T12345678"
    assert fields["passport_no"]["source_page"] == 1
    assert fields["expiry"]["value"] == (None if layout == "portal" else "2028-03-12")


@pytest.mark.parametrize(
    "pages",
    [
        ["Name: HOLDER EXAMPLE", "Passport No: T12345678"],
        [
            "Name: HOLDER EXAMPLE\nPassport No: T12345678",
            "Name: OTHER HOLDER\nPassport No: T23456789",
        ],
        ["Name: HOLDER EXAMPLE\nPassport No: T12345678\nPassport No: T23456789"],
        ["Name: HOLDER EXAMPLE\nPassport No: T12345678é"],
    ],
)
async def test_uncorroborated_passport_never_becomes_routing_evidence(pages):
    async def guesses(*args):
        return '{"passport_no":{"value":"T12345678","confidence":1,"source_page":1}}'

    r = await extract.extract_fields("kitas", pages, generate_fn=guesses)
    assert r["fields"]["passport_no"]["value"] is None


@pytest.mark.parametrize(
    ("second", "expected"),
    [("T12345678", "T12345678"), ("T12345978", "T12345678é"), ("", "T12345678é")],
)
async def test_noisy_portal_value_needs_agreeing_second_read(second, expected):
    from io import BytesIO

    from PIL import Image

    from backend.services.intake.kitas_holder import recheck_portal_passport

    image = BytesIO()
    Image.new("RGB", (500, 300), "white").save(image, "PNG")

    def observation(text, y):
        return {"text": text, "x": 0.3, "y": y, "w": 0.1, "h": 0.025}

    observations = [
        observation("Informasi Izin Tinggal", 0.1),
        observation("Personal Information", 0.2),
        observation("Passport (or other travel document) Information", 0.3),
        observation("Passport No.", 0.4),
        observation("T12345678é", 0.435),
    ]

    async def recognize(crop):
        assert 0 < Image.open(BytesIO(crop)).width < 500
        return {"observations": [observation(second, 0)] if second else []}

    checked = await recheck_portal_passport(image.getvalue(), observations, recognize)
    assert checked[-1]["text"] == expected
    assert observations[-1]["text"] == "T12345678é"


@pytest.mark.parametrize(
    ("rows", "state"),
    [
        ([], "not_found"),
        (["other"], "name_conflict"),
        (["holder", "other"], "ambiguous"),
        (["unverified"], "unverified"),
        (["holder"], "exact"),
    ],
)
async def test_canonical_lookup_requires_unique_verified_passport_and_full_name(rows, state):
    from unittest.mock import AsyncMock

    from backend.services.intake.kitas_holder import canonical_match

    conn = AsyncMock()
    conn.fetch.return_value = [
        {
            "id": i + 1,
            "uuid": "550e8400-e29b-41d4-a716-446655440000",
            "full_name": "Someone Else" if r == "other" else "Holder Example",
            "verified": "false" if r == "unverified" else None,
        }
        for i, r in enumerate(rows)
    ]
    result = await canonical_match(conn, " holder  example ", "T12345678")
    assert result["state"] == state
    assert ("id" in result) == (state == "exact")
    assert "deleted_at IS NULL" in conn.fetch.await_args.args[0]


@pytest.mark.parametrize(
    ("remote", "local_uuid", "local_name", "expected_decision"),
    [
        ("exact", "abc", "HOLDER EXAMPLE", "AUTO_ATTACH"),
        ("exact", "other", "HOLDER EXAMPLE", "LINK_CANDIDATE"),
        ("exact", "abc", "DIFFERENT HOLDER", "LINK_CANDIDATE"),
        ("unavailable", "abc", "HOLDER EXAMPLE", "AMBIGUOUS"),
        ("not_found", "abc", "HOLDER EXAMPLE", "AMBIGUOUS"),
    ],
)
async def test_route_never_uses_a_fly_primary_key_as_a_local_id(
    monkeypatch, remote, local_uuid, local_name, expected_decision
):
    from unittest.mock import AsyncMock, MagicMock

    from backend.services.intake import crm_push, routing

    conn = MagicMock()
    pool = MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    probe = AsyncMock(
        return_value={"state": "exact", "uuid": "abc", "id": 198}
        if remote == "exact"
        else {"state": remote}
    )
    monkeypatch.setattr(crm_push, "lookup_kitas_holder", probe)
    monkeypatch.setattr(
        routing,
        "_match_person_strong",
        AsyncMock(
            return_value=[
                {
                    "id": 27,
                    "client_uuid": local_uuid,
                    "name": local_name,
                    "table": "clients",
                    "method": "passport_number",
                    "id_verified": True,
                    "score": 1.0,
                    "matched_value": "T12345678",
                }
            ]
        ),
    )
    entity = await routing.resolve_entity(
        {"name": {"value": "HOLDER EXAMPLE"}, "passport_no": {"value": "T12345678"}}, "kitas", pool
    )
    assert entity["decision"] == expected_decision
    assert entity["reason"]["kita_holder"]["state"] == remote
    probe.assert_awaited_once_with("HOLDER EXAMPLE", "T12345678")
    if remote == "exact" and expected_decision != "AUTO_ATTACH":
        assert entity["reason"]["kita_holder"]["id"] == 198
        assert (await routing._resolve_routing_target(conn, entity))["client_id"] is None
    elif expected_decision == "AUTO_ATTACH":
        assert entity["candidates"][0]["id"] == 27


async def test_lookup_endpoint_checks_the_existing_service_credential(monkeypatch):
    from unittest.mock import AsyncMock

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app.core.config import settings
    from backend.app.dependencies import get_database_pool
    from backend.app.routers import crm_clients

    app = FastAPI()
    app.include_router(crm_clients.router)
    pool = AsyncMock()
    app.dependency_overrides[get_database_pool] = lambda: pool
    pool.fetch.return_value = []
    monkeypatch.setattr(settings, "wa_mirror_crm_write_enabled", True)
    monkeypatch.setattr(settings, "wa_mirror_crm_write_key", "test-service-auth")
    client = TestClient(app)
    url = "/api/crm/clients/resolve-kitas-holder"
    body = {"name": "Holder Example", "passport_no": "T12345678"}
    assert client.post(url, json=body).status_code == 401
    pool.fetch.assert_not_awaited()
    ok = client.post(url, json=body, headers={"X-CRM-Write-Key": "test-service-auth"})
    assert ok.status_code == 200 and ok.json() == {"state": "not_found"}
    pool.fetch.assert_awaited_once()


async def test_distinct_expiries_on_issued_permit():
    page = (
        "Name: HOLDER EXAMPLE\nPassport No. T12345678\n"
        "Passport Expiry: 2030-08-12\nValid Until: 2028-09-12"
    )
    fields = (await extract.extract_fields("kitas", [page]))["fields"]
    assert fields["expiry"]["value"] == "2028-09-12"
    assert fields["passport_expiry"]["value"] == "2030-08-12"

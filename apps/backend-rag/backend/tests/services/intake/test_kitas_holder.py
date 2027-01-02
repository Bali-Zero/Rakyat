"""Synthetic holder evidence across the shared intake entry point."""

import json

import pytest

from backend.services.intake import extract


@pytest.mark.parametrize("source", ["drive", "whatsapp"])
@pytest.mark.parametrize("layout", ["lines", "inline", "portal"])
async def test_holder_pair_through_worker_input(monkeypatch, source, layout):
    async def no_model(*args, **kwargs):
        return '{"expiry":{"value":"2028-03-12","source_page":1}}'

    monkeypatch.setattr(extract, "_ollama_generate", no_model)
    if layout == "portal":
        page = (
            "Informasi Izin Tinggal\nValid From Valid Until\nPersonal Information "
            "Passport (or other travel document) Information Residence Information\n"
            "Passport No. Address\nT12345678 SAMPLE STREET\nFull name Date of Issue\n"
            "HOLDER EXAMPLE 01/01/2020 City\nDate of Expiry\nMALE 01/01/2030 District"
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


PERMIT = "PERMIT NUMBER : 2C11XY12345\nSTAY PERMIT EXPIRY : 12/03/2028\n"
TITLE = "HOLDER EXAMPLE\n" + PERMIT
PASSPORT = "Passport Number\nNomor Paspor : T12345678\n"
LAW = "\n1. According to Article 63 Act Number 6 Year 2011 concerning Immigration, every guarantor"
PORTAL = (
    "Informasi Izin Tinggal\nPermit Number : 2C11XY12345\nPersonal Information\nHOLDER EXAMPLE\n"
    "Passport (or other travel document) Information\nPassport No. T12345678\nDate of Expiry"
)


async def read_permit(doc_type, pages, name="Holder Example"):
    async def model(*args):
        return json.dumps(
            {
                "name": {"value": name, "confidence": 0.9, "source_page": 1},
                "passport_no": {"value": "T12345678", "confidence": 1, "source_page": 1},
            }
        )

    return (await extract.extract_fields(doc_type, pages, generate_fn=model))["fields"]


@pytest.mark.parametrize("doc_type", ["itk", "itap"])
@pytest.mark.parametrize(
    "pages",
    [
        [TITLE + "Passport Number\r\nNomor Paspor : T12345678\r\nPassport Expiry"],
        [TITLE + "Passport Number\nNomor Paspor\n: T12345678\nPassport Expiry"],
        [TITLE + "Passport Number : T12345678"],
        [TITLE.replace("STAY", "RE-ENTRY") + "Passport Number : T12345678"],
        ["ELECTRONIC LIMITED STAY PERMIT\n" + TITLE + PASSPORT],
        ["RESIDENCE PERMIT\n" + TITLE + PASSPORT + "Guarantor Name : OTHER EXAMPLE\n"],
        ["Full Name : HOLDER EXAMPLE\nAddress\n" + PERMIT + PASSPORT],
        [TITLE + PASSPORT + "Guarantor\nFull Name : OTHER EXAMPLE"],
        [TITLE + "Passport No:\nPassport No: T12345678"],
        [TITLE + "Nomor Paspor\nPassport Number : T12345678"],
        [TITLE + "Passport Number : T12345678\nNomor Paspor : T12345678"],
        [PORTAL],
    ],
)
async def test_an_official_permit_gives_the_number_beside_the_name_read(doc_type, pages):
    fields = await read_permit(doc_type, [page + LAW for page in pages])
    # The name stays the model's own reading, with the model's confidence.
    assert fields["name"] == {"value": "Holder Example", "confidence": 0.85, "source_page": 1}
    assert (fields["passport_no"]["value"], fields["passport_no"]["source_page"]) == (
        "T12345678",
        1,
    )


async def test_a_kitas_page_without_a_name_read_by_itself_gives_no_passport():
    # The label reader takes this page without the model, and finds no name on it.
    assert (await read_permit("kitas", [TITLE + PASSPORT + LAW]))["passport_no"]["value"] is None


@pytest.mark.parametrize("doc_type", ["itk", "itap"])
@pytest.mark.parametrize(
    "pages",
    [
        # Two people, or a second person who cannot be read whole.
        [TITLE + PASSPORT + TITLE.replace("HOLDER", "OTHER")],
        [TITLE, TITLE.replace("HOLDER", "OTHER") + PASSPORT],
        [TITLE + PASSPORT, TITLE.replace("HOLDER", "OTHER") + PASSPORT],
        [TITLE + PASSPORT, "Name: OTHER EXAMPLE"],
        ["HOLDER (1)\n" + PERMIT + PASSPORT + "OTHER EXAMPLE\n" + PERMIT],
        [TITLE + PASSPORT + "Passport Number : T23456789"],
        [TITLE + "Passport Number : T12345678\nNomor Paspor\n: T23456789"],
        [TITLE + "Passport Number : T23456789\nNomor Paspor : T12345678"],
        ["Full Name\nNama Penjamin HOLDER EXAMPLE\n" + PERMIT + PASSPORT],
        # The name read is the guarantor's, whatever else it is on the page.
        [TITLE + PASSPORT + "Guarantor Name : HOLDER EXAMPLE"],
        [TITLE + PASSPORT + "Guarantor\nFull Name\nNama Lengkap : HOLDER EXAMPLE"],
        [TITLE + PASSPORT + "SPONSOR NAME HOLDER EXAMPLE"],
        [TITLE + PASSPORT + "Immigration officer\nHOLDER EXAMPLE"],
        ["RESIDENCE PERMIT\n" + TITLE + "Guarantor Name : OTHER EXAMPLE\n" + PASSPORT],
        [TITLE + PASSPORT + "HOLDER EXAMPLE"],
        # The passport comes before the name: whose it is, the page does not say.
        [PERMIT + PASSPORT + "HOLDER EXAMPLE"],
        # A letter that quotes a permit, signed by who guarantees for its holder.
        ["Surat Pernyataan\n" + TITLE + PASSPORT + "As penjamin of\nName : OTHER EXAMPLE"],
        ["I, the undersigned\n" + TITLE + PASSPORT],
        # A second paper in the file, whatever it is, and a page that could not be read.
        [TITLE + PASSPORT, ""],
        [TITLE + PASSPORT, "OTHER EXAMPLE\nPERMIT NUMBER\n: 2C11XY99999\nSTAY PERMIT EXPIRY : 1"],
        [TITLE + PASSPORT + "OTHER EXAMPLE\nPERMIT NUMBER\n: 2C11XY99999"],
        [TITLE + PASSPORT, "Surname : OTHER\nGiven Names : PERSON\nDocument No : P9876543"],
        [TITLE + PASSPORT, "KARTU TANDA PENDUDUK\n5171010101900001\nOTHER EXAMPLE"],
        [TITLE + PASSPORT + "P<XXXOTHER<<EXAMPLE<<<<<<"],
        ["Guarantor\nPenjamin\n" + TITLE + PASSPORT],
        # No number that can be a passport.
        [TITLE + "Passport Number\nNomor Paspor\nPassport Expiry : 12/03/2028"],
        [TITLE + "Passport Number : T1234567B90"],
        [TITLE + "Passport Number :"],
        ["HOLDER EXAMPLE\n" + PASSPORT],
    ],
)
async def test_a_file_with_any_second_voice_gives_no_passport(doc_type, pages):
    pages = [page + LAW if page else page for page in pages]
    assert (await read_permit(doc_type, pages))["passport_no"]["value"] is None


@pytest.mark.parametrize(
    "page",
    [
        TITLE + PASSPORT,
        "HOLDER EXAMPLE\nPERMIT NUMBER : 2C11XY12345\n" + PASSPORT + LAW,
        PORTAL.replace("Informasi Izin Tinggal", "Chat"),
    ],
)
async def test_a_page_that_is_not_the_form_nor_the_portal_gives_no_passport(page):
    assert (await read_permit("itk", [page]))["passport_no"]["value"] is None


@pytest.mark.parametrize(
    "name", [None, "", "Holder", "HolderExample", "- -", ". .", "Other Example", "Holder Exampel"]
)
async def test_the_name_read_has_to_be_whole_and_printed_on_the_page(name):
    fields = await read_permit("itap", [TITLE + PASSPORT + LAW], name=name)
    assert fields["passport_no"]["value"] is None
    assert (fields["name"]["value"] or "") == (name or "")


@pytest.mark.parametrize("doc_type", ["kitas", "itap", "itk"])
@pytest.mark.parametrize(
    ("state", "decision"),
    [("name_conflict", "AMBIGUOUS"), ("ambiguous", "AMBIGUOUS"), ("not_found", "NO_MATCH")],
)
async def test_every_permit_passport_is_confirmed_in_kita(monkeypatch, doc_type, state, decision):
    from unittest.mock import AsyncMock, MagicMock

    from backend.services.intake import crm_push, routing

    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock()
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)

    asked = []

    async def person_strong(_conn, fields):
        asked.append(set(fields))
        return []

    lookup = AsyncMock(return_value={"state": state})
    monkeypatch.setattr(crm_push, "lookup_kitas_holder", lookup)
    monkeypatch.setattr(routing, "_match_person_strong", person_strong)
    monkeypatch.setattr(routing, "_match_fuzzy_name", AsyncMock(return_value=[]))
    fields = {"name": {"value": "Holder Example"}, "passport_no": {"value": "T12345678"}}
    found = await routing.resolve_entity(fields, doc_type, pool)
    assert found["decision"] == decision
    lookup.assert_awaited_once_with("Holder Example", "T12345678")
    assert all("passport_no" not in names for names in asked)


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

    from backend.services.intake.kitas_holder import canonical_match, holder_proofs

    conn = AsyncMock()
    conn.fetch.return_value = [
        {
            "id": i + 1,
            "normalized_passport": "T12345678",
            "uuid": "550e8400-e29b-41d4-a716-446655440000",
            "full_name": "Someone Else" if r == "other" else "Holder Example",
            "verified": "false" if r == "unverified" else None,
        }
        for i, r in enumerate(rows)
    ]
    proof = holder_proofs("test-service-auth", " holder  example ", "T12345678")
    result = await canonical_match(conn, "test-service-auth", **proof)
    assert result["state"] == state
    assert ("id" in result) == (state == "exact")
    assert "deleted_at IS NULL" in conn.fetch.await_args.args[0]


@pytest.mark.parametrize(
    ("remote", "uuid", "local_pp", "decision"),
    [
        ("exact", "abc", "T12345678", "AUTO_ATTACH"),
        ("exact", "other", "T12345678", "LINK_CANDIDATE"),
        ("exact", "abc", None, "AUTO_ATTACH"),
        ("exact", "abc", "M11111111", "LINK_CANDIDATE"),
        ("not_found", "abc", "T12345678", "AUTO_ATTACH"),
        ("ambiguous", "abc", None, "AMBIGUOUS"),
    ],
)
async def test_canonical_result_preserves_independent_permit_match(
    monkeypatch, remote, uuid, local_pp, decision
):
    from unittest.mock import AsyncMock

    from backend.services.intake import crm_push, routing

    candidate = {"table": "clients", "id": 27, "method": "kitas_number", "score": 1.0}
    local = AsyncMock()
    local.fetch.return_value = [
        {
            "id": 27,
            "uuid": uuid,
            "passport_number": local_pp,
            "full_name": "Holder Example",
            "id_verified": True,
        }
    ]
    reply = {"state": "exact", "uuid": "abc", "id": 198} if remote == "exact" else {"state": remote}
    monkeypatch.setattr(crm_push, "lookup_kitas_holder", AsyncMock(return_value=reply))
    status, candidates, reason = await routing._corroborate_kitas_holder(
        local, "Holder Example", "T12345678", [candidate], "AUTO_ATTACH", [candidate], {}
    )
    assert status == decision
    assert reason["kita_holder"] == reply
    assert all(c["id"] == 27 for c in candidates)
    if remote == "exact" and status == "LINK_CANDIDATE":
        assert not candidates
        assert (
            await routing._resolve_routing_target(
                local, {"decision": status, "candidates": candidates}
            )
        )["client_id"] is None


async def test_transient_canonical_failure_retries(monkeypatch):
    from unittest.mock import AsyncMock

    from backend.services.intake import crm_push, routing
    from backend.services.intake.worker import TransientStageError

    monkeypatch.setattr(
        crm_push, "lookup_kitas_holder", AsyncMock(return_value={"state": "unavailable"})
    )
    with pytest.raises(TransientStageError):
        await routing._corroborate_kitas_holder(
            AsyncMock(), "Holder Example", "T12345678", [], "NO_MATCH", [], {}
        )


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
    from backend.services.intake.kitas_holder import holder_proofs

    body = holder_proofs("test-service-auth", "Holder Example", "T12345678")
    assert client.post(url, json=body).status_code == 401
    assert client.post(url, json=body, headers={"X-CRM-Write-Key": "wrong-key"}).status_code == 401
    monkeypatch.setattr(settings, "wa_mirror_crm_write_enabled", False)
    assert (
        client.post(url, json=body, headers={"X-CRM-Write-Key": "test-service-auth"}).status_code
        == 503
    )
    monkeypatch.setattr(settings, "wa_mirror_crm_write_enabled", True)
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


@pytest.mark.parametrize(
    ("permit_block", "expected"),
    [
        ("Valid From Valid Until\n01/01/2027 12/03/2028", "2028-03-12"),
        ("Valid Until : 12/03/2028", "2028-03-12"),
        ("Valid Until :", ""),
    ],
)
async def test_portal_overlay_preserves_legacy_fields_and_grounds_validity(permit_block, expected):
    async def legacy(*_):
        return '{"name":{"value":"Holder Example"},"sponsor":{"value":"Synthetic Sponsor"},"kitas_no":{"value":"FAKE123"},"expiry":{"value":"2030-01-01"}}'

    page = (
        "Informasi Izin Tinggal\n" + permit_block + "\nPersonal Information\n"
        "Passport (or other travel document) Information\nDate of Expiry 01/01/2030"
    )
    out = await extract.extract_fields("kitas", [page], generate_fn=legacy)
    f = out["fields"]
    assert (f["expiry"]["value"] or "") == expected
    assert f["kitas_no"]["value"] == "FAKE123" and f["sponsor"]["value"] == "Synthetic Sponsor"
    assert f["name"]["value"] == "Holder Example" and f["passport_no"]["value"] is None


def test_request_proofs_are_per_request_and_contain_no_input_fields():
    from backend.services.intake.kitas_holder import holder_proofs

    a = holder_proofs("synthetic", "Holder Example", "T12345678")
    b = holder_proofs("synthetic", "Holder Example", "T12345678")
    assert a.keys() == b.keys() == {"nonce", "passport_tag", "holder_tag"}
    assert all(a[k] != b[k] for k in a)
    assert "Holder" not in str(a) and "T12345678" not in str(a)


def test_sequential_residence_expiry_stays_out_of_passport_field():
    from backend.services.intake.kitas_holder import passport_expiry

    text = (
        "Informasi Izin Tinggal\nPersonal Information\n"
        "Passport (or other travel document) Information\n"
        "Residence Information\nDate of Expiry: 01/01/2030"
    )
    assert passport_expiry(text) is None


async def test_actual_lookup_request_carries_only_keyed_proofs(monkeypatch):
    import json
    import secrets

    import httpx

    from backend.services.intake import crm_push

    service_key = secrets.token_hex(32)

    def observe(request):
        assert request.url.path == "/api/crm/clients/resolve-kitas-holder"
        assert request.headers["X-CRM-Write-Key"] == service_key
        assert set(json.loads(request.content)) == {"nonce", "passport_tag", "holder_tag"}
        assert b"Holder" not in request.content and b"T12345678" not in request.content
        return httpx.Response(200, json={"state": "not_found"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(observe)) as client:
        monkeypatch.setattr(crm_push, "_get_client", lambda: client)
        result = await crm_push.lookup_kitas_holder(
            "Holder Example", "T12345678", service_key=service_key
        )
    assert result == {"state": "not_found"}


def test_grouped_residence_only_date_cannot_supply_passport_expiry():
    from backend.services.intake.kitas_holder import passport_expiry

    headers = (
        "Informasi Izin Tinggal\nPersonal Information "
        "Passport (or other travel document) Information Residence Information\n"
    )
    assert passport_expiry(headers + "Date of Expiry\n01/01/2030") is None
    assert passport_expiry(headers + "Date of Expiry\nFEMALE 01/01/2030 District") == "01/01/2030"


def test_reviewed_passport_formatting_compares_the_same_identity(monkeypatch):
    from backend.services.intake import kitas_holder

    monkeypatch.setattr(kitas_holder.secrets, "token_hex", lambda _: "0" * 32)
    reference = kitas_holder.holder_proofs("synthetic", "Holder Example", "T12345678")
    assert kitas_holder.holder_proofs("synthetic", "Holder Example", "t12-34 5678") == reference


async def test_review_lookup_credential_is_not_a_general_crm_write_credential(monkeypatch):
    import secrets

    import httpx

    from backend.services.intake import crm_delivery, crm_push

    for name in ("INTAKE_CRM_PUSH_WRITE_KEY", "WA_MIRROR_CRM_WRITE_KEY"):
        monkeypatch.delenv(name, raising=False)
    credential = secrets.token_hex(32)
    monkeypatch.setenv("INTAKE_KITAS_LOOKUP_KEY", credential)
    assert crm_push.crm_write_key_from_env() is None
    assert crm_delivery.crm_write_key_from_env() is None

    def receive(request):
        assert request.url.path == "/api/crm/clients/resolve-kitas-holder"
        assert request.headers["X-CRM-Write-Key"] == credential
        return httpx.Response(200, json={"state": "not_found"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(receive)) as client:
        monkeypatch.setattr(crm_push, "_get_client", lambda: client)
        result = await crm_push.lookup_kitas_holder("Holder Example", "T12345678")
    assert result == {"state": "not_found"}


async def test_exact_labeled_pair_reaches_routing_when_model_returns_a_different_name():
    async def model(*_):
        return '{"name":{"value":"Different Example"},"kitas_no":{"value":"PERMIT123"}}'

    pages = [{"text": "KITAS\nFull name: Holder Example\nPassport No: T12345678"}]
    result = await extract.extract_fields("kitas", pages, generate_fn=model)
    assert result["fields"]["name"]["value"] == "Holder Example"
    assert result["fields"]["passport_no"]["value"] == "T12345678"
    assert result["fields"]["kitas_no"]["value"] == "PERMIT123"

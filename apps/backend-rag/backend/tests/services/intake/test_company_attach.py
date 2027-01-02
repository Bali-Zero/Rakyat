"""A company document is filed alone only on two independent proofs of its own subject."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.intake import auto_attach, company_attach, routing
from backend.services.intake.company_attach import Company, assess

NIB = "1234567890123"
NPWP = "0123456789012345"
ALFA = Company(1, "PT Alfa Sample Studio", NIB, "", ((11, "Ada Example"),))
BETA = Company(2, "PT. BETA SAMPLE TRADING", "", NPWP, ((22, "Bo Example"),))
TWIN = Company(3, "Alfa Sample Studio", "", "", ())
BOOK = [ALFA, BETA]


def named(name):
    return {"company_name": {"value": name, "confidence": 0.9, "source_page": 1}}


@pytest.mark.parametrize(
    ("doc_type", "fields", "text", "senders", "proofs"),
    [
        ("nib", named("PT ALFA SAMPLE STUDIO") | {"nib_number": NIB}, "", set(), "number+name"),
        ("nib", named("PT ALFA SAMPLE") | {"nib_number": NIB}, "", set(), "number+name"),
        ("nib", {"nib_number": NIB}, "", {11}, "number+sender"),
        ("sk_kemenkumham", named("P.T. Alfa Sample Studio"), "", {11, 99}, "name+sender"),
        (
            "akta_pendirian",
            named("PT ALFA SAMPLE STUDIO"),
            "PT Alfa Sample Studio, Direktur ADA EXAMPLE, PT ALFA SAMPLE STUDIO, PT Bank Sample",
            set(),
            "name+owner",
        ),
    ],
)
def test_two_proofs_name_the_company(doc_type, fields, text, senders, proofs):
    company, found, _ = assess(BOOK, doc_type, fields, text, senders)
    assert company is ALFA
    assert "+".join(found) == proofs


def test_a_tax_card_names_its_company_under_a_plain_name():
    fields = {"npwp_number": "01.234.567.8-901.2345", "name": "BETA SAMPLE TRADING"}
    assert assess(BOOK, "npwp", fields, "", set())[:2] == (BETA, ("number", "name"))
    assert assess(BOOK, "akta_pendirian", {"name": BETA.name}, "", {22})[2] == "no_known_subject"


def test_a_person_with_a_company_like_name_keeps_their_own_tax_card():
    card = {"npwp_number": "999999999999999", "name": "Alfa Sample Studio"}
    assert assess(BOOK, "npwp", card, "", {11})[2] == "no_known_subject"
    card["name"] = "PT Alfa Sample Studio"
    assert assess(BOOK, "npwp", card, "", {11})[:2] == (ALFA, ("name", "sender"))


LESS_NAMED = "another_company_is_named_as_often"
FOUNDED_BY_ALFA = (
    "AKTA PENDIRIAN PT GAMMA SAMPLE HOLDING. PT Gamma Sample Holding didirikan oleh "
    "PT ALFA SAMPLE STUDIO, diwakili ADA EXAMPLE. PT Gamma Sample Holding berkedudukan di Bali"
)


@pytest.mark.parametrize(
    ("book", "fields", "text", "senders", "why"),
    [
        (BOOK, named("PT ALFA SAMPLE STUDIO"), "", set(), "one_proof"),
        (BOOK, {"nib_number": NIB}, "", set(), "one_proof"),
        (BOOK, named("PT ALFA SAMPLE STUDIOS"), "", {11}, "no_known_subject"),
        (BOOK, {}, "PT ALFA SAMPLE STUDIO, ADA EXAMPLE", {11}, "no_known_subject"),
        (BOOK, {"nib_number": NIB[:-1]}, "", {11}, "no_known_subject"),
        # The deed of a new company, read as the company that founds it.
        (BOOK, named("PT ALFA SAMPLE STUDIO"), FOUNDED_BY_ALFA, set(), LESS_NAMED),
        (BOOK, named("PT ALFA SAMPLE STUDIO"), FOUNDED_BY_ALFA, {11}, LESS_NAMED),
        # Another company with the same first word is another company.
        (
            BOOK,
            named("PT ALFA SAMPLE STUDIO"),
            "PT Alfa Sample Studio, ADA EXAMPLE. " + "PT Alfa Gamma Holding. " * 3,
            {11},
            LESS_NAMED,
        ),
        # The same deed read right: the founder alone is known, and is not the subject.
        (BOOK, named("PT GAMMA SAMPLE HOLDING"), FOUNDED_BY_ALFA, {11}, "no_known_subject"),
        (
            BOOK,
            named("PT ALFA SAMPLE STUDIO"),
            "PT Alfa Sample Studio dan PT Beta Sample Trading",
            {11},
            "more_than_one_company",
        ),
        (BOOK, named(BETA.name) | {"nib_number": NIB}, "", {11}, "more_than_one_company"),
        (
            BOOK,
            named("PT GAMMA SAMPLE HOLDING") | {"nib_number": NIB},
            "",
            {11},
            "number_and_name_disagree",
        ),
        ([ALFA, TWIN], named("PT ALFA SAMPLE STUDIO"), "", {11}, "more_than_one_company"),
        ([], named("PT ALFA SAMPLE STUDIO"), "", {11}, "no_known_subject"),
    ],
)
def test_a_doubt_stays_in_review(book, fields, text, senders, why):
    company, _, reason = assess(book, "akta_pendirian", fields, text, senders)
    assert (company, reason) == (None, why)


@pytest.fixture
def gate(monkeypatch):
    """The gate with a waiting NIB of ALFA; the writer and the delivery are doubles."""
    monkeypatch.setenv("INTAKE_AUTO_ATTACH_ENABLED", "true")
    monkeypatch.setenv("INTAKE_WRITER_ENABLED", "true")
    monkeypatch.delenv("INTAKE_COMPANY_AUTO_ATTACH_ENABLED", raising=False)
    row = {
        "id": 5,
        "queue_id": 6,
        "status": "review_pending",
        "routing": {"doc_type": "nib", "client_id": 11, "company_id": None},
        "entity_resolution": {"decision": "LINK_CANDIDATE"},
        "sender_phone": None,
        "source_context": {"chat_type": "direct"},
        "stage_output": {
            "extract": {"fields": named("PT ALFA SAMPLE STUDIO") | {"nib_number": NIB}},
            "classify": {"ocr_text_per_page": [{"page": 0, "text": "NIB"}, "page two", None]},
        },
    }
    conn = AsyncMock()
    conn.transaction = MagicMock()
    conn.fetchrow.return_value = row
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    plan = SimpleNamespace(blocked=False, block_reasons=[], payload={}, queue_id=6)
    done = SimpleNamespace(outcome="committed", doc_id=None)
    calls = SimpleNamespace(
        plan=AsyncMock(return_value=plan),
        commit=AsyncMock(return_value=done),
        deliver=AsyncMock(return_value={"status": "pushed"}),
    )
    monkeypatch.setattr(company_attach, "_companies", AsyncMock(return_value=BOOK))
    persons = AsyncMock(return_value=[])
    monkeypatch.setattr(company_attach, "_match_person_strong", persons)
    monkeypatch.setattr(company_attach.intake_writer, "plan_commit", calls.plan)
    monkeypatch.setattr(company_attach.intake_writer, "execute_commit", calls.commit)
    monkeypatch.setattr(
        company_attach.intake_crm_delivery, "deliver_committed_to_crm", calls.deliver
    )
    return SimpleNamespace(row=row, conn=conn, pool=pool, plan=plan, calls=calls, persons=persons)


async def test_the_document_is_filed_on_the_company_and_on_no_client(gate):
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert verdict["committed"] is True
    assert (verdict["company_id"], verdict["proofs"]) == (1, ["number", "name"])
    assert "FOR UPDATE" in gate.conn.fetchrow.await_args.args[0]
    planned = gate.calls.plan.await_args.kwargs
    assert (planned["override_company_id"], planned["company_explicit"]) == (1, True)
    assert (planned["override_client_id"], planned["client_explicit"]) == (None, True)
    assert gate.plan.payload["company_proofs"] == ["number", "name"]
    assert gate.calls.commit.await_args.kwargs == {
        "dry_run": False,
        "advance_from": "review_pending",
        "advance_to": "auto_routed",
    }
    gate.calls.deliver.assert_awaited_once()


@pytest.mark.parametrize(
    ("env", "row", "why"),
    [
        ({"INTAKE_COMPANY_AUTO_ATTACH_ENABLED": "false"}, {}, "company_killswitch_off"),
        ({"INTAKE_AUTO_ATTACH_ENABLED": ""}, {}, "company_killswitch_off"),
        ({"INTAKE_WRITER_ENABLED": ""}, {}, "writer_off"),
        ({}, {"status": "review_claimed"}, "not_review_pending"),
        ({}, {"routing": {"doc_type": "passport"}}, "not_a_company_document"),
        ({}, {"stage_output": {"extract": {"fields": {"nib_number": NIB}}}}, "one_proof"),
    ],
)
async def test_nothing_is_planned_without_the_switches_or_the_proofs(
    gate, monkeypatch, env, row, why
):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    gate.row.update(row)
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert (verdict["committed"], verdict["skipped"]) == (False, why)
    gate.calls.plan.assert_not_awaited()


async def test_a_number_that_a_person_holds_too_stays_in_review(gate):
    gate.persons.return_value = [{"table": "clients", "id": 11, "method": "npwp"}]
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert verdict["skipped"] == "a_person_holds_this_number"
    gate.calls.plan.assert_not_awaited()


async def test_a_blocked_plan_leaves_the_proposal_in_review(gate):
    gate.plan.blocked, gate.plan.block_reasons = True, ["company 1 is deleted"]
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert verdict["skipped"] == "plan_blocked"
    assert gate.calls.commit.await_args.kwargs == {"dry_run": False}
    gate.calls.deliver.assert_not_awaited()


async def test_a_group_member_or_a_team_number_is_no_proof(gate, monkeypatch):
    gate.row["sender_phone"] = "+62 840-0022-0000"
    gate.row["stage_output"]["extract"]["fields"] = {"nib_number": NIB}
    match = AsyncMock(return_value=[{"id": 11}])
    monkeypatch.setattr(company_attach, "_match_sender_phone", match)
    monkeypatch.setenv("BZ_INTERNAL_PHONE_NUMBERS", "+6284000220000")
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert verdict["skipped"] == "one_proof"
    match.assert_not_awaited()
    monkeypatch.setenv("BZ_INTERNAL_PHONE_NUMBERS", "")
    monkeypatch.setattr(auto_attach, "INTERNAL_PHONE_NUMBERS", ())
    gate.row["source_context"] = {"chat_type": "group"}
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert verdict["skipped"] == "one_proof"
    match.assert_not_awaited()
    gate.row["source_context"] = {"chat_type": "direct"}
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert verdict["proofs"] == ["number", "sender"]


@pytest.mark.parametrize(
    ("doc_type", "decision", "client_id", "committed", "expected"),
    [
        ("nib", "LINK_CANDIDATE", 11, True, ["company"]),
        ("nib", "LINK_CANDIDATE", 11, False, ["company", "direct_phone"]),
        ("nib", "AUTO_ATTACH", None, True, ["company"]),
        ("nib", "NO_MATCH", None, False, ["company"]),
        ("npwp", "AUTO_ATTACH", 11, True, ["person"]),
        ("passport", "LINK_CANDIDATE", 11, True, ["direct_phone"]),
    ],
)
async def test_a_company_paper_is_offered_to_the_company_before_the_sender(
    monkeypatch, doc_type, decision, client_id, committed, expected
):
    calls = []

    def record(name, verdict):
        async def called(*_args, **_kwargs):
            calls.append(name)
            return verdict

        return called

    no = {"committed": False, "skipped": "test"}
    monkeypatch.setattr(
        company_attach, "try_company_auto_attach", record("company", {"committed": committed})
    )
    monkeypatch.setattr(auto_attach, "try_auto_attach", record("person", no))
    monkeypatch.setattr(auto_attach, "try_direct_phone_auto_attach", record("direct_phone", no))
    await routing._try_auto_attach_after_route(
        proposal_id=5,
        proposal={
            "pipeline_version": "v2",
            "routing": {"doc_type": doc_type, "client_id": client_id},
            "entity_resolution": {"decision": decision},
        },
        pool=None,
        sender_phone=None,
        source_context=None,
        effective_status="review_pending",
    )
    assert calls == expected

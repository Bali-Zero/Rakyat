"""Service cards, company block round 3 (migration 426): the file against its reviewed list.

Parsed, not executed: the executed form is ``tests/db/test_service_cards_round3_426_pg.py``.
Three parts in one file: rows changed in place on seven live cards (reworded or switched off), rows
added to those cards, and two services retired from the catalogue.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
FIXTURE = FIXTURES / "company_cards_round3.json"
BATCH_4 = FIXTURES / "company_cards_batch4.json"
FOLLOWUP_416 = FIXTURES / "company_cards_followup_416.json"
OTHER_FIXTURES = (
    "visa_cards_seed.json",
    "visa_cards_batch1.json",
    "visa_cards_batch1_followup.json",
    "visa_cards_batch2.json",
    "visa_cards_batch3.json",
    "tax_cards_batch5.json",
)
MIGRATION = (
    Path(__file__).resolve().parents[4]
    / "db"
    / "migrations_v2"
    / "426_service_cards_company_round3.sql"
)
MARK = "-- === ROLLBACK ==="
# sha256 of the reviewed list of this migration, not a credential.
LIST_SHA256 = (
    "23abeedb605dd4a4638f51c295e1b826391a8f2727b5fd89ec0e9ace49f4607e"  # pragma: allowlist secret
)
TAG = "migration_426"
TEXT_FIELDS = ("label", "client_text", "condition_text")
ADD_FIELDS = ("label", "client_text", "provider", "condition_text", "reuse", "source")

PT_PMA = "company_pt_pma"
REVISION = "company_revision"
DISSOLVING = "company_dissolving"
ALCOHOL = "company_alcohol_bc"
HOTEL = "company_sls_hotel"
VILLA = "company_sls_villa"
SLHS = "company_slhs"
SEVEN = (PT_PMA, REVISION, DISSOLVING, ALCOHOL, HOTEL, VILLA, SLHS)
RETIRED = ["company_revision_akta", "company_alcohol_abc"]
REPLACED_BY = {"company_revision_akta": REVISION, "company_alcohol_abc": ALCOHOL}

_TOKEN = re.compile(r"'(?:[^']|'')*'|NULL|true|false|\d+")

REWORD_GUARDS = (
    "AND d.source <> 'request'",
    "AND d.label = v.old_label",
    "AND d.client_text = v.old_client_text",
    "AND d.condition_text IS NOT DISTINCT FROM v.old_condition_text::text",
    "\n  AND d.active",
)
SWITCH_GUARDS = (
    "AND d.source <> 'request'",
    "AND d.label = v.label",
    "AND d.client_text = v.client_text",
    "AND d.condition_text IS NOT DISTINCT FROM v.condition_text::text",
)

# ---- the cards as they are AFTER the migration, key by key, in order (written out, not computed):
# "all" is asked of every client, "offer" is a one-click offer ("only when ..."), "off" is switched off.
AFTER = {
    PT_PMA: [
        ("shareholder_passport", "all"),
        ("director_passport", "offer"),
        ("commissioner_passport", "offer"),
    ],
    REVISION: [
        ("shareholders_resolution", "offer"),
        ("premises_location_map", "offer"),
        ("premises_lease_agreement", "offer"),
        ("premises_land_certificate", "offer"),
        ("director_passport", "offer"),
        ("commissioner_passport", "offer"),
    ],
    DISSOLVING: [
        ("shareholders_resolution", "all"),
        ("notarial_power_of_attorney", "offer"),
    ],
    ALCOHOL: [
        ("tourism_business_licence", "off"),
        ("alcohol_distributor_appointment_letter", "all"),
        ("skpl_technical_data_form", "all"),
        ("nppbkc_certificate", "offer"),
        ("slhs_certificate", "offer"),
        ("building_permit_or_slf", "offer"),
        ("nppbkc_application_letter", "offer"),
        ("nppbkc_presentation_readiness_letter", "offer"),
        ("nppbkc_location_inspection_request", "offer"),
        ("premises_site_plan", "offer"),
        ("premises_floor_plan", "offer"),
        ("building_permit", "offer"),
        ("nitku_registration_proof", "offer"),
        ("nppbkc_sworn_statement", "offer"),
        ("company_nib", "all"),
        ("sertifikat_standar", "all"),
    ],
    HOTEL: [
        ("sls_application_form", "offer"),
        ("premises_site_plan", "offer"),
        ("premises_floor_plan", "offer"),
        ("tourism_business_licence", "off"),
        ("environmental_lab_test_results", "all"),
        ("food_safety_training_certificate_handlers", "offer"),
        ("accommodation_cleaning_staff_training_certificate", "all"),
        ("ikl_self_assessment_form", "all"),
        ("food_handler_health_briefing_letter", "offer"),
        ("accommodation_cleanliness_briefing_letter", "offer"),
        ("company_nib", "all"),
        ("sertifikat_standar", "all"),
        ("pool_water_lab_results", "offer"),
        ("food_handler_swab_results", "offer"),
    ],
    VILLA: [
        ("sls_application_form", "offer"),
        ("premises_site_plan", "offer"),
        ("premises_floor_plan", "offer"),
        ("tourism_business_licence", "off"),
        ("environmental_lab_test_results", "all"),
        ("food_handler_health_briefing_letter", "offer"),
        ("accommodation_cleanliness_briefing_letter", "offer"),
        ("ikl_self_assessment_form", "all"),
        ("food_safety_training_certificate_handlers", "offer"),
        ("accommodation_cleaning_staff_training_certificate", "all"),
        ("company_nib", "all"),
        ("sertifikat_standar", "all"),
        ("pool_water_lab_results", "offer"),
        ("food_handler_swab_results", "offer"),
    ],
    SLHS: [
        ("food_safety_training_certificate_responsible", "all"),
        ("food_safety_training_certificate_handlers", "offer"),
        ("dam_hygiene_training_certificate", "offer"),
        ("environmental_lab_test_results", "all"),
        ("ikl_inspection_form", "all"),
        ("company_nib", "all"),
        ("sertifikat_standar", "offer"),
        ("food_handler_health_certificate", "all"),
        ("depot_water_lab_results", "offer"),
        ("further_hazard_test_results", "offer"),
        ("sugar_salt_fat_lab_results", "offer"),
    ],
}

# ---- label and client text, word for word, of every row asked of every client after the migration and
# of every row the two fact checks touched (a switched-off row keeps the words it had).
NIB = (
    "Company NIB",
    "The business identification number certificate (NIB) of your company, issued through the "
    "government's online licensing system (OSS).",
)
STANDARD = (
    "Standard Certificate (Sertifikat Standar)",
    "Your company's Standard Certificate (Sertifikat Standar) for the business activity covered by "
    "this application.",
)
SLS_FORM = (
    "Application form, Sertifikat Laik Sehat",
    "Only if the health office handling your file asks for its own application form: we prepare "
    "the application form for the Sertifikat Laik Sehat (the health certificate for "
    "accommodation) for your property.",
)
SLS_SITE_PLAN = (
    "Site plan of the location of the accommodation",
    "Only if the health office handling your file asks for it: a site plan showing the location "
    "of your accommodation.",
)
SLS_FLOOR_PLAN = (
    "Layout of the building",
    "Only if the health office handling your file asks for it: a layout (floor plan) of the "
    "building your accommodation occupies.",
)
SLS_LAB = (
    "Lab results: drinking water, indoor air and food",
    "Laboratory results on your property's drinking water, indoor air and/or ready-to-serve food, "
    "issued by an accredited laboratory or a laboratory appointed by local government, confirming "
    "compliance with the applicable environmental-health quality standards, no more than 6 months "
    "old.",
)
SLS_FOOD_TRAINING = (
    "Food-safety course certificates of the outlet's manager and handlers",
    "Only if your property runs its own food outlet subject to food-safety training at the level "
    "of the food-hygiene certificate (SLHS): the food-safety course certificate of the outlet's "
    "manager or person in charge, and of at least 50% of its food handlers. A work-competency "
    "certificate from a licensed certification body, or another certificate from a course "
    "covering ready-to-serve food safety under the Ministry of Health curriculum, is accepted "
    "instead.",
)
SLS_CLEANING = (
    "Course certificate of your cleaning staff",
    "The course certificates of your cleaning (housekeeping) staff: at least 50% of your cleaning "
    "staff must hold one. The course is given by an accredited training institute, through the "
    "Ministry of Health's online learning platform or in local-government training; a "
    "competency-test certificate from a licensed certification body is accepted instead.",
)
SLS_IKL = (
    "Environmental health self-assessment form (IKL)",
    "We prepare the environmental health inspection (IKL) self-assessment form with you before "
    "the health office's on-site inspection.",
)
SLS_HSP = (
    "Food-safety briefing certificates of the outlet's manager and handlers",
    "Only if your property runs its own food outlet subject to the food hygiene and sanitation "
    "label (Label HSP): the food-safety briefing certificate of the outlet's manager or person "
    "in charge and of its food handlers.",
)
SLS_CLEANLINESS = (
    "Attendance letter, accommodation-cleanliness session",
    "Only if the health office handling your file asks for it and your business classification "
    "(KBLI) code is 55201, 55202, 55300, 55209, 55400, 55901, 55909 or 87303: a letter showing "
    "your staff attended an accommodation-cleanliness briefing session.",
)
SLS_POOL = (
    "Lab results: pool, spa or public bathing facility water",
    "Only if your property has a swimming pool, a spa or a public bathing facility: laboratory "
    "results of its water, issued by an accredited laboratory or a laboratory appointed by local "
    "government, confirming compliance with the applicable environmental-health quality "
    "standards, no more than 6 months old.",
)
SLS_SWAB = (
    "Swab tests: food handlers and equipment",
    "Only if the health office handling your file asks for them: laboratory results of the rectal "
    "swabs of your food handlers and of swab tests of your kitchen equipment.",
)
SLS_LICENCE = (
    "Business licence in the tourism sector",
    "Your company's business licence (Perizinan Berusaha) in the tourism sector, issued by the "
    "Ministry of Tourism and Creative Economy.",
)
SLS_TWIN = {
    "sls_application_form": SLS_FORM,
    "premises_site_plan": SLS_SITE_PLAN,
    "premises_floor_plan": SLS_FLOOR_PLAN,
    "tourism_business_licence": SLS_LICENCE,
    "environmental_lab_test_results": SLS_LAB,
    "food_safety_training_certificate_handlers": SLS_FOOD_TRAINING,
    "accommodation_cleaning_staff_training_certificate": SLS_CLEANING,
    "ikl_self_assessment_form": SLS_IKL,
    "food_handler_health_briefing_letter": SLS_HSP,
    "accommodation_cleanliness_briefing_letter": SLS_CLEANLINESS,
    "company_nib": NIB,
    "sertifikat_standar": STANDARD,
    "pool_water_lab_results": SLS_POOL,
    "food_handler_swab_results": SLS_SWAB,
}
NPPBKC_NEW = (
    "Only if you are applying for a new NPPBKC (the customs excise business registration number) "
    "for these premises and no location-inspection report issued within the preceding 3 months is "
    "available: "
)
TEXTS = {
    (PT_PMA, "shareholder_passport"): (
        "Passport of each shareholder",
        "Your passport photo page, and the same for each other shareholder (a company has 2 or "
        "more). Please also tell us each shareholder's percentage of shares, email address, phone "
        "number and address in Bali.",
    ),
    (PT_PMA, "director_passport"): (
        "Passport or ID card of each director without shares",
        "Only if your company has, or will have, at least one director who holds no shares: the "
        "passport photo page of each such director or, for an Indonesian director, the Indonesian "
        "identity card (KTP). A director who is also a shareholder is covered by the "
        "shareholders' passports above.",
    ),
    (PT_PMA, "commissioner_passport"): (
        "Passport or ID card of each commissioner without shares",
        "Only if your company has, or will have, at least one commissioner who holds no shares: "
        "the passport photo page of each such commissioner or, for an Indonesian commissioner, "
        "the Indonesian identity card (KTP). A commissioner who is also a shareholder is covered "
        "by the shareholders' passports above.",
    ),
    (REVISION, "director_passport"): (
        "Passport or ID card of each director without shares",
        "Only if your company has at least one director who holds no shares: the passport photo "
        "page of each such director or, for an Indonesian director, the Indonesian identity card "
        "(KTP).",
    ),
    (REVISION, "commissioner_passport"): (
        "Passport or ID card of each commissioner without shares",
        "Only if your company has at least one commissioner who holds no shares: the passport "
        "photo page of each such commissioner or, for an Indonesian commissioner, the Indonesian "
        "identity card (KTP).",
    ),
    (DISSOLVING, "shareholders_resolution"): (
        "Shareholders' resolution deciding dissolution",
        "We prepare the shareholders' resolution (RUPS, the general meeting of shareholders) "
        "deciding to dissolve the company, for the required signatures.",
    ),
    (DISSOLVING, "notarial_power_of_attorney"): (
        "Notarial power of attorney of an absent director",
        "Only if a director of the company is absent and cannot sign in person (for example, "
        "because the director is abroad): a power of attorney made before a notary, signed by "
        "that director, naming the person who acts in the director's place for the dissolution.",
    ),
    (ALCOHOL, "alcohol_distributor_appointment_letter"): (
        "Appointment letter from a Distributor or Sub-Distributor",
        "A letter from a registered alcohol Distributor or Sub-Distributor, naming your company "
        "as its direct seller.",
    ),
    (ALCOHOL, "skpl_technical_data_form"): (
        "SKPL-B/C technical data form",
        "We prepare the government's technical-data form for your class (Golongan) B and C "
        "direct-seller certificate (SKPL, Surat Keterangan Penjual Langsung).",
    ),
    (ALCOHOL, "nppbkc_location_inspection_request"): (
        "Request for the customs inspection of the location",
        NPPBKC_NEW + "we prepare the request to the customs office (Bea Cukai) for the "
        "location-inspection report that the NPPBKC application needs.",
    ),
    (ALCOHOL, "premises_site_plan"): (
        "Plan of the area around the premises (for NPPBKC)",
        NPPBKC_NEW + "a plan of the area around your premises, to go with the request for the "
        "inspection report; the customs office checks it against your building permit (PBG, or "
        "the older IMB).",
    ),
    (ALCOHOL, "premises_floor_plan"): (
        "Internal floor plan of the premises (for NPPBKC)",
        NPPBKC_NEW + "the internal floor plan of your premises showing its designated use, to go "
        "with the request for the inspection report.",
    ),
    (ALCOHOL, "building_permit"): (
        "Building permit of the premises (PBG or IMB)",
        NPPBKC_NEW + "the building permit of your premises (PBG, or the older IMB), against "
        "which the customs office checks your area plan.",
    ),
    (ALCOHOL, "tourism_business_licence"): (
        "Business licence in the tourism sector",
        "Your company's business licence (Perizinan Berusaha) in the tourism sector.",
    ),
    (ALCOHOL, "company_nib"): NIB,
    (ALCOHOL, "sertifikat_standar"): STANDARD,
    (SLHS, "food_safety_training_certificate_responsible"): (
        "Food-safety course certificate of the person in charge",
        "The food-safety course certificate of the manager or person in charge of the premises "
        "(for a drinking-water depot, the depot hygiene-sanitation course certificate). A "
        "work-competency certificate from a licensed certification body, or another certificate "
        "from a course covering ready-to-serve food safety under the Ministry of Health "
        "curriculum, is accepted instead. If the person in charge is also your only food handler "
        "or depot operator, this one certificate is enough.",
    ),
    (SLHS, "food_safety_training_certificate_handlers"): (
        "Food-safety training certificates of your food handlers",
        "Only if your premises is not a drinking-water depot: the food-safety course certificates "
        "of your food handlers; at least 50% of them must hold one. A work-competency "
        "certificate from a licensed certification body, or another certificate from a course "
        "covering ready-to-serve food safety under the Ministry of Health curriculum, is "
        "accepted instead.",
    ),
    (SLHS, "dam_hygiene_training_certificate"): (
        "Hygiene-sanitation training certificates of your depot operators",
        "Only if your premises is a drinking-water depot: the depot hygiene-sanitation course "
        "certificates of your depot operators; at least 50% of your depot operators must hold "
        "one. A work-competency certificate from a licensed certification body, or another "
        "certificate from a course covering ready-to-serve food safety under the Ministry of "
        "Health curriculum, is accepted instead.",
    ),
    (SLHS, "environmental_lab_test_results"): (
        "Laboratory proof of the quality standard",
        "Laboratory results on samples of your ready-to-serve food, testing E. coli and, "
        "according to the food's risks, formalin, borax, rhodamine B and/or metanil yellow, "
        "together with tests of the water used to prepare it. Use an accredited laboratory or "
        "one appointed by local government; results must be no more than 2 months old, or 1 "
        "month when filing in Denpasar.",
    ),
    (SLHS, "ikl_inspection_form"): (
        "Environmental health inspection form (IKL)",
        "We prepare the environmental health inspection form (IKL) with you before the health "
        "office's on-site inspection.",
    ),
    (SLHS, "company_nib"): NIB,
    (SLHS, "sertifikat_standar"): (
        "Standard Certificate or licence of the food activity",
        "Only if your business holds a Standard Certificate or a licence for its food activity: "
        "your company's Standard Certificate (Sertifikat Standar) or licence for the food "
        "business activity covered by this application.",
    ),
    (SLHS, "food_handler_health_certificate"): (
        "Health evidence of each food handler or depot operator",
        "Health evidence from a healthcare facility for each food handler or drinking-water-depot "
        "operator, showing their annual health examination.",
    ),
    (SLHS, "depot_water_lab_results"): (
        "Lab results: depot drinking water and raw-water supplier",
        "Only if your premises is a drinking-water depot: laboratory results (E. coli) of the "
        "drinking water you produce, and the laboratory results of the business that supplies "
        "your raw water, issued no more than 2 months before you apply.",
    ),
    (SLHS, "further_hazard_test_results"): (
        "Further test results, when the health office asks",
        "Only if the health office asks for further tests: results of laboratory tests of "
        "specific further parameters of your ready-to-serve food, and/or health examinations of "
        "your food handlers or depot operators, where contamination by other hazards is "
        "suspected or in special conditions (for example a mining area, an industrial zone, a "
        "hajj embarkation point or a food-poisoning outbreak).",
    ),
    (SLHS, "sugar_salt_fat_lab_results"): (
        "Lab results: sugar, salt and total fat",
        "Only if the health office asks for it: laboratory results of the sugar, salt and "
        "total-fat content of your ready-to-serve food, from a government laboratory or another "
        "accredited laboratory.",
    ),
    **{(code, key): words for code in (HOTEL, VILLA) for key, words in SLS_TWIN.items()},
}
# The two accommodation-certificate cards share these words; the alcohol card has its own licence row.
assert TEXTS[(HOTEL, "tourism_business_licence")] == SLS_LICENCE

# ---- provider, source and reuse of every added row, and provider of every changed row, as literals.
ADDED = {
    (PT_PMA, "director_passport"): ("client", "house", "client_file"),
    (PT_PMA, "commissioner_passport"): ("client", "house", "client_file"),
    (REVISION, "director_passport"): ("client", "house", "client_file"),
    (REVISION, "commissioner_passport"): ("client", "house", "client_file"),
    (DISSOLVING, "notarial_power_of_attorney"): ("client", "house", "fresh"),
    (ALCOHOL, "company_nib"): ("client", "house", "client_file"),
    (ALCOHOL, "sertifikat_standar"): ("client", "house", "client_file"),
    (HOTEL, "company_nib"): ("client", "house", "client_file"),
    (HOTEL, "sertifikat_standar"): ("client", "house", "client_file"),
    (HOTEL, "pool_water_lab_results"): ("client", "official", "fresh"),
    (HOTEL, "food_handler_swab_results"): ("client", "official", "fresh"),
    (VILLA, "company_nib"): ("client", "house", "client_file"),
    (VILLA, "sertifikat_standar"): ("client", "house", "client_file"),
    (VILLA, "pool_water_lab_results"): ("client", "official", "fresh"),
    (VILLA, "food_handler_swab_results"): ("client", "official", "fresh"),
    (SLHS, "company_nib"): ("client", "official", "client_file"),
    (SLHS, "sertifikat_standar"): ("client", "official", "client_file"),
    (SLHS, "food_handler_health_certificate"): ("client", "official", "fresh"),
    (SLHS, "depot_water_lab_results"): ("client", "official", "fresh"),
    (SLHS, "further_hazard_test_results"): ("client", "official", "fresh"),
    (SLHS, "sugar_salt_fat_lab_results"): ("client", "official", "fresh"),
}
SORT_ORDER = {
    (PT_PMA, "director_passport"): 2,
    (PT_PMA, "commissioner_passport"): 3,
    (REVISION, "director_passport"): 5,
    (REVISION, "commissioner_passport"): 6,
    (DISSOLVING, "notarial_power_of_attorney"): 2,
    (ALCOHOL, "company_nib"): 15,
    (ALCOHOL, "sertifikat_standar"): 16,
    (HOTEL, "company_nib"): 11,
    (HOTEL, "sertifikat_standar"): 12,
    (HOTEL, "pool_water_lab_results"): 13,
    (HOTEL, "food_handler_swab_results"): 14,
    (VILLA, "company_nib"): 11,
    (VILLA, "sertifikat_standar"): 12,
    (VILLA, "pool_water_lab_results"): 13,
    (VILLA, "food_handler_swab_results"): 14,
    (SLHS, "company_nib"): 6,
    (SLHS, "sertifikat_standar"): 7,
    (SLHS, "food_handler_health_certificate"): 8,
    (SLHS, "depot_water_lab_results"): 9,
    (SLHS, "further_hazard_test_results"): 10,
    (SLHS, "sugar_salt_fat_lab_results"): 11,
}
# Provider "us" ("we prepare") is kept on the three changed rows that had it; every other changed row is "client".
WE_PREPARE = {
    (ALCOHOL, "nppbkc_location_inspection_request"),
    (HOTEL, "sls_application_form"),
    (VILLA, "sls_application_form"),
}
SWITCHED_OFF = {
    (ALCOHOL, "tourism_business_licence"),
    (HOTEL, "tourism_business_licence"),
    (VILLA, "tourism_business_licence"),
}
REWORDED = {
    (ALCOHOL, "nppbkc_location_inspection_request"),
    (ALCOHOL, "premises_site_plan"),
    (ALCOHOL, "premises_floor_plan"),
    (ALCOHOL, "building_permit"),
    *{
        (code, key)
        for code in (HOTEL, VILLA)
        for key in (
            "sls_application_form",
            "premises_site_plan",
            "premises_floor_plan",
            "environmental_lab_test_results",
            "food_safety_training_certificate_handlers",
            "accommodation_cleaning_staff_training_certificate",
            "food_handler_health_briefing_letter",
            "accommodation_cleanliness_briefing_letter",
        )
    },
    (SLHS, "food_safety_training_certificate_responsible"),
    (SLHS, "food_safety_training_certificate_handlers"),
    (SLHS, "dam_hygiene_training_certificate"),
    (SLHS, "environmental_lab_test_results"),
}


def _fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _rows() -> list[dict]:
    return _fixture()["rows"]


def _kind(kind: str) -> list[dict]:
    return [r for r in _rows() if r["kind"] == kind]


def _key(row: dict) -> tuple[str, str]:
    return row["code"], row["document_type"]


def _halves() -> tuple[str, str]:
    forward, rollback = MIGRATION.read_text(encoding="utf-8").split(MARK)
    return forward, rollback


def _statements(half: str) -> list[str]:
    """The statements of a half, comment lines dropped, split on a `;` outside a quoted text."""
    code = "\n".join(line for line in half.splitlines() if not line.lstrip().startswith("--"))
    statements: list[str] = []
    start, quoted = 0, False
    for position, char in enumerate(code):
        if char == "'":
            quoted = not quoted  # a doubled quote closes and reopens: the state is right after it
        elif char == ";" and not quoted:
            statements.append(code[start:position].strip())
            start = position + 1
    assert not quoted and not code[start:].strip()
    return [s for s in statements if s]


def _parse_row(line: str) -> list:
    values: list = []
    for tok in _TOKEN.findall(line.strip().rstrip(",")[1:-1]):
        if tok == "NULL":
            values.append(None)
        elif tok in ("true", "false"):
            values.append(tok == "true")
        elif tok[0] == "'":
            values.append(tok[1:-1].replace("''", "'"))
        else:
            values.append(int(tok))
    return values


def _value_rows(statement: str) -> list[list]:
    return [_parse_row(line) for line in statement.splitlines() if line.startswith("    ('")]


def _forward() -> list[str]:
    return _statements(_halves()[0])


def _rollback() -> list[str]:
    return _statements(_halves()[1])


def _code_list(statement: str, after: str) -> list[str]:
    """The codes of the first ``IN (...)`` list that follows ``after`` in a statement."""
    tail = statement[statement.index(after) :]
    block = tail[tail.index("IN (") :].split(")", 1)[0]
    return re.findall(r"'([a-z0-9_]+)'", block)


def _before() -> dict[str, list[dict]]:
    """The seven cards as the repository's fixtures leave them before this migration: batch 4 (414),
    then the four rows and two rewords of 416, each row with its position as sort_order."""
    cards = {
        c["code"]: [dict(d) for d in c["documents"]]
        for c in json.loads(BATCH_4.read_text(encoding="utf-8"))["cards"]
    }
    for row in json.loads(FOLLOWUP_416.read_text(encoding="utf-8"))["rows"]:
        docs = cards[row["code"]]
        if row["kind"] == "add":
            assert row["sort_order"] == len(docs) + 1
            docs.append(
                {"document_type": row["document_type"], **{k: row["new"][k] for k in ADD_FIELDS}}
            )
        else:
            (doc,) = [d for d in docs if d["document_type"] == row["document_type"]]
            doc.update({k: row["new"][k] for k in TEXT_FIELDS})
    for docs in cards.values():
        for position, doc in enumerate(docs, start=1):
            doc["sort_order"], doc["active"] = position, True
    return cards


def _after() -> dict[str, list[dict]]:
    """The seven cards after the migration, in sort_order."""
    cards = _before()
    for row in _rows():
        docs = cards[row["code"]]
        if row["kind"] == "add":
            docs.append(
                {
                    "document_type": row["document_type"],
                    **{k: row["new"][k] for k in ADD_FIELDS},
                    "sort_order": row["sort_order"],
                    "active": True,
                }
            )
        else:
            (doc,) = [d for d in docs if d["document_type"] == row["document_type"]]
            doc.update({k: row["new"][k] for k in (*TEXT_FIELDS, "active")})
    return {code: sorted(cards[code], key=lambda d: d["sort_order"]) for code in SEVEN}


def _mark(doc: dict) -> str:
    return "off" if not doc["active"] else ("offer" if doc["condition_text"] else "all")


def _earlier_keys() -> set[str]:
    keys = {d["document_type"] for docs in _before().values() for d in docs}
    for name in OTHER_FIXTURES:
        data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        keys |= {d["document_type"] for c in data["cards"] for d in c["documents"]}
    return keys


# ------------------------------------------------------------------ the list


def test_the_reviewed_list_is_the_one_the_migration_names() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == LIST_SHA256
    assert f"(sha256 {LIST_SHA256})" in MIGRATION.read_text(encoding="utf-8")


def test_the_list_has_the_reviewed_size_and_no_row_twice() -> None:
    rows = _rows()
    assert set(_fixture()) == {"generated_on", "rows", "catalogue", "vocabulary_added"}
    assert Counter(r["kind"] for r in rows) == {"reword": 24, "deactivate": 3, "add": 21}
    keys = [_key(r) for r in rows]
    assert len(keys) == len(set(keys)) == 48
    assert {_key(r) for r in _kind("reword")} == REWORDED
    assert {_key(r) for r in _kind("deactivate")} == SWITCHED_OFF
    assert {_key(r) for r in _kind("add")} == set(ADDED)
    assert len([r for r in _kind("add") if r["new"]["condition_text"] is None]) == 8
    assert len([r for r in _kind("add") if r["new"]["condition_text"] is not None]) == 13
    assert {r["code"] for r in rows} == set(SEVEN)
    assert [c["code"] for c in _fixture()["catalogue"]] == RETIRED
    assert all(c["is_active"] is False for c in _fixture()["catalogue"])
    assert {c["code"]: c["replaced_by"] for c in _fixture()["catalogue"]} == REPLACED_BY


def test_no_working_note_of_the_list_reaches_the_fixture() -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    for word in (
        "internal_why",
        "reading_mine",
        "existing_practices",
        "held_not_shipped",
        "closed_questions_proposed",
        "owner_and_regulation_differ",
        "advice_to_consultant",
    ):
        assert word not in text, word
    for row in _rows():
        assert set(row) <= {
            "code",
            "document_type",
            "kind",
            "sort_order",
            "old",
            "new",
            "source_note",
        }
    assert not [r for r in _rows() if r["kind"] == "link"]
    assert "company_alcohol_a'" not in MIGRATION.read_text(encoding="utf-8")


# ------------------------------------------------------------------ the statements


def test_the_forward_half_is_four_statements_in_order_with_the_guards_of_the_models() -> None:
    reword, off, insert, retire = _forward()
    assert len(_forward()) == 4
    assert reword.startswith("UPDATE service_card_documents d\nSET label = v.new_label,")
    for guard in REWORD_GUARDS:
        assert guard in reword, guard
    assert "SET label = v.new_label, client_text = v.new_client_text,\n    condition_text" in reword
    assert "active =" not in reword.split("FROM (VALUES")[0]
    assert off.startswith("UPDATE service_card_documents d\nSET active = false\nFROM (VALUES")
    for guard in SWITCH_GUARDS:
        assert guard in off, guard
    assert reword.endswith("\n  AND d.active") and off.endswith("\n  AND d.active")
    for statement in (reword, off):
        assert "JOIN practice_types pt ON pt.code = v.code\n" in statement
        assert "WHERE d.practice_type_id = pt.id\n  AND d.document_type = v.document_type\n" in (
            statement
        )
    assert insert.startswith("INSERT INTO service_card_documents (practice_type_id,")
    assert "v.sort_order, true, 'migration_426'" in insert
    assert "JOIN practice_types pt ON pt.code = v.code\n" in insert
    assert "JOIN service_cards sc ON sc.practice_type_id = pt.id\n" in insert
    assert insert.endswith("ON CONFLICT (practice_type_id, document_type) DO NOTHING")
    assert "DO UPDATE" not in insert
    assert retire.startswith("UPDATE practice_types\nSET is_active = false\nWHERE code IN (")
    assert retire.endswith("\n  AND is_active")
    assert _code_list(retire, "WHERE") == RETIRED


def test_the_rollback_is_four_statements_part_one_then_part_three_then_part_two() -> None:
    reword, off, reactivate, delete = _rollback()
    assert len(_rollback()) == 4
    forward_reword, forward_off = _forward()[:2]
    for guard in REWORD_GUARDS:
        assert guard in reword, guard
    strip = re.compile(r"^    \('.*$", re.MULTILINE)
    # The reword rollback is the forward UPDATE text with the values exchanged, nothing more.
    assert strip.sub("", reword) == strip.sub("", forward_reword)
    assert off.startswith("UPDATE service_card_documents d\nSET active = true\nFROM (VALUES")
    for guard in SWITCH_GUARDS:
        assert guard in off, guard
    assert reword.endswith("\n  AND d.active") and off.endswith("\n  AND NOT d.active")
    assert strip.sub("", off).replace("SET active = true", "SET active = false").replace(
        "AND NOT d.active", "AND d.active"
    ) == strip.sub("", forward_off)
    assert reactivate.startswith("UPDATE practice_types t\nSET is_active = true\nFROM (VALUES")
    assert "\n  AND NOT t.is_active\n" in reactivate
    assert "AND EXISTS (" in reactivate
    assert "WHERE r.code = v.replacement_code AND d.created_by = 'migration_426'" in reactivate
    assert "JOIN practice_types r ON r.id = d.practice_type_id" in reactivate
    assert delete.startswith("DELETE FROM service_card_documents d\nUSING (VALUES")
    for guard in (
        "AND d.created_by = 'migration_426'",
        "AND d.source <> 'request'",
        "AND d.label = v.label AND d.client_text = v.client_text",
        "AND d.condition_text IS NOT DISTINCT FROM v.condition_text::text",
        "JOIN practice_types pt ON pt.code = v.code",
        "AND d.document_type = v.document_type",
    ):
        assert guard in delete, guard


def test_the_sql_rows_equal_the_list() -> None:
    reword, off, insert, _ = _forward()
    back_reword, back_off, pairs, delete = _rollback()
    rewords, offs, adds = _kind("reword"), _kind("deactivate"), _kind("add")
    want = [
        [r["code"], r["document_type"], *(r[a][k] for a in ("old", "new") for k in TEXT_FIELDS)]
        for r in rewords
    ]
    assert _value_rows(reword) == want
    assert _value_rows(back_reword) == [row[:2] + row[5:] + row[2:5] for row in want]
    off_rows = [[r["code"], r["document_type"], *(r["old"][k] for k in TEXT_FIELDS)] for r in offs]
    assert _value_rows(off) == off_rows
    assert _value_rows(back_off) == off_rows
    assert _value_rows(insert) == [
        [r["code"], r["document_type"], *(r["new"][k] for k in ADD_FIELDS), r["sort_order"]]
        for r in adds
    ]
    assert _value_rows(delete) == [
        [r["code"], r["document_type"], *(r["new"][k] for k in TEXT_FIELDS)] for r in adds
    ]
    assert _value_rows(pairs) == [[code, REPLACED_BY[code]] for code in RETIRED]


def test_the_migration_is_data_only_and_writes_nothing_else() -> None:
    text = MIGRATION.read_text(encoding="utf-8")
    assert text.startswith("-- depends: 396, 414, 416\n")
    forward, rollback = _halves()
    assert MARK not in forward + rollback
    statements = _statements(forward) + _statements(rollback)
    assert len(statements) == 8
    body = "\n".join(
        line for s in statements for line in s.splitlines() if not line.startswith("    ('")
    )
    for word in ("CREATE", "ALTER", "DROP", "TRUNCATE", "GRANT"):
        assert not re.search(rf"\b{word}\b", body.upper()), word
    assert Counter(re.findall(r"\b(UPDATE|INSERT INTO|DELETE FROM)\s+(\w+)", body)) == {
        ("UPDATE", "service_card_documents"): 4,
        ("INSERT INTO", "service_card_documents"): 1,
        ("DELETE FROM", "service_card_documents"): 1,
        ("UPDATE", "practice_types"): 2,
    }
    for name in (
        "situation_questions",
        "practice_situation",
        "service_card_document_conditions",
        "practices",
        "practice_required_documents",
    ):
        assert name not in body, name
    for s in statements:
        if s.startswith("UPDATE service_card_documents") or s.startswith("DELETE"):
            assert "d.source <> 'request'" in s, s[:60]
    assert TAG in text


def test_the_header_states_the_guards_and_every_limit_of_the_rollback_in_plain_words() -> None:
    header = " ".join(
        line[3:] for line in MIGRATION.read_text(encoding="utf-8").split("\n\n")[0].splitlines()
    )
    for phrase in (
        "The statements of part 1 are guarded by matching state, not by a record that this "
        "migration wrote the row",
        "the rollback of part 2 and of part 3 also tests the stamp created_by = 'migration_426'",
        "(a) a row that held the new words before the forward half is written back",
        "(b) a row that was already switched off by hand before the forward half",
        "is switched on again by the rollback (nothing records the difference)",
        "(c) an added row is removed only while it holds created_by = 'migration_426'",
        "was never replaced and is never removed",
        "(d) practice_types has no 'updated by' stamp",
        "company_revision for company_revision_akta, company_alcohol_bc for company_alcohol_abc",
        "a service that was already inactive before the forward half is therefore switched on",
        "switched on by hand between the two halves is left as it is",
        "the rollback leaves the service retired",
        "no structured condition is written",
        "Data only",
        "resolved by practice_types.code only",
    ):
        assert phrase in header, phrase
    assert "Every guarded statement below is guarded by matching state" not in header


# ------------------------------------------------------------------ per kind, against the repository record


def test_per_kind_only_what_the_kind_may_change_changes() -> None:
    for row in _kind("reword"):
        assert row["old"]["provider"] == row["new"]["provider"], _key(row)
        assert row["old"]["active"] is True and row["new"]["active"] is True, _key(row)
        assert [row["old"][k] for k in TEXT_FIELDS] != [row["new"][k] for k in TEXT_FIELDS]
    for row in _kind("deactivate"):
        assert {k: v for k, v in row["old"].items() if k != "active"} == {
            k: v for k, v in row["new"].items() if k != "active"
        }
        assert row["old"]["active"] is True and row["new"]["active"] is False
    for row in _kind("add"):
        assert set(row["new"]) == {*ADD_FIELDS, "active"} and row["new"]["active"] is True
        assert row["new"]["provider"] in ("client", "us")
        assert row["new"]["source"] in ("official", "house")
        assert row["new"]["reuse"] in ("client_file", "fresh")


def test_old_is_the_repository_record_of_every_changed_row_and_an_added_key_is_new_to_its_card() -> (
    None
):
    before = _before()
    for row in _kind("reword") + _kind("deactivate"):
        (found,) = [d for d in before[row["code"]] if d["document_type"] == row["document_type"]]
        assert {k: found[k] for k in (*TEXT_FIELDS, "provider")} == {
            k: row["old"][k] for k in (*TEXT_FIELDS, "provider")
        }, _key(row)
        assert found["source"] != "request" and row["old"]["active"] is True
    for row in _kind("add"):
        assert row["document_type"] not in {d["document_type"] for d in before[row["code"]]}
        assert row["sort_order"] not in {d["sort_order"] for d in before[row["code"]]}


def test_provider_source_and_reuse_of_every_changed_or_added_row_are_the_literals() -> None:
    for row in _kind("add"):
        assert (
            row["new"]["provider"],
            row["new"]["source"],
            row["new"]["reuse"],
        ) == ADDED[_key(row)], _key(row)
        assert row["sort_order"] == SORT_ORDER[_key(row)], _key(row)
    for row in _kind("reword") + _kind("deactivate"):
        want = "us" if _key(row) in WE_PREPARE else "client"
        assert row["old"]["provider"] == row["new"]["provider"] == want, _key(row)
    # What the migration writes for a changed row never names provider, source or reuse.
    reword, off = _forward()[:2]
    for statement in (reword, off):
        head = statement.split("FROM (VALUES")[0]
        for column in ("provider", "source =", "reuse"):
            assert column not in head, column


# ------------------------------------------------------------------ the cards after the migration


def test_each_card_ends_with_exactly_these_keys_in_this_order_marked_all_offer_or_off() -> None:
    after = _after()
    assert set(after) == set(AFTER)
    for code, expected in AFTER.items():
        assert [(d["document_type"], _mark(d)) for d in after[code]] == expected, code
        orders = [d["sort_order"] for d in after[code]]
        assert orders == sorted(set(orders)), code  # no two rows of one card share a sort_order
    counts = {code: Counter(mark for _, mark in rows) for code, rows in AFTER.items()}
    assert counts == {
        PT_PMA: {"all": 1, "offer": 2},
        REVISION: {"offer": 6},
        DISSOLVING: {"all": 1, "offer": 1},
        ALCOHOL: {"all": 4, "offer": 11, "off": 1},
        HOTEL: {"all": 5, "offer": 8, "off": 1},
        VILLA: {"all": 5, "offer": 8, "off": 1},
        SLHS: {"all": 5, "offer": 6},
    }


def test_label_and_client_text_of_every_row_asked_of_everyone_or_touched_are_the_literals() -> None:
    after = _after()
    for (code, key), (label, text) in TEXTS.items():
        (doc,) = [d for d in after[code] if d["document_type"] == key]
        assert doc["label"] == label, (code, key)
        assert doc["client_text"] == text, (code, key)
    covered = set(TEXTS)
    for code, docs in after.items():
        for doc in docs:
            if _mark(doc) == "all":
                assert (code, doc["document_type"]) in covered, (code, doc["document_type"])
    for row in _rows():
        assert _key(row) in covered, _key(row)


def test_the_two_accommodation_certificate_cards_hold_the_same_rows_with_the_same_wording() -> None:
    after = _after()
    fields = (*ADD_FIELDS, "active")
    hotel = {d["document_type"]: {k: d[k] for k in fields} for d in after[HOTEL]}
    villa = {d["document_type"]: {k: d[k] for k in fields} for d in after[VILLA]}
    assert hotel == villa and len(hotel) == 14
    assert sorted(hotel) == sorted(SLS_TWIN)
    for key, (label, text) in SLS_TWIN.items():
        assert (hotel[key]["label"], hotel[key]["client_text"]) == (label, text)
    # Each card keeps the sort orders it had for the rows it already held.
    assert [d["sort_order"] for d in after[HOTEL]] == list(range(1, 15))
    assert [d["sort_order"] for d in after[VILLA]] == list(range(1, 15))


def test_a_switched_off_row_keeps_every_word_it_had() -> None:
    before = _before()
    for row in _kind("deactivate"):
        (found,) = [d for d in before[row["code"]] if d["document_type"] == row["document_type"]]
        assert row["new"]["label"] == found["label"]
        assert row["new"]["client_text"] == found["client_text"]
        assert row["new"]["condition_text"] == found["condition_text"] is None


def test_every_conditional_row_opens_only_when_and_only_if_and_no_other_row_does() -> None:
    for code, docs in _after().items():
        for doc in docs:
            where = (code, doc["document_type"])
            if doc["condition_text"] is None:
                assert not doc["client_text"].startswith("Only if"), where
            else:
                assert doc["condition_text"].startswith("only when "), where
                assert doc["client_text"].startswith("Only if "), where
    for row in _rows():
        new = row["new"]
        if new["condition_text"] is None:
            assert not new["client_text"].startswith("Only if"), _key(row)
        else:
            assert new["condition_text"].startswith("only when "), _key(row)
            assert new["client_text"].startswith("Only if "), _key(row)


STAFF = re.compile(
    r"\bPasal\b|\bArt\.|\bArticle\b|\bRp\b|\bhouse practice\b|\bfact check\b|\bconductor\b"
    r"|\binternal_|\bsource_note\b|\bsaved text\b|\bsources/",
    re.IGNORECASE,
)
PRICE = re.compile(r"\bIDR\b|\bUSD\b|\bEUR\b|\bRp\b|[$€£]|\d{1,3}(?:[.,]\d{3})+")


def test_labels_fit_and_no_row_carries_staff_wording_or_a_price() -> None:
    for code, docs in _after().items():
        for doc in docs:
            where = (code, doc["document_type"])
            assert 1 <= len(doc["label"]) <= 75, where
            for field in TEXT_FIELDS:
                if doc[field] is not None:
                    assert not STAFF.search(doc[field]), (where, field)
                    assert not PRICE.search(doc[field]), (where, field)
    for row in _rows():
        for side in ("old", "new"):
            if side in row:
                for field in TEXT_FIELDS:
                    if row[side][field] is not None:
                        assert not STAFF.search(row[side][field]), (_key(row), side, field)
                        assert not PRICE.search(row[side][field]), (_key(row), side, field)


def test_no_number_period_percentage_or_code_in_a_row_is_missing_from_its_source_note() -> None:
    for row in _rows():
        note = row["source_note"]
        assert note.strip(), _key(row)
        new = row["new"]
        for field in TEXT_FIELDS:
            text = new[field]
            if text is None:
                continue
            for token in re.findall(r"\d+(?:[.,]\d+)*%?", text):
                assert token in note, (_key(row), field, token)
            for period in re.findall(r"\d+ (?:month|day|year)s?", text):
                assert period in note, (_key(row), field, period)
        for field in ("label", "client_text", "condition_text"):
            if row["kind"] == "deactivate" and new[field] is not None:
                assert not re.search(r"\d", new[field]), (_key(row), field)


# ------------------------------------------------------------------ vocabulary


def test_every_new_key_is_new_and_none_differs_from_an_existing_key_only_by_case_or_underscore() -> (
    None
):
    used = {r["document_type"] for r in _kind("add")}
    earlier = _earlier_keys()
    declared = _fixture()["vocabulary_added"]
    assert earlier and len(declared) == 9
    assert set(declared) == used - earlier == used - {"company_nib", "director_passport"}
    assert all(isinstance(text, str) and text.strip() for text in declared.values())
    assert not set(declared) & earlier
    squashed = Counter(k.replace("_", "").lower() for k in set(declared) | earlier)
    assert [k for k in declared if squashed[k.replace("_", "").lower()] != 1] == []
    # A reused key is the same paper with the wording of its own card (the label lives on the card row).
    assert {"company_nib", "director_passport"} <= earlier
    assert "power_of_attorney" in earlier and "notarial_power_of_attorney" in declared


# ------------------------------------------------------------------ part 3: two services retired


def test_part_three_switches_off_only_active_rows_of_the_two_codes() -> None:
    retire = _forward()[3]
    assert _code_list(retire, "WHERE") == RETIRED
    assert retire.count("is_active") == 2


def test_the_rollback_of_part_three_is_guarded_by_the_rows_this_migration_wrote() -> None:
    back = _rollback()[2]
    assert _value_rows(back) == [
        ["company_revision_akta", REVISION],
        ["company_alcohol_abc", ALCOHOL],
    ]
    for replacement in REPLACED_BY.values():
        assert any(r["code"] == replacement for r in _kind("add")), replacement
    assert back.index("NOT t.is_active") < back.index("EXISTS")


def test_no_card_and_no_card_row_of_a_retired_service_is_written() -> None:
    for row in _rows():
        assert row["code"] not in RETIRED, _key(row)
    # The card is read (joined) only to make sure it exists before a row is added: never written.
    others = [s for s in _forward() + _rollback() if not s.startswith("INSERT")]
    assert "service_cards " not in "\n".join(others)
    insert = next(s for s in _forward() if s.startswith("INSERT"))
    assert insert.count("service_cards ") == 1 and insert.startswith(
        "INSERT INTO service_card_documents"
    )
    values = "\n".join(line for line in insert.splitlines() if line.startswith("    ('"))
    for code in RETIRED:
        assert f"'{code}'" not in values


# ------------------------------------------------------------------ what an existing practice keeps


def test_the_practice_read_and_the_required_documents_read_do_not_filter_on_the_catalogue() -> None:
    import inspect

    from backend.app.routers import crm_practices
    from backend.services.crm import card_documents, practice_situation

    for function in (
        crm_practices.get_practice,
        crm_practices.get_required_documents,
        card_documents.practice_card_state,
        card_documents.card_documents_for_practice,
        practice_situation.situation_for_practice,
    ):
        assert "is_active" not in inspect.getsource(function), function.__name__
    assert "is_active" not in crm_practices.REQUIRED_DOCUMENTS_SQL
    # The seeder reads the card of the type: it never asks whether the SERVICE is in the catalogue.
    from backend.services.crm import service_cards

    assert "is_active" not in inspect.getsource(service_cards.seed_required_documents_from_card)


class _Catalogue:
    """A connection whose ``practice_types`` lookups honour the ``is_active`` filter of the SQL."""

    IDS = {"company_revision_akta": 57, "company_revision": 56}

    def __init__(self, active: dict[str, bool]) -> None:
        self.active = active
        self.lookups: list[str] = []
        self.updates: list[tuple[str, tuple]] = []
        self.conn = MagicMock()
        self.conn.fetchrow = AsyncMock(side_effect=self._fetchrow)
        self.conn.fetchval = AsyncMock(return_value=None)
        self.conn.fetch = AsyncMock(return_value=[])
        self.conn.execute = AsyncMock(return_value=None)

        class _Context:
            async def __aenter__(_self):
                return self.conn

            async def __aexit__(_self, *exc):
                return False

        self.conn.transaction = MagicMock(return_value=_Context())
        self.pool = MagicMock()
        self.pool.acquire = MagicMock(return_value=_Context())

    async def _fetchrow(self, sql: str, *args):
        if "FROM practice_types" in sql:
            code = args[0]
            self.lookups.append(code)
            if code not in self.active:
                return None
            if "is_active = true" in sql and not self.active[code]:
                return None
            return {"id": self.IDS[code], "base_price": None, "required_documents": None}
        if "UPDATE practices" in sql:
            self.updates.append((sql, args))
            return {
                "id": 1,
                "status": "on_process",
                "client_visible": True,
                "practice_type_id": 57,
                "client_id": 42,
                "practice_type_code": "company_revision_akta",
                "practice_type_name": "Company revision",
                "completion_date": None,
            }
        return {
            "status": "on_process",
            "client_id": 42,
            "client_visible": True,
            "created_by": "creator@example.test",
            "assigned_to": "assignee@example.test",
            "practice_type_code": "company_revision_akta",
        }


async def _update(catalogue: _Catalogue, **fields):
    from backend.app.routers.crm_practices import PracticeUpdate, update_practice

    with (
        patch("backend.app.routers.crm_practices.is_crm_admin", return_value=True),
        patch("backend.app.routers.crm_practices.invalidate_cache", new=AsyncMock()),
        patch("backend.app.routers.crm_practices.to_jsonb", return_value="{}"),
    ):
        return await update_practice(
            request=MagicMock(),
            practice_id=1,
            updates=PracticeUpdate(**fields),
            db_pool=catalogue.pool,
            current_user={"id": "u1", "email": "admin@example.test", "role": "admin"},
        )


@pytest.mark.asyncio
async def test_an_update_of_a_practice_of_a_retired_service_that_does_not_carry_the_type_goes_through() -> (
    None
):
    catalogue = _Catalogue({"company_revision_akta": False, "company_revision": True})
    await _update(catalogue, notes="Waiting for the new director's passport.")
    assert catalogue.lookups == []
    # What the route WRITES: one UPDATE that sets the note and never the type.
    ((sql, args),) = catalogue.updates
    assert "Waiting for the new director's passport." in args
    assert "practice_type_id" not in sql.split("RETURNING")[0]
    assert 57 not in args and 56 not in args


@pytest.mark.asyncio
async def test_an_update_that_carries_the_retired_code_is_refused_and_an_active_one_is_accepted() -> (
    None
):
    catalogue = _Catalogue({"company_revision_akta": False, "company_revision": True})
    with pytest.raises(HTTPException) as refused:
        await _update(catalogue, practice_type_code="company_revision_akta")
    assert refused.value.status_code == 404
    assert catalogue.lookups == ["company_revision_akta"]
    assert catalogue.updates == []

    await _update(catalogue, practice_type_code="company_revision")
    assert catalogue.lookups == ["company_revision_akta", "company_revision"]
    ((sql, args),) = catalogue.updates
    assert "practice_type_id = $" in sql
    # the type written is the active one that was sent (56), never the retired one (57)
    assert 56 in args and 57 not in args

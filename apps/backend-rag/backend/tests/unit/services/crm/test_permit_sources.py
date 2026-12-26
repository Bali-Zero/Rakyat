"""Public CRM consumers must agree on each permit and its admissible enrichment."""

from datetime import date
from itertools import permutations

import pytest

from backend.services.crm.client_attention import build_client_attention, classify_immigration
from backend.services.crm.permit_label import resolve_permit_evidence, resolve_permit_label

CAT = {
    code: f"{code} - Example"
    for code in (
        "D12",
        "E28A",
        "E28B",
        "E28D",
        "E28F",
        "E31A",
        "E33G",
        "E33D",
        "E23",
        "C1",
        "C2",
        "C22A",
        "BRIDGING",
        "KITAP-INV",
        "KITAP-DEP",
        "KITAP-RET",
    )
}
NEUTRAL = (
    "",
    "visa",
    "visa kunjungan",
    "immigration document",
    "other",
    "misc document",
    "document",
    "unknown",
    "misc",
    "uncategorized",
    "profile document",
    "family document",
)
FAMILIES = {"itk": "itk", "itas": "kitas", "itap": "kitap", "imk": "merp", "evisa": "evisa"}
FIELDS = {"visa_number": " SAMPLE ", "sponsor": " TEST "}


def document(title, holder=None, slot=None, **fields):
    if slot is not None:
        fields["visa_type"] = title
        title = slot
    return {
        "id": 2,
        "document_type": title,
        "family_member_id": holder,
        "issue_date": "2026-12-10",
        "expiry_date": "2027-05-01",
        "ocr_extracted_data": {"raw_response": fields},
    }


def current(holder):
    return dict(
        document("KITAS E28A", holder), id=1, issue_date="2026-09-10", expiry_date="2026-12-22"
    )


def evidence(doc, cat=CAT):
    args = doc["document_type"], doc["ocr_extracted_data"], cat
    result = resolve_permit_evidence(*args)
    assert result.label == resolve_permit_label(*args)
    return result


def attention(*docs, cat=CAT):
    return build_client_attention(
        client={"id": 42},
        family_members=[{"id": 5}],
        documents=docs,
        company_links=[],
        lkpm_reports=[],
        today=date(2026, 12, 17),
        catalogue=cat,
    )


def snapshot(result):
    return {
        (r["subject_id"], r["document_id"], r["days"], r["state"], r["code"], r["note"])
        for r in result["attention"]
    }


def assert_details(item):
    assert (item.label["permit_number"], item.label["permit_sponsor"]) == ("SAMPLE", "TEST")


def assert_no_details(item):
    assert not item.settled_kind and not item.printed_index
    if item.label:
        assert not item.label["permit_number"] and not item.label["permit_sponsor"]


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("slot", [None, *NEUTRAL])
@pytest.mark.parametrize("cat", [CAT, None], ids=["catalogue", "offline"])
@pytest.mark.parametrize(
    ("title", "code", "allowed", "role"),
    [
        ("Visit Visa (C1)", "C1", {"itk", "evisa"}, "visit"),
        ("ITK D12 extension No. 2", "D12", {"itk"}, "itk"),
        ("KITAS E28A", "E28A", {"itas"}, "stay"),
        ("KITAP E28A", "E28A", {"itap"}, "stay"),
        ("MERP D12", "D12", {"imk"}, None),
        ("E-Visa C1", "C1", {"evisa"}, "visit"),
        ("e-Visa on Arrival", None, {"itk", "evisa"}, "visit"),
        ("Electronic Visa on Arrival", None, {"itk", "evisa"}, "visit"),
        ("Electronic Residence Permit", None, {"itas"}, "stay"),
        ("Electronic Re-entry Permit", None, {"imk"}, None),
        ("IMK Elektronik E28A", "E28A", {"imk"}, None),
        ("MERP Elektronik", None, {"imk"}, None),
        ("Izin Masuk Kembali Elektronik", None, {"imk"}, None),
        ("Visa Elektronik D12", "D12", {"evisa"}, "visit"),
        ("Visa Kunjungan Elektronik", None, {"itk", "evisa"}, "visit"),
        ("Visa Tinggal Terbatas Elektronik E28A", "E28A", {"itas"}, "stay"),
        ("ITAS Elektronik / IMK Elektronik", None, {"itas"}, "stay"),
        ("ITK Elektronik D12 / MERP Elektronik", "D12", {"itk"}, "itk"),
        ("ITAP Elektronik / Izin Masuk Kembali Elektronik", None, {"itap"}, "stay"),
        ("VOA", None, {"itk", "evisa"}, "visit"),
        ("B211A", None, {"itk", "evisa"}, "visit"),
    ],
)
def test_family_compatibility_is_independent_of_slot_print_and_order(
    title, code, allowed, role, cat, slot, holder
):
    old = current(holder)
    clean = document(title, holder, slot)
    identity = evidence(clean, cat)
    baseline = attention(old, clean, cat=cat)
    assert attention(clean, old, cat=cat) == baseline
    classification = classify_immigration(
        clean["document_type"], title if slot is not None else None, cat
    )
    assert (classification[0] if classification else None) == role
    if role == "visit":
        assert snapshot(baseline) == {(holder, 2, 135, "upcoming", code, "itk_missing")}
    elif role == "stay":
        assert not baseline["attention"]
    else:
        assert snapshot(baseline) == {(holder, 1, 5, "urgent", "E28A", None)}

    for kind, family in FAMILIES.items():
        for print_fields in ({}, {"visa_index": code}) if code else ({},):
            doc = document(title, holder, slot, permit_kind=kind, **print_fields, **FIELDS)
            item = evidence(doc, cat)
            if kind in allowed:
                assert item.settled_kind == kind
                assert item.printed_index == print_fields.get("visa_index", "")
                assert item.label["permit_family"] == family
                if code:
                    assert item.label["permit_code"] == code
                assert_details(item)
            else:
                assert item == identity
                assert_no_details(item)
            assert attention(old, doc, cat=cat) == attention(doc, old, cat=cat) == baseline


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("slot", [None, "visa", "family_document"])
@pytest.mark.parametrize("cat", [CAT, None])
def test_simultaneous_holders_keep_independent_dates_and_real_replacements(holder, slot, cat):
    other = None if holder else 5
    separate = dict(current(other), id=11, expiry_date="2026-12-24")
    retained = (other, 11, 7, "urgent", "E28A", None)
    old = current(holder)
    visit = dict(old, document_type="Visa D12", expiry_date="2027-07-05")
    title = "ITK D12 extension No. 2"
    for kind in ("itas", "itk"):
        extension = dict(
            document(title, holder, slot, permit_kind=kind, **FIELDS), expiry_date="2026-12-22"
        )
        fee = dict(
            document(title + " fee", holder, slot, permit_kind=kind, **FIELDS),
            id=4,
            expiry_date="2027-12-01",
        )
        item = evidence(extension, cat)
        assert item.label["permit_family"] == "itk"
        if kind == "itas":
            assert_no_details(item)
        else:
            assert_details(item)
        for rows in permutations((separate, visit, extension, fee)):
            assert snapshot(attention(*rows, cat=cat)) == {
                retained,
                (holder, 2, 5, "urgent", "D12", None),
            }
    baseline = attention(separate, old, cat=cat)
    for paper in ("Invoice E28A", "EPO filing", "Work Permit Letter", "BRIDGING", "IMK E28A"):
        doc = document(paper, holder, slot, permit_kind="itas", visa_index="E28A", **FIELDS)
        for rows in permutations((separate, old, doc)):
            assert attention(*rows, cat=cat) == baseline
    for replacement in ("EPO", "KITAS E28A", "E28A KITAS + MERP"):
        for rows in permutations((separate, old, document(replacement, holder, slot))):
            assert snapshot(attention(*rows, cat=cat)) == {retained}


@pytest.mark.parametrize("slot", [None, "visa", "immigration_document"])
@pytest.mark.parametrize(
    "card,kind,base,stay",
    [
        ("ITK", "itk", "D12", "2B15"),
        ("KITAS", "itas", "E28A", "2C11"),
        ("KITAP", "itap", "E28A", "2C11"),
        ("IMK", "imk", "E28A", "2C11"),
    ],
)
def test_full_reference_survives_partial_print_and_vetoes_another_suffix(
    slot, card, kind, base, stay
):
    for title in (f"{card} {base}/{stay}", f"{base} {card} {stay}", f"{card} {base}{stay} Page 1"):
        clean = evidence(document(title, slot=slot))
        for index in (base, base + stay):
            good = evidence(
                document(title, slot=slot, permit_kind=kind, visa_index=index, **FIELDS)
            )
            assert_details(good)
            assert (good.label["permit_code"], good.label["permit_stay_index"]) == (base, stay)
        for index in ("C1", base + "2B14"):
            wrong = evidence(
                document(title, slot=slot, permit_kind=kind, visa_index=index, **FIELDS)
            )
            assert wrong == clean
    for title in (f"{card} {stay}", f"{stay} {card}"):
        matching = evidence(
            document(title, slot=slot, permit_kind=kind, visa_index=base + stay, **FIELDS)
        )
        assert_details(matching)
        conflict = evidence(
            document(title, slot=slot, permit_kind=kind, visa_index=base + "2B14", **FIELDS)
        )
        assert_no_details(conflict)


@pytest.mark.parametrize(
    ("title", "caption", "token", "kind"),
    [
        ("ITK D12/2B15", "ITK D12/2B14", "D122B15", "itk"),
        ("ITK D12/2B15", "ITK D12/2B14", "D12", "itk"),
        ("ITK D12", "ITK D122B15", "D122B14", "itk"),
        ("ITK C2 2A", "ITK C22A", "C2", "itk"),
        ("ITK C2 2A", "ITK C2 2B", "C2", "itk"),
        ("ITK C2 2A", "ITK D12", "C2", "itk"),
        ("ITK D12 ke-2", "ITAS Elektronik", "D12", "itk"),
        ("ITK Elektronik C2 2A", "ITK C22A", "C2", "itk"),
        ("ITAS E28A", "Izin Tinggal Tetap Elektronik", "E28A", "itas"),
        ("ITK D12 Page 1", "KITAS D12", "D12", None),
        ("ITK D12 Page 1", "ITK C1", "D12", "itk"),
        ("KITAS E28A", "ITK E28A", "E28A", "itas"),
        ("KITAS E28A", "ITK C1", "E28A", "itas"),
        ("KITAP E28A", "KITAS E28A", None, None),
        ("MERP D12", "KITAS D12", "D12", "itas"),
        ("Visit Visa (C1)", "KITAS C1", None, None),
        ("Visitor Visa", "KITAS E28A", "E28A", "itk"),
        ("B211A", "C1", "C1", "evisa"),
        ("ITK D12", "EPO", None, None),
        ("KITAS E28A", "Invoice E28A", "E28A", "itas"),
        ("Student KITAS (Higher Education)", "ITK", None, None),
    ],
)
def test_matching_pair_cannot_authorize_conflicting_fields(title, caption, token, kind):
    raw = dict(visa_type=caption, visa_index=token, permit_kind=kind, **FIELDS)
    for cat in (CAT, None):
        assert evidence(document(title, **raw), cat) == evidence(document(title), cat)


@pytest.mark.parametrize(
    "title", ["ITK", "MERP", "E-Visa", "E28AIMK", "IMKE28A", "E28ARe-entry Permit"]
)
def test_a_complete_form_cannot_be_replaced_by_a_different_reader_family(title):
    from backend.services.crm.permit_authority import document_agrees

    raw = dict(visa_type="E28A", visa_index="E28A", permit_kind="itas", **FIELDS)
    assert not document_agrees(title, "itas", ("E28A", None), CAT)
    assert evidence(document(title, **raw)) == evidence(document(title))
    if "IMK" in title or "MERP" in title or "Re-entry" in title:
        assert classify_immigration(title, None, CAT) is None


def test_fused_and_separated_form_names_preserve_roles():
    for form, kind, role in (
        ("D12Ijin Tinggal Kunjungan", "itk", "itk"),
        ("D12E-VOA", "itk", "visit"),
        ("D12E-visa", "evisa", "visit"),
        ("D12Ijin Tinggal Kunjungan Elektronik", "itk", "itk"),
        ("D12E-ITK", "itk", "itk"),
        ("Tourist Visa D12", "itk", "visit"),
    ):
        for slot in (None, "visa"):
            doc = document(form, slot=slot, permit_kind=kind, visa_index="D12", **FIELDS)
            item = evidence(doc)
            assert_details(item)
            assert item.label["permit_code"] == "D12"
            assert classify_immigration("visa", form, CAT)[0] == role
            assert attention(current(None), doc) == attention(
                current(None), document(form, slot=slot)
            )
    assert evidence(document("E28E Visa"), dict(CAT, E28E="Example")).label["permit_code"] == "E28E"
    selected = evidence(document("d12e_itk_ke_2"), dict(CAT, D12E="Example"))
    assert selected.label["permit_code"] == "D12E"


def test_print_is_authoritative_on_scan_and_unqualified_slot_only():
    for kind, family in FAMILIES.items():
        data = dict(permit_kind=" " + kind.upper() + " ", visa_index="D122B15", **FIELDS)
        for slot in NEUTRAL:
            item = evidence(document("C1", slot=slot.replace(" ", "—"), **data))
            assert item.label["permit_family"] == family
            assert (item.label["permit_code"], item.label["permit_stay_index"]) == ("D12", "2B15")
            assert_details(item)
        assert_no_details(evidence(document("C1", **data)))
    for title in (
        "eVisa C1",
        "Telex D12",
        "Visa D12 File2",
        "KITAS D12 Page 1",
        "ITK D12 Halaman 3",
    ):
        item = evidence(document(title, visa_type="Visit Visa C1", visa_index="E28A2C11", **FIELDS))
        assert item.label["permit_code"] == "E28A"
        assert_details(item)
    for service in ("BRIDGING", "KITAP-INV", "KITAP-DEP", "KITAP-RET"):
        for slot, code in ((None, service), ("document", "C1")):
            item = evidence(
                document(service, slot=slot, permit_kind="itas", visa_index="C1", **FIELDS)
            )
            assert item.label["permit_code"] == code
            assert_no_details(item)


@pytest.mark.parametrize("token", ["C22A", "E99Z", "C1 and D12", ["C1"], {"code": "C1"}, False])
@pytest.mark.parametrize("kind", [None, "itas"])
def test_bad_print_keeps_only_the_reference_proven_by_the_title(token, kind):
    for title, code, stay in (
        ("ITK", "ITK", None),
        ("ITK D12", "D12", None),
        ("ITK D12/2B15", "D12", "2B15"),
    ):
        for printed in ("C1", token):
            item = evidence(
                document(title, visa_type="C1", permit_kind=kind, visa_index=printed, **FIELDS)
            )
            if title == "ITK" and printed == "C1" and kind is None:
                # The matching print and caption can refine an unindexed stamp.
                assert item.label["permit_code"] == "C1"
                assert_details(item)
                continue
            assert item == evidence(document(title))
            assert (item.label["permit_code"], item.label["permit_stay_index"]) == (code, stay)
            assert_no_details(item)


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("slot", [None, "visa", "family_document"])
@pytest.mark.parametrize("cat", [CAT, None])
def test_unreadable_print_preserves_the_actual_reminder_and_stay_suffix(holder, slot, cat):
    old = current(holder)
    long = dict(old, expiry_date="2027-04-04")
    for title, previous, expiry, expected in (
        ("Visa D12", long, "2027-05-01", {(holder, 2, 135, "upcoming", "D12", "itk_missing")}),
        ("Visit Visa (C1)", old, "2027-05-01", {(holder, 2, 135, "upcoming", "C1", "itk_missing")}),
        ("E28A", old, "2027-05-01", set()),
        ("e-Visa E28A", old, "2027-05-01", set()),
        ("KITAS E28A/2C11", old, "2027-01-11", {(holder, 2, 25, "urgent", "E28A", None)}),
    ):
        clean = dict(document(title, holder, slot), expiry_date=expiry)
        baseline = attention(previous, clean, cat=cat)
        assert snapshot(baseline) == expected
        for token in ("unreadable", ["C1"], "C22A"):
            new = document(title, holder, slot, visa_index=token, permit_kind="itas", **FIELDS)
            new["expiry_date"] = expiry
            item = evidence(new, cat)
            assert item == evidence(clean, cat)
            if "2C11" in title:
                assert item.label["permit_stay_index"] == "2C11"
            assert_no_details(item)
            assert (
                attention(previous, new, cat=cat) == attention(new, previous, cat=cat) == baseline
            )


@pytest.mark.parametrize("slot", [None, "visa", "family_document"])
@pytest.mark.parametrize("base,stay", [("C2", "2A"), ("C2", "2B"), ("C1", "2B")])
def test_explicit_split_survives_a_competing_catalogue_key(base, stay, slot):
    key = base + stay
    cat = {**CAT, key: "Different product"}
    for template in (
        "Visa {} {}",
        "ITK {} {}",
        "Izin Tinggal Kunjungan Elektronik {} {}",
        "{} ITK {}",
        "{} ITK Elektronik {}",
        "Visa {}/{}",
        "{} {} ITK",
        "{}ITK{}",
        "ITK {}-{} Page 1",
        "{} {}",
    ):
        title = template.format(base, stay)
        clean = evidence(document(title, slot=slot), cat)
        assert (clean.label["permit_code"], clean.label["permit_stay_index"]) == (base, stay)
        for token in (base, f"{base} {stay}"):
            good = document(title, slot=slot, permit_kind="itk", visa_index=token, **FIELDS)
            item = evidence(good, cat)
            assert (item.label["permit_code"], item.label["permit_stay_index"]) == (base, stay)
            assert item.settled_kind == "itk" and item.printed_index == token
            assert_details(item)
        for token in (key, "bad", "D12", base + "2B15"):
            bad = document(title, slot=slot, permit_kind="itk", visa_index=token, **FIELDS)
            assert evidence(bad, cat) == clean
    for title in (f"ITK {key}", f"{key} ITK", f"ITK {key} {stay}"):
        bad = document(title, slot=slot, permit_kind="itk", visa_index=base, **FIELDS)
        item = evidence(bad, cat)
        assert item.label["permit_code"] == key
        assert item.label["permit_stay_index"] == (stay if title.endswith(" " + stay) else None)
        assert_no_details(item)
    unlisted = document("ITK", slot=slot, permit_kind="itk", visa_index=f"{base} {stay}", **FIELDS)
    assert_no_details(evidence(unlisted, {key: "Different product"}))


@pytest.mark.parametrize("key", ["C22A", "C22B"])
def test_bad_print_cannot_settle_an_ambiguous_code_or_reconstruct_an_unlisted_key(key):
    cat = {**CAT, key: "Example"}
    for token in (key, "unreadable"):
        raw = dict(visa_type=key, visa_index=token, permit_kind="evisa", **FIELDS)
        for title in (key, "Visa " + key, "eVisa " + key + " 2025"):
            item = evidence(document(title, **raw), cat)
            assert item.label["permit_code"] == key
            assert_no_details(item)
        for catalogue in (cat, None):
            separate = evidence(document("Visa C2 " + key[2:], **raw), catalogue)
            assert (separate.label["permit_code"], separate.label["permit_stay_index"]) == (
                "C2",
                key[2:],
            )
            assert_no_details(separate)
            for title in ("visa", "Visa C22 " + key[-1] + " 2025"):
                item = evidence(document(title, **raw), catalogue)
                assert not item.label or item.label["permit_code"] not in ("C2", key)
                assert_no_details(item)
    unlisted = document("C31", visa_index="C31", permit_kind="itk", **FIELDS)
    assert not evidence(unlisted).label


@pytest.mark.parametrize("slot", [None, "visa"])
def test_split_product_reference_must_agree_with_the_complete_name(slot):
    for template in ("C2 2A {}", "{} C2/2A"):
        good = document(
            template.format("Visit Visa Business"), slot=slot, visa_index="C2", **FIELDS
        )
        item = evidence(good)
        assert (item.label["permit_code"], item.label["permit_stay_index"]) == ("C2", "2A")
        assert_details(item)
        wrong_name = template.format("Visit Visa Internship Akademik")
        assert evidence(document(wrong_name, slot=slot, visa_index="C2", **FIELDS)).attachment


@pytest.mark.parametrize("key", ["C22A", "C22B"])
def test_bad_print_can_retain_a_caption_key_only_with_an_independent_complete_name(key):
    from backend.services.crm.permit_names import HISTORICAL_NAMES

    cat = {**CAT, key: "Example"}
    for name in HISTORICAL_NAMES[key]:
        for title in (f"{key} {name}", f"Copy of {name} {key}"):
            bad = document(title, slot="visa", visa_index="unreadable", **FIELDS)
            item = evidence(bad, cat)
            assert item == evidence(document(title, slot="visa"), cat)
            assert item.label["permit_code"] == key
            assert_no_details(item)
    # C2 and the longer key have the same generic catalogue name.
    shared = document(key + " Example", slot="visa", visa_index="unreadable", **FIELDS)
    assert not evidence(shared, cat).label


def test_bad_print_cannot_turn_a_historical_description_into_a_selected_product():
    from backend.services.crm.permit_names import HISTORICAL_NAMES

    note = HISTORICAL_NAMES["E28G"][0]
    cat = {**CAT, "E28G": note}
    for title in (note, "Student KITAS (Higher Education)", "Copy of " + note + " E28G"):
        bad = document(title, visa_type="C1", visa_index="unreadable", **FIELDS)
        assert evidence(bad, cat) == evidence(document(title), cat)
    assert not evidence(document(note), cat).label
    assert evidence(document("Copy of " + note + " E28G"), cat).label["permit_code"] == "E28G"


def test_nontext_and_unknown_reader_values_never_supply_roles_or_private_fields():
    for value in (["E28A"], {"private": "Visit Visa (C1)"}, 42, False):
        item = evidence(document("visa", visa_type=value, sponsor=value, visa_number=value))
        assert not item.label and not item.visa_type
        assert evidence(document(value, visa_type="KITAS E28A")).attachment
        assert attention(current(None), document("visa", visa_type=value)) == attention(
            current(None)
        )
    for value in ("unknown", "e-visa", "Kitap", "itk1", 1, ["itk"]):
        for title in ("Visit Visa (C1)", "KITAS", "IMK", "misc_document"):
            assert evidence(document(title, permit_kind=value)) == evidence(document(title))


@pytest.mark.parametrize("slot", ["visa", "family_document", "immigration document"])
def test_isolated_kind_and_structured_caption_cannot_replace_a_card(slot):
    baseline = attention(current(None))
    for fields in (
        {"permit_kind": "itas"},
        {"permit_kind": "itas", "visa_index": "E28A", "visa_type": {"key": "E28A"}},
    ):
        doc = document(slot, **fields, **FIELDS)
        assert evidence(doc) == evidence(document(slot))
        assert attention(current(None), doc) == baseline
    valid = document(slot, permit_kind="itas", visa_index="E28A", **FIELDS)
    assert_details(evidence(valid))
    assert not attention(current(None), valid)["attention"]


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("slot", [None, "visa", "family_document"])
@pytest.mark.parametrize(
    "kind,indonesian,english,base,stay",
    [
        ("itas", "Terbatas", "Limited", "E28A", "2C11"),
        ("itap", "Tetap", "Permanent", "E31A", "2C11"),
        ("itk", "Kunjungan", "Visit", "D12", "2B15"),
    ],
)
def test_issued_headings_preserve_the_card_and_its_reminder(
    holder, slot, kind, indonesian, english, base, stay
):
    from backend.services.crm.document_requests import derive_document_type

    heading = f"Izin Tinggal {indonesian} Elektronik"
    translation = f"Electronic {english} Stay Permit"
    bilingual = f"{heading} / {translation}".upper()
    old = current(holder)
    if kind == "itk":
        old = dict(old, document_type="Visa D12", expiry_date="2027-07-05")
    for form in (
        heading,
        heading.replace("Izin", "Ijin"),
        "Kartu " + heading,
        f"{kind.upper()} Elektronik",
        f"{FAMILIES[kind].upper()} Elektronik",
        f"{heading} ({kind.upper()})",
        translation,
        translation.replace(" Stay", "Stay"),
        translation.replace(" ", ""),
        bilingual,
        f"{translation} / {heading}",
    ):
        for title in (form, derive_document_type(form)):
            doc = dict(document(title, holder, slot), expiry_date="2027-01-11")
            item = evidence(doc)
            assert item.label and item.label["permit_family"] == FAMILIES[kind], title
            assert not item.label["permit_stay_index"]
            state, code = ("upcoming", "D12") if kind == "itk" else ("urgent", None)
            assert snapshot(attention(old, doc)) == {(holder, 2, 25, state, code, None)}
            assert attention(doc, old) == attention(old, doc)
            if kind != "itk":
                assert not attention(old, document(title, holder, slot))["attention"]

    for title in (
        f"{heading} {base}/{stay}",
        f"{base} {bilingual} {stay}",
        f"{bilingual} {base}{stay}",
        f"{heading} {base} {stay} / {translation}",
        derive_document_type(f"{heading} {base}/{stay}"),
    ):
        clean = document(title, holder, slot)
        expected = evidence(clean)
        assert expected.label and expected.label["permit_family"] == FAMILIES[kind], title
        assert (expected.label["permit_code"], expected.label["permit_stay_index"]) == (base, stay)
        assert snapshot(attention(old, clean)) == (
            {(holder, 2, 135, "upcoming", "D12", None)} if kind == "itk" else set()
        )
        for token in (base, base + stay):
            good = document(title, holder, slot, permit_kind=kind, visa_index=token, **FIELDS)
            item = evidence(good)
            assert_details(item)
            assert item.label["permit_stay_index"] == stay
        for token, supplied in (
            ("unreadable", kind),
            ("C1", kind),
            (base + "2B17", kind),
            (base, "itk" if kind == "itas" else "itas"),
        ):
            bad = document(title, holder, slot, permit_kind=supplied, visa_index=token, **FIELDS)
            assert evidence(bad) == expected
            assert attention(bad, old) == attention(old, clean)


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("slot", [None, "visa", "family_document"])
def test_itk_ordinal_alone_dates_a_longer_visit_until_a_new_extension(holder, slot):
    from backend.services.crm.document_requests import derive_document_type

    visit = dict(current(holder), document_type="Visa D12", expiry_date="2027-07-05")
    later = dict(
        document("Perpanjangan ITK D12 ke-3", holder, slot),
        id=3,
        issue_date="2026-12-15",
        expiry_date="2027-01-11",
    )
    for title in (
        "ITK ke-2",
        "ITK D12 ke-2",
        "D12 ITK ke-2",
        "ITK ke-2 D12",
        "ITK Elektronik ke-2",
        "Izin Tinggal Kunjungan ke-2",
        "ITK D12 2B15 ke-2",
        "ITK C2 2A ke-2",
        "D12ITK ke-2",
        "ITKD12 ke-2",
        "D12E-ITK ke-2",
    ):
        for value in (title, derive_document_type(title)):
            stamp = dict(document(value, holder, slot), expiry_date="2026-12-22")
            item = evidence(stamp)
            assert item.label and item.label["permit_family"] == "itk", value
            assert item.label["permit_code"] == (
                "C2" if "C2" in title else "D12" if "D12" in title else "ITK"
            )
            assert item.label["permit_stay_index"] == (
                "2A" if "C2" in title else "2B15" if "2B15" in title else None
            )
            assert snapshot(attention(visit, stamp)) == {(holder, 2, 5, "urgent", "D12", None)}
            for rows in permutations((visit, stamp, later)):
                assert snapshot(attention(*rows)) == {(holder, 3, 25, "upcoming", "D12", None)}


@pytest.mark.parametrize("slot", [None, "visa"])
def test_bilingual_key_requires_a_distinguishable_translation_and_preserves_a_visible_key(slot):
    from backend.services.crm.document_requests import derive_document_type

    heading = "Izin Tinggal Terbatas Elektronik"
    translation = "Electronic Limited Stay Permit"
    for form in (
        f"E28A {heading} / {translation}",
        f"{heading} E28A / {translation}",
        f"E28A {heading} / ITAS Elektronik",
        f"{heading} / {translation} E28A",
    ):
        key = derive_document_type(form)
        assert len(key) == 50
        item = evidence(document(key, slot=slot))
        assert item.label and item.label["permit_family"] == "kitas", key
        # A reference beyond the cutoff is absent, never inferred.
        assert item.label["permit_code"] == ("E28A" if "e28a" in key else "KITAS / ITAS")
    clipped = derive_document_type(f"E28A 2C11 {heading} / {translation}")
    assert clipped == derive_document_type(f"E28A 2C11 {heading} / Electronic Visit Stay Permit")
    for key in (
        clipped,
        f"{heading} / Electronic Limite",
        derive_document_type(heading + " / " + translation)[:-1],
    ):
        assert evidence(document(key, slot=slot, permit_kind="itas", **FIELDS)).attachment


@pytest.mark.parametrize("slot", [None, "visa", "family_document"])
@pytest.mark.parametrize(
    "title,primary",
    [
        ("Izin Tinggal Terbatas Elektronik / Izin Masuk Kembali", "ITAS"),
        ("Electronic Limited Stay Permit / Electronic Re-entry Permit", "ITAS"),
        ("Electronic Limited Stay Permit E28A / Electronic Re-entry Permit", "ITAS E28A"),
        ("Electronic Limited Stay Permit / Multiple Re-entry Permit", "ITAS"),
        ("Izin Tinggal Terbatas Elektronik / Electronic Reentry Permit", "ITAS"),
        ("Izin Tinggal Terbatas Elektronik E28A / Multiple Reentry Permit", "ITAS E28A"),
        ("Electronic Limited Stay Permit / Multiple Exit Reentry Permit", "ITAS"),
        ("Izin Tinggal Tetap Elektronik / Multiple Exit Re-entry Permit", "ITAP"),
        ("E28A Electronic Limited Stay Permit / Multiple Exit Re-entry Permit", "ITAS E28A"),
        ("Kartu Izin Tinggal Tetap Elektronik / Izin Masuk Kembali Elektronik", "ITAP"),
        ("Electronic Visit Stay Permit C2 2A / Multiple Re-entry Permit", "ITK C2 2A"),
        ("ITK D12 ke-2 / IMK Elektronik", "ITK D12"),
        ("Perpanjangan ITK D12 ke-2 / IMK Elektronik", "ITK D12"),
        ("Scan copy of ITAS Elektronik / IMK", "ITAS"),
        ("Foto Visa Elektronik D12", "Electronic Visa D12"),
        ("ITAS Elektronik / IMK Elektronik", "ITAS"),
        ("E-KITAS / MERP", "ITAS"),
        ("e-Limited Stay Permit / IMK", "ITAS"),
        ("Investor KITAS E28A / IMK", "ITAS E28A"),
        ("Electronic LimitedStay Permit / IMK Elektronik", "ITAS"),
        ("IMK Elektronik / ITAS Elektronik", "ITAS"),
        ("IMK Elektronik / Visa Elektronik D12", "Electronic Visa D12"),
        ("Visa Tinggal Terbatas Elektronik E28A / MERP Elektronik", "ITAS E28A"),
        ("Visa Elektronik D12 / IMK Elektronik", "Electronic Visa D12"),
        ("Visa Kunjungan Elektronik / Izin Masuk Kembali Elektronik", "Electronic Visa Kunjungan"),
        ("KITAS / IMK C1", "KITAS"),
        ("ITAS E28A / IMK C1", "ITAS E28A"),
        ("ITAS Elektronik E28A 2C11 / IMK Elektronik", "ITAS E28A 2C11"),
    ],
)
def test_reentry_qualifier_preserves_the_primary_card_without_donating_product_or_details(
    title, primary, slot
):
    from backend.services.crm.document_requests import derive_document_type

    for catalogue in (CAT, None):
        baseline = evidence(document(primary, slot=slot), catalogue)
        assert baseline.label
        for value in (title, derive_document_type(title)):
            doc = document(value, slot=slot)
            identity = evidence(doc, catalogue)
            assert identity.label == baseline.label, value
            assert classify_immigration(
                doc["document_type"], value if slot else None, catalogue
            ) == classify_immigration(primary, None, catalogue)
            for fields in (
                {"permit_kind": "imk", "visa_index": "C1"},
                {"permit_kind": "imk"},
                {"visa_index": "unreadable"},
                {"visa_index": "C22A"},
            ):
                stale = document(value, slot=slot, **fields, **FIELDS)
                assert evidence(stale, catalogue) == identity
                assert attention(current(None), stale, cat=catalogue) == attention(
                    current(None), doc, cat=catalogue
                )


@pytest.mark.parametrize("slot", [None, "visa"])
def test_qualified_stay_cannot_borrow_the_return_code_from_an_untyped_reading(slot):
    for title in ("ITAS / IMK C1", "ITAS Elektronik / MERP Elektronik C1"):
        for token in ("C1", None):
            item = evidence(document(title, slot=slot, visa_index=token, **FIELDS))
            assert item.label["permit_code"] == "KITAS / ITAS"
            assert_no_details(item)
        own = evidence(document(title, slot=slot, permit_kind="itas", visa_index="E28A", **FIELDS))
        assert own.label["permit_code"] == "E28A"
        assert_details(own)
    # A corroborated reference on the primary title can support an untyped print.
    own = evidence(document("ITAS E28A / IMK C1", slot=slot, visa_index="E28A", **FIELDS))
    assert_details(own)


@pytest.mark.parametrize("slot", [None, "visa"])
@pytest.mark.parametrize(
    "primary,companion,token",
    [
        ("ITAS", "IMK C1", "C1"),
        ("ITAS", "IMKC1", "C1"),
        ("ITAS", "IMK C12B15", "C1"),
        ("ITAS", "MERP Elektronik C1", "C12B15"),
        ("ITAS", "Izin Masuk Kembali C1 2B15", "C12B15"),
        ("ITAS", "Electronic Re-entry Permit C2 2A", "C2 2A"),
        ("ITAS", "IMK C1", None),
        ("ITAS C1", "IMK C12B15", "C12B15"),
        ("ITAS E28A", "IMK 2C11", "E28A2C11"),
        ("ITAS E28A 2C11", "IMK C1", "C1"),
        ("ITAS E28A", "Multiple Exit Re-entry Permit C1", "C1"),
    ],
)
def test_typed_read_cannot_repeat_a_reference_seen_only_on_the_return(
    primary, companion, token, slot
):
    from backend.services.crm.document_requests import derive_document_type

    for holder in (None, 5):
        baseline = document(primary, holder, slot)
        expected = evidence(baseline)
        for heading in (f"{primary} / {companion}", f"{companion} / {primary}"):
            for value in (heading, derive_document_type(heading)):
                doc = document(value, holder, slot, permit_kind="itas", visa_index=token, **FIELDS)
                assert evidence(doc) == expected, value
                assert attention(dict(doc, expiry_date="2027-01-11")) == attention(
                    dict(baseline, expiry_date="2027-01-11")
                )
                assert not snapshot(attention(current(holder), doc))


@pytest.mark.parametrize("slot", [None, "visa"])
def test_separator_resolves_a_middle_product_before_upload_removes_the_boundary(slot):
    from backend.services.crm.document_requests import derive_document_type

    fields = dict(permit_kind="itas", visa_index="C1", **FIELDS)
    card = evidence(document("ITAS C1", slot=slot, **fields))
    plain = evidence(document("ITAS", slot=slot))
    for own, foreign, key_read in (
        ("ITAS C1 / IMK", "ITAS / C1 IMK", card),
        ("IMK / C1 ITAS", "IMK C1 / ITAS", plain),
    ):
        key = derive_document_type(own)
        assert key == derive_document_type(foreign)
        assert evidence(document(own, slot=slot, **fields)) == card
        assert evidence(document(foreign, slot=slot, **fields)) == plain
        assert evidence(document(key, slot=slot, **fields)) == key_read


@pytest.mark.parametrize("slot", [None, "visa"])
def test_return_cannot_enable_a_conflicting_print_on_a_grant_or_page(slot):
    for title in (
        "Electronic Visa E28A / IMK C1",
        "IMK / E-Visa E28A",
        "Visa E28A / MERP page 1",
        "ITAS E28A / IMK page 2",
    ):
        own = evidence(document(title, slot=slot))
        assert own.label["permit_code"] == "E28A"
        for token in ("C1", "E31A"):
            item = evidence(document(title, slot=slot, visa_index=token, **FIELDS))
            assert item == own, title


@pytest.mark.parametrize("slot", [None, "visa"])
def test_unindexed_generic_forms_cannot_promote_a_reentry_to_a_stay(slot):
    for primary in ("Visa", "Family Visa", "Tourist Visa", "Stay Permit", "B211", "E28A"):
        for title in (f"{primary} / IMK", f"IMK / {primary}"):
            doc = document(title, slot=slot, permit_kind="itas", visa_index="C1", **FIELDS)
            assert attention(current(None), doc) == attention(current(None)), title


@pytest.mark.parametrize("slot", [None, "visa"])
def test_qualified_card_admits_a_distinct_print_or_a_reference_on_the_card_itself(slot):
    for primary, companion, token in (
        ("ITAS", "IMK C1", "E28A2C11"),
        ("ITAS E28A", "IMK C1", "E28A"),
        ("ITAS C1", "IMK C1", "C1"),
        ("ITAS C1 2B15", "IMK C12B15", "C12B15"),
        ("ITAS C2 2A", "IMK C22A", "C2 2A"),
    ):
        fields = dict(permit_kind="itas", visa_index=token, **FIELDS)
        own = evidence(document(primary, slot=slot, **fields))
        assert_details(own)
        for title in (f"{primary} / {companion}", f"{companion} / {primary}"):
            assert evidence(document(title, slot=slot, **fields)) == own


@pytest.mark.parametrize(
    "title,caption",
    [
        ("ITAS", "ITAS / IMK C1"),
        ("ITAS / IMK C1", "ITAS C1"),
        ("ITAS / IMK C1", "C1"),
        ("ITAS / IMK C1", "ITAS"),
        ("ITAS / IMK C1", "IMK C1 / ITAS"),
    ],
)
def test_return_reference_is_not_a_second_independent_ocr_confirmation(title, caption):
    for printed in ("C1", None):
        doc = document(title, visa_type=caption, permit_kind="itas", visa_index=printed, **FIELDS)
        assert evidence(doc) == evidence(document("ITAS"))
    confirmed = document(
        title, visa_type="ITAS E28A", permit_kind="itas", visa_index="E28A", **FIELDS
    )
    assert_details(evidence(confirmed))


@pytest.mark.parametrize("slot", [None, "family_document"])
@pytest.mark.parametrize(
    "primary",
    [
        "Visa C1",
        "Tourist Visa C1",
        "Investor Visa E28A",
        "Family Visa E28A",
        "Pre Entry Visa C1",
        "Business Visa C1",
        "Work Visa E28A",
        "Retirement Visa E28A",
        "Single Entry Visa C1",
        "Multiple Entry Visa C1",
        "Stay Permit E28A",
        "Visit Permit C1",
        "Investor E28A Visa",
        "Visa C1 30 days",
        "ITAS E28A 2C11 1 year",
        "Permanent Residence Visa E28A",
        "Electronic Stay Permit E28A 30 days",
        "ITAS Investor E28A 2C11",
        "Visa C2 2A",
    ],
)
def test_whole_indexed_form_keeps_its_own_role_beside_a_return(primary, slot):
    from backend.services.crm.document_requests import derive_document_type

    baseline = document(primary, slot=slot)
    expected = evidence(baseline)
    assert expected.label and classify_immigration(primary, None, CAT)
    fields = dict(visa_index=expected.label["permit_code"], **FIELDS)
    own = evidence(document(primary, slot=slot, **fields))
    assert_details(own)
    for qualifier in ("IMK", "MERP", "Izin Masuk Kembali", "Electronic Re-entry Permit"):
        for title in (f"{primary} / {qualifier}", f"{qualifier} / {primary}"):
            key = derive_document_type(title)
            # A cut in the primary title is different evidence.
            for value in (title, key) if len(key) < 50 else (title,):
                doc = document(value, slot=slot)
                assert evidence(doc) == expected, value
                assert evidence(document(value, slot=slot, **fields)) == own
                assert evidence(document(value, slot=slot, permit_kind="imk", **fields)) == expected
                assert attention(current(None), doc) == attention(current(None), baseline)


def test_unique_truncated_return_after_an_indexed_heading_with_a_duration_or_holder():
    from backend.services.crm.document_requests import derive_document_type

    for primary in (
        "ITAS Investor E28A 2C11",
        "Electronic Stay Permit E28A 30 days",
        "Permanent Residence Visa E28A",
    ):
        key = derive_document_type(f"{primary} / Multiple Exit Re-entry Permit")
        assert len(key) == 50 and "_multiple_exit" in key
        assert evidence(document(key)) == evidence(document(primary)), key


@pytest.mark.parametrize("slot", [None, "visa"])
def test_return_keeps_a_visit_heading_with_a_duration_or_stay_suffix_only(slot):
    for primary in ("Visitor Visa 30 days", "VOA 2A", "Visa on Arrival 2C11", "E-VOA 2A 30 days"):
        expected = document(primary, slot=slot)
        assert classify_immigration(primary, None, CAT) == ("visit", "Visit visa", None)
        for title in (f"{primary} / IMK", f"IMK / {primary}"):
            doc = document(title, slot=slot)
            assert evidence(doc) == evidence(expected)
            assert attention(current(None), doc) == attention(current(None), expected)


@pytest.mark.parametrize("slot", [None, "visa"])
@pytest.mark.parametrize(
    "primary,companion,token",
    [
        ("ITAS E28A/2C11", "IMK C1", "E28A2C11"),
        ("ITAS E28A/2C11", "IMK", "E28A2C11"),
        ("ITAS E28A", "IMK C1/2B15", "E28A"),
        ("ITAS", "IMK C1/2B15", "E28A"),
        ("ITAS E28A/2C11", "IMK C1/2B15", "E28A"),
        ("ITAS E28A/2C11", "IMKC1/2B15", "E28A2C11"),
        ("E28A/2C11 ITAS", "C1/2B15 IMK", "E28A2C11"),
    ],
)
def test_internal_slash_binds_the_reference_on_its_own_side(primary, companion, token, slot):
    from backend.services.crm.document_requests import derive_document_type

    fields = dict(permit_kind="itas", visa_index=token, **FIELDS)
    clean = evidence(document(primary, slot=slot))
    own = evidence(document(primary, slot=slot, **fields))
    assert_details(own)
    assert own.label["permit_stay_index"] == ("2C11" if "/2C11" in primary else None)
    for left, right in permutations((primary, companion)):
        for separator in (" / ", " + "):
            title = left + separator + right
            for value in (title, derive_document_type(title)):
                assert evidence(document(value, slot=slot)) == clean, value
                assert evidence(document(value, slot=slot, **fields)) == own, value
                stale = document(value, slot=slot, **dict(fields, visa_index="C12B15"))
                assert evidence(stale) == clean, value


@pytest.mark.parametrize("slot", [None, "family_document"])
@pytest.mark.parametrize(
    "primary,companion,code",
    [
        ("Visa Kunjungan Wisata C1", "IMK", "C1"),
        ("Visit Visa Tourism B1", "IMK", "B1"),
        ("B1 - Visa Kunjungan Wisata", "MERP", "B1"),
        ("ITAS E28A", "Izin Masuk Kembali Elektronik / Electronic Re-entry Permit", "E28A"),
        ("ITAS E28A", "Izin Masuk Kembali / Re-entry Permit", "E28A"),
        ("KITAS E28A", "Exit Re-entry Permit", "E28A"),
        ("ITAS E28A / Izin Tinggal Terbatas", "IMK C1/2B15", "E28A"),
        ("ITAS E28A", "IMK C1/2B15 / Re-entry Permit", "E28A"),
    ],
)
def test_each_side_can_be_a_complete_translation_or_indexed_name(primary, companion, code, slot):
    from backend.services.crm.document_requests import derive_document_type

    fields = dict(permit_kind="itas" if code == "E28A" else "evisa", visa_index=code, **FIELDS)
    for catalog in ({**CAT, "B1": "B1 - Example"}, None):
        baseline = document(primary, slot=slot, **fields)
        expected = evidence(baseline, catalog)
        assert_details(expected)
        for left, right in permutations((primary, companion)):
            for separator in (" / ", " + "):
                title = left + separator + right
                key = derive_document_type(title)
                for value in (title, key) if len(key) < 50 else (title,):
                    doc = document(value, slot=slot, **fields)
                    assert evidence(doc, catalog) == expected, value
                    assert attention(current(None), doc, cat=catalog) == attention(
                        current(None), baseline, cat=catalog
                    )


@pytest.mark.parametrize("slot", [None, "visa"])
def test_duration_after_a_reentry_code_is_not_an_indexed_primary_name(slot):
    for heading in ("IMK", "EIMK", "MERP", "Izin Masuk Kembali", "Electronic Re-entry Permit"):
        doc = document(f"{heading} E28A 30 days", slot=slot, permit_kind="itas", **FIELDS)
        item = evidence(doc)
        assert item.label["permit_family"] == "merp"
        assert_no_details(item)
        assert attention(current(None), doc) == attention(current(None))


@pytest.mark.parametrize(
    "code,name",
    [
        ("E33A", "Second Home Visa Tenaga Ahli Government Invitation"),
        ("E33C", "Second Home Visa World Figure Government Invitation"),
    ],
)
def test_only_the_two_published_invitation_names_can_carry_a_return(code, name):
    cat = {**CAT, code: f"{code} - Example"}
    for primary in (f"{name} {code}", f"{code} - {name}"):
        expected = evidence(document(primary), cat)
        assert expected.label["permit_code"] == code
        for title in (f"IMK / {primary}", f"{primary} + MERP"):
            assert evidence(document(title), cat) == expected
            assert evidence(document(title.replace(code, "C1")), cat).attachment
            assert evidence(document(title.replace(name, "Government Invitation")), cat).attachment


@pytest.mark.parametrize("slot", [None, "visa"])
def test_unique_truncated_return_translation_preserves_both_owners_of_the_references(slot):
    from backend.services.crm.document_requests import derive_document_type

    for primary, companion in (
        ("ITAS E28A", "Izin Masuk Kembali / Electronic Re-entry Permit"),
        ("ITAS", "Izin Masuk Kembali C1/2B15 / Electronic Re-entry Permit"),
        ("ITAS", "Electronic Re-entry Permit C1/2B15 / Izin Masuk Kembali"),
    ):
        key = derive_document_type(f"{primary} / {companion}")
        assert len(key) == 50
        clean = evidence(document(primary, slot=slot))
        assert evidence(document(key, slot=slot)) == clean, key
        stale = document(key, slot=slot, permit_kind="itas", visa_index="C12B15", **FIELDS)
        assert evidence(stale) == clean, key
        own = evidence(document(key, slot=slot, permit_kind="itas", visa_index="E28A", **FIELDS))
        assert_details(own)
        assert own.label["permit_code"] == "E28A" and not own.label["permit_stay_index"]


@pytest.mark.parametrize("slot", [None, "visa"])
def test_two_possible_boundaries_cannot_assign_a_middle_reference_to_either_side(slot):
    for left, right in permutations(("ITAS", "IMK")):
        for token in ("C1", "C1/2B15", "2B15"):
            for title in (f"{left} / {token} / {right}", f"{left} + {token} / {right}"):
                doc = document(title, slot=slot, permit_kind="itas", visa_index="C1", **FIELDS)
                assert evidence(doc).attachment, title
                assert attention(current(None), doc) == attention(current(None))


@pytest.mark.parametrize("slot", [None, "visa"])
@pytest.mark.parametrize(
    "companion",
    [
        "IMK C1 / MERP C1",
        "C1 IMK / Re-entry Permit C1",
        "IMK C1/2B15 / MERP C12B15",
        "Izin Masuk Kembali C1 / Electronic Re-entry Permit C1",
    ],
)
def test_translation_repeating_the_return_reference_cannot_suppress_or_enrich_the_card(
    slot, companion
):
    from backend.services.crm.document_requests import derive_document_type

    plain = evidence(document("ITAS", slot=slot))
    for left, right in permutations(("ITAS", companion)):
        title = f"{left} / {right}"
        values = [title]
        key = derive_document_type(title)
        if right.startswith("C1 "):
            # Flattening loses which side led with C1. The middle index
            # then follows ITAS, as it does without a translation.
            assert evidence(document(key, slot=slot)) == evidence(document("ITAS C1", slot=slot))
        elif len(key) < 50:
            values.append(key)
        for value in values:
            doc = document(value, slot=slot, permit_kind="itas", visa_index="C1", **FIELDS)
            assert evidence(doc) == plain, value
            assert attention(current(None), doc) == attention(document("ITAS"))


@pytest.mark.parametrize("slot", [None, "visa"])
def test_unresolved_sides_cannot_supply_a_stay_or_details(slot):
    from backend.services.crm.document_requests import derive_document_type

    stem = "ITAS E28A / Izin Masuk Kembali Elektronik / Electronic "
    cut = derive_document_type(stem + "Re-entry Permit")
    assert cut == derive_document_type(stem + "Residence Permit")
    for title in (
        cut,
        "ITAS E28A/2C11 / IMK C1 / MERP E31A",
        "ITAS E28A / IMK C2/2A / MERP C22A",
        "ITAS E28A / IMK C1/2B15 / MERP C1/2C11",
        "ITAS E28A/2C11 / IMK C1 / Flight itinerary",
        "ITAS E28A / IMK C1/2B15 / Electronic Re",
        "ITAS E28A / ITAP / IMK C1",
        "IMK C1/2B15 / ITAS E28A / Permit application",
        "IMK / Visit Visa Tourism E28A",
        "Visa Kunjungan Wisata C1 / IMK reimbursement",
        "KITAS E28A / Exit Re-entry Permit invoice",
        "IMK C1 / ITAS E28A/2C11 / MERP",
    ):
        doc = document(title, slot=slot, permit_kind="itas", visa_index="E28A", **FIELDS)
        assert evidence(doc).attachment, title
        assert attention(current(None), doc) == attention(current(None))


@pytest.mark.asyncio
@pytest.mark.parametrize("slot", [None, "visa"])
async def test_portal_reads_the_visible_card_when_the_return_has_a_slash_in_its_index(slot):
    from unittest.mock import AsyncMock

    from backend.services.crm.document_requests import derive_document_type
    from backend.services.portal._client_dates import fetch_client_dates, fetch_stay

    today = date(2026, 12, 17)
    conn = AsyncMock()
    conn.fetchrow.return_value = {"visa_expiry_date": None, "passport_expiry": None}
    old = dict(current(None), shown=True, visa_type=None)
    title = "IMK C1/2B15 / ITAS E28A/2C11"
    for value in (title, derive_document_type(title)):
        card = dict(document(slot or value), visa_type=value if slot else None, shown=True)
        for end in (date(2027, 1, 11), date(2027, 5, 1)):
            conn.fetch.return_value = [old, dict(card, expiry_date=end)]
            stay = await fetch_stay(conn, 42, today)
            assert stay.end == end and stay.paper["id"] == 2
            dates = await fetch_client_dates(conn, 42, today=today)
            expected = {(2, "E28A")} if end.month == 1 else set()
            assert {(r["document_id"], r["code"]) for r in dates} == expected


@pytest.mark.parametrize("slot", [None, "visa"])
@pytest.mark.parametrize(
    "heading,code",
    [
        ("Izin MasukKembali E28A", "E28A"),
        ("IjinMasuk KembaliE28A", "E28A"),
        ("IzinMasukKembaliE28A", "E28A"),
        ("E28AIjinMasukKembali", "E28A"),
        ("izinmasukkembali_e28a", "E28A"),
        ("IzinMasukKembaliElektronikE28A", "E28A"),
        ("WorkingIMK", None),
        ("InvestorIMK", None),
        ("WorkingEIMKE28A", "E28A"),
        ("InvestorMERPE28A", "E28A"),
        ("IMKC1/2B15", "C1"),
        ("E28AIMK", "E28A"),
        ("ReentryPermitC1", "C1"),
        ("MultipleExitReentryPermitE28A", "E28A"),
        ("Electronic Reentry PermitE28A", "E28A"),
        ("IjinMasukKembaliC1/2B15 / ReentryPermitC12B15", "C1"),
    ],
)
def test_complete_return_has_a_family_but_never_supplies_a_stay_date(heading, code, slot):
    from backend.services.crm.document_requests import derive_document_type

    for title in (heading, derive_document_type(heading)):
        base = document(title, slot=slot)
        item = evidence(base)
        assert item.label and item.label["permit_family"] == "merp", title
        assert item.label["permit_code"] == (code or "MERP")
        assert classify_immigration(base["document_type"], title if slot else None, CAT) is None
        own = document(title, slot=slot, permit_kind="imk", visa_index=code, **FIELDS)
        assert_details(evidence(own))
        for kind in ("itas", "itk", "evisa"):
            stale = document(
                title, slot=slot, permit_kind=kind, visa_index=code or "E28A", **FIELDS
            )
            assert evidence(stale) == item
        for holder in (None, 5):
            later = dict(own, family_member_id=holder, expiry_date="2028-12-01")
            for expiry in ("2026-12-10", "2026-12-22", "2027-01-11", "2027-05-01"):
                stay = dict(current(holder), expiry_date=expiry)
                assert attention(stay, later) == attention(later, stay) == attention(stay)


@pytest.mark.parametrize("slot", [None, "visa", "family_document"])
def test_compact_return_alongside_a_real_permit_cannot_hide_or_enrich_the_card(slot):
    from backend.services.crm.document_requests import derive_document_type

    for primary, other in (
        ("E28AITAS", "IMKC1/2B15"),
        ("ITASE28A/2C11", "IjinMasukKembaliC1/2B15"),
        ("E28AKITAS", "WorkingIMKC1"),
        ("Visa C1", "InvestorIMKE28A"),
        ("ITKD12", "Electronic Reentry PermitE28A"),
        ("KITAS E28A", "IzinMasukKembaliElektronik / ReentryPermit"),
    ):
        base = document(primary, slot=slot)
        expected = evidence(base)
        assert expected.label
        for left, right in permutations((primary, other)):
            heading = left + " / " + right
            key = derive_document_type(heading)
            for title in (heading, key) if len(key) < 50 else (heading,):
                doc = document(title, slot=slot, permit_kind="imk", visa_index="C1", **FIELDS)
                assert evidence(doc) == expected, title
                assert attention(current(None), doc) == attention(current(None), base)


@pytest.mark.parametrize("slot", [None, "visa"])
def test_cached_return_kind_cannot_demote_an_indexed_primary_title(slot):
    for primary, code in (
        ("Employee Visa C1", "C1"),
        ("Visa C1", "C1"),
        ("Family Visa E28A", "E28A"),
    ):
        clean = document(primary, slot=slot)
        expected = evidence(clean)
        for title in (primary, f"{primary} / IMK", f"IMK / {primary}"):
            doc = document(title, slot=slot, permit_kind="imk", visa_index=code, **FIELDS)
            assert evidence(doc) == expected
            assert attention(current(None), doc) == attention(current(None), clean)


@pytest.mark.parametrize("slot", [None, "visa"])
def test_fused_prefix_on_a_return_is_read_the_same_with_and_without_the_stay(slot):
    for catalogue, companion, token in (
        (CAT, "C1IMK", "C1"),
        (CAT, "C1EIMK", "C1"),
        (CAT, "C1EIMK2B15", "C12B15"),
        (CAT, "C1EIMK / ReentryPermitC1", "C1"),
        (CAT, "E28AIjinMasukKembali", "E28A"),
        ({**CAT, "C1E": "Example"}, "C1EIMK", "C1E"),
    ):
        solo = evidence(document(companion, slot=slot), catalogue)
        assert solo.label and solo.label["permit_family"] == "merp", companion
        assert solo.label["permit_code"] == token.removesuffix("2B15")
        for title in (f"ITAS / {companion}", f"{companion} / ITAS"):
            stale = document(title, slot=slot, permit_kind="itas", visa_index=token, **FIELDS)
            assert evidence(stale, catalogue) == evidence(document("ITAS", slot=slot), catalogue)


@pytest.mark.parametrize("slot", [None, "visa"])
def test_translated_reentry_titles_remain_reentry_only(slot):
    from backend.services.crm.document_requests import derive_document_type

    title = "Izin Masuk Kembali Elektronik / Electronic Re-entry Permit"
    for value in (title, derive_document_type(title)):
        for holder in (None, 5):
            old = current(holder)
            doc = document(value, holder, slot, permit_kind="imk", visa_index="E28A", **FIELDS)
            item = evidence(doc)
            assert item.label and item.label["permit_family"] == "merp"
            assert_details(item)
            assert attention(old, doc) == attention(old)


@pytest.mark.parametrize("slot", [None, "visa"])
def test_shortened_compact_return_must_still_identify_one_role(slot):
    from backend.services.crm.document_requests import derive_document_type

    card = "Electronic Limited Stay Permit E28A"
    for form in (
        "IzinMasukKembali",
        "IjinMasuk Kembali",
        "Izin MasukKembali",
        "MultipleExitReentryPermit",
        "MultipleReentry Permit",
    ):
        key = derive_document_type(f"{card} / {form}")
        assert len(key) == 50
        for holder in (None, 5):
            doc = document(key, holder, slot)
            actual = document(card, holder, slot)
            assert evidence(doc) == evidence(actual)
            assert attention(current(holder), doc) == attention(current(holder), actual)
    ambiguous = derive_document_type(f"{card} 2C11 / MultipleExitReentryPermit")
    assert ambiguous == derive_document_type(f"{card} 2C11 / MultipleEntry Visa")
    assert evidence(document(ambiguous, slot=slot)).attachment
    clear = derive_document_type(f"{card}2C11 / MultipleExitReentryPermit")
    assert evidence(document(clear, slot=slot)).label["permit_stay_index"] == "2C11"


@pytest.mark.parametrize("slot", [None, "visa"])
def test_shortened_qualifier_needs_a_unique_role_and_a_real_derived_key(slot):
    from backend.services.crm.document_requests import derive_document_type

    # One final separator distinguishes re-entry from residence.
    form = "Electronic Limited Stay Permit E28A / Electronic Re-entry Permit"
    key = derive_document_type(form)
    assert key.endswith("_electronic_re_") and len(key) == 50
    assert evidence(document(key, slot=slot)).label["permit_code"] == "E28A"
    ambiguous = derive_document_type(form.replace("E28A", "D122A"))
    assert ambiguous == derive_document_type(
        form.replace("E28A", "D122A").replace("Re-entry", "Residence")
    )
    multiple = derive_document_type(form.replace("E28A / Electronic", "E28A2C11 / Multiple Exit"))
    assert multiple == derive_document_type(
        form.replace("E28A / Electronic Re-entry Permit", "E28A2C11 / Multiple Entry Visa")
    )
    cut_imk = derive_document_type("Scan Izin Tinggal Terbatas Elektronik E28A 2C11 / IMK")
    cut_merp = derive_document_type("Foto Izin Tinggal Terbatas Elektronik E28A2C11 / MERP")
    assert cut_imk.endswith("_im") and cut_merp.endswith("_mer")
    for paper in (
        key[:-1],
        key.replace("_", " "),
        ambiguous,
        multiple,
        cut_imk,
        cut_merp,
        "Electronic Limited Stay Permit Electronic Refusal",
        "Electronic Limited Stay Permit Electronic Reimbursement",
        "Electronic Limited Stay Permit E28A Multiple Entry Visa",
        "Electronic Limited Stay Permit E28A IM",
        "Izin Tinggal Terbatas Elektronik / Izin Masuk Kembali Letter",
        "ITAS Elektronik / IMK Elektronik billing",
        "Permohonan IMK Elektronik",
        "Surat Visa Kunjungan Elektronik",
        "Visa Elektronik D12 payment receipt",
        "Visa Tinggal Terbatas Elektronik correspondence",
        "Confirmation of ITAS Elektronik",
        "IMK / Flight itinerary KITAS",
        "Passport Visa Elektronik",
    ):
        doc = document(paper, slot=slot, visa_index="E28A", permit_kind="itas", **FIELDS)
        item = evidence(doc)
        assert item.attachment and not item.label, paper
        assert attention(current(None), doc) == attention(current(None))


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("slot", [None, "family_document"])
def test_contradictory_translations_and_loose_ordinals_never_supersede_a_permit(holder, slot):
    from backend.services.crm.document_requests import derive_document_type

    old = current(holder)
    visit = dict(old, document_type="Visa D12", expiry_date="2027-07-05")
    for title in (
        "Izin Tinggal Terbatas Elektronik / Electronic Permanent Stay Permit",
        "Izin Tinggal Tetap / Visit Stay Permit",
        "Electronic Visit Stay Permit / Izin Tinggal Terbatas Elektronik",
        "ITAS Elektronik / ITAP",
        "ITK Elektronik / Limited Stay Permit",
        "ITAS Elektronik / Electronic PermanentStay Permit",
        "ElectronicLimitedStayPermit / ITAP Elektronik",
        "Izin Tinggal Terbatas Elektronik / Electronic Visa",
        "ITAP Elektronik / Visa on Arrival",
        "Izin Tinggal Kunjungan Elektronik / Visit Visa",
        "Izin Tinggal Terbatas Elektronik letter",
        "Permohonan ITAS Elektronik",
        "Kwitansi Izin Tinggal Tetap Elektronik",
        "ITK ke-2 invoice",
        "ITK D12 ke-2 letter",
        "ITK D12 ke-2 other text",
        "Alih Status ITK ke ITAS",
        "ITK ke-0",
        "ITK ke-2A",
        "ITK ke-2 days",
        "ITK ke-2 ke-3",
        "ITK 2",
        "ITAS ke-2",
        "Visa D12 ke-2",
    ):
        for value in (title, derive_document_type(title)):
            doc = document(value, holder, slot, visa_index="D12", permit_kind="itk", **FIELDS)
            item = evidence(doc)
            assert item.attachment and not item.label, value
            assert_no_details(item)
            for previous in (old, visit):
                assert attention(previous, doc) == attention(previous)


def test_renewal_orders_keep_the_short_stamp_but_never_its_service_fee():
    from backend.services.crm.document_requests import derive_document_type

    visit = dict(current(None), document_type="Visa D12", expiry_date="2027-07-05")
    for title in (
        "ITK D12 extension 1",
        "ITK card",
        "ITK extension 2 D12",
        "D12 ITK 2nd extension",
        "ITK D12 Perpanjangan 2",
        "Perpanjangan ITK D12 ke-2 card",
        "Perpanjangan Izin Tinggal Kunjungan ke-2",
        "ITK D12 Extension No. 2",
        "Perpanjangan ITK D12 2B15",
        "Perpanjangan ITK D12 2 bulan",
        "ITK Work Permit D12",
        "ITK D12 12 Desember 2026",
        "Stamp ITK 180 Days",
        "ITK 180 Extension",
    ):
        for value in (title, derive_document_type(title)):
            stamp = dict(
                document(value, visa_index="D122B15", permit_kind="itk", **FIELDS),
                expiry_date="2026-12-22",
            )
            item = evidence(stamp)
            assert item.label["permit_stay_index"] == "2B15"
            assert_details(item)
            assert snapshot(attention(visit, stamp)) == {(None, 2, 5, "urgent", "D12", None)}
            for suffix in (" fee", " letter", " kwitansi", " invoice"):
                assert attention(visit, dict(stamp, document_type=value + suffix)) == attention(
                    visit
                )


@pytest.mark.parametrize("holder", [None, 5])
@pytest.mark.parametrize("slot", [None, "visa", "family_document"])
def test_complete_electronic_titles_keep_their_family_and_the_visit_stamp(holder, slot):
    old = current(holder)
    for title, family in (
        ("e-Visa on Arrival", "evisa"),
        ("Electronic Visa on Arrival", "evisa"),
        ("eVisa on Arrival 30 Days", "evisa"),
        ("Electronic Visa Kunjungan", "evisa"),
        ("Electronic Residence Permit", "kitas"),
        ("e-Residence Permit", "kitas"),
        ("e-Limited Stay Permit", "kitas"),
        ("e-Permanent Stay Permit", "kitap"),
        ("e-Visit Stay Permit", "itk"),
        ("Electronic Re-entry Permit", "merp"),
        ("e-Reentry Permit", "merp"),
        ("Electronic Multiple Exit Re-entry Permit", "merp"),
    ):
        doc = document(title, holder, slot)
        assert evidence(doc).label["permit_family"] == family
        if family == "evisa":
            stamp = dict(document("ITK C2 2A", holder, slot), id=3, expiry_date="2026-12-22")
            for rows in permutations((old, doc, stamp)):
                assert snapshot(attention(*rows)) == {(holder, 3, 5, "urgent", None, None)}
        elif family in ("kitas", "kitap"):
            soon = dict(doc, expiry_date="2027-01-11")
            assert snapshot(attention(old, soon)) == {(holder, 2, 25, "urgent", None, None)}
        else:
            assert attention(old, doc) == attention(old)


@pytest.mark.parametrize("slot", [None, "profile_document"])
def test_only_complete_cards_visits_and_exits_can_displace_a_dated_permit(slot):
    old = current(None)
    baseline = attention(old)
    for paper in (
        "C1 fee summary",
        "Office KITAS",
        "Visa rejection notice",
        "ITK Work permit letter D12",
        "Visa price breakdown",
        "KITAS E28A attachment",
        "EPO payment",
        "Office EPO",
        "IMTA D12",
        "RPTKA KITAS",
        "Bupot A1",
        "Travel itinerary E28A",
        "Visa Kunjungan ditolak",
        "Family card KITAS E31A",
        "Visit Visa miscellaneous text",
        "Visa D12 dashboard",
        "Passport E28A",
        "E28A photo",
        "Sticker E28A application",
        "E-Visa onboarding summary",
        "e-Visa on",
        "Electronic Visa on Arrival questionnaire",
        "Electronic Residence Permit requirements",
        "Electronic Residence",
        "Electronic Re-entry",
        "Electronic Re-entry Permit invoice",
        "ElectronicReentryPermit",
        "Electronic ResidencePermit",
        "ElectronicVisaOnArrival",
        "Electronic Document E28A",
    ):
        doc = document(paper, slot=slot, visa_index="E28A", permit_kind="itas", **FIELDS)
        if slot is None:
            doc["ocr_extracted_data"]["raw_response"]["visa_type"] = "E28A"
        item = evidence(doc)
        assert item.attachment and not item.label and not item.exit_permit
        assert attention(old, doc) == attention(doc, old) == baseline
    for exit_title in ("EPO", "Exit Permit Only (EPO)", "EPO KITAS E28A", "EPO Page 1"):
        doc = document(exit_title, slot=slot, visa_index="E28A", permit_kind="itas", **FIELDS)
        assert evidence(doc).exit_permit
        assert not attention(old, doc)["attention"]
    for form in ("KITAS E28A", "VOA", "Student KITAS (Higher Education)", "Visitor Visa", "B211A"):
        for pattern in ("Scan copy of {}", "{} 12 Maret 2026", "Foto {} 13 Agustus 2026 Page 1"):
            title = pattern.format(form)
            new = dict(document(title, slot=slot), expiry_date="2027-01-11")
            (item,) = attention(old, new)["attention"]
            assert (item["document_id"], item["days"]) == (2, 25)


def test_old_filename_requires_the_original_receipt_and_complete_issuer_and_holder():
    raw = {
        "full_name": "Sample Holder",
        "sponsor": "Example Flight",
        "visa_number": "N",
        "visa_type": "D12",
    }
    saved = {"raw_response": raw, "auto_triggered": True, "extracted_at": "2026-09-10"}
    title = "eVisa D12 Multiple Pre-Investment 1 year Example Flight Sample Holder.pdf"
    item = resolve_permit_evidence(title, saved, CAT)
    assert item.label["permit_number"] == "N" and "Sample Holder" not in repr(item)
    for wrong in (
        {"raw_response": raw},
        {**saved, "raw_response": dict(raw, full_name="Other Holder")},
        {**saved, "raw_response": dict(raw, permit_kind="unknown")},
        {**saved, "raw_response": dict(raw, visa_index=[])},
    ):
        assert not resolve_permit_label(title, wrong, CAT)
    assert not resolve_permit_label("Invoice " + title, saved, CAT)


def test_registered_names_are_exact_and_do_not_lend_another_card_their_kind():
    from backend.services.crm.permit_names import HISTORICAL_NAMES

    for code, names in HISTORICAL_NAMES.items():
        for name in names:
            for title in (f"{code} {name} extra", f"Invoice {name} {code}"):
                item = evidence(
                    document(title, visa_index=code, permit_kind="itas", **FIELDS), {code: name}
                )
                assert not item.label and not item.settled_kind
    for code, name in (
        ("E33A", "Second Home Visa Tenaga Ahli Government Invitation"),
        ("E33C", "Second Home Visa World Figure Government Invitation"),
        ("E28D", "Visa Investor Pendirian Cabang atau Anak Perusahaan"),
        ("E23", "Impresariat KITAS"),
        ("E31E", "Family Visa Child of ITAS/ITAP Holder"),
    ):
        for title in (name, f"{code} {name}", f"Foto {name} {code} Page 1"):
            item = evidence(
                document(title, visa_index=code, permit_kind="itas", **FIELDS), {code: name}
            )
            assert item.settled_kind == "itas" and item.label["permit_code"] == code
            assert_details(item)
            assert evidence(
                document("Letter " + title, visa_index=code, **FIELDS), {code: name}
            ).attachment

"""Only a printed, named line for the correct service can bind a family invoice."""

from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject
from reportlab.pdfgen.canvas import Canvas

from backend.services.crm.issued_visa_family_invoice import names_on_invoice


def invoice_pdf(
    *,
    member="FIXTURE DEPENDENT",
    service="C2",
    bill_to="FIXTURE PRINCIPAL",
    extra=(),
    heading="DESCRIPTION",
    before_number=(),
    after_number=(),
    number="FIXTURE-INV-1",
):
    output = BytesIO()
    doc = Canvas(output, invariant=1)
    text = doc.beginText(35, 795)
    for line in [
        "INVOICE",
        *before_number,
        number,
        *after_number,
        "BILL TO",
        bill_to,
        heading,
        f"APPLICATION {service} BUSINESS VISA",
        "- FIXTURE PRINCIPAL",
        "- " + member,
        *extra,
    ]:
        text.textLine(line)
    doc.drawText(text)
    doc.save()
    return output.getvalue()


@pytest.mark.parametrize(
    ("changes", "accepted"),
    [
        ({}, True),
        ({"before_number": ["INVOICE NO."]}, True),
        ({"number": "INVOICE NO. FIXTURE-INV-1"}, True),
        ({"heading": "DESCRIPTION QTY UNIT PRICE TOTAL"}, True),
        (
            {
                "heading": "DESCRIPTION  QTY   UNIT PRICE TOTAL",
                "number": "INVOICE NO. FIXTURE-INV-1",
            },
            True,
        ),
        ({"heading": "DESCRIPTION EXTRA QTY UNIT PRICE TOTAL"}, False),
        ({"heading": "DESCRIPTION QTY UNIT PRICE TOTAL OTHER"}, False),
        ({"extra": ["DESCRIPTION QTY UNIT PRICE TOTAL"]}, False),
        ({"before_number": ["PAYMENT REFERENCE"]}, False),
        ({"before_number": ["OTHER", "BANK REFERENCE"]}, False),
        ({"before_number": ["INVOICE"]}, False),
        ({"after_number": ["UNRELATED"]}, False),
        ({"extra": ["INVOICE"]}, False),
        ({"before_number": ["INVOICE NO. DIFFERENT"]}, False),
        ({"before_number": ["INVOICE NO: DIFFERENT"]}, False),
        ({"before_number": ["INVOICE NUMBER DIFFERENT"]}, False),
        ({"number": "OTHER", "extra": ["FIXTURE-INV-1"]}, False),
        ({"number": "INVOICE NO. FIXTURE-INV-1", "extra": ["FIXTURE-INV-1"]}, False),
        ({"before_number": ["INVOICE NO. FIXTURE-INV-1"]}, False),
        ({"before_number": ["INVOICE NO.", "OTHER"]}, False),
        ({"number": "REFERENCE: FIXTURE-INV-1"}, False),
        ({"number": "INVOICE NO. FIXTURE-INV-10"}, False),
        ({"number": "INVOICE NO. FIXTURE-INV-1", "extra": ["- FIXTURE THIRD"]}, False),
        ({"member": "FIXTURE OTHER"}, False),
        ({"member": "FIXTURE DEPENDENT JR"}, False),
        ({"service": "C1"}, False),
        ({"number": "FIXTURE-INV-2"}, False),
        ({"bill_to": "FIXTURE OTHER"}, False),
        ({"extra": ["- FIXTURE THIRD"]}, False),
        (
            {
                "extra": [
                    "APPLICATION C2 BUSINESS VISA",
                    "- FIXTURE PRINCIPAL",
                    "- FIXTURE DEPENDENT",
                ]
            },
            False,
        ),
    ],
)
def test_invoice_printed_beneficiaries(changes, accepted):
    result = names_on_invoice(
        invoice_pdf(**changes), "FIXTURE-INV-1", "FIXTURE PRINCIPAL", "FIXTURE DEPENDENT", "C2"
    )
    assert result is accepted


@pytest.mark.parametrize("printed", ["FIXTURE-INV-1", "FIXTURE-INV-11"])
def test_invoice_number_and_column_headers_drawn_in_separate_cells(printed):
    output = BytesIO()
    doc = Canvas(output, invariant=1)
    doc.drawString(35, 790, "INVOICE")
    doc.drawString(35, 760, "BILL TO")
    doc.drawString(35, 745, "FIXTURE PRINCIPAL")
    doc.drawString(35, 720, "INVOICE NO.")
    doc.drawString(190, 720, printed)
    for x, label in [(35, "DESCRIPTION"), (260, "QTY"), (320, "UNIT PRICE"), (455, "TOTAL")]:
        doc.drawString(x, 695, label)
    doc.drawString(35, 675, "APPLICATION C2 BUSINESS VISA")
    doc.drawString(35, 660, "- FIXTURE PRINCIPAL")
    doc.drawString(35, 645, "- FIXTURE DEPENDENT")
    doc.save()
    assert names_on_invoice(
        output.getvalue(), "FIXTURE-INV-1", "FIXTURE PRINCIPAL", "FIXTURE DEPENDENT", "C2"
    ) is (printed == "FIXTURE-INV-1")


@pytest.mark.parametrize("price_row", [0, 1, 2])
@pytest.mark.parametrize(
    ("variant", "accepted"),
    [
        ("cells", True),
        ("right_aligned", True),
        ("flat", False),
        ("extra_word", False),
        ("other_visa", False),
        ("third", False),
        ("changed_total", False),
        ("other_currency", False),
        ("quantity", False),
        ("misaligned", False),
        ("two_price_rows", False),
        ("bad_grouping", False),
    ],
)
def test_price_cells_are_not_part_of_the_beneficiary_or_service(price_row, variant, accepted):
    output = BytesIO()
    doc = Canvas(output, invariant=1)
    for y, line in enumerate(["INVOICE", "FIXTURE-INV-1", "BILL TO", "FIXTURE PRINCIPAL"]):
        doc.drawString(35, 790 - 15 * y, line)
    xs = (35, 265, 314, 454)
    for x, word in zip(xs, ("DESCRIPTION", "QTY", "UNIT PRICE", "TOTAL"), strict=True):
        doc.drawString(x, 700, word)
    rows = ["APPLICATION C2 BUSINESS VISA", "- FIXTURE PRINCIPAL", "- FIXTURE DEPENDENT"]
    if variant == "extra_word":
        rows[2] += " JR"
    if variant == "other_visa":
        rows[0] = "APPLICATION C1 TOURIST VISA"
    if variant == "third":
        rows.append("- THIRD PERSON")
    unit = "USD 1,000,000" if variant == "other_currency" else "IDR 1,000,000"
    if variant == "bad_grouping":
        unit = "IDR 10,00,000"
    amounts = (
        "2" if variant == "quantity" else "1",
        unit,
        "IDR 1,000" if variant == "changed_total" else unit,
    )
    for index, row in enumerate(rows):
        has_price = index == price_row or (
            variant == "two_price_rows" and index == (price_row + 1) % 3
        )
        cells = (row, *amounts) if has_price else (row,)
        if variant == "flat":
            cells = (" ".join(cells),)
        positions = {"right_aligned": (35, 273, 300, 439), "misaligned": (35, 265, 270, 275)}
        for x, value in zip(positions.get(variant, xs), cells, strict=False):
            doc.drawString(x, 675 - index * 18, value)
    doc.save()
    assert (
        names_on_invoice(
            output.getvalue(), "FIXTURE-INV-1", "FIXTURE PRINCIPAL", "FIXTURE DEPENDENT", "C2"
        )
        is accepted
    )


@pytest.mark.parametrize(
    ("total_x", "media", "crop", "accepted"),
    [
        (439, (0, 0, 500, 800), None, True),
        (455, (0, 0, 500, 800), None, True),
        (499, (0, 0, 500, 800), None, True),
        (500, (0, 0, 500, 800), None, False),
        (600, (0, 0, 500, 800), None, False),
        (1000, (0, 0, 500, 800), None, False),
        # UNIT PRICE at 320 and TOTAL at 455 put the column edges at 387.5 and 522.5.
        (387.5, (0, 0, 1200, 800), None, False),
        (522, (0, 0, 1200, 800), None, True),
        (522.5, (0, 0, 1200, 800), None, False),
        (600, (0, 0, 1200, 800), None, False),
        # Both boxes constrain the visible region in page coordinates.
        (499, (20, 10, 510, 810), (30, 20, 500, 800), True),
        (500, (20, 10, 510, 810), (30, 20, 500, 800), False),
        (500, (20, 10, 500, 810), (30, 20, 510, 800), False),
        (490, (-20, 0, 480, 800), None, False),
        (439, (0, 0, 500, 800), (0, 0, 455, 800), False),
        (455, (0, 0, 500, 800), (36, 0, 500, 800), False),
        (455, (0, 0, 500, 800), (0, 670, 500, 800), False),
    ],
)
def test_price_cells_visible_and_in_column(total_x, media, crop, accepted):
    output = BytesIO()
    doc = Canvas(output, invariant=1)
    for i, line in enumerate(["INVOICE", "FIXTURE-INV-1", "BILL TO", "FIXTURE PRINCIPAL"]):
        doc.drawString(35, 790 - 15 * i, line)
    for x, label in [(35, "DESCRIPTION"), (260, "QTY"), (320, "UNIT PRICE"), (455, "TOTAL")]:
        doc.drawString(x, 700, label)
    doc.drawString(35, 675, "APPLICATION C2 BUSINESS VISA")
    doc.drawString(35, 660, "- FIXTURE PRINCIPAL")
    doc.drawString(35, 645, "- FIXTURE DEPENDENT")
    for x, value in [(260, "1"), (320, "IDR 1,000"), (total_x, "IDR 1,000")]:
        doc.drawString(x, 645, value)
    doc.save()
    writer = PdfWriter()
    page = writer.add_page(PdfReader(output).pages[0])
    page.mediabox = RectangleObject(media)
    if crop is not None:
        page.cropbox = RectangleObject(crop)
    data = BytesIO()
    writer.write(data)
    assert (
        names_on_invoice(
            data.getvalue(), "FIXTURE-INV-1", "FIXTURE PRINCIPAL", "FIXTURE DEPENDENT", "C2"
        )
        is accepted
    )

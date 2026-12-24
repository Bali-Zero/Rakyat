"""Only a printed, named line for the correct service can bind a family invoice."""

from io import BytesIO

import pytest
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

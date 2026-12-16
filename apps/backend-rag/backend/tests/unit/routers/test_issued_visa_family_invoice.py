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
    number="FIXTURE-INV-1",
):
    output = BytesIO()
    doc = Canvas(output, invariant=1)
    text = doc.beginText(35, 795)
    for line in [
        "INVOICE",
        number,
        "BILL TO",
        bill_to,
        "DESCRIPTION",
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

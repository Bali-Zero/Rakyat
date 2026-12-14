"""The two invoice mails put data values in an HTML body: each must be escaped once.

Client mail (_send_invoice_email_to_client) and accounting mail (_send_accounting_notification).
A name without special characters must give the same HTML as before the escaping.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY, ENTITIES
from backend.services.invoicing.invoice_service import (
    ACCOUNTING_EMAIL,
    InvoiceAutomationService,
)
from backend.services.notifications.email_branding import team_email_html

HOSTILE_NAME = 'A <b>x</b> & "Co"'
HOSTILE_NAME_ESCAPED = "A &lt;b&gt;x&lt;/b&gt; &amp; &quot;Co&quot;"
HOSTILE_NUMBER = "INV-<i>1"
HOSTILE_NUMBER_ESCAPED = "INV-&lt;i&gt;1"
PLAIN_NAME = "Placeholder Client"
PLAIN_NUMBER = "INV-2026-001"


@pytest.fixture
def service():
    with (
        patch("backend.services.invoicing.invoice_service.ServiceAccountDriveService"),
        patch("backend.services.invoicing.invoice_service.InvoiceGenerator"),
    ):
        return InvoiceAutomationService(MagicMock())


@pytest.fixture
def posted():
    """Capture the payload each mail posts, with no real HTTP."""
    payloads: list[dict] = []
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json = MagicMock(return_value={"success": True})
    client = MagicMock()

    async def _post(url, headers=None, json=None):
        payloads.append(json)
        return response

    client.post = AsyncMock(side_effect=_post)
    with patch(
        "backend.services.invoicing.invoice_service.get_email_client",
        AsyncMock(return_value=client),
    ):
        yield payloads


async def _client_mail(service, name, number):
    await service._send_invoice_email_to_client(
        client_email="client@example.com",
        client_name=name,
        invoice_number=number,
        pdf_bytes=b"x",
        filename="f.pdf",
        amount=1000,
    )


async def _accounting_mail(service, name, number):
    await service._send_accounting_notification(
        client_data={"full_name": name, "email": "client@example.com"},
        practice_data={"id": 7},
        invoice_number=number,
        pdf_bytes=b"x",
        filename="f.pdf",
        entity=ENTITIES[DEFAULT_ENTITY_KEY],
        amount=1000.0,
    )


@pytest.mark.asyncio
async def test_client_mail_escapes_name_and_number(service, posted):
    await _client_mail(service, HOSTILE_NAME, HOSTILE_NUMBER)
    body = posted[0]["body"]
    assert f"<p>Dear {HOSTILE_NAME_ESCAPED},</p>" in body
    assert f"Invoice Number: {HOSTILE_NUMBER_ESCAPED}<br>" in body
    assert "<b>x</b>" not in body
    assert "<i>1" not in body


@pytest.mark.asyncio
async def test_client_mail_plain_name_is_unchanged(service, posted):
    from backend.app.core.config import settings

    await _client_mail(service, PLAIN_NAME, PLAIN_NUMBER)
    expected = (
        f"<p>Dear {PLAIN_NAME},</p>"
        f"<p>Thank you for choosing Bali Zero for your business in Indonesia.</p>"
        f"<p>Please find your invoice attached to this email.</p>"
        f"<p><b>Invoice Details:</b><br>"
        f"Invoice Number: {PLAIN_NUMBER}<br>"
        f"Amount Due: IDR {1000:,.0f}<br>"
        f"Payment Terms: Net 2 days</p>"
        f"<p>Payment can be made via bank transfer to the details provided on the invoice.</p>"
        f"<p>We look forward to serving you!</p>"
        f"<p>Best regards,<br>Zantara — Bali Zero Team</p>"
        f"<hr><small>For support: {ACCOUNTING_EMAIL} | WhatsApp: {settings.CLIENT_CONTACT_WHATSAPP}</small>"
    )
    assert posted[0]["body"] == expected


def _expected_accounting_body(name, number, entity):
    return team_email_html(
        title=f"New Invoice {number}",
        intro=f"Hi Asya — a new invoice has been generated and sent to {name}. PDF attached.",
        meta_rows=[
            ("Client", name),
            ("Email", "client@example.com"),
            ("Practice", "#7"),
            ("Issuing Company", entity.company_name),
            ("Bank Name", entity.bank_name),
            ("Amount", f"IDR {1000:,.0f}"),
        ],
        body_html=(
            "<b>Next steps:</b>"
            "<ol style='margin:6px 0 4px 18px;padding:0;'>"
            "<li>Reach out to the client via WhatsApp for payment follow-up</li>"
            "<li>Keep an eye on our bank account</li>"
            "<li>Once payment comes through, confirm it on the "
            "<a href='https://kita.balizero.com/accounting'>Accounting page</a>, "
            "then move the practice to ON PROCESS</li>"
            "</ol>"
        ),
        cta_label="Open practice in CRM",
        cta_url="https://kita.balizero.com/process/7",
        signature="Zantara CRM",
    )


@pytest.mark.asyncio
async def test_accounting_mail_escapes_name_and_number(service, posted):
    await _accounting_mail(service, HOSTILE_NAME, HOSTILE_NUMBER)
    body = posted[0]["body"]
    assert HOSTILE_NAME_ESCAPED in body
    assert HOSTILE_NUMBER_ESCAPED in body
    assert "<b>x</b>" not in body
    assert "<i>1" not in body
    assert "&amp;amp;" not in body


@pytest.mark.asyncio
async def test_accounting_mail_plain_name_is_unchanged(service, posted):
    await _accounting_mail(service, PLAIN_NAME, PLAIN_NUMBER)
    entity = ENTITIES[DEFAULT_ENTITY_KEY]
    assert posted[0]["body"] == _expected_accounting_body(PLAIN_NAME, PLAIN_NUMBER, entity)


HOSTILE_WHATSAPP = "+62 <x> & 8"
HOSTILE_WHATSAPP_ESCAPED = "+62 &lt;x&gt; &amp; 8"


@pytest.mark.asyncio
async def test_cta_url_holds_only_digits_for_an_integer_id(service, posted):
    await _accounting_mail(service, PLAIN_NAME, PLAIN_NUMBER)
    assert 'href="https://kita.balizero.com/process/7"' in posted[0]["body"]


@pytest.mark.asyncio
async def test_cta_url_refuses_an_id_that_is_not_an_integer(service, posted):
    with pytest.raises(ValueError):
        await service._send_accounting_notification(
            client_data={"full_name": PLAIN_NAME, "email": "client@example.com"},
            practice_data={"id": '7"><script>'},
            invoice_number=PLAIN_NUMBER,
            pdf_bytes=b"x",
            filename="f.pdf",
            entity=ENTITIES[DEFAULT_ENTITY_KEY],
            amount=1000.0,
        )
    assert posted == []


@pytest.mark.asyncio
async def test_whatsapp_setting_is_escaped_in_both_mails(service, posted, monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "CLIENT_CONTACT_WHATSAPP", HOSTILE_WHATSAPP, raising=False)
    await _client_mail(service, PLAIN_NAME, PLAIN_NUMBER)
    await _accounting_mail(service, PLAIN_NAME, PLAIN_NUMBER)
    for payload in posted:
        assert HOSTILE_WHATSAPP_ESCAPED in payload["body"]
        assert "<x>" not in payload["body"]


def test_footer_whatsapp_plain_value_is_byte_identical(monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "CLIENT_CONTACT_WHATSAPP", "+62 811 0000 000", raising=False)
    out = team_email_html(title="t", intro="i", signature="s")
    assert "General: WhatsApp +62 811 0000 000 · balizero.com" in out


def test_footer_whatsapp_hostile_value_is_escaped(monkeypatch):
    from backend.app.core.config import settings

    monkeypatch.setattr(settings, "CLIENT_CONTACT_WHATSAPP", HOSTILE_WHATSAPP, raising=False)
    out = team_email_html(title="t", intro="i", signature="s")
    assert f"WhatsApp {HOSTILE_WHATSAPP_ESCAPED} ·" in out
    assert "<x>" not in out

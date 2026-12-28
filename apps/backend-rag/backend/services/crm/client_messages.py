"""Messages to clients that wait for a person: who sends one, who is copied, what it says.

The automations only leave a reason in ``client_outbound_drafts`` (this case waits for a payment,
this visa expires). The words are written here when the lead opens the list, from the facts of that
moment, so a paid invoice or a finished case never becomes a message.

Owner decision, 28 December 2026: the lead of the case approves, the message leaves from the
lead's own mailbox, their supervisor is copied (setup: the director, tax: the tax supervisor), and
the two supervisors copy the operations lead when they send one themselves.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from datetime import date
from typing import Any, Literal

from backend.app.services.hr.hr_leave_routing import (
    SETUP_DIRECTOR_EMAIL,
    SETUP_TEAM_EMAILS,
    TAX_SUPERVISOR_EMAIL,
    TAX_TEAM_EMAILS,
)
from backend.services.accounting.invoice_balance import PAID_IDR_SQL, finite_int

OPERATIONS_LEAD_EMAIL = "subhi@balizero.com"
SUPERVISORS = frozenset({SETUP_DIRECTOR_EMAIL, TAX_SUPERVISOR_EMAIL})

Kind = Literal["invoice", "documents", "progress", "inquiry", "expiry"]
_KIND_OF_CASE_STATUS: dict[str, Kind] = {
    "sending_invoice": "invoice",
    "waiting_documents": "documents",
    "on_process": "progress",
    "inquiry": "inquiry",
}

_CASE_MARKER = re.compile(r"^\[naga:draft-practice:\d+:([a-z_]+)\]$")
_ALERT_MARKER = re.compile(r"^\[naga:draft-compliance:(alert_visa_expiry_[a-z0-9_]+)\]$")
#: A list item with nothing after the dash: the lead still has to write it.
_BLANK_ITEM = re.compile(r"^[ \t]*-[ \t]*$", re.MULTILINE)
#: Titles that name no service: the message then says "your case with Bali Zero".
_NAMELESS_SERVICES = frozenset({"", "custom", "other"})


#: One row per draft with the facts of this moment. $1: one draft, or NULL for every one waiting.
#: The case, the invoice and the alert count only when they are this client's; a visa date counts only
#: while it is the one on the client's file, so a renewal silences the alert written before it.
FACTS_SQL = f"""
    SELECT d.id, d.client_id, d.practice_id, d.channel, d.language, d.subject, d.body,
           d.dedup_marker, d.owner_team, d.status, d.created_by, d.created_at, d.updated_at,
           c.full_name AS client_name, c.email AS client_email, c.assigned_to AS client_lead,
           p.status AS case_status, p.payment_status, p.assigned_to AS case_lead,
           COALESCE(NULLIF(p.title, ''), pt.name, p.practice_type_code) AS service,
           pt.category,
           inv.invoice_number, inv.invoice_sent, inv.invoice_amount_idr, inv.invoice_paid_idr,
           inv.invoice_pph_idr,
           ca.status AS alert_status, ca.deadline AS alert_deadline,
           ca.deadline IN (c.visa_expiry_date, c.kitas_expiry_date) AS alert_current
    FROM client_outbound_drafts d
    JOIN clients c ON c.id = d.client_id AND c.deleted_at IS NULL
    LEFT JOIN practices p ON p.id = d.practice_id AND p.client_id = d.client_id
    LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
    LEFT JOIN LATERAL (
        SELECT i.invoice_number, i.email_sent_to_client AS invoice_sent,
               i.amount_idr AS invoice_amount_idr, {PAID_IDR_SQL} AS invoice_paid_idr,
               i.pph_expected_idr AS invoice_pph_idr
        FROM invoices i
        WHERE i.practice_id = p.id
        ORDER BY i.generated_at DESC NULLS LAST, i.id DESC
        LIMIT 1
    ) inv ON TRUE
    LEFT JOIN compliance_alerts ca
           ON ca.alert_id = substring(d.dedup_marker from '^\\[naga:draft-compliance:(.+)\\]$')
          AND ca.client_id = d.client_id
    WHERE d.channel <> 'note'
      AND d.status IN ('pending_review', 'send_failed', 'needs_reconciliation', 'approved_sending')
      AND ($1::bigint IS NULL OR d.id = $1::bigint)
    ORDER BY d.created_at DESC, d.id DESC
"""


def _clean(email: Any) -> str:
    return str(email or "").strip().lower()


def is_tax_service(category: str | None, owner_team: str | None = None) -> bool:
    """Every tax category of ``practice_types`` starts with "tax"; without one, the team says it."""
    if category:
        return category.strip().lower().startswith("tax")
    return _clean(owner_team) == "tax"


def supervisor_of(sender: str, *, tax_service: bool) -> str:
    """Who is copied on what ``sender`` sends."""
    sender = _clean(sender)
    if sender in SUPERVISORS:
        return OPERATIONS_LEAD_EMAIL
    if sender in TAX_TEAM_EMAILS:
        return TAX_SUPERVISOR_EMAIL
    if sender in SETUP_TEAM_EMAILS:
        return SETUP_DIRECTOR_EMAIL
    return TAX_SUPERVISOR_EMAIL if tax_service else SETUP_DIRECTOR_EMAIL


def lead_of(
    case_lead: str | None,
    client_lead: str | None,
    *,
    tax_service: bool,
    active_staff: frozenset[str],
) -> str:
    """The case's lead, else the client's; one who left, or none, falls to the supervisor."""
    for email in (_clean(case_lead), _clean(client_lead)):
        if email:
            if email in active_staff:
                return email
            break
    return TAX_SUPERVISOR_EMAIL if tax_service else SETUP_DIRECTOR_EMAIL


def may_send_for(user_email: str, lead: str, *, tax_service: bool) -> bool:
    """The lead and the lead's supervisor. CRM admins are the caller's check."""
    user = _clean(user_email)
    return bool(user) and (
        user == lead
        or (user in SUPERVISORS and supervisor_of(lead, tax_service=tax_service) == user)
    )


def alert_id_of(marker: str | None) -> str | None:
    match = _ALERT_MARKER.match(marker or "")
    return match.group(1) if match else None


def is_automatic(marker: str | None) -> bool:
    """Left by an automation for a reason that can go away, not written by a person."""
    match = _CASE_MARKER.match(marker or "")
    return bool(alert_id_of(marker) or (match and match.group(1) in _KIND_OF_CASE_STATUS))


def invoice_due(row: Mapping[str, Any]) -> int:
    """What the client still has to transfer: the TOTAL DUE of their invoice, less what they paid.

    The PPh a client withholds is never part of it. (The accounting matcher keeps it on an unpaid
    invoice, to judge a transfer; the invoice itself prints the total without it.)
    """
    return (
        finite_int(row["invoice_amount_idr"])
        - finite_int(row["invoice_pph_idr"])
        - finite_int(row["invoice_paid_idr"])
    )


def kind_now(row: Mapping[str, Any], today: date) -> Kind | None:
    """What the message is about, or None when its reason is gone."""
    marker = row["dedup_marker"] or ""
    if match := _CASE_MARKER.match(marker):
        status = match.group(1)
        kind = _KIND_OF_CASE_STATUS.get(status)
        if kind is None or row["case_status"] != status:
            return None
        if kind == "invoice" and not (
            row["payment_status"] != "paid"
            and row["invoice_sent"]
            and row["invoice_number"]
            and invoice_due(row) > 0
        ):
            return None
        return kind
    if alert_id_of(marker):
        deadline = row["alert_deadline"]
        if (
            row["alert_status"] == "pending"
            and row["alert_current"]
            and deadline is not None
            and deadline >= today
        ):
            return "expiry"
    return None


def has_blank_item(body: str) -> bool:
    return bool(_BLANK_ITEM.search(body))


_MONTHS = {
    "en": "January February March April May June July August September October November December",
    "it": "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre",
    "id": "Januari Februari Maret April Mei Juni Juli Agustus September Oktober November Desember",
}


def _day(value: date, language: str) -> str:
    return f"{value.day} {_MONTHS[language].split()[value.month - 1]} {value.year}"


def _rupiah(amount: int) -> str:
    # A no-break space: the figure never wraps away from its currency.
    return "Rp\u00a0" + f"{amount:,}".replace(",", ".")


def facts_key(kind: Kind, row: Mapping[str, Any], *, sender: str, copied: str) -> str:
    """One key for all the lead reads and the server decides: who sends, who receives, who is
    copied, the client, the service and the figure. The page hands it back on Send, and another key
    means that what was read is not what would leave."""
    figure: tuple[Any, ...] = ()
    if kind == "invoice":
        figure = (row["invoice_number"], invoice_due(row))
    elif kind == "expiry":
        figure = (row["alert_deadline"],)
    shown = (
        *(kind, sender, copied, row["client_email"], row["client_name"], row["service"]),
        *figure,
    )
    return hashlib.sha256(json.dumps(shown, default=str).encode()).hexdigest()


def names_a_figure(kind: Kind | None, words: str, row: Mapping[str, Any] | None) -> bool:
    """Words about money or a date that carry one: true only of the day they were written.

    Any digit counts, whatever the spelling, except those of the service's own name (C1, E33).
    """
    if row is None or kind not in ("invoice", "expiry"):
        return False
    service = str(row["service"] or "")
    return re.search(r"\d", words.replace(service, "") if service else words) is not None


_NO_NAME = {
    "en": "your case with Bali Zero",
    "it": "la sua pratica con Bali Zero",
    "id": "proses Anda di Bali Zero",
}
_OPENING = {"en": "Dear {name},", "it": "Gentile {name},", "id": "Halo {name},"}
_CLOSING = {"en": "Kind regards,", "it": "Cordiali saluti,", "id": "Salam hangat,"}

# (subject, body) for each kind and language; {service} is the service as the case names it.
_TEXTS: dict[tuple[Kind, str], tuple[str, str]] = {
    ("invoice", "en"): (
        "Invoice {invoice}: {service}",
        "a friendly reminder about invoice {invoice} for {service}. The amount still open is {due}.\n\n"
        "If you have already paid, please reply with the receipt and we will update your file. "
        "If anything is unclear, just reply to this email.",
    ),
    ("invoice", "it"): (
        "Fattura {invoice}: {service}",
        "le ricordiamo la fattura {invoice} per {service}. L'importo ancora aperto è {due}.\n\n"
        "Se ha già pagato, risponda con la ricevuta e aggiorniamo la sua pratica. "
        "Per qualsiasi dubbio basta rispondere a questa email.",
    ),
    ("invoice", "id"): (
        "Invoice {invoice}: {service}",
        "kami ingin mengingatkan invoice {invoice} untuk {service}. Sisa yang belum dibayar adalah {due}.\n\n"
        "Jika sudah dibayar, mohon balas dengan bukti transfer agar data Anda kami perbarui. "
        "Jika ada yang kurang jelas, silakan balas email ini.",
    ),
    ("documents", "en"): (
        "Documents we still need: {service}",
        "to continue with {service} we still need from you:\n\n- \n\n"
        "You can reply to this email with a scan or a clear photo.",
    ),
    ("documents", "it"): (
        "Documenti che ci servono ancora: {service}",
        "per andare avanti con {service} ci serve ancora:\n\n- \n\n"
        "Può rispondere a questa email con una scansione o una foto leggibile.",
    ),
    ("documents", "id"): (
        "Dokumen yang masih kami perlukan: {service}",
        "untuk melanjutkan {service}, kami masih memerlukan:\n\n- \n\n"
        "Anda bisa membalas email ini dengan hasil scan atau foto yang jelas.",
    ),
    ("progress", "en"): (
        "In progress: {service}",
        "a short update on {service}: our team is working on it, and we will write to you as soon as "
        "there is news.\n\nIf you have a question in the meantime, just reply to this email.",
    ),
    ("progress", "it"): (
        "In lavorazione: {service}",
        "un breve aggiornamento su {service}: il nostro team ci sta lavorando e le scriveremo appena ci "
        "sono novità.\n\nSe nel frattempo ha una domanda, basta rispondere a questa email.",
    ),
    ("progress", "id"): (
        "Sedang diproses: {service}",
        "kabar singkat tentang {service}: tim kami sedang mengerjakannya, dan kami akan menghubungi Anda "
        "begitu ada perkembangan.\n\nJika ada pertanyaan, silakan balas email ini.",
    ),
    ("inquiry", "en"): (
        "Your question about {service}",
        "thank you for your interest in {service}. Would you like to go ahead, or is there something we "
        "can explain first?\n\nJust reply to this email and we will take it from there.",
    ),
    ("inquiry", "it"): (
        "La sua richiesta: {service}",
        "grazie per l'interesse per {service}. Desidera procedere, o c'è qualcosa che possiamo spiegarle "
        "prima?\n\nBasta rispondere a questa email e ci pensiamo noi.",
    ),
    ("inquiry", "id"): (
        "Pertanyaan Anda: {service}",
        "terima kasih atas minat Anda pada {service}. Apakah Anda ingin melanjutkan, atau ada yang perlu "
        "kami jelaskan dulu?\n\nSilakan balas email ini, kami siap membantu.",
    ),
    ("expiry", "en"): (
        "Your visa expires on {expiry}",
        "according to our records your visa or stay permit expires on {expiry}.\n\n"
        "Would you like us to take care of the extension? Reply to this email and we will tell you the "
        "next steps. If you have already arranged it, please let us know.",
    ),
    ("expiry", "it"): (
        "Il suo visto scade il {expiry}",
        "secondo i nostri dati il suo visto o permesso di soggiorno scade il {expiry}.\n\n"
        "Vuole che ci occupiamo noi del rinnovo? Risponda a questa email e le indichiamo i prossimi "
        "passi. Se ha già provveduto, ce lo faccia sapere.",
    ),
    ("expiry", "id"): (
        "Visa Anda berakhir pada {expiry}",
        "menurut data kami, visa atau izin tinggal Anda berakhir pada {expiry}.\n\n"
        "Apakah Anda ingin kami bantu perpanjangannya? Balas email ini dan kami akan jelaskan langkah "
        "berikutnya. Jika sudah diurus, mohon kabari kami.",
    ),
}


def write_message(
    kind: Kind, language: str, row: Mapping[str, Any], sender_name: str
) -> tuple[str, str]:
    """(subject, body) ready to be read, corrected and sent."""
    if language not in _OPENING:
        language = "en"
    service = " ".join(str(row["service"] or "").split())
    facts = {
        "service": _NO_NAME[language] if service.lower() in _NAMELESS_SERVICES else service,
        "invoice": row["invoice_number"] or "",
        "due": _rupiah(invoice_due(row)),
        "expiry": _day(row["alert_deadline"], language) if row["alert_deadline"] else "",
    }
    name = " ".join(str(row["client_name"] or "").split())
    if name.isupper():
        name = name.title()
    subject, body = _TEXTS[(kind, language)]
    opening = _OPENING[language].format(name=name)
    closing = f"{_CLOSING[language]}\n{sender_name}\nBali Zero"
    return (
        subject.format_map(facts)[:200],
        f"{opening}\n\n{body.format_map(facts)}\n\n{closing}",
    )

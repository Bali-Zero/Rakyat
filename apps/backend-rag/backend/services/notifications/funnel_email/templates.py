"""Inline HTML templates for funnel-app drip emails.

Rationale for not using Jinja files
-----------------------------------
We have 6 templates total (5 Clock checkpoints + 1 Match pre-arrival).
External Jinja files would add a loader, a path config, and a file
dependency at import time. Keeping them here as f-strings:

- Makes the prompt-to-render path transparent.
- Lets tests assert on the exact output without filesystem I/O.
- Survives import-order issues (we had the migration-runner scar 2026-04-19
  for similar pattern-based bugs).

If we grow past ~12 templates, extract to Jinja files then.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.services.visa_check.catalogue import VisaType
from backend.services.visa_check.clock import uses_non_extendable_copy

# Sender alignment with CLAUDE.md §14: always zantara@balizero.com, always
# the "Zantara" display name.
SENDER_EMAIL = "zantara@balizero.com"
SENDER_NAME = "Zantara"


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    html: str
    preheader: str  # shown in inbox preview


# ----------------------------------------------------------------------
# Visa Clock checkpoints (D-60 / D-30 / D-14 / D-7 / D-1)
# ----------------------------------------------------------------------

_CLOCK_SUBJECTS: dict[str, str] = {
    "visa_clock_d60": "Your {visa_type} expires in 60 days — time to start",
    "visa_clock_d30": "{visa_type} renewal: 30 days left to gather docs",
    "visa_clock_d14": "{visa_type}: 14 days — kantor imigrasi window opens",
    "visa_clock_d7": "{visa_type}: 1 week to pickup or renewal",
    "visa_clock_d1": "{visa_type} expires tomorrow",
}

_CLOCK_BODIES: dict[str, str] = {
    "visa_clock_d60": (
        "Your {visa_type} expires on {expiry_date}. Today is D-60 — the right "
        "time to decide: extend, switch, or let it lapse. "
        "If you want us to handle the paperwork, reply to this email or message us "
        "on WhatsApp: {whatsapp_url}."
    ),
    "visa_clock_d30": (
        "30 days before your {visa_type} expiry ({expiry_date}). "
        "Documents we usually need by now: passport valid 6+ months, proof of address, "
        "and — if you're extending — confirmation of sponsor/employer. "
        "Send us what you have; we'll flag gaps: {whatsapp_url}."
    ),
    "visa_clock_d14": (
        "Two weeks out from {expiry_date}. This is when we book your kantor imigrasi "
        "appointment (biometrics + passport hand-in). You'll be unable to travel "
        "abroad during the ~5-day processing window. Start WhatsApp: {whatsapp_url}."
    ),
    "visa_clock_d7": (
        "One week from expiry. If we haven't filed yet, we can still process "
        "urgent. If you've filed already, pickup window opens now. "
        "WhatsApp for status: {whatsapp_url}."
    ),
    "visa_clock_d1": (
        "Your {visa_type} expires tomorrow, {expiry_date}. If you still hold the "
        "passport (no KITAS/extension in hand), message us NOW: {whatsapp_url}. "
        "Overstaying costs IDR 1M per day and can trigger deportation."
    ),
}


# Variants used when uses_non_extendable_copy() is true (EXTENSION_POLICY
# gives 0 extensions for the visa, e.g. C7, C7A, C7B, C18, E23-FREELANCE):
# this visa cannot be extended. E23-FREELANCE is a KITAS, so D-14 flags the
# possible exit permit (EPO).
_CLOCK_SUBJECTS_FIXED: dict[str, str] = {
    "visa_clock_d60": "Your {visa_type} expires in 60 days — plan your next step",
    "visa_clock_d30": "{visa_type}: 30 days left — confirm your plans",
    "visa_clock_d14": "{visa_type}: 14 days left — prepare to leave",
    "visa_clock_d7": "{visa_type}: 1 week left on your stay",
    "visa_clock_d1": "{visa_type} expires tomorrow — last day of stay",
}

_CLOCK_BODIES_FIXED: dict[str, str] = {
    "visa_clock_d60": (
        "Your {visa_type} expires on {expiry_date} and cannot be extended. "
        "Plan to leave Indonesia on or before that date. If you want to stay "
        "longer, ask us about a new application: {whatsapp_url}."
    ),
    "visa_clock_d30": (
        "30 days before your {visa_type} expiry ({expiry_date}). "
        "This visa cannot be extended, so use the remaining month to plan "
        "your departure — or talk to us about a new application: {whatsapp_url}."
    ),
    "visa_clock_d14": (
        "Two weeks out from {expiry_date}. This visa cannot be extended, so "
        "there is no extension to apply for. If you hold a KITAS, ask us "
        "whether you need an exit permit (EPO) before you leave: {whatsapp_url}."
    ),
    "visa_clock_d7": (
        "One week from expiry. This visa cannot be extended. Confirm your "
        "departure date: {whatsapp_url}."
    ),
    "visa_clock_d1": (
        "Your {visa_type} expires tomorrow, {expiry_date} — the last day of "
        "your stay. This visa cannot be extended, and overstaying costs "
        "IDR 1M per day. Questions? {whatsapp_url}."
    ),
}


def _uses_non_extendable_copy(visa_type: str) -> bool:
    """Shared helper decides; unknown types keep the extendable copy."""
    try:
        vt = VisaType(visa_type)
    except ValueError:
        return False
    return uses_non_extendable_copy(vt)


def render_clock(
    *,
    trigger_type: str,
    visa_type: str,
    expiry_date: str,  # already formatted, e.g. "15 Nov 2025"
    whatsapp_url: str,
    unsubscribe_url: str,
) -> RenderedEmail:
    if trigger_type not in _CLOCK_SUBJECTS:
        raise ValueError(f"unknown clock trigger: {trigger_type}")

    if not _uses_non_extendable_copy(visa_type):
        subjects, bodies = _CLOCK_SUBJECTS, _CLOCK_BODIES
    else:
        subjects, bodies = _CLOCK_SUBJECTS_FIXED, _CLOCK_BODIES_FIXED

    subject = subjects[trigger_type].format(visa_type=visa_type)
    body = bodies[trigger_type].format(
        visa_type=visa_type,
        expiry_date=expiry_date,
        whatsapp_url=whatsapp_url,
    )

    html = _wrap_html(
        title=subject,
        body=body,
        primary_cta=("Continue on WhatsApp", whatsapp_url),
        unsubscribe_url=unsubscribe_url,
    )
    preheader = f"{visa_type} expires {expiry_date} — next step enclosed."
    return RenderedEmail(subject=subject, html=html, preheader=preheader)


# ----------------------------------------------------------------------
# Visa Clock double opt-in confirmation (neutral: no promotional content)
# ----------------------------------------------------------------------


def render_clock_confirmation(*, confirm_url: str) -> RenderedEmail:
    subject = "Please confirm your Visa Clock reminders"
    body = (
        "This address was entered on Bali Zero's Visa Clock page to receive "
        "reminder e-mails about a visa expiry date. Nothing will be sent until you "
        "confirm. If it was not you, ignore this message and nothing will be sent. "
        "The link is valid for 7 days."
    )
    # No unsubscribe link here: it acts on GET, so a mail scanner opening it would cancel
    # the opt-in before the person confirms. Nothing is sent until they do.
    html = _wrap_html(
        title=subject,
        body=body,
        primary_cta=("Confirm reminders", confirm_url),
        unsubscribe_url=None,
    )
    return RenderedEmail(
        subject=subject, html=html, preheader="Confirm to start your Visa Clock reminders."
    )


# ----------------------------------------------------------------------
# Visa Match pre-arrival (D-7 before expected_arrival_date)
# ----------------------------------------------------------------------


def render_match_prearrival(
    *,
    recommended_visa: str,
    arrival_date: str,
    whatsapp_url: str,
    pre_arrival_steps: list[str],
    unsubscribe_url: str,
) -> RenderedEmail:
    steps_html = "".join(f"<li>{step}</li>" for step in pre_arrival_steps)
    subject = f"Arriving in Bali next week? {recommended_visa} checklist inside"
    body = (
        f"You're arriving in Bali on {arrival_date}. Before you board, "
        f"make sure you have the {recommended_visa} essentials: "
    )
    html = _wrap_html(
        title=subject,
        body=body + f'<ol class="bz-steps">{steps_html}</ol>'
        "<p>If you want us to file on arrival, book a 15-minute call: </p>",
        primary_cta=("Continue on WhatsApp", whatsapp_url),
        unsubscribe_url=unsubscribe_url,
    )
    preheader = f"{recommended_visa} checklist — {len(pre_arrival_steps)} items to confirm."
    return RenderedEmail(subject=subject, html=html, preheader=preheader)


# ----------------------------------------------------------------------
# HTML wrapper — shared chrome (logo, footer, unsubscribe)
# ----------------------------------------------------------------------


def _wrap_html(
    *,
    title: str,
    body: str,
    primary_cta: tuple[str, str],  # (label, url)
    unsubscribe_url: str | None,
) -> str:
    cta_label, cta_url = primary_cta
    unsubscribe_html = f' · <a href="{unsubscribe_url}">unsubscribe</a>' if unsubscribe_url else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
          background: #f5f5f4; color: #0c0c0e; margin: 0; padding: 32px 16px; }}
  .wrap {{ max-width: 560px; margin: 0 auto; background: #fff;
           border-radius: 12px; padding: 32px; }}
  h1 {{ font-size: 20px; line-height: 1.3; margin: 0 0 16px; }}
  p, li {{ font-size: 15px; line-height: 1.55; }}
  .bz-steps {{ padding-left: 18px; margin: 16px 0 24px; }}
  .bz-steps li {{ margin-bottom: 6px; }}
  .cta {{ display: inline-block; margin-top: 16px;
          background: #25D366; color: #fff; text-decoration: none;
          padding: 12px 22px; border-radius: 8px; font-weight: 600; }}
  .footer {{ font-size: 12px; color: #666; margin-top: 32px; border-top: 1px solid #eee; padding-top: 16px; }}
  a {{ color: #0c0c0e; }}
</style>
</head>
<body>
  <div class="wrap">
    <h1>{title}</h1>
    <p>{body}</p>
    <p><a class="cta" href="{cta_url}">{cta_label}</a></p>
    <div class="footer">
      Bali Zero · Jalan Raya Anyar n.2, Kerobokan, Bali{unsubscribe_html}
    </div>
  </div>
</body>
</html>"""

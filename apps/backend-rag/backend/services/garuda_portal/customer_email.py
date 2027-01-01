"""Pure customer email rendering. No tracking pixels or delivery code; no remote asset but
the Bali Zero logo, and only where the caller asks for it."""

from __future__ import annotations

from html import escape


def _button(label: str, url: str) -> str:
    return f"""<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%">
<tr><td bgcolor="#253E33" align="center" style="border-radius:9px">
<a href="{escape(url)}" style="display:block;padding:15px 14px;font:700 16px/22px Arial,Helvetica,sans-serif;color:#FFFCF7;text-decoration:none">{escape(label)}</a>
</td></tr></table>"""


def render_notice(
    *,
    title: str,
    preview: str,
    message: str,
    label: str,
    url: str,
    note: str,
    case_type: str | None = None,
    amount: tuple[str, int] | None = None,
    secondary_url: str | None = None,
    product: str = "Visa on Arrival",
    eyebrow: str = "Indonesia",
    logo_url: str | None = None,
    footer: str | None = None,
) -> str:
    """Accept plain text only. Link destinations come from the journey's existing adapters."""
    service = {"issuance": "Visa issuance", "extension": "Visa extension"}.get(case_type, case_type)
    service_line = f" · {escape(service)}" if service else ""
    price = ""
    if amount:
        caption, value = amount
        total = f"IDR {value:,}".replace(",", ".")
        price = f"""<div style="margin:0 0 24px;padding:18px 20px;background-color:#F2EFE7;border-radius:10px">
<p style="margin:0 0 4px;font:15px/22px Arial,sans-serif;color:#485563">{escape(caption)}</p>
<strong style="font:normal 29px/36px Georgia,serif;color:#1D2C3B">{total}</strong></div>"""
    secondary = ""
    if secondary_url:
        secondary = f"""<p style="margin:12px 0 0;text-align:center">
<a href="{escape(secondary_url)}" style="display:inline-block;padding:12px;font:700 15px/22px Arial,sans-serif;color:#253E33;text-decoration:underline">Track my application</a></p>"""
    logo = ""
    if logo_url:
        logo = f"""<td width="52"><img src="{escape(logo_url)}" alt="" width="40" height="40" style="display:block;border:0"></td>
"""
    closing = ""
    if footer:
        closing = f"""<p style="max-width:600px;margin:0 auto;padding:18px 0 0;font:13px/20px Arial,sans-serif;color:#505D66">{escape(footer)}</p>
"""

    return f"""<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN" "http://www.w3.org/TR/html4/loose.dtd">
<html lang="en"><head><meta http-equiv="Content-Type" content="text/html; charset=UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} | Bali Zero</title></head>
<body style="margin:0;padding:0;background-color:#F2EFE7;color:#1D2C3B">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;mso-hide:all">{escape(preview)}</div>
<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" bgcolor="#F2EFE7">
<tr><td align="center" style="padding:24px 12px">
<!--[if mso]><table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0"><tr><td><![endif]-->
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px;border-collapse:separate">
<tr><td align="left" bgcolor="#1D2C3B" style="padding:21px 6%;border-radius:16px 16px 0 0">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"><tr>
{logo}<td style="font:normal 24px/30px Georgia,serif;color:#FFFCF7">Bali Zero</td>
<td align="right" style="font:14px/20px Arial,sans-serif;color:#F2EFE7">{escape(product)}</td>
</tr></table></td></tr>
<tr><td align="left" bgcolor="#FFFCF7" style="padding:30px 6% 28px;border-radius:0 0 16px 16px;word-wrap:break-word">
<p style="margin:0 0 10px;font:600 14px/21px Arial,sans-serif;color:#526858">{escape(eyebrow)}{service_line}</p>
<h1 style="margin:0 0 18px;font:normal 32px/37px Georgia,serif;letter-spacing:-0.7px;color:#1D2C3B">{escape(title)}</h1>
<p style="margin:0 0 24px;font:16px/25px Arial,Helvetica,sans-serif;color:#364655">{escape(message)}</p>
{price}{_button(label, url)}{secondary}
<p style="margin:22px 0 0;padding-top:18px;border-top:1px solid #DAD8D1;font:15px/23px Arial,sans-serif;color:#505D66">{escape(note)}</p>
</td></tr></table>
{closing}<!--[if mso]></td></tr></table><![endif]-->
</td></tr></table></body></html>"""


def access_email(url: str, minutes: int) -> str:
    return render_notice(
        title="Continue your application",
        preview=f"Your private link works once and expires in {minutes} minutes.",
        message=(
            f"Use this one-time link within {minutes} minutes. Check the email address shown "
            "on the next screen, then continue to your passport details."
        ),
        label="Continue my application",
        url=url,
        note=(
            "Keep this link private. If it expires, return to your result and request a new one. "
            "If you did not request it, you can ignore this email."
        ),
    )


def portal_email(url: str) -> str:
    return render_notice(
        title="Open your client portal",
        preview="One press and you are in. No password to create.",
        message=(
            "Your Visa on Arrival application now has a place in the Bali Zero client portal. "
            "Open your invitation to see it. There is no password to create."
        ),
        label="Open my portal",
        url=url,
        note=(
            "This invitation is personal and works once, within 72 hours. If it has expired, "
            "open it anyway: the page can send you a new link. There is no payment step here."
        ),
    )

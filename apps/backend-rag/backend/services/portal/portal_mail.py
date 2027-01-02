"""The two e-mails that open the client portal: the invitation and the sign-in link.

They use the layout of the customer mails (`render_notice`), so the message and the page it
opens look like one thing. Plain text in, HTML out; sending belongs to the callers.
"""

from backend.services.garuda_portal.customer_email import render_notice

_LOGO = "https://balizero.com/assets/logo/balizero-logo-circle.png"
_FOOTER = (
    "Bali Zero \u00b7 Jl. Raya Anyar No. 2, Kerobokan Kelod, Kuta Utara, Badung, Bali 80361 "
    "\u00b7 zantara@balizero.com \u00b7 +62 821 3454 721 \u00b7 my.balizero.com"
)


def _greeting(name: str | None) -> str:
    name = (name or "").strip()
    return f"Hello {name}," if name else "Hello,"


def invitation_email(client_name: str, url: str, consultant_name: str | None = None) -> str:
    """The invitation: one press opens the portal (`POST /api/portal/invite/enter`)."""
    consultant = f" Your consultant is {consultant_name}." if consultant_name else ""
    return render_notice(
        title="Your portal is ready",
        preview="One press and you are in. No password to create.",
        message=(
            f"{_greeting(client_name)} your documents, the status of each case and the messages "
            "with your team now have one private place. Press the button and you are in: "
            f"there is no password to create.{consultant}"
        ),
        label="Open my portal",
        url=url,
        note=(
            "This link is yours alone and works once, within 72 hours. If it has expired, open "
            "it anyway: the page can send you a new one. Nobody at Bali Zero will ever ask for "
            "your PIN. If you did not expect this email, ignore it."
        ),
        product="Client portal",
        eyebrow="my.balizero.com",
        logo_url=_LOGO,
        footer=_FOOTER,
    )


def sign_in_email(name: str | None, url: str, minutes: int) -> str:
    """The one-time sign-in link a client asked for."""
    return render_notice(
        title="Your sign-in link",
        preview=f"It works once and expires in {minutes} minutes.",
        message=f"{_greeting(name)} press the button to open your Bali Zero client portal.",
        label="Open my portal",
        url=url,
        note=(
            f"The link works once and expires in {minutes} minutes. If you did not ask for it, "
            "ignore this email and nothing changes."
        ),
        product="Client portal",
        eyebrow="my.balizero.com",
        logo_url=_LOGO,
        footer=_FOOTER,
    )

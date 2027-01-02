"""Our own invoices, which come back to the intake from the chats they were sent in.

Kita makes the PDF, a colleague sends it to the client, and the intake reads it like any paper that
passes. It prints our tax number and the name of the service, so the reader takes it for a tax card,
a stay permit or a passport. It is no paper of the client, and Kita keeps its own invoices: nobody
has to file it, and no gate may file it on a person.

Only the whole PDF is known here, by its own text and by what ``invoicing`` knows of the issuers.
A photo or a screenshot of an invoice, a draft, one with more text around the form, and one on two
pages wait for a person: there can be something else on them.
"""

from __future__ import annotations

import re
from typing import Any

_NUMBER = re.compile(r"\bINV-\d{6}-\d{5,}\b")
_PRACTICE = re.compile(r"\bPRACTICE ID:? ?# ?(\d+)\b")
_TAX_NUMBER = re.compile(r"\bNPWP: ?((?:\d ?){15,16})")


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def own_invoice_number(classify_out: dict[str, Any]) -> str | None:
    """The number of our invoice when the document is the PDF that Kita made, else None."""
    pages = classify_out.get("ocr_text_per_page") or []
    page = pages[0] if len(pages) == 1 and isinstance(pages[0], dict) else {}
    if page.get("via") != "textlayer":
        return None
    text = " ".join(str(page.get("text") or "").upper().split())
    numbers = list(dict.fromkeys(_NUMBER.findall(text)))
    # The number ends with the practice it was made for, which the form prints on its own line.
    practices = [int(practice) for practice in _PRACTICE.findall(text)]
    if len(numbers) != 1 or [int(n.rpartition("-")[2]) for n in numbers] != practices:
        return None

    # Here and not above: the package needs the settings of the backend.
    from backend.services.invoicing.entities import ENTITIES

    printed = _TAX_NUMBER.search(text)
    for issuer in ENTITIES.values():
        name = issuer.company_name
        if (
            text.startswith(f"INVOICE {name} ")
            # The form of today, and the one that was used until November 2026.
            and text.endswith((" PAYMENT INFORMATION", f" {name} | BALI, INDONESIA"))
            and printed
            and _digits(printed[1]) == _digits(issuer.tax_id)
        ):
            return numbers[0]
    return None

"""Whole-rupiah balance shown when reviewing an invoice for confirmation."""

from decimal import Decimal
from typing import Any

# A legacy payment may be recorded on either row or both.
PAID_IDR_SQL = "GREATEST(COALESCE(i.paid_amount_idr, 0), COALESCE(p.paid_amount, 0))"


def finite_int(value: Any) -> int:
    """A stored amount as an int; NULL, NaN and Infinity become 0 (the matcher never matches 0)."""
    if value is None:
        return 0
    try:
        number = value if isinstance(value, Decimal) else Decimal(value)
    except (ArithmeticError, TypeError, ValueError):
        return 0
    return int(number) if number.is_finite() else 0


def invoice_balance_idr(amount_idr: Any, paid_idr: Any, pph_expected_idr: Any = 0) -> int:
    """What is still owed, each stored value normalized before subtracting.

    The recorded PPh comes off only once something has been paid: INVOICE_BALANCE_SQL
    (reconcile_service) is the confirm-time truth and reads amount - PPh - paid, so a part-paid
    invoice owes its net. An unpaid invoice keeps the whole amount, where the matcher's
    net-of-withholding rule judges a transfer of the amount less the PPh.
    """
    paid = finite_int(paid_idr)
    withheld = finite_int(pph_expected_idr) if paid > 0 else 0
    return finite_int(amount_idr) - withheld - paid

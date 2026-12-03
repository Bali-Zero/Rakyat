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


def invoice_balance_idr(amount_idr: Any, paid_idr: Any) -> int:
    """Normalize each stored value before subtracting, as on the candidate list."""
    return finite_int(amount_idr) - finite_int(paid_idr)

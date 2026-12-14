"""Read a monetary figure without conversion or rounding for comparison."""

from decimal import Decimal

# Exponents keep a scale word exact even for a fractional figure.
_SCALE = {
    "thousand": 3,
    "thousands": 3,
    "ribu": 3,
    "ribunya": 3,
    "ribuan": 3,
    "million": 6,
    "millions": 6,
    "juta": 6,
    "jutanya": 6,
    "jutaan": 6,
    "billion": 9,
    "billions": 9,
    "miliar": 9,
}
SCALE_WORD = "|".join(sorted(_SCALE, key=len, reverse=True))


def price_amount(raw: str, scale: str | None = None) -> Decimal:
    """Read the catalogue's comma and dot conventions, then apply one scale.

    Three digits after the final separator indicate thousands. With mixed
    separators otherwise, the final separator marks the decimal places.
    """
    dots, commas = raw.count("."), raw.count(",")
    if dots and commas:
        decimal = "." if raw.rfind(".") > raw.rfind(",") else ","
        if len(raw.rsplit(decimal, 1)[1]) == 3:
            decimal = None
    elif dots + commas == 1:
        mark = "." if dots else ","
        decimal = mark if len(raw.split(mark)[1]) != 3 else None
    else:
        decimal = None
    for mark in ".,":
        if mark != decimal:
            raw = raw.replace(mark, "")
    if decimal:
        raw = raw.replace(decimal, ".")
    if not raw or not raw.replace(".", "", 1).isdecimal():
        raise ValueError("Invalid price figure")
    exponent = _SCALE.get(scale.lower()) if scale else 0
    if exponent is None:
        raise ValueError("Invalid price scale")
    return Decimal(f"{raw}e{exponent}")

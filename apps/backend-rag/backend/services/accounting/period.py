"""Calendar-month bounds for the optional accounting workspace filter."""

from calendar import monthrange
from datetime import date
from typing import Any


def month_bounds(month: date) -> tuple[date, date]:
    return month.replace(day=1), month.replace(day=monthrange(month.year, month.month)[1])


def month_condition(
    column: str, month: date | None, params: list[Any], since: date | None = None
) -> str:
    """Append date parameters; callers supply a fixed SQL column, never user input.

    `since` is an open period: the movement date on or after that day, with no upper bound.
    """
    if since is not None:
        params.append(since)
        return f" AND {column} >= ${len(params)}::date"
    if month is None:
        return ""
    first = len(params) + 1
    params.extend(month_bounds(month))
    return f" AND {column} BETWEEN ${first}::date AND ${first + 1}::date"

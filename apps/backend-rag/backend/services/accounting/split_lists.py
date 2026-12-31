"""The price and split list: what a service costs, what the partner is owed, what stays with us.

Confidential. The amounts live only in ``accounting_split_lists`` (migration 513) and are never written to a log, an
error text or this public repository. Margins are derived here, never stored, so they cannot disagree with the prices.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import asyncpg
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from pydantic_core import PydanticCustomError

MAX_IDR = 10_000_000_000
Amount = StrictInt


def _refused(why: str) -> PydanticCustomError:
    """A refusal whose error entry serialises as it is and carries no amount."""
    return PydanticCustomError("split_list", "{why}", {"why": why})


class SplitRow(BaseModel):
    """One service. A share of None means "agreed case by case, not in the list", never zero."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)

    section: str = Field(min_length=1, max_length=60)
    service: str = Field(min_length=1, max_length=120)
    practice_codes: list[str] = Field(default_factory=list, max_length=6)
    price_idr: Amount = Field(ge=0, le=MAX_IDR)
    cost_idr: Amount = Field(ge=0, le=MAX_IDR)
    partner_share_idr: Amount | None = Field(default=None, ge=0, le=MAX_IDR)
    reseller_price_idr: Amount | None = Field(default=None, ge=0, le=MAX_IDR)
    #: only when it differs from partner_share_idr
    reseller_partner_share_idr: Amount | None = Field(default=None, ge=0, le=MAX_IDR)
    note: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _adds_up(self) -> SplitRow:
        if self.reseller_partner_share_idr is not None and self.reseller_price_idr is None:
            raise _refused("a reseller share needs a reseller price")
        for margin in (self.margin_idr, self.reseller_margin_idr):
            if margin is not None and margin < 0:
                raise _refused("cost and share are more than the price")
        return self

    @property
    def margin_idr(self) -> int | None:
        if self.partner_share_idr is None:
            return None
        return self.price_idr - self.cost_idr - self.partner_share_idr

    @property
    def reseller_margin_idr(self) -> int | None:
        share = self.reseller_partner_share_idr
        if share is None:
            share = self.partner_share_idr
        if self.reseller_price_idr is None or share is None:
            return None
        return self.reseller_price_idr - self.cost_idr - share

    def shown(self) -> dict[str, Any]:
        return {
            **self.model_dump(),
            "margin_idr": self.margin_idr,
            "reseller_margin_idr": self.reseller_margin_idr,
        }


class SplitList(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, hide_input_in_errors=True)

    valid_from: date
    partner_label: str = Field(min_length=1, max_length=60)
    reseller_label: str = Field(min_length=1, max_length=60)
    rows: list[SplitRow] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _no_service_twice(self) -> SplitList:
        names = [r.service.casefold() for r in self.rows]
        codes = [c for r in self.rows for c in r.practice_codes]
        if len(set(names)) != len(names):
            raise _refused("a service is listed twice")
        if len(set(codes)) != len(codes):
            raise _refused("a service code is listed twice")
        return self


class UnknownServiceCodes(ValueError):
    """Codes that are not in the service catalogue."""


async def save_split_list(conn: asyncpg.Connection, split: SplitList, *, saved_by: str) -> None:
    codes = sorted({c for r in split.rows for c in r.practice_codes})
    known = {
        r["code"]
        for r in await conn.fetch(
            "SELECT code FROM practice_types WHERE code = ANY($1::text[])", codes
        )
    }
    unknown = [c for c in codes if c not in known]
    if unknown:
        raise UnknownServiceCodes("unknown service codes: " + ", ".join(unknown))
    # text -> jsonb in SQL: independent of whether the pool registers a json codec
    await conn.execute(
        """
        INSERT INTO accounting_split_lists (valid_from, partner_label, reseller_label, rows, saved_by)
        VALUES ($1, $2, $3, $4::text::jsonb, $5)
        """,
        split.valid_from,
        split.partner_label,
        split.reseller_label,
        json.dumps([r.model_dump() for r in split.rows]),
        saved_by,
    )


async def read_split_list(
    conn: asyncpg.Connection, valid_from: date | None = None
) -> dict[str, Any]:
    """One list (the newest date when none is asked) with the one before it beside each service."""
    lists = await conn.fetch(
        """
        SELECT DISTINCT ON (valid_from) valid_from, partner_label, reseller_label,
               rows::text AS rows, saved_at
        FROM accounting_split_lists
        ORDER BY valid_from DESC, id DESC
        """
    )
    dates = [r["valid_from"] for r in lists]
    if not lists or (valid_from is not None and valid_from not in dates):
        return {"versions": dates, "list": None}
    at = dates.index(valid_from) if valid_from is not None else 0
    chosen = lists[at]
    earlier = lists[at + 1] if at + 1 < len(lists) else None
    before = {r.service.casefold(): r.shown() for r in _rows(earlier)} if earlier else {}
    return {
        "versions": dates,
        "list": {
            "valid_from": chosen["valid_from"],
            "previous_valid_from": earlier["valid_from"] if earlier else None,
            "partner_label": chosen["partner_label"],
            "reseller_label": chosen["reseller_label"],
            "saved_at": chosen["saved_at"],
            "rows": [
                {**r.shown(), "previous": before.get(r.service.casefold())} for r in _rows(chosen)
            ],
        },
    }


def _rows(record: asyncpg.Record) -> list[SplitRow]:
    return [SplitRow.model_validate(r) for r in json.loads(record["rows"])]

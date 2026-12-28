"""Reconciliation lights — advice for one unmatched incoming transfer.

Pure logic, no database, no clock, no randomness (spec L1). The classifier looks at both
invoice pools at once, the OPEN pool (practice not yet paid) and the RECORDED pool (practice
already marked paid), and gives the transfer exactly one of four lights:

  green     exactly one STRONG open invoice and no STRONG recorded one
  recorded  at least one STRONG recorded invoice and no STRONG open one
  red       no invoice of either pool is a CANDIDATE
  yellow    every other case

A CANDIDATE is an invoice whose amount agrees with the transfer exactly or net of PPh23, or,
in the OPEN pool only, inside the FX band (the matcher's "FX difference": the panel lists such
an invoice under "Same amount", so its transfer is not "no match"). A STRONG one is an exact
or net candidate with payer-name evidence, inside the date window: an FX-band invoice is never
strong, so it can turn red into yellow and never makes a light green or recorded. All these
rules are the matcher's own, read from the structured fields it puts on its candidates, so the
two cannot drift apart. A light is advice: nothing here confirms, links or ignores anything.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from backend.services.accounting.matcher import (
    NAME_HINT_FLOOR,
    MatchCandidate,
    OpenInvoice,
    _amount_signals,
    _within_fx_band,
    is_permata_transfer,
    rank_candidates,
)

GREEN = "green"
RECORDED = "recorded"
YELLOW = "yellow"
RED = "red"
LIGHTS = (GREEN, RECORDED, YELLOW, RED)

_CANDIDATE_RELATIONS = ("exact", "net")
_FX_RELATIONS = ("partial", "over")


@dataclass(frozen=True)
class LightResult:
    light: str
    open_candidates: int
    open_strong: int
    recorded_candidates: int
    recorded_strong: int
    suggestion: MatchCandidate | None
    recorded_ranked: tuple[MatchCandidate, ...] = ()


def _candidates(
    pool: list[OpenInvoice],
    *,
    amount: int,
    day: date,
    memo: str,
    payer_memory: dict[str, int] | None,
    fx: bool,
) -> list[MatchCandidate]:
    """Every invoice of the pool whose amount is exact or net, or in the FX band when `fx`.

    The matcher's amount rule runs first, alone, so the fuzzy name comparison is paid only
    for invoices that can be candidates; ranking a subset ranks each member exactly as
    ranking the whole pool would.
    """
    fits = [inv for inv in pool if _fits(amount, inv, fx=fx)]
    if not fits:
        return []
    return rank_candidates(
        transfer_amount_idr=amount,
        transfer_date=day,
        payer_memo=memo,
        open_invoices=fits,
        payer_memory=payer_memory,
        limit=len(fits),
    )


def _fits(amount: int, inv: OpenInvoice, *, fx: bool) -> bool:
    _score, _reasons, delta, _withheld, relation = _amount_signals(amount, inv)
    if relation in _CANDIDATE_RELATIONS:
        return True
    return fx and relation in _FX_RELATIONS and _within_fx_band(delta, inv.amount_idr)


def _is_strong(c: MatchCandidate) -> bool:
    return (
        c.amount_relation in _CANDIDATE_RELATIONS
        and c.name_score >= NAME_HINT_FLOOR
        and c.in_window
    )


def classify_transfer(
    *,
    transfer_amount_idr: int,
    transfer_date: date,
    payer_memo: str,
    open_invoices: list[OpenInvoice],
    recorded_invoices: list[OpenInvoice],
    payer_memory: dict[str, int] | None = None,
) -> LightResult:
    """One light, four counts and the suggested invoice (if any) for one credit."""
    open_c = _candidates(
        open_invoices,
        amount=transfer_amount_idr,
        day=transfer_date,
        memo=payer_memo,
        payer_memory=payer_memory,
        fx=True,
    )
    rec_c = _candidates(
        recorded_invoices,
        amount=transfer_amount_idr,
        day=transfer_date,
        memo=payer_memo,
        payer_memory=payer_memory,
        fx=False,
    )
    open_s = [c for c in open_c if _is_strong(c)]
    rec_s = [c for c in rec_c if _is_strong(c)]

    suggestion: MatchCandidate | None = None
    recorded_ranked: tuple[MatchCandidate, ...] = ()
    if not open_c and not rec_c:
        light = RED
    elif len(open_s) == 1 and not rec_s:
        light = GREEN
        suggestion = open_s[0]
    elif (
        rec_s
        and not open_s
        and (
            len(rec_s) == 1
            or (not is_permata_transfer(payer_memo) and not any(c.company_match for c in rec_s))
        )
    ):
        light = RECORDED
        # In the matcher's own order (confidence, closest amount, nearest date, id), the one the
        # panel lists them in. The router asks the link about the first twenty, the ones the panel
        # shows: one beyond them is never suggested, and with none to suggest the row is "To choose".
        recorded_ranked = tuple(rec_s)
        suggestion = recorded_ranked[0]
    else:
        light = YELLOW

    return LightResult(
        light=light,
        open_candidates=len(open_c),
        open_strong=len(open_s),
        recorded_candidates=len(rec_c),
        recorded_strong=len(rec_s),
        suggestion=suggestion,
        recorded_ranked=recorded_ranked,
    )

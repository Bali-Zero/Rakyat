"""Outgoings: the debits of the imported statements still to justify, each with a reading.

A reading is the bank's own text taken apart (payee and purpose of a transfer, the e-billing
code of a PNBP payment, the cheque of a cash withdrawal) and the transfer a fee belongs to. It
is shown and never stored. A state payment is listed by what its billing code says it paid: a
tax or a customs code is not a PNBP, though the import stores all three as one kind. Each debit
also carries its state: `justified` when an active justification stands (outgoing_justify.py
writes it), or, for a transfer fee, when its paired transfer is justified; otherwise
`to_justify`. The reading of a debit paid with a billing code also counts the debits that carry
that code (`code_debits`): two or more is a possible double payment.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import asyncpg

from backend.services.accounting.companies import (
    account_for_company_key,
    account_key_for_account,
    company_key_for_account,
)
from backend.services.accounting.outgoing_justify import (
    BILLING,
    PAIR_LATERAL,
    billing_code,
    billing_system,
    code_counts,
)
from backend.services.accounting.period import month_condition

# "OCTO Biz TO <payee> IBI<reference> <BIC> <purpose>" — 60 of 60 transfers on 2026-11-21.
_TRANSFER = re.compile(r"^OCTO Biz TO (?P<payee>.+?) IBI\d+\s+[A-Z]{8}(?:\s+(?P<purpose>.*?))?\s*$")
# "BDS  CLEARING <branch> <7-digit cheque><who>" — the name is missing on some.
_WITHDRAWAL = re.compile(
    r"^BDS\s+CLEARING\s+(?P<branch>.+?)\s+(?P<cheque>\d{7})(?P<who>\D.*?)?\s*$"
)

READING = {
    "government_fee": "PNBP",
    "transfer_out": "Transfer",
    "transfer_fee": "Transfer fee",
    "cash_withdrawal": "Cash withdrawal",
    "payroll": "Payroll",
    "bank_fee": "Bank charges",
    "tax": "Tax",
    "other": "Other",
}


def shown_kind(kind: str, description: str | None) -> str:
    """The kind a debit is listed under, which is the stored one except for a state payment.

    The import stores every payment made with a billing code as `government_fee`. The code's
    first digit tells what was paid (outgoing_justify.billing_system): a tax is listed with the
    taxes, a customs payment with "other", and only the rest is PNBP.
    """
    if kind == "government_fee":
        system = billing_system(billing_code(description))
        if system == "tax":
            return "tax"
        if system == "customs":
            return "other"
    return kind


def read_outgoing(kind: str, description: str, payment_type: str | None) -> dict[str, Any]:
    """What the bank's text says about one debit: a label and the parts worth showing.

    `kind` is the stored kind; the label is the one of the kind the debit is listed under.
    """
    text = (description or "").strip()
    out: dict[str, Any] = {
        "label": READING.get(shown_kind(kind, text), "Other"),
        "detail": text or payment_type or "",
    }
    if kind == "government_fee" and (m := BILLING.match(text)):
        out["billing_code"] = m["code"]
        out["detail"] = f"e-billing {m['code']}"
        if billing_system(m["code"]) == "customs":
            out["label"] = "Customs"
    elif kind == "transfer_out" and (m := _TRANSFER.match(text)):
        out["payee"] = m["payee"].strip()
        out["purpose"] = (m["purpose"] or "").strip()
        out["detail"] = out["purpose"] or "no purpose written"
    elif kind == "cash_withdrawal" and (m := _WITHDRAWAL.match(text)):
        out["cheque"] = m["cheque"]
        out["payee"] = (m["who"] or "").strip() or None
        out["detail"] = f"{m['branch'].strip()}, cheque {m['cheque']}"
    elif kind == "other" and "BPJS" in text.upper():
        out["label"] = "BPJS"
    return out


_STATES = ("to_justify", "justified", "all")

# Every unmatched debit with its pair and its justification; the state is derived here once so
# the list and the totals cannot disagree.
_BASE = f"""
    SELECT bt.id, bt.txn_date, bt.posted_at, bt.amount_idr, bt.kind, bt.description,
           bt.raw_row->>'Payment Type' AS payment_type, bs.account_number,
           CASE WHEN pair.n = 1 THEN pair.id END AS fee_of_txn_id,
           CASE WHEN pair.n = 1 THEN pair.description END AS fee_of_description,
           COALESCE(j.id, pj.id) AS justification_id,
           CASE WHEN pj.id IS NOT NULL AND j.id IS NULL THEN pair.id END AS follows_txn_id,
           (COALESCE(j.id, pj.id) IS NOT NULL) AS is_justified
    FROM bank_transactions bt
    LEFT JOIN bank_statements bs ON bs.id = bt.statement_id
    {PAIR_LATERAL}
    LEFT JOIN outgoing_justifications j ON j.txn_id = bt.id AND j.undone_at IS NULL
    LEFT JOIN outgoing_justifications pj
           ON pair.n = 1 AND pj.txn_id = pair.id AND pj.undone_at IS NULL
    WHERE bt.direction = 'debit' AND bt.reconciled_status = 'unmatched'
"""


async def load_outgoings(
    conn: asyncpg.Connection,
    *,
    limit: int = 1000,
    state: str = "to_justify",
    month: date | None = None,
    since: date | None = None,
    company_key: str | None = None,
) -> dict[str, Any]:
    """Debits newest first, each with its reading and state, and the totals per kind.

    `state` filters the list: `to_justify` (the default, what the Slice 1 view always listed),
    `justified`, or `all`. `by_kind`, `n` and
    `total_idr` always count what is still to justify; `n_justified` and `justified_total_idr`
    count the rest.

    A transfer fee is paired with the transfer of the same statement that carries the same bank
    "Other Reference" (the bank posts both under one; 60 of 60 unique on 2026-11-21); the fee
    then carries that transfer's id and payee, and is justified when that transfer is. A fee
    with no such transfer, or with two, stays unpaired. The pair is looked for among ALL rows
    of the statement, not only the listed ones.
    """
    if state not in _STATES:
        raise ValueError(f"state must be one of {_STATES}")
    account = account_for_company_key(company_key) if company_key else None
    if company_key and account is None:
        raise ValueError("company_key must identify one bank account")
    row_params = [limit, None if state == "all" else state]
    account_filter = ""
    if account:
        row_params.append(account)
        account_filter = " AND regexp_replace(COALESCE(account_number, ''), '[^0-9]', '', 'g') = $3"
    row_period = month_condition("txn_date", month, row_params, since)
    total_params: list[Any] = []
    total_filter = ""
    if account:
        total_params.append(account)
        total_filter = " AND regexp_replace(COALESCE(account_number, ''), '[^0-9]', '', 'g') = $1"
    total_period = month_condition("txn_date", month, total_params, since)
    rows = await conn.fetch(
        f"""
        SELECT * FROM ({_BASE}) b
        WHERE ($2::text IS NULL OR is_justified = ($2::text = 'justified'))
          {account_filter}{row_period}
        ORDER BY txn_date DESC, posted_at DESC NULLS LAST, id DESC
        LIMIT $1
        """,
        *row_params,
    )
    totals = await conn.fetch(
        f"""
        SELECT COALESCE(kind, 'other') AS kind, is_justified,
               CASE WHEN kind = 'government_fee' THEN description END AS description,
               count(*) AS n, COALESCE(sum(amount_idr), 0) AS total
        FROM ({_BASE}) b
        WHERE TRUE{total_filter}{total_period}
        GROUP BY 1, 2, 3
        """,
        *total_params,
    )
    justified = await _justifications(conn, [r["justification_id"] for r in rows])
    counts = await code_counts(conn)
    items: list[dict[str, Any]] = []
    for r in rows:
        stored = r["kind"] or "other"
        reading = read_outgoing(stored, r["description"] or "", r["payment_type"])
        if "billing_code" in reading:
            # 2 or more: the same e-billing code was debited again, a possible double payment.
            reading["code_debits"] = counts[reading["billing_code"]]
        if r["fee_of_txn_id"] is not None:
            payee = read_outgoing("transfer_out", r["fee_of_description"] or "", None).get("payee")
            reading["payee"] = payee
            reading["detail"] = f"fee of the transfer to {payee}"
        justification = justified.get(r["justification_id"])
        if justification is not None and r["follows_txn_id"] is not None:
            justification = {**justification, "follows_txn_id": r["follows_txn_id"]}
        items.append(
            {
                "id": r["id"],
                "txn_date": r["txn_date"],
                "posted_at": r["posted_at"],
                "amount_idr": int(r["amount_idr"]),
                "kind": shown_kind(stored, r["description"]),
                "description": r["description"] or "",
                "company_key": company_key_for_account(r["account_number"])
                or account_key_for_account(r["account_number"]),
                "reading": reading,
                "fee_of_txn_id": r["fee_of_txn_id"],
                "state": "justified" if r["is_justified"] else "to_justify",
                "justification": justification,
            }
        )
    open_totals: dict[str, dict[str, Any]] = {}
    done_n = done_total = 0
    for t in totals:
        if t["is_justified"]:
            done_n += t["n"]
            done_total += int(t["total"])
        else:
            # A state payment is counted under the kind it is listed under, read from its own
            # text by the one reader of the code (never by a second reading in SQL).
            kind = shown_kind(t["kind"], t["description"])
            slot = open_totals.setdefault(
                kind,
                {
                    "kind": kind,
                    "label": READING.get(kind, "Other"),
                    "n": 0,
                    "total_idr": 0,
                },
            )
            slot["n"] += t["n"]
            slot["total_idr"] += int(t["total"])
    by_kind = sorted(open_totals.values(), key=lambda k: (-k["total_idr"], k["kind"]))
    return {
        "items": items,
        "by_kind": by_kind,
        "n": sum(k["n"] for k in by_kind),
        "total_idr": sum(k["total_idr"] for k in by_kind),
        "n_justified": done_n,
        "justified_total_idr": done_total,
    }


async def _justifications(
    conn: asyncpg.Connection, ids: list[int | None]
) -> dict[int, dict[str, Any]]:
    """The justifications behind the listed debits, with their breakdown lines.

    Each case (``practice_id``) also comes as ``case``: client name and service, or None.
    """
    wanted = sorted({i for i in ids if i is not None})
    if not wanted:
        return {}
    heads = await conn.fetch(
        """
        WITH heads AS (
            SELECT id, category, practice_id, recipient, note, justified_by, justified_at, batch_id
            FROM outgoing_justifications WHERE id = ANY($1::bigint[])
        ), sizes AS (
            SELECT batch_id, count(*) AS active_count FROM outgoing_justifications
            WHERE undone_at IS NULL AND batch_id IN (SELECT batch_id FROM heads)
            GROUP BY batch_id
        )
        SELECT heads.*, sizes.active_count FROM heads LEFT JOIN sizes USING (batch_id)
        """,
        wanted,
    )
    line_rows = await conn.fetch(
        "SELECT justification_id, amount_idr, category, note, practice_id"
        " FROM outgoing_justification_lines WHERE justification_id = ANY($1::bigint[]) ORDER BY id",
        wanted,
    )
    cases = await _case_labels(
        conn, [h["practice_id"] for h in heads] + [ln["practice_id"] for ln in line_rows]
    )
    out = {
        h["id"]: {
            "category": h["category"],
            "practice_id": h["practice_id"],
            "case": cases.get(h["practice_id"]),
            "recipient": h["recipient"],
            "note": h["note"],
            "lines": [],
            "by": h["justified_by"],
            "at": h["justified_at"],
            "batch_id": str(h["batch_id"]) if h["batch_id"] else None,
            **({"batch_active_count": h["active_count"]} if h["batch_id"] else {}),
        }
        for h in heads
    }
    for ln in line_rows:
        out[ln["justification_id"]]["lines"].append(
            {
                "amount_idr": int(ln["amount_idr"]),
                "category": ln["category"],
                "note": ln["note"],
                "practice_id": ln["practice_id"],
                "case": cases.get(ln["practice_id"]),
            }
        )
    return out


async def _case_labels(
    conn: asyncpg.Connection, ids: list[int | None]
) -> dict[int, dict[str, str | None]]:
    """Client name and service of each case, so the accountant reads a case and not a number."""
    wanted = sorted({i for i in ids if i is not None})
    if not wanted:
        return {}
    rows = await conn.fetch(
        "SELECT p.id, c.full_name AS client, pt.name AS service FROM practices p"
        " LEFT JOIN clients c ON c.id = p.client_id"
        " LEFT JOIN practice_types pt ON pt.id = p.practice_type_id"
        " WHERE p.id = ANY($1::int[])",
        wanted,
    )
    return {r["id"]: {"client": r["client"], "service": r["service"]} for r in rows}

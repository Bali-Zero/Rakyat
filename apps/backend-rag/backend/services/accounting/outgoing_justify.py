"""Justify a bank debit, and take the justification back on any day.

Owner decision 2026-12-01: an undo has no day limit (it has no side effect to protect: a
justification writes nothing else). Append-only: a justification is undone, never edited or deleted, and a later one justifies the
debit again. Nothing here writes to `weekly_cashout` or any cash-out table (owner 2026-11-22).
"""

from __future__ import annotations

import re
import uuid
from collections import Counter
from typing import Any

import asyncpg

from backend.services.accounting.companies import OTHER_KEY, company_key_for_account

CATEGORIES = (
    "pnbp_case",
    "vendor_case",
    "staff_reimbursement",
    "payroll",
    "cash_withdrawal",
    "bank_charges",
    "tax",
    "own_transfer",
    "other",
)
LINE_CATEGORIES = tuple(c for c in CATEGORIES if c != "cash_withdrawal")

# The transfer a fee was charged for: same statement, same bank "Other Reference", exactly one.
PAIR_LATERAL = """
    LEFT JOIN LATERAL (
        SELECT count(*) AS n, min(t.id) AS id, min(t.description) AS description
        FROM bank_transactions t
        WHERE bt.kind = 'transfer_fee'
          AND t.kind = 'transfer_out'
          AND t.statement_id = bt.statement_id
          AND NULLIF(btrim(t.raw_row->>'Other Reference'), '')
              = NULLIF(btrim(bt.raw_row->>'Other Reference'), '')
    ) pair ON true
"""

# "EMPN BILLING  <code>" — every state payment seen so far. The ONE reader of the code: the list shows
# it and counts it, the batch checks it, so the two can never read a description differently.
BILLING = re.compile(r"^EMPN BILLING\s+(?P<code>\d+)")


def billing_code(description: str | None) -> str | None:
    """The e-billing code of a state payment's bank text, or None."""
    m = BILLING.match((description or "").strip())
    return m["code"] if m else None


def billing_system(code: str | None) -> str | None:
    """The state system that issued a billing code: "tax", "customs" or "pnbp"; None when unread.

    A billing code has 15 digits and its first one names the system: 0 to 3 the tax office (DJP),
    4 to 6 customs (DJBC), 8 the budget office (DJA), which is where PNBP is paid. The bank
    prints them all as "EMPN BILLING", so the digit is the only thing that tells a tax from a
    PNBP. Only a tax and a customs code are told apart: any other first digit reads as PNBP, as
    every code did before (public pages differ on 7 and 9: the treasury's own billing, or the
    budget office's). A code of another length is not read.
    """
    if not code or len(code) != 15:
        return None
    if code[0] in "0123":
        return "tax"
    if code[0] in "456":
        return "customs"
    return "pnbp"


async def code_counts(conn: asyncpg.Connection) -> Counter[str]:
    """How many debits carry each state billing code, whatever their state and whatever was paid.

    Two or more is a possible double payment (one code was debited twice on 2026-10-19); a tax
    code debited twice is one as much as a PNBP code.
    """
    rows = await conn.fetch(
        "SELECT description FROM bank_transactions"
        " WHERE direction = 'debit' AND kind = 'government_fee'"
    )
    return Counter(c for r in rows if (c := billing_code(r["description"])))


# One «Justify all PNBP» click justifies at most this many debits.
BATCH_LIMIT = 500


class OutgoingError(Exception):
    """A refusal with its HTTP status (404, 409 or 422), a fixed, value-free text and, when a
    screen can branch on it, a stable snake_case code."""

    def __init__(self, status: int, detail: str, code: str | None = None) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.code = code


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


async def justify_outgoing(
    conn: asyncpg.Connection,
    *,
    txn_id: int,
    category: str,
    practice_id: int | None,
    recipient: str | None,
    note: str | None,
    lines: list[dict[str, Any]] | None,
    justified_by: str,
) -> dict[str, Any]:
    if category not in CATEGORIES:
        raise OutgoingError(422, f"category must be one of: {', '.join(CATEGORIES)}")
    recipient, note = _clean(recipient), _clean(note)
    lines = lines or []
    if category != "cash_withdrawal" and lines:
        raise OutgoingError(422, "lines are only for a cash withdrawal")
    if category == "other" and not note:
        raise OutgoingError(422, "category other needs a note")
    if category == "cash_withdrawal" and not (recipient and note and lines):
        raise OutgoingError(
            422, "a cash withdrawal needs a recipient, a note and at least one line"
        )
    for line in lines:
        if line["category"] not in LINE_CATEGORIES:
            raise OutgoingError(
                422, f"a line category must be one of: {', '.join(LINE_CATEGORIES)}"
            )
        if not _clean(line.get("note")):
            raise OutgoingError(422, "every line needs a note")
        if int(line["amount_idr"]) <= 0:
            raise OutgoingError(422, "every line amount must be above zero")
    if conn.is_in_transaction():
        raise OutgoingError(500, "justify runs in a transaction of its own")
    async with conn.transaction():
        bt = await conn.fetchrow(
            f"""
            SELECT bt.id, bt.amount_idr, bt.direction, bt.kind, bs.account_number,
                   CASE WHEN pair.n = 1 THEN pair.id END AS fee_of_txn_id
            FROM bank_transactions bt
            LEFT JOIN bank_statements bs ON bs.id = bt.statement_id
            {PAIR_LATERAL}
            WHERE bt.id = $1
            FOR UPDATE OF bt
            """,
            txn_id,
        )
        if bt is None or bt["direction"] != "debit":
            raise OutgoingError(404, "no such debit")
        if bt["kind"] == "cash_withdrawal" and category != "cash_withdrawal":
            raise OutgoingError(
                422,
                "a cash withdrawal is justified as a cash withdrawal: recipient, note and lines",
            )
        if bt["kind"] == "transfer_fee" and bt["fee_of_txn_id"] is not None:
            raise OutgoingError(409, "a transfer fee follows its transfer: justify the transfer")
        if await conn.fetchval(
            "SELECT 1 FROM outgoing_justifications WHERE txn_id = $1 AND undone_at IS NULL", txn_id
        ):
            raise OutgoingError(409, "this debit is already justified: undo it first")
        if category == "cash_withdrawal":
            gap = int(bt["amount_idr"]) - sum(int(line["amount_idr"]) for line in lines)
            if gap:
                raise OutgoingError(
                    422,
                    f"the lines must sum to the withdrawal: {abs(gap)} IDR "
                    f"{'missing' if gap > 0 else 'too much'}",
                )
        practice_ids = {p for p in [practice_id, *(line.get("practice_id") for line in lines)] if p}
        if practice_ids:
            found = await conn.fetchval(
                "SELECT count(*) FROM practices WHERE id = ANY($1::int[])", list(practice_ids)
            )
            if found != len(practice_ids):
                raise OutgoingError(422, "a case id does not exist")
        jid = await conn.fetchval(
            """
            INSERT INTO outgoing_justifications
                (txn_id, company_key, category, practice_id, recipient, note, justified_by)
            VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING id
            """,
            txn_id,
            company_key_for_account(bt["account_number"]) or OTHER_KEY,
            category,
            practice_id,
            recipient,
            note,
            justified_by,
        )
        for line in lines:
            await conn.execute(
                "INSERT INTO outgoing_justification_lines"
                " (justification_id, amount_idr, category, note, practice_id)"
                " VALUES ($1, $2, $3, $4, $5)",
                jid,
                int(line["amount_idr"]),
                line["category"],
                _clean(line["note"]),
                line.get("practice_id"),
            )
    return {"txn_id": txn_id, "justification_id": jid, "state": "justified"}


async def undo_justification(
    conn: asyncpg.Connection, *, txn_id: int, undone_by: str
) -> dict[str, Any]:
    """Take back the active justification, on any day (owner decision 2026-12-01)."""
    if conn.is_in_transaction():
        raise OutgoingError(500, "undo runs in a transaction of its own")
    async with conn.transaction():
        if (
            await conn.fetchval("SELECT id FROM bank_transactions WHERE id = $1 FOR UPDATE", txn_id)
            is None
        ):
            raise OutgoingError(404, "no such debit")
        row = await conn.fetchrow(
            "SELECT id FROM outgoing_justifications WHERE txn_id = $1 AND undone_at IS NULL",
            txn_id,
        )
        if row is None:
            raise OutgoingError(409, "this debit has no justification to undo", "nothing_to_undo")
        await conn.execute(
            "UPDATE outgoing_justifications SET undone_by = $2, undone_at = now() WHERE id = $1",
            row["id"],
            undone_by,
        )
    return {"txn_id": txn_id, "justification_id": row["id"], "state": "to_justify"}


async def justify_pnbp_batch(
    conn: asyncpg.Connection, *, txn_ids: list[int], justified_by: str
) -> dict[str, Any]:
    """Justify the listed PNBP debits in one go as `pnbp_case`, with no case, as one batch.

    All or nothing: every id must be a PNBP debit not justified yet whose e-billing code no other
    debit carries; one that is not refuses the whole batch and the accountant reloads the list.
    A debit paid with a tax or customs billing code is not a PNBP, whatever kind it was stored as.
    A code on two debits is a possible double payment: it is justified by hand, with a note.
    """
    if not txn_ids:
        raise OutgoingError(422, "no debit to justify")
    if len(set(txn_ids)) != len(txn_ids):
        raise OutgoingError(422, "a debit is listed twice")
    if len(txn_ids) > BATCH_LIMIT:
        raise OutgoingError(422, f"at most {BATCH_LIMIT} debits in one go")
    if conn.is_in_transaction():
        raise OutgoingError(500, "justify runs in a transaction of its own")
    batch_id = uuid.uuid4()
    async with conn.transaction():
        rows = await conn.fetch(
            """
            SELECT bt.id, bt.amount_idr, bt.direction, bt.kind, bt.description,
                   bs.account_number
            FROM bank_transactions bt
            LEFT JOIN bank_statements bs ON bs.id = bt.statement_id
            WHERE bt.id = ANY($1::bigint[])
            ORDER BY bt.id
            FOR UPDATE OF bt
            """,
            txn_ids,
        )
        if len(rows) != len(txn_ids):
            raise OutgoingError(404, "no such debit")
        if any(r["direction"] != "debit" or r["kind"] != "government_fee" for r in rows):
            raise OutgoingError(422, "only PNBP debits are justified in one go")
        codes = [billing_code(r["description"]) for r in rows]
        if any(c is None for c in codes):
            raise OutgoingError(422, "a PNBP debit without an e-billing code is justified by hand")
        if any(billing_system(c) in ("tax", "customs") for c in codes):
            raise OutgoingError(
                422, "a tax or customs billing code is not a PNBP: it is justified by hand"
            )
        counts = await code_counts(conn)
        if any(counts[c] > 1 for c in codes):
            raise OutgoingError(
                409, "an e-billing code on more than one debit is justified by hand"
            )
        if await conn.fetchval(
            "SELECT 1 FROM outgoing_justifications"
            " WHERE txn_id = ANY($1::bigint[]) AND undone_at IS NULL LIMIT 1",
            txn_ids,
        ):
            raise OutgoingError(409, "a debit is already justified: reload the list")
        await conn.executemany(
            """
            INSERT INTO outgoing_justifications
                (txn_id, company_key, category, justified_by, batch_id)
            VALUES ($1, $2, 'pnbp_case', $3, $4)
            """,
            [
                (
                    r["id"],
                    company_key_for_account(r["account_number"]) or OTHER_KEY,
                    justified_by,
                    batch_id,
                )
                for r in rows
            ],
        )
    return {
        "batch_id": str(batch_id),
        "n": len(rows),
        "total_idr": sum(int(r["amount_idr"]) for r in rows),
        "state": "justified",
    }


async def undo_batch(
    conn: asyncpg.Connection, *, batch_id: uuid.UUID, undone_by: str
) -> dict[str, Any]:
    """Take back what is still active of a batch, on any day (owner decision 2026-12-01)."""
    if conn.is_in_transaction():
        raise OutgoingError(500, "undo runs in a transaction of its own")
    async with conn.transaction():
        # The debits first, in id order, as justify and the single undo lock them.
        txn_ids = await conn.fetch(
            "SELECT id FROM bank_transactions WHERE id IN"
            " (SELECT txn_id FROM outgoing_justifications"
            "  WHERE batch_id = $1 AND undone_at IS NULL)"
            " ORDER BY id FOR UPDATE",
            batch_id,
        )
        rows = await conn.fetch(
            "SELECT id FROM outgoing_justifications"
            " WHERE batch_id = $1 AND undone_at IS NULL AND txn_id = ANY($2::bigint[])",
            batch_id,
            [r["id"] for r in txn_ids],
        )
        if not rows:
            raise OutgoingError(409, "this batch has nothing to undo", "nothing_to_undo")
        await conn.execute(
            "UPDATE outgoing_justifications SET undone_by = $2, undone_at = now()"
            " WHERE id = ANY($1::bigint[])",
            [r["id"] for r in rows],
            undone_by,
        )
    return {"batch_id": str(batch_id), "n": len(rows), "state": "to_justify"}

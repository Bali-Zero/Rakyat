"""Store a parsed bank statement (spec SPEC-bank-statement-import, guarantees I1 to I10).

`import_statement` writes one parsed statement to `bank_statements` and
`bank_transactions` (migration 238, extended by 363) in ONE transaction: the statement
row plus every transaction not yet stored, or nothing. A transaction's identity is its
account number, instant, debit, credit, balance and its ordinal among identical rows of
the statement; a unique index enforces it, and one INSERT ... ON CONFLICT DO NOTHING
RETURNING makes the inserted count real. For partial BNIdirect CSVs, NULL balances
cannot use that index. Compare journals under the same per-account lock instead.

This module never logs and never puts content of the statement in a message: refusals
are fixed text and counts (I9).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from backend.services.accounting.bank_parser import (
    TIMESTAMP_JITTER,
    ParsedStatement,
    ParsedTxn,
    check_running_balance,
)
from backend.services.accounting.companies import statement_company

_SOURCE_FILENAME_MAX = 255
_LOCK_NAMESPACE = 363  # second key of the per-account advisory lock


class BankImportError(Exception):
    """The statement is refused and nothing was stored. The message is fixed text and counts."""


class _NothingNew(Exception):
    """Internal signal: every row is already stored. Rolls the transaction back cleanly."""


@dataclass(frozen=True)
class ImportResult:
    statement_id: int | None
    rows_inserted: int
    rows_duplicate: int
    history_segments: int | None  # unverifiable while the account has rows without balances
    nothing_new: bool
    company: dict[str, str] | None
    gaps: list[dict[str, str]]


def _round_idr(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def _ordinals(txns: list[ParsedTxn]) -> list[int]:
    # Ordinals: identical rows of this statement (a zero amount, or a debit, its reversal and the
    # same debit again within one second) are numbered oldest first, so all are kept.
    seen: dict[tuple[Any, ...], int] = {}
    ordinals: list[int] = []
    for t in txns:
        key = (t.posted_at, t.debit, t.credit, t.balance)
        ordinals.append(seen.get(key, 0))
        seen[key] = ordinals[-1] + 1
    return ordinals


async def _history(conn: Any, account: str) -> tuple[int, list[dict[str, str]]]:
    """Match openings and closings by amount, pooling all rows at the same instant.
    A positive final shortage counts chain heads. Date those heads at the first
    instants when the running shortage reaches each of those levels."""
    heads = await conn.fetch(
        """
        WITH movements AS (
            SELECT posted_at, balance - credit + debit AS amount, 1 AS needed
            FROM bank_transactions WHERE bank_account_id = $1 AND posted_at IS NOT NULL
            UNION ALL
            SELECT posted_at, balance, -1
            FROM bank_transactions WHERE bank_account_id = $1 AND posted_at IS NOT NULL
        ), shortages AS (
            SELECT posted_at, amount,
                   sum(sum(needed)) OVER (PARTITION BY amount ORDER BY posted_at) AS running,
                   sum(sum(needed)) OVER (PARTITION BY amount) AS total
            FROM movements GROUP BY amount, posted_at
        ), levels AS (
            SELECT posted_at, least(total, running) AS level,
                   greatest(0, max(running) OVER (PARTITION BY amount ORDER BY posted_at
                       ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)) AS earlier_peak
            FROM shortages WHERE total > 0
        )
        SELECT posted_at, sum(level - earlier_peak)::int AS heads,
               (SELECT max(t.posted_at) FROM bank_transactions t
                WHERE t.bank_account_id = $1 AND t.posted_at < levels.posted_at - $2::interval) AS previous
        FROM levels WHERE level > earlier_peak GROUP BY posted_at ORDER BY posted_at
        """,
        account,
        TIMESTAMP_JITTER,
    )
    segments = max(1, sum(row["heads"] for row in heads))
    gaps = [
        {"after": row["previous"].isoformat(), "before": row["posted_at"].isoformat()}
        for row in heads[1:]
        if row["previous"] is not None
    ]
    return segments, gaps


_BNI_CONFLICT = "BNI statement disagrees with rows already stored or has an ambiguous journal"


def _journal(raw: str | None) -> str:
    # The PDF may print a journal without the CSV's left padding.
    return raw.zfill(6) if raw and raw.isascii() and raw.isdigit() else ""


async def _bni_overlap(conn: Any, statement: ParsedStatement) -> dict[int, Any]:
    """Match a partial export against either format, regardless of which arrived first.

    Complete vs complete still uses the balance identity. An exact timestamp and
    amount alone cannot identify a payment (tied transfers are legitimate).
    """
    if statement.bank_code != "bni":
        return {}
    rows = await conn.fetch(
        """
        SELECT t.id, t.posted_at, t.debit, t.credit, t.raw_row->>'Journal No.' AS journal,
               t.raw_row->>'Branch' AS branch, t.description, s.uploaded_at, s.uploaded_by
        FROM bank_transactions t JOIN bank_statements s ON s.id = t.statement_id
        WHERE t.bank_account_id = $1 AND t.posted_at::date = ANY($2::date[])
          AND ($3::boolean OR t.balance IS NULL)
        """,
        statement.account_number,
        list({t.txn_date for t in statement.transactions}),
        statement.is_bni_csv,
    )
    by_journal: dict[tuple[Any, str], list[Any]] = {}
    movements = set()
    unidentified = set()
    for row in rows:
        journal = _journal(row["journal"])
        facts = (row["posted_at"], row["debit"], row["credit"])
        movements.add(facts)
        if not journal:
            unidentified.add(facts)
        else:
            by_journal.setdefault((row["posted_at"], journal), []).append(row)
    covered: dict[int, Any] = {}
    used = set()
    for i, txn in enumerate(statement.transactions):
        journal = _journal(txn.raw_row.get("Journal No."))
        facts = (txn.posted_at, txn.debit, txn.credit)
        if facts in unidentified or (not journal and facts in movements):
            raise BankImportError(_BNI_CONFLICT)
        matches = by_journal.get((txn.posted_at, journal), [])
        if not matches:
            continue
        row = matches[0]
        if (
            len(matches) != 1
            or row["id"] in used
            or facts != (row["posted_at"], row["debit"], row["credit"])
        ):
            raise BankImportError(_BNI_CONFLICT)
        if (
            statement.is_bni_csv
            and row["branch"]
            and (row["branch"] != txn.raw_row["Branch"] or row["description"] != txn.description)
        ):
            raise BankImportError(_BNI_CONFLICT)
        used.add(row["id"])
        covered[i] = row
    return covered


async def _statement_history(
    conn: Any, statement: ParsedStatement
) -> tuple[int | None, list[dict[str, str]]]:
    if statement.is_bni_csv or (
        statement.bank_code == "bni"
        and await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM bank_transactions WHERE bank_account_id = $1 AND balance IS NULL)",
            statement.account_number,
        )
    ):
        return None, []
    return await _history(conn, statement.account_number)


async def preview_history(conn: Any, statement: ParsedStatement) -> dict[str, Any]:
    txns = statement.transactions
    account = statement.account_number
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        latest = await conn.fetchrow(
            """
            SELECT count(*) OVER () AS rows, s.uploaded_at, s.uploaded_by
            FROM unnest($2::timestamp[], $3::numeric[], $4::numeric[], $5::numeric[], $6::int[])
                 AS f(posted_at, debit, credit, balance, dup_ordinal)
            JOIN bank_transactions t USING (posted_at, debit, credit, balance, dup_ordinal)
            JOIN bank_statements s ON s.id = t.statement_id
            WHERE t.bank_account_id = $1
            ORDER BY s.uploaded_at DESC, s.id DESC LIMIT 1
            """,
            account, [t.posted_at for t in txns], [t.debit for t in txns],
            [t.credit for t in txns], [t.balance for t in txns], _ordinals(txns),
        )
        covered = await _bni_overlap(conn, statement)
        count = (latest["rows"] if latest else 0) + len(covered)
        if covered:
            last = max(covered.values(), key=lambda r: r["uploaded_at"])
            if not latest or last["uploaded_at"] > latest["uploaded_at"]:
                latest = last
        segments, gaps = await _statement_history(conn, statement)
    return {
        "company": statement_company(account),
        "stored": {
            "rows": count,
            "uploaded_at": latest["uploaded_at"].isoformat() if latest else None,
            "uploaded_by": latest["uploaded_by"] if latest and latest["uploaded_by"] != "unknown" else None,
        },
        "gaps": gaps,
        "history_segments": segments,
    }


async def _finalize_statement(
    conn: Any, statement_id: int, inserted: int, duplicate: int, segments: int | None
) -> None:
    await conn.execute(
        "UPDATE bank_statements SET rows_inserted = $2, rows_duplicate = $3, history_segments = $4 "
        "WHERE id = $1",
        statement_id, inserted, duplicate, segments,
    )


async def _refuse_reordered_days(
    conn: Any, account: str, txns: list[Any], ordinals: list[int]
) -> None:
    """For a statement whose balances are derived from the rows before them (Permata), the same
    movements listed in another order get other balances, so they would be stored a second time.
    On every day of the statement that the account already stores, the stored rows and the
    statement's rows of that day must agree: one set contains the other (a partial day before the
    full day, or the full day before a partial one). Anything else is refused, whole."""
    mine: dict[Any, set[tuple[Any, ...]]] = {}
    for t, n in zip(txns, ordinals, strict=True):
        mine.setdefault(t.posted_at.date(), set()).add((t.posted_at, t.debit, t.credit, t.balance, n))
    stored_rows = await conn.fetch(
        "SELECT posted_at, debit, credit, balance, dup_ordinal FROM bank_transactions "
        "WHERE bank_account_id = $1 AND posted_at IS NOT NULL AND posted_at::date = ANY($2::date[])",
        account, list(mine),
    )
    stored: dict[Any, set[tuple[Any, ...]]] = {}
    for r in stored_rows:
        stored.setdefault(r["posted_at"].date(), set()).add(
            (r["posted_at"], r["debit"], r["credit"], r["balance"], r["dup_ordinal"])
        )
    for day, rows in stored.items():
        if not (rows <= mine[day] or mine[day] <= rows):
            raise BankImportError(
                "this statement lists a day's transactions in a different order than the "
                "statement already stored; nothing was imported"
            )


async def import_statement(
    conn: Any,
    statement: ParsedStatement,
    *,
    uploaded_by: str,
    source_filename: str | None,
) -> ImportResult:
    """Store `statement`, or refuse it with `BankImportError`; see the module docstring."""
    txns = statement.transactions
    account = statement.account_number
    if not txns:  # I2: also keeps min()/max() below from raising on an empty sequence
        raise BankImportError("statement has no transactions")
    partial = statement.is_bni_csv
    if any(t.posted_at is None or (t.balance is None) != partial or t.debit is None or t.credit is None for t in txns):
        raise BankImportError("statement rows lack an exact timestamp or exact amounts")
    mismatches = [] if partial else check_running_balance(txns)
    if mismatches:  # I2
        raise BankImportError(
            f"statement failed its running-balance check ({len(mismatches)} row(s) out of place)"
        )
    if not account:  # I2
        raise BankImportError("statement has no account number")

    ordinals = _ordinals(txns)

    stamps = [t.posted_at for t in txns if t.posted_at is not None]  # all of them, by the guard
    first_at, last_at = min(stamps), max(stamps)
    opening = None if partial else statement.opening_balance
    closing = None if partial else statement.closing_balance
    kept = statement.kept_columns
    filename = None if source_filename is None else source_filename[:_SOURCE_FILENAME_MAX]

    try:
        async with conn.transaction():
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended($1, $2))", account, _LOCK_NAMESPACE
            )
            if statement.balances_derived:
                await _refuse_reordered_days(conn, account, txns, ordinals)
            # Re-read after the lock, never trust a previous preview. A filtered export
            # need not contain every stored row and cannot seal a period against new rows.
            covered = await _bni_overlap(conn, statement)
            file_txns = txns
            if covered:
                txns = [t for i, t in enumerate(file_txns) if i not in covered]
                ordinals = [n for i, n in enumerate(ordinals) if i not in covered]
                if not txns:
                    segments, gaps = await _statement_history(conn, statement)
                    raise _NothingNew
            # I5 (a), part 1: what the account already stores inside the new statement's
            # SETTLED period (up to, not including, its last instant minus the jitter)
            settled_end = last_at - TIMESTAMP_JITTER
            stored_settled = await conn.fetchval(
                "SELECT count(*) FROM bank_transactions "
                "WHERE bank_account_id = $1 AND posted_at >= $2 AND posted_at < $3",
                account, first_at, settled_end,
            )
            statement_id = await conn.fetchval(
                """
                INSERT INTO bank_statements
                    (bank_code, source_format, parse_status, balance_check_ok, uploaded_by,
                     source_filename, period_start, period_end, opening_balance_idr,
                     closing_balance_idr, txn_count, account_number, account_name,
                     period_first_at, period_last_at, opening_balance, closing_balance,
                     order_decided_by)
                VALUES ($15, $16, 'parsed', $17, $1,
                        $2, $3, $4, $5,
                        $6, $7, $8, $9,
                        $10, $11, $12, $13,
                        $14)
                RETURNING id
                """,
                uploaded_by, filename, first_at.date(), last_at.date(),
                _round_idr(opening) if opening is not None else None,
                _round_idr(closing) if closing is not None else None, len(file_txns), account, statement.account_name,
                first_at, last_at, opening, closing,
                statement.order_decided_by, statement.bank_code, statement.source_format, None if partial else True,
            )
            inserted_rows = await conn.fetch(
                """
                INSERT INTO bank_transactions
                    (statement_id, txn_date, description, amount_idr, direction,
                     running_balance_idr, bank_account_id, raw_row, posted_at, debit, credit,
                     balance, kind, dup_ordinal)
                SELECT $1, t.txn_date, t.description, t.amount_idr, t.direction, t.rb, $2,
                       t.raw_row::jsonb, t.posted_at, t.debit, t.credit, t.balance, t.kind,
                       t.dup_ordinal
                FROM unnest($3::date[], $4::text[], $5::bigint[], $6::text[], $7::bigint[],
                            $8::text[], $9::timestamp[], $10::numeric[], $11::numeric[],
                            $12::numeric[], $13::text[], $14::int[])
                     AS t(txn_date, description, amount_idr, direction, rb, raw_row, posted_at,
                          debit, credit, balance, kind, dup_ordinal)
                ON CONFLICT (bank_account_id, posted_at, debit, credit, balance, dup_ordinal)
                    WHERE posted_at IS NOT NULL DO NOTHING
                RETURNING id, posted_at
                """,
                statement_id, account,
                [t.txn_date for t in txns],
                [t.description for t in txns],
                [t.amount_idr for t in txns],
                [t.direction for t in txns],
                [t.running_balance_idr for t in txns],
                [json.dumps({k: t.raw_row.get(k, "") for k in kept}) for t in txns],
                [t.posted_at for t in txns],
                [t.debit for t in txns],
                [t.credit for t in txns],
                [t.balance for t in txns],
                [t.kind for t in txns],
                ordinals,
            )
            inserted = len(inserted_rows)
            duplicate = len(file_txns) - inserted
            # I5 (a): a stored row of the new statement's settled period that is not among its rows
            rows_settled = sum(1 for t in file_txns if first_at <= t.posted_at < settled_end)  # type: ignore[operator]
            inserted_settled = sum(1 for r in inserted_rows if first_at <= r["posted_at"] < settled_end)
            missing = stored_settled - (rows_settled - inserted_settled)
            if not partial and missing > 0:
                raise BankImportError(
                    "statement disagrees with rows already stored "
                    f"({missing} stored row(s) in its settled period are not in it)"
                )
            # I5 (b): a row not yet stored inside the settled period of an already stored statement
            added = await conn.fetchval(
                """
                SELECT count(*) FROM unnest($1::timestamp[]) AS p(at)
                WHERE EXISTS (
                    SELECT 1 FROM bank_statements s
                    WHERE s.account_number = $2 AND s.id <> $3
                      AND NOT (s.bank_code = 'bni' AND s.source_format = 'csv')
                      AND p.at >= s.period_first_at AND p.at < s.period_last_at - $4::interval)
                """,
                [r["posted_at"] for r in inserted_rows], account, statement_id, TIMESTAMP_JITTER,
            )
            if added:
                raise BankImportError(
                    "statement disagrees with rows already stored "
                    f"({added} new row(s) fall inside the settled period of a stored statement)"
                )
            # I7: describes the history as it will be (also on the nothing-new path, where it
            # is simply the current count)
            segments, gaps = await _statement_history(conn, statement)
            if inserted == 0:  # I4
                raise _NothingNew
            await _finalize_statement(conn, statement_id, inserted, duplicate, segments)
    except _NothingNew:
        return ImportResult(None, 0, len(statement.transactions), segments, True, statement_company(account), gaps)
    return ImportResult(statement_id, inserted, duplicate, segments, False, statement_company(account), gaps)

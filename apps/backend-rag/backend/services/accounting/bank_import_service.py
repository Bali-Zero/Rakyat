"""Store a parsed bank statement (spec SPEC-bank-statement-import, guarantees I1 to I10).

`import_statement` stores the statement and any new movements atomically in
`bank_statements` and `bank_transactions` (migrations 238 and 363). A verified BNI PDF can also
supply missing balances for existing CSV rows without changing their source or links.
A complete transaction's identity is its account number, instant, debit, credit,
balance and its ordinal among identical rows of the statement. A unique index
enforces it and INSERT ... ON CONFLICT DO NOTHING RETURNING counts only newly
inserted rows. For partial BNIdirect CSVs, NULL balances
cannot use that index. Compare journals under the same per-account lock instead.

This module never logs and never puts content of the statement in a message: refusals
are fixed text and counts (I9).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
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
    balances_verified: int = 0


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
    # PDF padding varies. Compare at CSV width without truncating significant digits.
    return raw.lstrip("0").zfill(6) if raw and raw.isascii() and raw.isdigit() else ""


async def _bni_overlap(conn: Any, statement: ParsedStatement) -> dict[int, Any]:
    """Check BNI overlaps and return matches that the balance index cannot count.

    Two full PDFs must agree on both the printed journal and the balance identity.
    The last second can contain tied movements and lies outside the settled period.
    """
    if statement.bank_code != "bni":
        return {}
    rows = await conn.fetch(
        """
        SELECT t.id, t.posted_at, t.debit, t.credit, t.balance, t.dup_ordinal,
               s.bank_code = 'bni' AND s.source_format = 'csv' AS from_csv,
               t.raw_row->>'Journal No.' AS journal,
               t.raw_row->>'Branch' AS branch, t.raw_row->>'Value Date' AS value_date,
               t.description, s.uploaded_at, s.uploaded_by
        FROM bank_transactions t JOIN bank_statements s ON s.id = t.statement_id
        WHERE t.bank_account_id = $1 AND t.posted_at = ANY($2::timestamp[])
        """,
        statement.account_number,
        list({t.posted_at for t in statement.transactions}),
    )
    if not rows:
        return {}
    partial = statement.is_bni_csv
    ordinals = _ordinals(statement.transactions)
    complete = {}
    pdf_journals = set()
    by_journal: dict[tuple[Any, str], list[Any]] = {}
    movements = set()
    unidentified = set()
    for row in rows:
        journal = _journal(row["journal"])
        facts = (row["posted_at"], row["debit"], row["credit"])
        movements.add(facts)
        if not journal:
            unidentified.add(facts)
        if not partial and row["balance"] is not None:
            complete[(*facts, row["balance"], row["dup_ordinal"])] = row
            if not row["from_csv"]:
                if journal:
                    pdf_journals.add((row["posted_at"], journal))
                continue
        if journal:
            by_journal.setdefault((row["posted_at"], journal), []).append(row)
    covered: dict[int, Any] = {}
    used = set()
    for i, txn in enumerate(statement.transactions):
        journal = _journal(txn.raw_row.get("Journal No."))
        facts = (txn.posted_at, txn.debit, txn.credit)
        exact = complete.get((*facts, txn.balance, ordinals[i]))
        # A split debit/reversal/debit can reuse a balance and ordinal for a
        # different journal. A reordered tie can move a journal to a new balance.
        # Exact PDF replays still work when a transfer and its fee share a journal.
        if exact and _journal(exact["journal"]) != journal:
            raise BankImportError(_BNI_CONFLICT)
        if not exact and (
            (txn.posted_at, journal) in pdf_journals
            or facts in unidentified
            or (not journal and facts in movements)
        ):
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
        if partial and row["from_csv"] and (
            row["branch"] != txn.raw_row["Branch"]
            or row["value_date"] != txn.raw_row["Value Date"]
            or row["description"] != txn.description
        ):
            raise BankImportError(_BNI_CONFLICT)
        used.add(row["id"])
        if not partial:
            if row["balance"] is not None:
                if exact is None or exact["id"] != row["id"]:
                    raise BankImportError(_BNI_CONFLICT)
                continue  # Previously verified. The normal identity query counts it.
            if not row["from_csv"] or exact:
                raise BankImportError(_BNI_CONFLICT)
        covered[i] = row
    return covered


async def _verify_bni_balances(
    conn: Any, statement: ParsedStatement, covered: dict[int, Any], ordinals: list[int]
) -> int:
    """Add only the missing evidence from a checked PDF under the account lock."""
    if not covered or statement.is_bni_csv:
        return 0
    if statement.bank_code != "bni" or statement.source_format != "pdf":
        raise BankImportError(_BNI_CONFLICT)
    txns = statement.transactions
    updated = await conn.fetchval(
        """
        WITH verified AS (
            UPDATE bank_transactions t
            SET balance = f.balance, running_balance_idr = f.rounded, dup_ordinal = f.ordinal
            FROM unnest($1::bigint[], $2::numeric[], $3::bigint[], $4::int[])
                 AS f(id, balance, rounded, ordinal)
            WHERE t.id = f.id AND t.bank_account_id = $5 AND t.balance IS NULL
              AND t.running_balance_idr IS NULL
            RETURNING t.id
        )
        SELECT count(*) FROM verified
        """,
        [row["id"] for row in covered.values()],
        [txns[i].balance for i in covered],
        [txns[i].running_balance_idr for i in covered],
        [ordinals[i] for i in covered],
        statement.account_number,
    )
    if updated != len(covered):
        raise BankImportError(_BNI_CONFLICT)
    return updated


async def _stored_settled(conn: Any, account: str, start: datetime, end: datetime) -> int:
    return await conn.fetchval(
        "SELECT count(*) FROM bank_transactions "
        "WHERE bank_account_id = $1 AND posted_at >= $2 AND posted_at < $3",
        account, start, end,
    )


def _refuse_missing(missing: int) -> None:
    if missing > 0:
        raise BankImportError(
            "statement disagrees with rows already stored "
            f"({missing} stored row(s) in its settled period are not in it)"
        )


async def _refuse_added(
    conn: Any, account: str, stamps: list[datetime], statement_id: int | None = None
) -> None:
    """I5 (b). Only full statements seal a period. Exclude the current insert, if any."""
    if not stamps:
        return
    added = await conn.fetchval(
        """
        SELECT count(*) FROM unnest($1::timestamp[]) AS p(at)
        WHERE EXISTS (
            SELECT 1 FROM bank_statements s
            WHERE s.account_number = $2 AND s.id IS DISTINCT FROM $3
              AND (s.bank_code = 'bni' AND s.source_format = 'csv') IS NOT TRUE
              AND p.at >= s.period_first_at AND p.at < s.period_last_at - $4::interval)
        """,
        stamps, account, statement_id, TIMESTAMP_JITTER,
    )
    if added:
        raise BankImportError(
            "statement disagrees with rows already stored "
            f"({added} new row(s) fall inside the settled period of a stored statement)"
        )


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
    full_bni = statement.bank_code == "bni" and statement.source_format == "pdf"
    stamps = {i: t.posted_at for i, t in enumerate(txns) if t.posted_at is not None}
    ordinals = _ordinals(txns)
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        if statement.balances_derived:
            await _refuse_reordered_days(conn, account, txns, ordinals)
        covered = await _bni_overlap(conn, statement)
        # I5 needs the exact file positions. A timestamp may have both saved and new rows.
        latest = await conn.fetchrow(
            """
            WITH matched AS (
                SELECT f.pos - 1 AS idx, t.statement_id
                FROM unnest($2::timestamp[], $3::numeric[], $4::numeric[], $5::numeric[], $6::int[])
                     WITH ORDINALITY AS f(posted_at, debit, credit, balance, dup_ordinal, pos)
                JOIN bank_transactions t USING (posted_at, debit, credit, balance, dup_ordinal)
                WHERE t.bank_account_id = $1
            )
            SELECT s.uploaded_at, s.uploaded_by, ARRAY(SELECT idx FROM matched) AS indices
            FROM bank_statements s WHERE s.id IN (SELECT statement_id FROM matched)
            ORDER BY s.uploaded_at DESC, s.id DESC LIMIT 1
            """,
            account, [t.posted_at for t in txns], [t.debit for t in txns],
            [t.credit for t in txns], [t.balance for t in txns], ordinals,
        )
        matched = set(covered)
        if latest:
            matched.update(latest["indices"])
        if stamps and not statement.is_bni_csv:
            cutoff = max(stamps.values()) - TIMESTAMP_JITTER
            stored = await _stored_settled(conn, account, min(stamps.values()), cutoff)
            settled = sum(at < cutoff for i, at in stamps.items() if i in matched)
            _refuse_missing(stored - settled)
        await _refuse_added(conn, account, [at for i, at in stamps.items() if i not in matched])
        if covered:
            last = max(covered.values(), key=lambda r: r["uploaded_at"])
            if not latest or last["uploaded_at"] > latest["uploaded_at"]:
                latest = last
        segments, gaps = await _statement_history(conn, statement)
    return {
        "company": statement_company(account),
        **({"balances_to_verify": len(covered)} if full_bni and covered else {}),
        "stored": {
            "rows": len(matched),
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
            verified = await _verify_bni_balances(conn, statement, covered, ordinals)
            file_txns = txns
            if covered:
                txns = [t for i, t in enumerate(file_txns) if i not in covered]
                ordinals = [n for i, n in enumerate(ordinals) if i not in covered]
                if partial and not txns:
                    segments, gaps = await _statement_history(conn, statement)
                    raise _NothingNew
            # I5 (a), part 1: what the account already stores inside the new statement's
            # SETTLED period (up to, not including, its last instant minus the jitter)
            settled_end = last_at - TIMESTAMP_JITTER
            stored_settled = await _stored_settled(conn, account, first_at, settled_end)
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
            if not partial:
                _refuse_missing(stored_settled - (rows_settled - inserted_settled))
            await _refuse_added(conn, account, [r["posted_at"] for r in inserted_rows], statement_id)
            # I7: describes the history as it will be (also on the nothing-new path, where it
            # is simply the current count)
            segments, gaps = await _statement_history(conn, statement)
            if inserted == 0 and not verified:  # I4: no new movement or balance evidence
                raise _NothingNew
            await _finalize_statement(conn, statement_id, inserted, duplicate, segments)
    except _NothingNew:
        return ImportResult(None, 0, len(statement.transactions), segments, True, statement_company(account), gaps)
    return ImportResult(
        statement_id, inserted, duplicate, segments, False, statement_company(account), gaps, verified
    )

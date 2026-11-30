"use client";

import React, { useEffect, useState } from "react";
import { Money } from "@balizero/core";

import {
  editorialErrorMessage,
  listEditorialHistorical,
  type EditorialHistoricalPage,
  type EditorialHistoricalRow,
} from "@/lib/api/hr/editorial";
import {
  DECISION_LABEL,
  editorialDate,
  editorialMonthLabel,
  KIND_LABEL,
} from "@/lib/hr/editorial-format";
import {
  BTN_SECONDARY,
  CARD,
  FIELD,
  ProofLink,
} from "../../editorial/_components/entry-ui";

export const ARCHIVE_PAGE_SIZE = 50;
const SEARCH_DELAY_MS = 300;

function ArchivePill({ row }: { row: EditorialHistoricalRow }) {
  const tone = row.needs_reconciliation
    ? "var(--state-warning)"
    : "var(--bz-text-2)";
  return (
    <span
      className="inline-block whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold"
      style={{ borderColor: tone, color: tone }}
    >
      {row.needs_reconciliation
        ? "Unconfirmed · Reconcile"
        : `Historical · ${row.decision ? DECISION_LABEL[row.decision] : "No decision"}`}
    </span>
  );
}

export function EditorialArchive() {
  const [month, setMonth] = useState("");
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const [page, setPage] = useState<EditorialHistoricalPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [months, setMonths] = useState<string[]>([]);

  useEffect(() => {
    const next = search.trim();
    if (next === q) return;
    const timer = setTimeout(() => {
      setQ(next);
      setOffset(0);
    }, SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [search, q]);

  useEffect(() => {
    // An answer for filters that are no longer selected is dropped.
    let current = true;
    setLoading(true);
    listEditorialHistorical({
      month: month || undefined,
      q: q || undefined,
      limit: ARCHIVE_PAGE_SIZE,
      offset,
    })
      .then((data) => {
        if (!current) return;
        setPage(data);
        // A filtered answer may list fewer months; keep every one seen.
        setMonths((seen) =>
          [...new Set([...seen, ...data.months])].sort().reverse(),
        );
        setError(null);
        setLoading(false);
      })
      .catch((err) => {
        if (!current) return;
        setPage(null);
        setError(editorialErrorMessage(err));
        setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [month, q, offset, attempt]);

  const th = "px-3 py-2 text-left text-xs font-medium uppercase";

  return (
    <section
      aria-label="Historical archive"
      className="space-y-3 rounded-2xl border p-4"
      style={CARD}
    >
      <h2 className="text-lg font-semibold text-[var(--bz-text-1)]">
        Historical Archive
      </h2>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="rounded-lg border border-[var(--bz-border)] px-3 py-1.5 text-sm text-[var(--bz-text-1)]">
          Read-only · No payroll payout generated
        </p>
        <div className="flex flex-wrap gap-2">
          <select
            aria-label="Archive month"
            value={month}
            onChange={(e) => {
              setMonth(e.target.value);
              setOffset(0);
            }}
            className="rounded-xl border px-3 py-2 text-sm"
            style={FIELD}
          >
            <option value="">All months</option>
            {months.map((m) => (
              <option key={m} value={m}>
                {editorialMonthLabel(m)}
              </option>
            ))}
          </select>
          <input
            type="search"
            aria-label="Search the archive"
            placeholder="Search…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="rounded-xl border px-3 py-2 text-sm"
            style={FIELD}
          />
        </div>
      </div>

      {error ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 text-sm text-[var(--bz-text-1)]"
        >
          <span>The archive could not be loaded. {error}</span>
          <button
            type="button"
            className={BTN_SECONDARY}
            onClick={() => setAttempt((n) => n + 1)}
          >
            Retry
          </button>
        </div>
      ) : !page ? (
        <p className="text-sm text-[var(--bz-text-2)]">Loading archive…</p>
      ) : page.items.length === 0 ? (
        <p className="text-sm text-[var(--bz-text-2)]">
          No archive rows for this selection.
        </p>
      ) : (
        <>
          <div className="overflow-x-auto" aria-busy={loading}>
            <table className="w-full text-sm text-[var(--bz-text-1)]">
              <thead className="text-[var(--bz-text-2)]">
                <tr>
                  <th className={th}>Date</th>
                  <th className={th}>Sheet</th>
                  <th className={th}>Type</th>
                  <th className={th}>Title</th>
                  <th className={th}>Proof</th>
                  <th className={th}>Status</th>
                  <th className={`${th} !text-right`}>Source IDR</th>
                </tr>
              </thead>
              <tbody>
                {page.items.map((row) => (
                  <tr
                    key={row.id}
                    className="border-t border-[var(--bz-border)]"
                  >
                    <td className="whitespace-nowrap px-3 py-2">
                      {row.published_on ? editorialDate(row.published_on) : "—"}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2">
                      {row.source_sheet}
                    </td>
                    <td className="px-3 py-2">{KIND_LABEL[row.kind]}</td>
                    <td className="min-w-[16rem] break-words px-3 py-2">
                      {row.title}
                    </td>
                    <td className="px-3 py-2">
                      {row.proof_url ? <ProofLink href={row.proof_url} /> : "—"}
                    </td>
                    <td className="px-3 py-2">
                      <ArchivePill row={row} />
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-right">
                      {row.source_idr != null ? (
                        <Money value={row.source_idr} />
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-[var(--bz-text-2)]">
            <span>
              {offset + 1}–{offset + page.items.length} of {page.total}
            </span>
            <span className="flex gap-2">
              <button
                type="button"
                className={BTN_SECONDARY}
                disabled={loading || offset === 0}
                onClick={() =>
                  setOffset(Math.max(0, offset - ARCHIVE_PAGE_SIZE))
                }
              >
                Previous
              </button>
              <button
                type="button"
                className={BTN_SECONDARY}
                disabled={loading || offset + page.items.length >= page.total}
                onClick={() => setOffset(offset + ARCHIVE_PAGE_SIZE)}
              >
                Next
              </button>
            </span>
          </div>
        </>
      )}
    </section>
  );
}

"use client";

import { useMemo, useState } from "react";
import Link from "next/link";

export interface KbliCrosswalkRow {
  code2025: string;
  codes2020: string[];
  titleEn: string;
  titleId: string;
  pmaStatus: string;
  baliPosture: string;
}

const QUICK_FILTERS = [
  { label: "Top 40 Investor Codes", query: "" },
  { label: "55193 → 55203 (Villa)", query: "55193" },
  { label: "70204 → 70202 (Consulting)", query: "70204" },
  { label: "62019 → 62199 (Software)", query: "62019" },
  { label: "Hospitality & F&B", query: "55" },
] as const;

export function KbliCrosswalkFinder({
  featuredRows,
  allRows,
}: {
  featuredRows: KbliCrosswalkRow[];
  allRows: KbliCrosswalkRow[];
}) {
  const [query, setQuery] = useState("");
  const [showAll, setShowAll] = useState(false);

  const visibleRows = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return showAll ? allRows.slice(0, 200) : featuredRows;
    return allRows
      .filter(
        (r) =>
          r.code2025.includes(q) ||
          r.codes2020.some((old) => old.includes(q)) ||
          r.titleEn.toLowerCase().includes(q) ||
          r.titleId.toLowerCase().includes(q),
      )
      .slice(0, 150);
  }, [query, showAll, featuredRows, allRows]);

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <label htmlFor="kbli-crosswalk-search" className="sr-only">
          Search by KBLI 2020 code, KBLI 2025 code, or business activity
        </label>
        <input
          id="kbli-crosswalk-search"
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search old KBLI 2020 (e.g. 55193, 70204, 62019) or activity..."
          className="w-full rounded-xl border border-[var(--border)] bg-transparent px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[var(--kbli-accent,#d01033)]"
        />
        {!query && (
          <button
            type="button"
            onClick={() => setShowAll((v) => !v)}
            className="shrink-0 rounded-xl border border-[var(--border)] px-4 py-2.5 text-xs font-semibold hover:bg-white/[0.04]"
          >
            {showAll ? "Show Top 40" : `Browse More (${allRows.length} changed)`}
          </button>
        )}
      </div>

      <div className="flex flex-wrap gap-2">
        {QUICK_FILTERS.map((f) => (
          <button
            key={f.label}
            type="button"
            onClick={() => {
              setQuery(f.query);
              setShowAll(false);
            }}
            className="rounded-full border border-[var(--border)] px-3 py-1 text-xs font-medium hover:border-[var(--kbli-accent,#d01033)]"
          >
            {f.label}
          </button>
        ))}
      </div>

      <p className="text-xs text-[var(--foreground-muted,var(--text-secondary))]">
        Showing {visibleRows.length} of {allRows.length} KBLI 2025 codes whose BPS 2020 ancestor code differs from the 2025 code.
      </p>

      <div className="overflow-x-auto rounded-xl border border-[var(--border)]">
        <table className="w-full text-left text-sm border-collapse">
          <thead>
            <tr className="border-b border-[var(--border)] text-xs uppercase tracking-wider">
              <th scope="col" className="px-4 py-3 font-semibold">KBLI 2020 (Old)</th>
              <th scope="col" className="px-4 py-3 font-semibold">KBLI 2025 (New)</th>
              <th scope="col" className="px-4 py-3 font-semibold">Business Activity (EN / ID)</th>
              <th scope="col" className="px-4 py-3 font-semibold">PMA Basis</th>
              <th scope="col" className="px-4 py-3 font-semibold">Bali Posture</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border)]">
            {visibleRows.map((r) => (
              <tr key={r.code2025}>
                <th scope="row" className="px-4 py-3 font-mono text-xs font-semibold whitespace-nowrap">
                  {r.codes2020.join(", ")}
                </th>
                <td className="px-4 py-3 font-mono font-bold whitespace-nowrap">
                  <Link href={`/kbli/${r.code2025}`} className="underline underline-offset-4">
                    {r.code2025}
                  </Link>
                </td>
                <td className="px-4 py-3">
                  <Link href={`/kbli/${r.code2025}`} className="font-semibold hover:underline">
                    {r.titleEn}
                  </Link>
                  <div className="text-xs text-[var(--foreground-muted,var(--text-secondary))]">{r.titleId}</div>
                </td>
                <td className="px-4 py-3 text-xs whitespace-nowrap">{r.pmaStatus}</td>
                <td className="px-4 py-3 text-xs">{r.baliPosture}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

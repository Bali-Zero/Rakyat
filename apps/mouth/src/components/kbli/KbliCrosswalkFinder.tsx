"use client";

import { useMemo, useState } from "react";
import Link from "next/link";

export interface KbliCrosswalkRow {
  code2025: string;
  codes2020: string[];
  isChanged: boolean;
  titleEn: string;
  titleId: string;
  pmaStatus: string;
  baliPosture: string;
}

export type CrosswalkSectorFilter = "all" | "hospitality_fb";

export interface CrosswalkFilterResult {
  rows: KbliCrosswalkRow[];
  totalMatches: number;
}

const SEARCH_DISPLAY_LIMIT = 150;
const BROWSE_DISPLAY_LIMIT = 200;

function isHospitalityOrFb(row: KbliCrosswalkRow): boolean {
  const isDiv55or56 = (code: string) => code.startsWith("55") || code.startsWith("56");
  return isDiv55or56(row.code2025) || row.codes2020.some(isDiv55or56);
}

export function filterCrosswalkRows(
  allRows: KbliCrosswalkRow[],
  featuredRows: KbliCrosswalkRow[],
  query: string,
  sectorFilter: CrosswalkSectorFilter,
  showAllChanged: boolean,
): CrosswalkFilterResult {
  const q = query.trim().toLowerCase();
  if (q) {
    const matched = allRows.filter(
      (r) =>
        r.code2025.includes(q) ||
        r.codes2020.some((old) => old.includes(q)) ||
        r.titleEn.toLowerCase().includes(q) ||
        r.titleId.toLowerCase().includes(q),
    );
    return {
      rows: matched.slice(0, SEARCH_DISPLAY_LIMIT),
      totalMatches: matched.length,
    };
  }
  if (sectorFilter === "hospitality_fb") {
    const matched = allRows.filter((r) => r.isChanged && isHospitalityOrFb(r));
    return {
      rows: matched.slice(0, SEARCH_DISPLAY_LIMIT),
      totalMatches: matched.length,
    };
  }
  if (showAllChanged) {
    const matched = allRows.filter((r) => r.isChanged);
    return {
      rows: matched.slice(0, BROWSE_DISPLAY_LIMIT),
      totalMatches: matched.length,
    };
  }
  return { rows: featuredRows, totalMatches: featuredRows.length };
}

export function KbliCrosswalkFinder({
  featuredRows,
  allRows,
  changedCount,
}: {
  featuredRows: KbliCrosswalkRow[];
  allRows: KbliCrosswalkRow[];
  changedCount: number;
}) {
  const [query, setQuery] = useState("");
  const [sectorFilter, setSectorFilter] = useState<CrosswalkSectorFilter>("all");
  const [showAllChanged, setShowAllChanged] = useState(false);

  const { rows: visibleRows, totalMatches } = useMemo(
    () => filterCrosswalkRows(allRows, featuredRows, query, sectorFilter, showAllChanged),
    [allRows, featuredRows, query, sectorFilter, showAllChanged],
  );

  const quickButtons: Array<{ label: string; onClick: () => void; active: boolean }> = [
    { label: `Key Investor Codes (${featuredRows.length})`, onClick: () => { setQuery(""); setSectorFilter("all"); setShowAllChanged(false); }, active: !query && sectorFilter === "all" && !showAllChanged },
    { label: "55193 → 55203 (Villa)", onClick: () => { setQuery("55193"); setSectorFilter("all"); setShowAllChanged(false); }, active: query === "55193" },
    { label: "70204 → 70202 (Consulting)", onClick: () => { setQuery("70204"); setSectorFilter("all"); setShowAllChanged(false); }, active: query === "70204" },
    { label: "62019 → 62199 (Software)", onClick: () => { setQuery("62019"); setSectorFilter("all"); setShowAllChanged(false); }, active: query === "62019" },
    { label: "Hospitality & F&B (Div. 55–56)", onClick: () => { setQuery(""); setSectorFilter("hospitality_fb"); setShowAllChanged(false); }, active: sectorFilter === "hospitality_fb" && !query },
  ];

  const statusText = query.trim()
    ? totalMatches > visibleRows.length
      ? `Showing first ${visibleRows.length} of ${totalMatches.toLocaleString("en-US")} matches across all ${allRows.length.toLocaleString("en-US")} KBLI 2025 codes (refine your search to narrow results).`
      : `Showing ${visibleRows.length} match${visibleRows.length === 1 ? "" : "es"} across all ${allRows.length.toLocaleString("en-US")} KBLI 2025 codes (changed and unchanged).`
    : `Showing ${visibleRows.length} of ${changedCount.toLocaleString("en-US")} changed KBLI 2025 codes (${allRows.length.toLocaleString("en-US")} total searchable above).`;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <label htmlFor="kbli-crosswalk-search" className="sr-only">
          Search any KBLI 2020 code, KBLI 2025 code, or business activity
        </label>
        <input
          id="kbli-crosswalk-search"
          type="search"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setSectorFilter("all");
          }}
          placeholder="Search any KBLI 2020/2025 code (e.g. 55193, 70201, 10216, 56101) or activity..."
          className="w-full rounded-xl border border-[var(--border)] bg-transparent px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-[var(--kbli-accent,#d01033)]"
        />
        {!query && sectorFilter === "all" && (
          <button
            type="button"
            onClick={() => setShowAllChanged((v) => !v)}
            className="shrink-0 rounded-xl border border-[var(--border)] px-4 py-2.5 text-xs font-semibold hover:bg-white/[0.04]"
          >
            {showAllChanged ? `Show Key ${featuredRows.length}` : `Browse Changed (${changedCount})`}
          </button>
        )}
      </div>

      <div className="flex flex-wrap gap-2">
        {quickButtons.map((b) => (
          <button
            key={b.label}
            type="button"
            onClick={b.onClick}
            aria-pressed={b.active}
            className={`rounded-full border px-3 py-1 text-xs font-medium ${b.active ? "border-[var(--kbli-accent,#d01033)] font-semibold" : "border-[var(--border)] hover:border-[var(--kbli-accent,#d01033)]"}`}
          >
            {b.label}
          </button>
        ))}
      </div>

      <p className="text-xs text-[var(--foreground-muted,var(--text-secondary))]">{statusText}</p>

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
            {visibleRows.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-4 py-8 text-center text-sm text-[var(--foreground-muted,var(--text-secondary))]">
                  No KBLI 2020 or KBLI 2025 codes matched &ldquo;{query.trim()}&rdquo;. Try a 5-digit code (e.g. 55193, 56101, 70201) or an English/Indonesian keyword.
                </td>
              </tr>
            ) : (
              visibleRows.map((r) => (
                <tr key={r.code2025}>
                  <th scope="row" className="px-4 py-3 font-mono text-xs font-semibold whitespace-nowrap">
                    {r.codes2020.length > 0 ? r.codes2020.join(", ") : r.code2025}
                    {!r.isChanged && (
                      <span className="ml-2 rounded border border-[var(--border)] px-1.5 py-0.5 text-[10px] font-normal">
                        Unchanged
                      </span>
                    )}
                  </th>
                  <td className="px-4 py-3 font-mono font-bold whitespace-nowrap">
                    <Link href={`/kbli/${r.code2025}`} className="underline underline-offset-4">{r.code2025}</Link>
                  </td>
                  <td className="px-4 py-3">
                    <Link href={`/kbli/${r.code2025}`} className="font-semibold hover:underline">{r.titleEn}</Link>
                    <div className="text-xs text-[var(--foreground-muted,var(--text-secondary))]">{r.titleId}</div>
                  </td>
                  <td className="px-4 py-3 text-xs whitespace-nowrap">{r.pmaStatus}</td>
                  <td className="px-4 py-3 text-xs">{r.baliPosture}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

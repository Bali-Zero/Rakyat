"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import type {
  BaliPostureTone,
  ForeignOwnershipFinderRow,
  PmaDisplayStatus,
} from "@/lib/kbli-foreign-index";

type PmaFilterValue = "ALL" | PmaDisplayStatus | "ZERO_CAP";

const PMA_BADGE_STYLE: Record<PmaDisplayStatus, string> = {
  TERBUKA: "border-[var(--kbli-pma-open)] text-[var(--kbli-pma-open)]",
  TERBATAS:
    "border-[var(--kbli-pma-restricted)] text-[var(--kbli-pma-restricted)]",
  TERTUTUP: "border-[var(--kbli-pma-closed)] text-[var(--kbli-pma-closed)]",
  NOT_VERIFIED: "border-[var(--kbli-border)] text-[var(--kbli-text-muted)]",
};

const BALI_TONE_STYLE: Record<BaliPostureTone, string> = {
  closed: "text-[var(--kbli-pma-closed)]",
  caution: "text-[var(--kbli-pma-restricted)]",
  open: "text-[var(--kbli-pma-open)]",
  unverified: "text-[var(--kbli-text-muted)]",
};

const PMA_FILTERS: readonly { value: PmaFilterValue; label: string }[] = [
  { value: "ALL", label: "All PMA" },
  { value: "TERBUKA", label: "TERBUKA (Open)" },
  { value: "TERBATAS", label: "TERBATAS (Restricted)" },
  { value: "TERTUTUP", label: "TERTUTUP (National Closed)" },
  { value: "ZERO_CAP", label: "0% Foreign Cap (All Closed to PMA)" },
  { value: "NOT_VERIFIED", label: "NOT_VERIFIED" },
];

const BALI_FILTERS: readonly { value: "ALL" | BaliPostureTone; label: string }[] = [
  { value: "ALL", label: "All Bali Posture" },
  { value: "closed", label: "Closed in Bali / 0% Cap" },
  { value: "caution", label: "Caution / Verify OSS & Scope" },
  { value: "open", label: "Open Posture (Verify Zoning)" },
  { value: "unverified", label: "Unverified (National Gap)" },
];

const RISK_FILTERS: readonly { value: string; label: string }[] = [
  { value: "ALL", label: "All Risk Tiers" },
  { value: "Rendah", label: "Rendah (Low)" },
  { value: "Menengah Rendah", label: "Menengah Rendah" },
  { value: "Menengah Tinggi", label: "Menengah Tinggi" },
  { value: "Tinggi", label: "Tinggi (High)" },
];

const PAGE_STEP = 50;

export interface ForeignOwnershipFinderProps {
  featuredEntries: readonly ForeignOwnershipFinderRow[];
  allEntries: readonly ForeignOwnershipFinderRow[];
}

function formatAncestors(ancestors: readonly string[], rawQuery: string): string {
  if (ancestors.length === 0) return "—";
  const needle = rawQuery.trim().toLowerCase();
  const ordered = needle
    ? [
        ...ancestors.filter((c) => c.toLowerCase().includes(needle)),
        ...ancestors.filter((c) => !c.toLowerCase().includes(needle)),
      ]
    : ancestors;
  const shown = ordered.slice(0, 3).join(", ");
  return ordered.length > 3 ? `${shown} +${ordered.length - 3}` : shown;
}

export function ForeignOwnershipFinder({
  featuredEntries,
  allEntries,
}: ForeignOwnershipFinderProps) {
  const [query, setQuery] = useState("");
  const [pmaFilter, setPmaFilter] = useState<PmaFilterValue>("ALL");
  const [baliFilter, setBaliFilter] = useState<"ALL" | BaliPostureTone>("ALL");
  const [riskFilter, setRiskFilter] = useState<string>("ALL");
  const [scope, setScope] = useState<"featured" | "all">("featured");
  const [limit, setLimit] = useState(PAGE_STEP);

  const hasActiveFilter =
    query.trim().length > 0 ||
    pmaFilter !== "ALL" ||
    baliFilter !== "ALL" ||
    riskFilter !== "ALL";

  const activeScope: "featured" | "all" = hasActiveFilter ? "all" : scope;

  const filtered = useMemo(() => {
    const source = activeScope === "featured" ? featuredEntries : allEntries;
    const needle = query.trim().toLowerCase();

    return source.filter((entry) => {
      if (pmaFilter === "ZERO_CAP") {
        const isZeroCap =
          entry.pmaDisplayStatus === "TERTUTUP" ||
          entry.pmaMaxForeignDisplay.startsWith("0%");
        if (!isZeroCap) return false;
      } else if (pmaFilter !== "ALL" && entry.pmaDisplayStatus !== pmaFilter) {
        return false;
      }
      if (baliFilter !== "ALL" && entry.baliTone !== baliFilter) {
        return false;
      }
      if (riskFilter !== "ALL") {
        const tiers = entry.riskTiers.split("/").map((t) => t.trim());
        if (!tiers.includes(riskFilter)) return false;
      }
      if (needle) {
        const inCode = entry.code.includes(needle);
        const inAncestors = entry.kbli2020Ancestors.some((c) =>
          c.toLowerCase().includes(needle),
        );
        const inEn = entry.titleEn.toLowerCase().includes(needle);
        const inId = entry.titleId.toLowerCase().includes(needle);
        if (!inCode && !inAncestors && !inEn && !inId) return false;
      }
      return true;
    });
  }, [activeScope, allEntries, baliFilter, featuredEntries, pmaFilter, query, riskFilter]);

  const visibleRows = filtered.slice(0, limit);
  const remaining = Math.max(0, filtered.length - visibleRows.length);

  function resetAll() {
    setQuery("");
    setPmaFilter("ALL");
    setBaliFilter("ALL");
    setRiskFilter("ALL");
    setScope("featured");
    setLimit(PAGE_STEP);
  }

  return (
    <section aria-labelledby="index-table-heading" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2
            id="index-table-heading"
            className="text-2xl font-bold text-[var(--kbli-text-primary)]"
          >
            {activeScope === "featured"
              ? `Top ${featuredEntries.length} Foreign-Investor KBLI 2025 Codes`
              : `KBLI 2025 Foreign-Ownership & 2020→2025 Crosswalk Finder (${filtered.length.toLocaleString("en-US")} of ${allEntries.length.toLocaleString("en-US")})`}
          </h2>
          <p className="mt-1 text-xs text-[var(--kbli-text-muted)]">
            Search all {allEntries.length.toLocaleString("en-US")} KBLI 2025
            codes by 5-digit 2025 code, legacy BPS KBLI 2020 code (e.g.{" "}
            <span className="font-mono">55193</span> →{" "}
            <span className="font-mono">55203</span>), or English/Indonesian
            business activity. BPS 2020 crosswalk provenance is mechanical only
            and does not imply licensing inheritance.
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <button
            type="button"
            onClick={resetAll}
            aria-pressed={activeScope === "featured"}
            className={`rounded-lg border px-3 py-1.5 font-medium transition-colors ${
              activeScope === "featured"
                ? "border-[var(--kbli-accent)] bg-[var(--kbli-accent)]/10 text-[var(--kbli-accent)]"
                : "border-[var(--kbli-border)] text-[var(--kbli-text-muted)] hover:text-[var(--kbli-text-primary)]"
            }`}
          >
            Top {featuredEntries.length} Featured
          </button>
          <button
            type="button"
            onClick={() => {
              setScope("all");
              setLimit(PAGE_STEP);
            }}
            aria-pressed={activeScope === "all"}
            className={`rounded-lg border px-3 py-1.5 font-medium transition-colors ${
              activeScope === "all"
                ? "border-[var(--kbli-accent)] bg-[var(--kbli-accent)]/10 text-[var(--kbli-accent)]"
                : "border-[var(--kbli-border)] text-[var(--kbli-text-muted)] hover:text-[var(--kbli-text-primary)]"
            }`}
          >
            Browse All {allEntries.length.toLocaleString("en-US")} Codes
          </button>
        </div>
      </div>

      {/* Interactive Search & Filter Controls */}
      <div className="rounded-xl border border-[var(--kbli-border)] bg-[var(--kbli-bg-card)] p-4 space-y-3">
        <div className="grid gap-3 md:grid-cols-4">
          <div className="md:col-span-2">
            <label
              htmlFor="kbli-finder-search"
              className="block text-xs font-medium text-[var(--kbli-text-muted)] mb-1"
            >
              Search KBLI 2025, Legacy KBLI 2020 Code, or Activity
            </label>
            <input
              id="kbli-finder-search"
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setLimit(PAGE_STEP);
              }}
              placeholder="e.g. 55193, 55203, villa, restaurant, consulting..."
              className="w-full rounded-lg border border-[var(--kbli-border)] bg-[var(--kbli-bg-secondary)] px-3 py-2 text-sm text-[var(--kbli-text-primary)] placeholder:text-[var(--kbli-text-muted)]"
            />
          </div>

          <div>
            <label
              htmlFor="kbli-finder-pma"
              className="block text-xs font-medium text-[var(--kbli-text-muted)] mb-1"
            >
              National PMA Status
            </label>
            <select
              id="kbli-finder-pma"
              value={pmaFilter}
              onChange={(e) => {
                setPmaFilter(e.target.value as PmaFilterValue);
                setLimit(PAGE_STEP);
              }}
              className="w-full rounded-lg border border-[var(--kbli-border)] bg-[var(--kbli-bg-secondary)] px-3 py-2 text-sm text-[var(--kbli-text-primary)]"
            >
              {PMA_FILTERS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="kbli-finder-bali"
              className="block text-xs font-medium text-[var(--kbli-text-muted)] mb-1"
            >
              Conservative Bali Posture
            </label>
            <select
              id="kbli-finder-bali"
              value={baliFilter}
              onChange={(e) => {
                setBaliFilter(e.target.value as "ALL" | BaliPostureTone);
                setLimit(PAGE_STEP);
              }}
              className="w-full rounded-lg border border-[var(--kbli-border)] bg-[var(--kbli-bg-secondary)] px-3 py-2 text-sm text-[var(--kbli-text-primary)]"
            >
              {BALI_FILTERS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-[var(--kbli-text-muted)]">
              PP 28/2025 Risk:
            </span>
            {RISK_FILTERS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => {
                  setRiskFilter(opt.value);
                  setLimit(PAGE_STEP);
                }}
                aria-pressed={riskFilter === opt.value}
                className={`rounded-full border px-2.5 py-1 text-xs transition-colors ${
                  riskFilter === opt.value
                    ? "border-[var(--kbli-accent)] bg-[var(--kbli-accent)]/10 text-[var(--kbli-accent)] font-medium"
                    : "border-[var(--kbli-border)] text-[var(--kbli-text-muted)] hover:text-[var(--kbli-text-primary)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-3">
            <p
              aria-live="polite"
              className="text-xs text-[var(--kbli-text-muted)]"
            >
              Showing {visibleRows.length.toLocaleString("en-US")} of{" "}
              {filtered.length.toLocaleString("en-US")}{" "}
              {activeScope === "featured" ? "featured" : "matching"} KBLI 2025
              codes
            </p>
            {hasActiveFilter && (
              <button
                type="button"
                onClick={resetAll}
                className="text-xs font-medium text-[var(--kbli-accent)] underline underline-offset-2"
              >
                Reset filters
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Results Table */}
      <div className="overflow-x-auto rounded-xl border border-[var(--kbli-border)] bg-[var(--kbli-bg-card)]">
        <table className="w-full border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-[var(--kbli-border)] bg-[var(--kbli-bg-secondary)] text-xs uppercase tracking-wide text-[var(--kbli-text-muted)]">
              <th scope="col" className="px-4 py-3">
                KBLI 2025
              </th>
              <th scope="col" className="px-4 py-3">
                BPS 2020
              </th>
              <th scope="col" className="px-4 py-3">
                Business Activity
              </th>
              <th scope="col" className="px-4 py-3">
                PMA Status
              </th>
              <th scope="col" className="px-4 py-3">
                Max Foreign
              </th>
              <th scope="col" className="px-4 py-3">
                PP 28/2025 Risk Tiers
              </th>
              <th scope="col" className="px-4 py-3">
                Bali Conservative Posture
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--kbli-border)]">
            {visibleRows.length === 0 ? (
              <tr>
                <td
                  colSpan={7}
                  className="px-4 py-8 text-center text-sm text-[var(--kbli-text-muted)]"
                >
                  No KBLI 2025 codes match your filter. Try clearing a filter or
                  searching a 5-digit code.
                </td>
              </tr>
            ) : (
              visibleRows.map((entry) => (
                <tr
                  key={entry.code}
                  className="hover:bg-[var(--kbli-bg-secondary)]/60"
                >
                  <td className="px-4 py-3 font-mono font-semibold whitespace-nowrap">
                    <Link
                      href={`/kbli/${entry.code}`}
                      className="text-[var(--kbli-accent)] underline underline-offset-2"
                    >
                      {entry.code}
                    </Link>
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-[var(--kbli-text-muted)] whitespace-nowrap">
                    {formatAncestors(entry.kbli2020Ancestors, query)}
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-medium text-[var(--kbli-text-primary)]">
                      {entry.titleEn}
                    </div>
                    <div className="text-xs text-[var(--kbli-text-muted)]">
                      {entry.titleId}
                    </div>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span
                      className={`inline-block rounded-full border px-2.5 py-0.5 text-xs font-medium ${PMA_BADGE_STYLE[entry.pmaDisplayStatus]}`}
                    >
                      {entry.pmaDisplayStatus}
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap font-medium text-[var(--kbli-text-primary)]">
                    {entry.pmaMaxForeignDisplay}
                  </td>
                  <td className="px-4 py-3 text-[var(--kbli-text-primary)]">
                    {entry.riskTiers}
                  </td>
                  <td
                    className={`px-4 py-3 text-xs font-medium ${BALI_TONE_STYLE[entry.baliTone]}`}
                  >
                    {entry.baliPosture}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {remaining > 0 && (
        <div className="flex justify-center">
          <button
            type="button"
            onClick={() => setLimit((prev) => prev + PAGE_STEP)}
            className="rounded-lg border border-[var(--kbli-border)] bg-[var(--kbli-bg-card)] px-4 py-2 text-sm font-medium text-[var(--kbli-text-primary)] hover:border-[var(--kbli-accent)]"
          >
            Show {Math.min(PAGE_STEP, remaining)} more codes ({remaining} remaining)
          </button>
        </div>
      )}

      <div className="rounded-xl border border-[var(--kbli-border)] bg-[var(--kbli-bg-secondary)] p-4 flex flex-wrap items-center justify-between gap-3 text-sm">
        <p className="text-[var(--kbli-text-muted)]">
          Planning a PT PMA in Bali? Verify your 5-digit KBLI 2025 codes, Bali
          OSS restrictions, and plot zoning before signing any lease.
        </p>
        <Link
          href="/services/company"
          className="font-semibold text-[var(--kbli-accent)] underline underline-offset-4 whitespace-nowrap"
        >
          PT PMA &amp; KBLI Setup Desk →
        </Link>
      </div>
    </section>
  );
}

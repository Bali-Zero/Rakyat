"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Plus, Trash2 } from "lucide-react";
import { WhatsAppLeadButton } from "@/components/lead/WhatsAppLeadButton";
import {
  calculateIndonesiaTaxResidency,
  INDONESIA_PRESENCE_THRESHOLD_DAYS,
  type DomicileSignals,
  type StayPeriod,
} from "@/lib/seo/tax-residency-183";

const INITIAL_PERIODS: StayPeriod[] = [
  { id: "trip-1", start: "2026-01-10", end: "2026-04-09", label: "Stay 1" },
  { id: "trip-2", start: "2026-08-01", end: "2026-10-15", label: "Stay 2" },
];

const SIGNAL_OPTIONS = [
  ["holdsKitasOrKitap", "I hold an active KITAS or KITAP in Indonesia"],
  ["hasPermanentHomeOrLongLease", "I maintain a long-term residential lease or permanent home in Indonesia"],
  ["hasIndonesiaWorkOrFamilyTies", "My primary work, PT PMA directorship, or family base is in Indonesia"],
] as const;

export function TaxResidencyCalculator() {
  const [periods, setPeriods] = useState<StayPeriod[]>(INITIAL_PERIODS);
  const [signals, setSignals] = useState<DomicileSignals>({
    holdsKitasOrKitap: false,
    hasPermanentHomeOrLongLease: false,
    hasIndonesiaWorkOrFamilyTies: false,
  });

  const result = useMemo(() => calculateIndonesiaTaxResidency(periods, signals), [periods, signals]);
  const addPeriod = () => setPeriods((prev) => [...prev, { id: `trip-${Date.now()}`, start: "", end: "", label: `Stay ${prev.length + 1}` }]);
  const updatePeriod = (id: string, field: "start" | "end", value: string) => setPeriods((prev) => prev.map((p) => (p.id === id ? { ...p, [field]: value } : p)));
  const removePeriod = (id: string) => setPeriods((prev) => (prev.length > 1 ? prev.filter((p) => p.id !== id) : prev));
  const toggleSignal = (key: keyof DomicileSignals) => setSignals((prev) => ({ ...prev, [key]: !prev[key] }));

  const badgeText =
    result.status === "invalid-input"
      ? "Check Stay Dates — Complete Every Arrival & Departure (Departure ≥ Arrival)"
      : result.status === "spdn-presence"
        ? "SPDN Triggered (>183 Days in Rolling 12 Months)"
        : result.status === "spdn-domicile-review"
          ? "≤183 Days — Domicile / Intention Review Required"
          : result.peakRolling12MonthDays === INDONESIA_PRESENCE_THRESHOLD_DAYS
            ? "At 183-Day Physical Presence Limit (Day 184 Triggers SPDN)"
            : "Below 183-Day Physical Presence Threshold";

  const badgeTone =
    result.status === "invalid-input"
      ? "border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300"
      : result.status === "spdn-presence"
        ? "border-red-500/40 bg-red-500/10 text-red-700 dark:text-red-300"
        : result.status === "spdn-domicile-review"
          ? "border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300"
          : "border-emerald-600/40 bg-emerald-600/10 text-emerald-800 dark:text-emerald-300";

  return (
    <section aria-label="Indonesia 183-Day Tax Residency Calculator" className="rounded-2xl border border-[var(--border)] bg-[var(--surface-elevated,var(--background))] p-5 sm:p-7 space-y-6">
      <div className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-bold">1. Enter Your Indonesia Stay Dates</h2>
          <button type="button" onClick={addPeriod} className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs font-semibold hover:opacity-80">
            <Plus className="h-3.5 w-3.5" aria-hidden="true" /> Add Stay
          </button>
        </div>
        <p className="text-xs text-[var(--foreground-muted,var(--text-secondary))]">
          Include arrival and departure dates. Overlapping ranges are deduplicated automatically.
        </p>
        <div className="space-y-2.5">
          {periods.map((p, idx) => (
            <div key={p.id} className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_1fr_auto] items-end">
              <label className="flex flex-col gap-1 text-xs font-medium">
                <span>Stay {idx + 1} — Arrival</span>
                <input type="date" value={p.start} onChange={(e) => updatePeriod(p.id, "start", e.target.value)} className="rounded-lg border border-[var(--border)] bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="flex flex-col gap-1 text-xs font-medium">
                <span>Stay {idx + 1} — Departure</span>
                <input type="date" value={p.end} onChange={(e) => updatePeriod(p.id, "end", e.target.value)} className="rounded-lg border border-[var(--border)] bg-transparent px-3 py-2 text-sm" />
              </label>
              <button type="button" onClick={() => removePeriod(p.id)} disabled={periods.length <= 1} aria-label={`Remove Stay ${idx + 1}`} className="inline-flex items-center justify-center rounded-lg border border-[var(--border)] p-2.5 text-xs disabled:opacity-40">
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          ))}
        </div>
      </div>

      <fieldset className="space-y-2.5 border-t border-[var(--border)] pt-5">
        <legend className="text-lg font-bold mb-1">2. Domicile &amp; Intention Indicators (PER-23/PJ/2025)</legend>
        {SIGNAL_OPTIONS.map(([key, label]) => (
          <label key={key} className="flex items-start gap-2.5 text-sm cursor-pointer">
            <input type="checkbox" checked={signals[key]} onChange={() => toggleSignal(key)} className="mt-1 h-4 w-4" />
            <span>{label}</span>
          </label>
        ))}
      </fieldset>

      <div role="status" aria-live="polite" className="rounded-xl border border-[var(--border)] p-4 sm:p-5 space-y-4">
        <div className={`inline-flex rounded-full border px-3 py-1 text-xs font-semibold ${badgeTone}`}>{badgeText}</div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <div>
            <div className="text-xs text-[var(--foreground-muted,var(--text-secondary))]">Peak Rolling 12-Month Days</div>
            <div className="text-2xl font-extrabold">{result.status === "invalid-input" ? "—" : result.peakRolling12MonthDays}</div>
          </div>
          <div>
            <div className="text-xs text-[var(--foreground-muted,var(--text-secondary))]">Days Left Before Day 184</div>
            <div className="text-2xl font-extrabold">{result.status === "invalid-input" ? "—" : result.daysRemainingBeforeTrigger}</div>
          </div>
          <div className="col-span-2 sm:col-span-1">
            <div className="text-xs text-[var(--foreground-muted,var(--text-secondary))]">Peak 12-Month Window</div>
            <div className="text-sm font-semibold mt-1">
              {result.peakWindowStart && result.peakWindowEnd ? `${result.peakWindowStart} → ${result.peakWindowEnd}` : "Fix or complete dates above"}
            </div>
          </div>
        </div>
        <p className="text-xs leading-relaxed text-[var(--foreground-muted,var(--text-secondary))]">
          Under UU PPh Pasal 2(3)(a) (UU 7/2021 &amp; UU 6/2023), physical presence triggers domestic tax residency (SPDN) once you exceed{" "}
          <strong>{INDONESIA_PRESENCE_THRESHOLD_DAYS} days</strong> (Day 184+) in any rolling 12-month period, or earlier if domicile/intention criteria apply. Informational only — confirm treaty tie-breakers (P3B / DGT) and CoreTax filings with a licensed consultant.
        </p>
        <div className="flex flex-wrap items-center gap-3 pt-1">
          <WhatsAppLeadButton source="cta_handoff" whatsappContext={[{ label: "Tool", value: "183-Day Tax Residency Calculator" }, { label: "Peak Rolling Days", value: result.status === "invalid-input" ? "pending" : String(result.peakRolling12MonthDays) }, { label: "Status", value: result.status }]} className="inline-flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-semibold text-white bg-[#1a1a1a] hover:opacity-90">
            Review Status with Bali Zero Tax Desk →
          </WhatsAppLeadButton>
          <Link href="/services/tax" className="text-sm font-medium underline underline-offset-4">Explore Tax &amp; CoreTax Services</Link>
        </div>
      </div>
    </section>
  );
}

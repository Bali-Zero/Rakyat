"use client";

import { useMemo, useState } from "react";
import { WhatsAppLeadButton } from "@/components/lead/WhatsAppLeadButton";
import {
  calculatePtPmaYearOneBudget, formatIdr,
  type CompliancePlanMode, type KitasLocationMode, type SectorPermitMode,
} from "@/lib/business/pt-pma-cost-planner";

const FIELD_CLS = "w-full rounded-lg border border-[#78716c] px-3 py-2 text-sm bg-white text-[#1a1a1a]";

export function PtPmaCostCalculator() {
  const [kbliLocationPairs, setKbliLocationPairs] = useState(1);
  const [includeVirtualOffice, setIncludeVirtualOffice] = useState(true);
  const [investorKitasCount, setInvestorKitasCount] = useState(1);
  const [workingKitasCount, setWorkingKitasCount] = useState(0);
  const [kitasMode, setKitasMode] = useState<KitasLocationMode>("offshore");
  const [compliancePlan, setCompliancePlan] = useState<CompliancePlanMode>("zero");
  const [sectorPermit, setSectorPermit] = useState<SectorPermitMode>("none");

  const result = useMemo(
    () => calculatePtPmaYearOneBudget({ kbliLocationPairs, includeVirtualOffice, investorKitasCount, workingKitasCount, kitasMode, compliancePlan, sectorPermit }),
    [kbliLocationPairs, includeVirtualOffice, investorKitasCount, workingKitasCount, kitasMode, compliancePlan, sectorPermit],
  );
  const allItems = [...result.formationItems, ...result.complianceItems];

  return (
    <section aria-label="Interactive PT PMA Year-1 Cost and Capital Calculator" className="rounded-2xl border border-[#e5e2dc] bg-white p-5 sm:p-7 shadow-sm space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">5-Digit KBLI × Locations (1–5)</span>
          <input type="number" min={1} max={5} value={kbliLocationPairs} onChange={(e) => setKbliLocationPairs(Number(e.target.value) || 1)} className={FIELD_CLS} />
        </label>
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">Investor KITAS E28A (0–5)</span>
          <input type="number" min={0} max={5} value={investorKitasCount} onChange={(e) => setInvestorKitasCount(Number(e.target.value) || 0)} className={FIELD_CLS} />
        </label>
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">Working KITAS E23 (0–5)</span>
          <input type="number" min={0} max={5} value={workingKitasCount} onChange={(e) => setWorkingKitasCount(Number(e.target.value) || 0)} className={FIELD_CLS} />
        </label>
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">KITAS Application Route</span>
          <select value={kitasMode} onChange={(e) => setKitasMode(e.target.value as KitasLocationMode)} className={FIELD_CLS}>
            <option value="offshore">Offshore (apply outside Indonesia)</option>
            <option value="onshore">Onshore (convert inside Indonesia)</option>
          </select>
        </label>
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">Year-1 Tax &amp; LKPM Compliance</span>
          <select value={compliancePlan} onChange={(e) => setCompliancePlan(e.target.value as CompliancePlanMode)} className={FIELD_CLS}>
            <option value="zero">Pre-Operational (Zero SPT + LKPM)</option>
            <option value="operational_tier1">Operational (from Tier 0–50 Monthly + SPT + LKPM)</option>
            <option value="none">Exclude ongoing compliance for now</option>
          </select>
        </label>
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">Optional Sector Sanitation Permit</span>
          <select value={sectorPermit} onChange={(e) => setSectorPermit(e.target.value as SectorPermitMode)} className={FIELD_CLS}>
            <option value="none">None / General Services</option>
            <option value="slhs">SLHS — Restaurant / Cafe</option>
            <option value="sls_villa">SLS — Villa &amp; Boutique Stay</option>
          </select>
        </label>
      </div>

      <label className="inline-flex items-center gap-2.5 text-sm text-[#1a1a1a]">
        <input type="checkbox" checked={includeVirtualOffice} onChange={(e) => setIncludeVirtualOffice(e.target.checked)} className="h-4 w-4 rounded border-[#78716c]" />
        <span>Include 1-year Virtual Office registered address</span>
      </label>

      <div role="status" aria-live="polite" className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-xl border border-[#1a1a1a] bg-[#faf8f4] p-5 space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#57534e]">1. Estimated Bali Zero Service Fees (Year 1)</p>
          <p className="text-2xl sm:text-3xl font-bold text-[#1a1a1a]">{result.hasFloorEstimate ? "From " : ""}{formatIdr(result.totalServiceFeesIdr)}</p>
          <p className="text-xs text-[#57534e]">Setup &amp; permits: {formatIdr(result.formationSubtotalIdr)} · Tax &amp; LKPM: {formatIdr(result.complianceSubtotalIdr)}</p>
        </div>
        <div className="rounded-xl border border-[#d6d2c9] bg-[#f5f3ee] p-5 space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#57534e]">2. Statutory Capital (Company Working Capital — Not a Fee)</p>
          <p className="text-xl sm:text-2xl font-bold text-[#1a1a1a]">{formatIdr(result.paidUpCapitalIdr)} Paid-Up Minimum</p>
          <p className="text-xs text-[#57534e]">Baseline investment plan ({result.clampedKbliLocationPairs} KBLI × location): over {formatIdr(result.investmentPlanBaselineIdr)} (ex. land &amp; building, subject to Perka BKPM 7/2026 Art. 26 sector exceptions).</p>
        </div>
      </div>

      <div className="overflow-x-auto rounded-xl border border-[#e5e2dc]">
        <table className="w-full text-left text-sm">
          <thead className="bg-[#f5f3ee] text-[#1a1a1a]">
            <tr>
              <th className="px-4 py-2.5 font-semibold">Line Item (Live SKU)</th>
              <th className="px-4 py-2.5 font-semibold">Qty</th>
              <th className="px-4 py-2.5 font-semibold text-right">Subtotal</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#e5e2dc]">
            {allItems.map((item) => (
              <tr key={item.id}>
                <td className="px-4 py-2.5">
                  <div className="font-medium text-[#1a1a1a]">{item.label}</div>
                  <div className="text-xs text-[#57534e]">{item.note}</div>
                </td>
                <td className="px-4 py-2.5 text-[#57534e]">{item.quantity}</td>
                <td className="px-4 py-2.5 text-right font-medium text-[#1a1a1a] whitespace-nowrap">{item.isFloorEstimate ? "From " : ""}{formatIdr(item.subtotalIdr)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ul className="space-y-1.5 text-xs text-[#57534e] list-disc pl-5">
        {result.statutoryNotes.map((note) => (<li key={note}>{note}</li>))}
      </ul>

      <div className="flex flex-wrap items-center justify-between gap-4 pt-2 border-t border-[#e5e2dc]">
        <p className="text-xs text-[#57534e]">Need a KBLI 2025 &amp; Bali zoning check before incorporating?</p>
        <WhatsAppLeadButton
          source="cta_handoff"
          whatsappContext={[
            { label: "Tool", value: "PT PMA Cost & Capital Calculator" },
            { label: "KBLI Locations", value: String(result.clampedKbliLocationPairs) },
            { label: "Estimated Fees", value: formatIdr(result.totalServiceFeesIdr) },
            { label: "Compliance", value: compliancePlan },
          ]}
          className="inline-flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-semibold text-white bg-[#1a1a1a] hover:opacity-90"
        >
          Request Written PT PMA Quote
        </WhatsAppLeadButton>
      </div>
    </section>
  );
}

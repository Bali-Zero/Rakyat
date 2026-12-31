"use client";

import { useMemo, useState } from "react";
import { WhatsAppLeadButton } from "@/components/lead/WhatsAppLeadButton";
import {
  calculatePtPmaYearOneBudget, clampPtPmaCount, formatIdr,
  type CompliancePlanMode, type KitasLocationMode, type SectorPermitMode,
} from "@/lib/business/pt-pma-cost-planner";

const FIELD_CLS = "w-full rounded-lg border border-[#78716c] px-3 py-2 text-sm bg-white text-[#1a1a1a]";

export function PtPmaCostCalculator() {
  const [kbliLocationPairs, setKbliLocationPairs] = useState(1);
  const [includeVirtualOffice, setIncludeVirtualOffice] = useState(true);
  const [investorKitasCount, setInvestorKitasCount] = useState(1);
  const [workingKitasCount, setWorkingKitasCount] = useState(0);
  const [kitasMode, setKitasMode] = useState<KitasLocationMode>("offshore");
  const [compliancePlan, setCompliancePlan] = useState<CompliancePlanMode>("none");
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
          <input type="number" min={1} max={5} value={kbliLocationPairs} onChange={(e) => setKbliLocationPairs(clampPtPmaCount(Number(e.target.value), 1, 5))} className={FIELD_CLS} />
        </label>
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">Investor KITAS E28A (0–5)</span>
          <input type="number" min={0} max={5} value={investorKitasCount} onChange={(e) => setInvestorKitasCount(clampPtPmaCount(Number(e.target.value), 0, 5))} className={FIELD_CLS} />
        </label>
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">Working KITAS E23 (0–5)</span>
          <input type="number" min={0} max={5} value={workingKitasCount} onChange={(e) => setWorkingKitasCount(clampPtPmaCount(Number(e.target.value), 0, 5))} className={FIELD_CLS} />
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
            <option value="none">Setup &amp; Visas Only (Quote Tax &amp; LKPM Separately)</option>
            <option value="bundled_tier1">Monthly Tax Bundled (from Tier 0–50, incl. LKPM &amp; Annual)</option>
            <option value="basic_monthly">Monthly Tax Basic (from Tier 0–50, excl. LKPM &amp; Annual)</option>
          </select>
        </label>
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">Optional Sector Sanitation Permit</span>
          <select value={sectorPermit} onChange={(e) => setSectorPermit(e.target.value as SectorPermitMode)} className={FIELD_CLS}>
            <option value="none">None / General Services</option>
            <option value="slhs">SLHS — Restaurant / Cafe</option>
            <option value="sls_hotel">SLS — Hotel &amp; Resort (PT PMA-eligible)</option>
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
          <p className="text-xs text-[#57534e]">Setup &amp; permits: {formatIdr(result.formationSubtotalIdr)} · Tax &amp; LKPM: {result.complianceSubtotalIdr > 0 ? `${result.hasFloorEstimate ? "From " : ""}${formatIdr(result.complianceSubtotalIdr)}` : "Contact for quote"}</p>
        </div>
        <div className="rounded-xl border border-[#d6d2c9] bg-[#f5f3ee] p-5 space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#57534e]">2. Statutory Company Capital (12-Month Lock-In — Not a Fee)</p>
          <p className="text-xl sm:text-2xl font-bold text-[#1a1a1a]">{formatIdr(result.paidUpCapitalIdr)} Paid-Up Minimum</p>
          <p className="text-xs text-[#57534e]">
            {result.clampedInvestorKitasCount > 0
              ? `Reflects ${result.clampedInvestorKitasCount} Investor KITAS shareholder(s) × IDR 10B paid-up shares (company floor without Investor KITAS: ${formatIdr(result.companyPaidUpFloorIdr)}). `
              : `Company floor under Perka BKPM 7/2026 Art. 26(11); locked 12 months under Art. 27(1) except capital assets, buildings, or equipment. `}
            Investment plan ({result.clampedKbliLocationPairs} KBLI × location): over {formatIdr(result.investmentPlanBaselineIdr)} (ex. land &amp; building, Art. 26 sector rules apply).
          </p>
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

"use client";

import { useMemo, useState } from "react";
import { WhatsAppLeadButton } from "@/components/lead/WhatsAppLeadButton";
import {
  evaluatePropertyDueDiligence,
  resetZoneDependentChecks,
  type PropertyDealStructure,
  type PropertyZoneType,
} from "@/lib/property/due-diligence-audit";

const FIELD_CLS = "w-full rounded-lg border border-[#78716c] px-3 py-2 text-sm bg-white text-[#1a1a1a]";

const BADGE_STYLES = {
  DEAL_BREAKER: { box: "border-red-700 bg-red-50 text-red-900", title: "Deal-Breaker Red Flag — Do Not Pay Deposit" },
  RESOLVE_BEFORE_DEPOSIT: { box: "border-amber-700 bg-amber-50 text-amber-950", title: "Unverified Items Remain — Resolve Before Deposit" },
  READY_FOR_PPAT: { box: "border-emerald-700 bg-emerald-50 text-emerald-950", title: "Pre-Screening Complete — Ready for Independent PPAT Verification" },
} as const;

export function PropertyDueDiligenceTool() {
  const [structure, setStructure] = useState<PropertyDealStructure>("leasehold");
  const [zone, setZone] = useState<PropertyZoneType>("unverified");
  const [checkedIds, setCheckedIds] = useState<ReadonlySet<string>>(() => new Set());

  const toggle = (id: string) => {
    setCheckedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const result = useMemo(
    () => evaluatePropertyDueDiligence({ structure, zone, checkedIds }),
    [structure, zone, checkedIds],
  );
  const badge = BADGE_STYLES[result.verdict];

  return (
    <section aria-label="Interactive Bali Property Due-Diligence Checklist" className="rounded-2xl border border-[#e5e2dc] bg-white p-5 sm:p-7 shadow-sm space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">Proposed Ownership / Acquisition Structure</span>
          <select value={structure} onChange={(e) => setStructure(e.target.value as PropertyDealStructure)} className={FIELD_CLS}>
            <option value="leasehold">Hak Sewa (Notarized Leasehold)</option>
            <option value="pt_pma_hgb">HGB Title via PT PMA (up to 80 years on State/HPL land)</option>
            <option value="hak_pakai">Hak Pakai (Residential Right to Use)</option>
            <option value="nominee">Indonesian Nominee on Hak Milik</option>
          </select>
        </label>
        <label className="block space-y-1.5 text-sm">
          <span className="font-medium text-[#1a1a1a]">Bali Spatial Zoning Status (RTRW / RDTR)</span>
          <select
            value={zone}
            onChange={(e) => {
              setZone(e.target.value as PropertyZoneType);
              setCheckedIds((prev) => resetZoneDependentChecks(prev));
            }}
            className={FIELD_CLS}
          >
            <option value="unverified">Not Yet Officially Verified</option>
            <option value="pink_tourism">Pink Zone (Tourism / Commercial)</option>
            <option value="yellow_residential">Yellow Zone (Residential)</option>
            <option value="green_lp2b">Green Zone / Protected Farmland (LP2B)</option>
          </select>
        </label>
      </div>

      <div role="status" aria-live="polite" className={`rounded-xl border p-4 space-y-2 ${badge.box}`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-bold">{badge.title}</p>
          <span className="text-xs font-semibold">{result.completedCount} / {result.totalCount} checks confirmed</span>
        </div>
        {result.dealBreakers.length > 0 && (
          <ul className="list-disc pl-5 text-xs space-y-1">
            {result.dealBreakers.map((msg) => (<li key={msg} className="font-medium">{msg}</li>))}
          </ul>
        )}
        {result.dealBreakers.length === 0 && zone === "unverified" && (
          <p className="text-xs">Official RDTR/LP2B zoning has not been confirmed yet — never pay a non-refundable booking deposit before zoning clearance.</p>
        )}
        {result.dealBreakers.length === 0 && result.unresolvedCritical.length > 0 && (
          <p className="text-xs">{result.unresolvedCritical.length} critical title, zoning/LP2B, permit, or road-access check(s) still unverified.</p>
        )}
      </div>

      <div className="space-y-2.5">
        {result.applicableChecks.map((check) => {
          const checked = checkedIds.has(check.id);
          return (
            <label key={check.id} className="flex items-start gap-3 rounded-xl border border-[#e5e2dc] p-3.5 cursor-pointer hover:bg-[#faf8f4]">
              <input type="checkbox" checked={checked} onChange={() => toggle(check.id)} className="mt-1 h-4 w-4 rounded border-[#78716c]" />
              <div className="space-y-0.5 text-sm">
                <div className="font-medium text-[#1a1a1a]">
                  <span className="mr-2 text-xs font-semibold uppercase tracking-wide text-[#57534e]">[{check.domain}]</span>
                  {check.label}
                  {check.critical && <span className="ml-2 text-xs font-semibold text-red-900">· Critical</span>}
                </div>
                <p className="text-xs text-[#57534e]">{check.detail}</p>
              </div>
            </label>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-4 pt-2 border-t border-[#e5e2dc]">
        <p className="text-xs text-[#57534e]">Bali Zero acts strictly as an independent due-diligence &amp; corporate advisory (not a law firm and never the seller&apos;s broker); formal deeds are executed before an independent Indonesian PPAT/notary.</p>
        <WhatsAppLeadButton
          source="cta_handoff"
          whatsappContext={[
            { label: "Tool", value: "Bali Property Due-Diligence Checklist" },
            { label: "Structure", value: structure },
            { label: "Zoning", value: zone },
            { label: "Verdict", value: `${result.verdict} (${result.completedCount}/${result.totalCount})` },
          ]}
          className="inline-flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-semibold text-white bg-[#1a1a1a] hover:opacity-90"
        >
          Request Independent BPN &amp; Zoning Audit
        </WhatsAppLeadButton>
      </div>
    </section>
  );
}

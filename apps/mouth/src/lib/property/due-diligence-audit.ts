export type PropertyDealStructure = "leasehold" | "hak_pakai" | "pt_pma_hgb" | "nominee";
export type PropertyZoneType = "pink_tourism" | "yellow_residential" | "green_lp2b" | "unverified";
export type AuditVerdictLevel = "DEAL_BREAKER" | "RESOLVE_BEFORE_DEPOSIT" | "READY_FOR_PPAT";

export interface AuditCheckDef {
  id: string;
  domain: "Title & BPN" | "Zoning & Permits" | "Contract & Tax";
  label: string;
  detail: string;
  critical: boolean;
  appliesTo?: readonly PropertyDealStructure[];
}

export const PROPERTY_AUDIT_CHECKS: readonly AuditCheckDef[] = [
  { id: "bpn_original", domain: "Title & BPN", label: "Original BPN certificate (SHM/SHGB/SHP) verified at land office", detail: "Confirm real owner, parcel boundaries, and zero Girik/Letter C gaps.", critical: true },
  { id: "encumbrance_free", domain: "Title & BPN", label: "Certificate checked free of bank mortgages (Hak Tanggungan) or disputes", detail: "Verify BPN encumbrance clearance before paying any deposit.", critical: true },
  { id: "road_access", domain: "Title & BPN", label: "Notarized legal road access (easement / public road frontage)", detail: "Confirm permanent vehicular access registered by deed, not verbal permission.", critical: true },
  { id: "zoning_kkpr", domain: "Zoning & Permits", label: "Official RDTR / KKPR zoning AND written LP2B farmland clearance confirmed", detail: "Map color alone cannot establish LP2B status — verify both RDTR/KKPR zoning and the separate Bali LP2B protected-farmland registry (Perda Bali 4/2026).", critical: true },
  { id: "pbg_permit", domain: "Zoning & Permits", label: "PBG building approval (replacing IMB under PP 16/2021) matches structure", detail: "Verify SIMBG PBG covers actual floor count, pool, and setbacks.", critical: true },
  { id: "slf_certificate", domain: "Zoning & Permits", label: "SLF building occupancy/fitness certificate verified (or formally scoped for new build)", detail: "Required under PP 16/2021 before legal commercial operation.", critical: false },
  { id: "kbli_oss_match", domain: "Zoning & Permits", label: "KBLI 2025 & Bali OSS posture verified (note: villa KBLI 55203 closed to new PT PMA)", detail: "Confirm OSS licensing eligibility before committing to commercial short-term rentals.", critical: false, appliesTo: ["pt_pma_hgb", "leasehold"] },
  { id: "extension_formula", domain: "Contract & Tax", label: "Leasehold extension clause defines objective pricing formula and notice period", detail: "Avoid vague 'mutual agreement' renewal wording without valuation cap or formula.", critical: false, appliesTo: ["leasehold"] },
  { id: "sublease_heirs", domain: "Contract & Tax", label: "Explicit sublease, transfer, and inheritance clauses drafted in Indonesian deed", detail: "Protect resale and estate transfer rights in binding Bahasa Indonesia deed.", critical: false, appliesTo: ["leasehold"] },
  { id: "pbb_receipts", domain: "Contract & Tax", label: "Past 3–5 years of PBB land & building tax receipts verified paid", detail: "Confirm zero unpaid municipal tax arrears attached to the parcel.", critical: false },
  { id: "independent_ppat", domain: "Contract & Tax", label: "Independent PPAT notary retained (not solely the seller's or broker's notary)", detail: "Ensure independent legal representation and escrow milestones.", critical: false },
  { id: "tax_split_clear", domain: "Contract & Tax", label: "Transaction taxes (BPHTB, PPh final / rental WHT, notary fees) allocated in writing", detail: "Confirm buyer vs seller tax obligations prior to signing.", critical: false },
];

export interface PropertyAuditInput {
  structure: PropertyDealStructure;
  zone: PropertyZoneType;
  checkedIds: ReadonlySet<string>;
}

export interface PropertyAuditResult {
  verdict: AuditVerdictLevel;
  applicableChecks: readonly AuditCheckDef[];
  completedCount: number;
  totalCount: number;
  dealBreakers: string[];
  unresolvedCritical: readonly AuditCheckDef[];
  unresolvedStandard: readonly AuditCheckDef[];
}

export function resetZoneDependentChecks(checkedIds: ReadonlySet<string>): ReadonlySet<string> {
  if (!checkedIds.has("zoning_kkpr")) return checkedIds;
  const next = new Set(checkedIds);
  next.delete("zoning_kkpr");
  return next;
}

export function evaluatePropertyDueDiligence(input: PropertyAuditInput): PropertyAuditResult {
  const applicableChecks = PROPERTY_AUDIT_CHECKS.filter(
    (c) => !c.appliesTo || c.appliesTo.includes(input.structure),
  );
  const completedCount = applicableChecks.filter((c) => input.checkedIds.has(c.id)).length;
  const unresolvedCritical = applicableChecks.filter((c) => c.critical && !input.checkedIds.has(c.id));
  const unresolvedStandard = applicableChecks.filter((c) => !c.critical && !input.checkedIds.has(c.id));

  const dealBreakers: string[] = [];
  if (input.structure === "nominee") {
    dealBreakers.push("Nominee Hak Milik land agreements are legally void under Agrarian Law UU 5/1960 Arts. 21(1) & 26(2) (the land falls to the State) and prohibited under Perda Bali 4/2026 — do not sign or transfer funds (UU 25/2007 Art. 33 separately voids nominee PT shareholdings).");
  }
  if (input.zone === "green_lp2b") {
    dealBreakers.push("Protected agricultural / Green Zone (LP2B) parcels are barred from construction under Perda Bali 4/2026 — walk away or verify official RDTR reclassification first.");
  }

  let verdict: AuditVerdictLevel = "READY_FOR_PPAT";
  if (dealBreakers.length > 0) verdict = "DEAL_BREAKER";
  else if (input.zone === "unverified" || unresolvedCritical.length > 0 || unresolvedStandard.length > 0) {
    verdict = "RESOLVE_BEFORE_DEPOSIT";
  }

  return {
    verdict,
    applicableChecks,
    completedCount,
    totalCount: applicableChecks.length,
    dealBreakers,
    unresolvedCritical,
    unresolvedStandard,
  };
}

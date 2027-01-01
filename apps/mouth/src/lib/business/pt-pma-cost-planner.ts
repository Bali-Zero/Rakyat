import { getExactSnapshotPrice, getTierSetFloorPrice } from "@/lib/pricing-snapshot";

export type KitasLocationMode = "offshore" | "onshore";
export type CompliancePlanMode = "none" | "bundled_tier1" | "basic_monthly";
export type SectorPermitMode = "none" | "slhs" | "sls_hotel";

export interface PtPmaBudgetInput {
  kbliLocationPairs: number;
  includeVirtualOffice: boolean;
  investorKitasCount: number;
  workingKitasCount: number;
  kitasMode: KitasLocationMode;
  compliancePlan: CompliancePlanMode;
  sectorPermit: SectorPermitMode;
}

export interface BudgetLineItem {
  id: string;
  label: string;
  quantity: number;
  unitPriceIdr: number;
  subtotalIdr: number;
  isFloorEstimate?: boolean;
  note: string;
}

export interface PtPmaBudgetResult {
  formationItems: BudgetLineItem[];
  complianceItems: BudgetLineItem[];
  formationSubtotalIdr: number;
  complianceSubtotalIdr: number;
  totalServiceFeesIdr: number;
  hasFloorEstimate: boolean;
  companyPaidUpFloorIdr: number;
  paidUpCapitalIdr: number;
  investmentPlanBaselineIdr: number;
  clampedKbliLocationPairs: number;
  clampedInvestorKitasCount: number;
  clampedWorkingKitasCount: number;
  statutoryNotes: string[];
}

export const STATUTORY_PAID_UP_CAPITAL_IDR = 2_500_000_000;
export const STATUTORY_INVESTOR_KITAS_SHARES_IDR = 10_000_000_000;
export const STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR = 10_000_000_000;

export function clampPtPmaCount(v: number, min: number, max: number): number {
  return !Number.isFinite(v) ? min : Math.min(max, Math.max(min, Math.trunc(v)));
}

function parseIdrStrict(raw: string | null, label: string): number {
  if (!raw) throw new Error(`Missing live pricing snapshot entry for ${label}`);
  const amount = Number(raw.replace(/[^\d]/g, ""));
  if (!Number.isFinite(amount) || amount <= 0) throw new Error(`Invalid live IDR price "${raw}" for ${label}`);
  return amount;
}

export function getLivePtPmaFeeCatalog() {
  const exact = (cat: string, key: string) => parseIdrStrict(getExactSnapshotPrice(cat, key), key);
  return {
    ptPmaSetup: exact("company_services", "New Company (PT PMA)"),
    virtualOffice: exact("company_services", "Virtual Office"),
    investorKitasOffshore: exact("kitas_permits", "Investor KITAS 2 Years (Offshore)"),
    investorKitasOnshore: exact("kitas_permits", "Investor KITAS 2 Years (Altus/Onshore)"),
    workingKitasOffshore: exact("kitas_permits", "Working KITAS (Offshore)"),
    workingKitasOnshore: exact("kitas_permits", "Working KITAS (Altus/Onshore)"),
    monthlyTaxBundledFloor: exact("tax_accounting.monthly_tax_bundled", "Tier 0-50"),
    monthlyTaxBasicFloor: parseIdrStrict(getTierSetFloorPrice("tax_accounting.monthly_tax_basic", ["Tier 0-50"]), "Tier 0-50 monthly tax basic"),
    slhsPermit: exact("company_services", "SLHS (Sertifikat Laik Higiene Sanitasi)"),
    slsHotelPermit: exact("company_services", "SLS — Hotel & Resort"),
  };
}

export function formatIdr(amount: number): string {
  return `IDR ${Math.round(amount).toLocaleString("en-US")}`;
}

export function calculatePtPmaYearOneBudget(input: PtPmaBudgetInput): PtPmaBudgetResult {
  const p = getLivePtPmaFeeCatalog();
  const kbliPairs = clampPtPmaCount(input.kbliLocationPairs, 1, 5);
  const invCount = clampPtPmaCount(input.investorKitasCount, 0, 5);
  const workCount = clampPtPmaCount(input.workingKitasCount, 0, 5);
  const modeLabel = input.kitasMode === "onshore" ? "Onshore" : "Offshore";
  const add = (arr: BudgetLineItem[], id: string, label: string, quantity: number, unitPriceIdr: number, note: string, isFloorEstimate = false) =>
    arr.push({ id, label, quantity, unitPriceIdr, subtotalIdr: unitPriceIdr * quantity, note, ...(isFloorEstimate ? { isFloorEstimate: true } : {}) });

  const formationItems: BudgetLineItem[] = [];
  add(formationItems, "pt_pma_setup", "New Company (PT PMA) Establishment", 1, p.ptPmaSetup, "Name reservation, Notary Deed, AHU approval, corporate NPWP, OSS NIB.");
  if (input.includeVirtualOffice) add(formationItems, "virtual_office", "Virtual Office (1-year registered address)", 1, p.virtualOffice, "Compliant commercial domicile where permitted by KBLI zoning.");
  if (invCount > 0) add(formationItems, "investor_kitas", `Investor KITAS E28A 2 Years (${modeLabel})`, invCount, input.kitasMode === "onshore" ? p.investorKitasOnshore : p.investorKitasOffshore, "Requires at least IDR 10B in paid-up shares per qualifying shareholder.");
  if (workCount > 0) add(formationItems, "working_kitas", `Working KITAS E23 (${modeLabel})`, workCount, input.kitasMode === "onshore" ? p.workingKitasOnshore : p.workingKitasOffshore, "Agency processing; statutory DKP-TKA fund is billed separately per RPTKA.");
  if (input.sectorPermit === "slhs") add(formationItems, "slhs", "SLHS Hygiene Certificate (Restaurant / Cafe)", 1, p.slhsPermit, "Government filing fee (Rp 0) included; third-party KAN lab testing, PKP training, and staff medical checks are pass-through costs.");
  if (input.sectorPermit === "sls_hotel") add(formationItems, "sls_hotel", "SLS — Hotel & Resort Sanitation Certificate", 1, p.slsHotelPermit, "For PT PMA-eligible hotels/resorts (note: villa KBLI 55203 is closed to new PT PMA). Third-party KAN lab testing and staff health checks are pass-through costs.");

  const complianceItems: BudgetLineItem[] = [];
  if (input.compliancePlan === "bundled_tier1") {
    add(complianceItems, "monthly_tax_bundled", "Monthly Tax Bundled (from Tier 0–50, 12 months)", 12, p.monthlyTaxBundledFloor, "From Tier 0–50 (up to 50 bank + cash transactions/month); includes LKPM contribution and Annual Tax report per live catalog.", true);
  } else if (input.compliancePlan === "basic_monthly") {
    add(complianceItems, "monthly_tax_basic", "Monthly Tax Basic (from Tier 0–50, 12 months)", 12, p.monthlyTaxBasicFloor, "Entry-tier monthly filing floor only; quarterly LKPM and Annual Corporate SPT Badan are NOT included (Contact for quote).", true);
  }

  const formationSubtotalIdr = formationItems.reduce((s, i) => s + i.subtotalIdr, 0);
  const complianceSubtotalIdr = complianceItems.reduce((s, i) => s + i.subtotalIdr, 0);
  const paidUpCapitalIdr = Math.max(STATUTORY_PAID_UP_CAPITAL_IDR, invCount * STATUTORY_INVESTOR_KITAS_SHARES_IDR);

  const statutoryNotes = [
    "Paid-up capital (Modal Disetor, min. IDR 2.5B under Perka BKPM 7/2026 Art. 26(11)) belongs to your PT PMA bank account — it is not a fee — and under Art. 27(1) cannot be transferred out for at least 12 months except for purchasing capital assets, constructing buildings, or procuring machinery and equipment (not salaries, rent, or routine operating expenses).",
    "Investment plan baseline (>IDR 10B per 5-digit KBLI per location excluding land & building) carries statutory sector exceptions for F&B, wholesale, construction, and specified property/accommodation activities under Perka BKPM 7/2026 Art. 26.",
    "Standalone quarterly LKPM and operational Annual Corporate SPT Badan quotes are confirmed per transaction volume (Contact for quote); the catalog's 'Annual Company ZERO' applies strictly to dormant companies with zero inflows or outflows.",
  ];
  if (invCount > 0) statutoryNotes.push(`With ${invCount} Investor KITAS (E28A) shareholder(s), paid-up share capital scales to at least ${formatIdr(paidUpCapitalIdr)} (IDR 10B per qualifying foreign shareholder).`);
  if (kbliPairs > 1) statutoryNotes.push(`You selected ${kbliPairs} KBLI/location pairs: confirm whether Perka BKPM 7/2026 Art. 26 sector aggregation applies before committing to multiple codes.`);

  return {
    formationItems,
    complianceItems,
    formationSubtotalIdr,
    complianceSubtotalIdr,
    totalServiceFeesIdr: formationSubtotalIdr + complianceSubtotalIdr,
    hasFloorEstimate: complianceItems.some((i) => i.isFloorEstimate),
    companyPaidUpFloorIdr: STATUTORY_PAID_UP_CAPITAL_IDR,
    paidUpCapitalIdr,
    investmentPlanBaselineIdr: STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR * kbliPairs,
    clampedKbliLocationPairs: kbliPairs,
    clampedInvestorKitasCount: invCount,
    clampedWorkingKitasCount: workCount,
    statutoryNotes,
  };
}

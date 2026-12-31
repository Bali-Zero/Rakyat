import { getExactSnapshotPrice, getTierSetFloorPrice } from "@/lib/pricing-snapshot";

export type KitasLocationMode = "offshore" | "onshore";
export type CompliancePlanMode = "none" | "zero" | "operational_tier1";
export type SectorPermitMode = "none" | "slhs" | "sls_villa";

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
  paidUpCapitalIdr: number;
  investmentPlanBaselineIdr: number;
  clampedKbliLocationPairs: number;
  statutoryNotes: string[];
}

export const STATUTORY_PAID_UP_CAPITAL_IDR = 2_500_000_000;
export const STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR = 10_000_000_000;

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
    monthlyTaxFloor: parseIdrStrict(getTierSetFloorPrice("tax_accounting.monthly_tax_basic", ["Tier 0-50"]), "Tier 0-50 monthly tax"),
    annualCompanyZero: exact("tax_accounting.annual_basic_packages", "Annual Company ZERO"),
    annualTaxCompany: exact("tax_accounting.annual_standalone", "Annual Tax Company"),
    lkpmYearly: exact("tax_accounting.annual_standalone", "LKPM Yearly Report"),
    slhsPermit: exact("company_services", "SLHS (Sertifikat Laik Higiene Sanitasi)"),
    slsVillaPermit: exact("company_services", "SLS — Villa & Boutique Accommodation"),
  };
}

export function formatIdr(amount: number): string {
  return `IDR ${Math.round(amount).toLocaleString("en-US")}`;
}

const clampInt = (v: number, min: number, max: number) => (!Number.isFinite(v) ? min : Math.min(max, Math.max(min, Math.trunc(v))));

export function calculatePtPmaYearOneBudget(input: PtPmaBudgetInput): PtPmaBudgetResult {
  const p = getLivePtPmaFeeCatalog();
  const kbliPairs = clampInt(input.kbliLocationPairs, 1, 5);
  const invCount = clampInt(input.investorKitasCount, 0, 5);
  const workCount = clampInt(input.workingKitasCount, 0, 5);
  const modeLabel = input.kitasMode === "onshore" ? "Onshore" : "Offshore";
  const add = (arr: BudgetLineItem[], id: string, label: string, quantity: number, unitPriceIdr: number, note: string, isFloorEstimate = false) =>
    arr.push({ id, label, quantity, unitPriceIdr, subtotalIdr: unitPriceIdr * quantity, note, ...(isFloorEstimate ? { isFloorEstimate: true } : {}) });

  const formationItems: BudgetLineItem[] = [];
  add(formationItems, "pt_pma_setup", "New Company (PT PMA) Establishment", 1, p.ptPmaSetup, "Name reservation, Notary Deed, AHU approval, corporate NPWP, OSS NIB.");
  if (input.includeVirtualOffice) add(formationItems, "virtual_office", "Virtual Office (1-year registered address)", 1, p.virtualOffice, "Compliant commercial domicile where permitted by KBLI zoning.");
  if (invCount > 0) add(formationItems, "investor_kitas", `Investor KITAS E28A 2 Years (${modeLabel})`, invCount, input.kitasMode === "onshore" ? p.investorKitasOnshore : p.investorKitasOffshore, "Requires qualifying IDR 10B personal shareholding in the sponsoring PT PMA.");
  if (workCount > 0) add(formationItems, "working_kitas", `Working KITAS E23 (${modeLabel})`, workCount, input.kitasMode === "onshore" ? p.workingKitasOnshore : p.workingKitasOffshore, "Agency processing; statutory DKP-TKA fund is billed separately per RPTKA.");
  if (input.sectorPermit === "slhs") add(formationItems, "slhs", "SLHS Hygiene Certificate (F&B / Restaurant)", 1, p.slhsPermit, "Sanitation hygiene certification for restaurants and cafes.");
  if (input.sectorPermit === "sls_villa") add(formationItems, "sls_villa", "SLS — Villa & Boutique Accommodation", 1, p.slsVillaPermit, "Health & sanitation certificate for qualifying villa operations.");

  const complianceItems: BudgetLineItem[] = [];
  if (input.compliancePlan === "zero") {
    add(complianceItems, "annual_zero", "Annual Corporate SPT (Zero / Pre-Operational)", 1, p.annualCompanyZero, "Annual corporate tax return for a PT PMA with no commercial revenue yet.");
    add(complianceItems, "lkpm_yearly", "LKPM Quarterly Investment Reports (1-year bundle)", 1, p.lkpmYearly, "Mandatory quarterly OSS investment reporting even before revenue.");
  } else if (input.compliancePlan === "operational_tier1") {
    add(complianceItems, "monthly_tax", "Monthly Tax Reporting (from Tier 0–50, 12 months)", 12, p.monthlyTaxFloor, "Entry-tier floor from live catalog; scales with monthly transaction count.", true);
    add(complianceItems, "annual_company", "Annual Corporate Tax Return (Operational)", 1, p.annualTaxCompany, "Annual SPT Badan filing via DJP CoreTax.");
    add(complianceItems, "lkpm_yearly", "LKPM Quarterly Investment Reports (1-year bundle)", 1, p.lkpmYearly, "Mandatory 4 quarterly LKPM submissions on oss.go.id.");
  }

  const formationSubtotalIdr = formationItems.reduce((s, i) => s + i.subtotalIdr, 0);
  const complianceSubtotalIdr = complianceItems.reduce((s, i) => s + i.subtotalIdr, 0);
  const statutoryNotes = [
    "Paid-up capital (IDR 2.5B minimum under BKPM Reg 5/2025 & Perka BKPM 7/2026 Art. 26) belongs to your company bank account as working capital — it is not a government or agency fee.",
    "Investment plan baseline (>IDR 10B per 5-digit KBLI per location excluding land & building) has statutory sector exceptions for F&B, wholesale, construction, and specified property/accommodation activities under Perka BKPM 7/2026 Art. 26.",
  ];
  if (invCount > 0) statutoryNotes.push("Investor KITAS (E28A) requires each qualifying foreign shareholder to hold at least IDR 10B in paid-up shares of the sponsoring PT PMA.");
  if (kbliPairs > 1) statutoryNotes.push(`You selected ${kbliPairs} KBLI/location pairs: confirm whether Perka BKPM 7/2026 Art. 26 sector aggregation applies before committing to multiple codes.`);

  return {
    formationItems,
    complianceItems,
    formationSubtotalIdr,
    complianceSubtotalIdr,
    totalServiceFeesIdr: formationSubtotalIdr + complianceSubtotalIdr,
    hasFloorEstimate: complianceItems.some((i) => i.isFloorEstimate),
    paidUpCapitalIdr: STATUTORY_PAID_UP_CAPITAL_IDR,
    investmentPlanBaselineIdr: STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR * kbliPairs,
    clampedKbliLocationPairs: kbliPairs,
    statutoryNotes,
  };
}

import { describe, expect, it } from "vitest";
import { getExactSnapshotPrice, getTierSetFloorPrice } from "@/lib/pricing-snapshot";
import {
  calculatePtPmaYearOneBudget,
  clampPtPmaCount,
  formatIdr,
  getLivePtPmaFeeCatalog,
  STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR,
  STATUTORY_INVESTOR_KITAS_SHARES_IDR,
  STATUTORY_PAID_UP_CAPITAL_IDR,
} from "./pt-pma-cost-planner";

function toIdrNumber(raw: string | null): number {
  expect(raw).toBeTruthy();
  return Number((raw ?? "").replace(/[^\d]/g, ""));
}

describe("pt-pma-cost-planner", () => {
  it("reads every agency SKU dynamically from the live pricing snapshot and excludes mismatched dormant/yearly SKUs", () => {
    const catalog = getLivePtPmaFeeCatalog();
    expect(catalog.ptPmaSetup).toBe(
      toIdrNumber(getExactSnapshotPrice("company_services", "New Company (PT PMA)")),
    );
    expect(catalog.virtualOffice).toBe(
      toIdrNumber(getExactSnapshotPrice("company_services", "Virtual Office")),
    );
    expect(catalog.investorKitasOffshore).toBe(
      toIdrNumber(
        getExactSnapshotPrice("kitas_permits", "Investor KITAS 2 Years (Offshore)"),
      ),
    );
    expect(catalog.monthlyTaxBundledFloor).toBe(
      toIdrNumber(
        getExactSnapshotPrice("tax_accounting.monthly_tax_bundled", "Tier 0-50"),
      ),
    );
    expect(catalog.monthlyTaxBasicFloor).toBe(
      toIdrNumber(
        getTierSetFloorPrice("tax_accounting.monthly_tax_basic", ["Tier 0-50"]),
      ),
    );
    expect("annualCompanyZero" in catalog).toBe(false);
    expect("lkpmYearly" in catalog).toBe(false);
  });

  it("scales paid-up capital minimum with Investor KITAS shareholders (0 -> 2.5B, 1 -> 10B, 5 -> 50B) and cites Art. 27(1) lock-in", () => {
    const catalog = getLivePtPmaFeeCatalog();
    const zeroKitas = calculatePtPmaYearOneBudget({
      kbliLocationPairs: 1,
      includeVirtualOffice: true,
      investorKitasCount: 0,
      workingKitasCount: 0,
      kitasMode: "offshore",
      compliancePlan: "none",
      sectorPermit: "none",
    });
    expect(zeroKitas.paidUpCapitalIdr).toBe(STATUTORY_PAID_UP_CAPITAL_IDR);
    expect(zeroKitas.complianceSubtotalIdr).toBe(0);
    expect(zeroKitas.formationSubtotalIdr).toBe(catalog.ptPmaSetup + catalog.virtualOffice);

    const oneKitas = calculatePtPmaYearOneBudget({
      kbliLocationPairs: 1,
      includeVirtualOffice: true,
      investorKitasCount: 1,
      workingKitasCount: 0,
      kitasMode: "offshore",
      compliancePlan: "none",
      sectorPermit: "none",
    });
    expect(oneKitas.paidUpCapitalIdr).toBe(STATUTORY_INVESTOR_KITAS_SHARES_IDR);
    expect(oneKitas.companyPaidUpFloorIdr).toBe(STATUTORY_PAID_UP_CAPITAL_IDR);
    expect(oneKitas.statutoryNotes.some((n) => n.includes("Art. 27(1)") && n.includes("12 months"))).toBe(true);
    expect(oneKitas.statutoryNotes.some((n) => /working capital/i.test(n))).toBe(false);

    const fiveKitas = calculatePtPmaYearOneBudget({
      kbliLocationPairs: 1,
      includeVirtualOffice: false,
      investorKitasCount: 5,
      workingKitasCount: 0,
      kitasMode: "offshore",
      compliancePlan: "none",
      sectorPermit: "none",
    });
    expect(fiveKitas.paidUpCapitalIdr).toBe(5 * STATUTORY_INVESTOR_KITAS_SHARES_IDR);
  });

  it("prices bundled and basic monthly compliance accurately from Tier 0-50 and adds onshore KITAS + hotel SLS permit with lab-cost disclosure", () => {
    const catalog = getLivePtPmaFeeCatalog();
    const bundled = calculatePtPmaYearOneBudget({
      kbliLocationPairs: 2,
      includeVirtualOffice: false,
      investorKitasCount: 0,
      workingKitasCount: 2,
      kitasMode: "onshore",
      compliancePlan: "bundled_tier1",
      sectorPermit: "sls_hotel",
    });
    expect(bundled.hasFloorEstimate).toBe(true);
    expect(bundled.formationSubtotalIdr).toBe(
      catalog.ptPmaSetup + catalog.workingKitasOnshore * 2 + catalog.slsHotelPermit,
    );
    expect(bundled.complianceSubtotalIdr).toBe(catalog.monthlyTaxBundledFloor * 12);
    expect(bundled.formationItems.find((i) => i.id === "sls_hotel")?.note).toContain("55203");
    expect(bundled.formationItems.find((i) => i.id === "sls_hotel")?.note).toContain("pass-through");
    expect(bundled.investmentPlanBaselineIdr).toBe(STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR * 2);

    const basic = calculatePtPmaYearOneBudget({
      kbliLocationPairs: 1,
      includeVirtualOffice: false,
      investorKitasCount: 0,
      workingKitasCount: 0,
      kitasMode: "offshore",
      compliancePlan: "basic_monthly",
      sectorPermit: "slhs",
    });
    expect(basic.complianceSubtotalIdr).toBe(catalog.monthlyTaxBasicFloor * 12);
    expect(basic.formationItems.find((i) => i.id === "slhs")?.note).toContain("pass-through");
  });

  it("clamps invalid counts safely in helper and planner", () => {
    expect(clampPtPmaCount(99, 0, 5)).toBe(5);
    expect(clampPtPmaCount(-5, 1, 5)).toBe(1);
    const res = calculatePtPmaYearOneBudget({
      kbliLocationPairs: -5,
      includeVirtualOffice: false,
      investorKitasCount: 99,
      workingKitasCount: Number.NaN,
      kitasMode: "offshore",
      compliancePlan: "none",
      sectorPermit: "slhs",
    });
    expect(res.clampedKbliLocationPairs).toBe(1);
    expect(res.clampedInvestorKitasCount).toBe(5);
    expect(res.clampedWorkingKitasCount).toBe(0);
    expect(res.paidUpCapitalIdr).toBe(5 * STATUTORY_INVESTOR_KITAS_SHARES_IDR);
    expect(formatIdr(25_000_000)).toBe("IDR 25,000,000");
  });
});

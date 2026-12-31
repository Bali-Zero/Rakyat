import { describe, expect, it } from "vitest";
import { getExactSnapshotPrice, getTierSetFloorPrice } from "@/lib/pricing-snapshot";
import {
  calculatePtPmaYearOneBudget,
  formatIdr,
  getLivePtPmaFeeCatalog,
  STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR,
  STATUTORY_PAID_UP_CAPITAL_IDR,
} from "./pt-pma-cost-planner";

function toIdrNumber(raw: string | null): number {
  expect(raw).toBeTruthy();
  return Number((raw ?? "").replace(/[^\d]/g, ""));
}

describe("pt-pma-cost-planner", () => {
  it("reads every agency SKU dynamically from the live pricing snapshot", () => {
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
    expect(catalog.monthlyTaxFloor).toBe(
      toIdrNumber(
        getTierSetFloorPrice("tax_accounting.monthly_tax_basic", ["Tier 0-50"]),
      ),
    );
  });

  it("separates agency fees from statutory paid-up working capital", () => {
    const catalog = getLivePtPmaFeeCatalog();
    const res = calculatePtPmaYearOneBudget({
      kbliLocationPairs: 1,
      includeVirtualOffice: true,
      investorKitasCount: 1,
      workingKitasCount: 0,
      kitasMode: "offshore",
      compliancePlan: "zero",
      sectorPermit: "none",
    });

    expect(res.formationSubtotalIdr).toBe(
      catalog.ptPmaSetup + catalog.virtualOffice + catalog.investorKitasOffshore,
    );
    expect(res.complianceSubtotalIdr).toBe(
      catalog.annualCompanyZero + catalog.lkpmYearly,
    );
    expect(res.totalServiceFeesIdr).toBe(
      res.formationSubtotalIdr + res.complianceSubtotalIdr,
    );
    expect(res.hasFloorEstimate).toBe(false);
    expect(res.paidUpCapitalIdr).toBe(STATUTORY_PAID_UP_CAPITAL_IDR);
    expect(res.investmentPlanBaselineIdr).toBe(STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR);
    expect(res.totalServiceFeesIdr).toBeLessThan(STATUTORY_PAID_UP_CAPITAL_IDR);
  });

  it("flags floor estimate on operational monthly tax and adds onshore KITAS + sector permits", () => {
    const catalog = getLivePtPmaFeeCatalog();
    const res = calculatePtPmaYearOneBudget({
      kbliLocationPairs: 2,
      includeVirtualOffice: false,
      investorKitasCount: 0,
      workingKitasCount: 2,
      kitasMode: "onshore",
      compliancePlan: "operational_tier1",
      sectorPermit: "sls_villa",
    });

    expect(res.hasFloorEstimate).toBe(true);
    expect(res.formationSubtotalIdr).toBe(
      catalog.ptPmaSetup + catalog.workingKitasOnshore * 2 + catalog.slsVillaPermit,
    );
    expect(res.complianceSubtotalIdr).toBe(
      catalog.monthlyTaxFloor * 12 + catalog.annualTaxCompany + catalog.lkpmYearly,
    );
    expect(res.investmentPlanBaselineIdr).toBe(STATUTORY_INVESTMENT_PLAN_PER_KBLI_IDR * 2);
    expect(res.statutoryNotes.some((n) => n.includes("2 KBLI/location pairs"))).toBe(true);
  });

  it("clamps invalid counts safely and formats IDR cleanly", () => {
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
    expect(res.formationItems.find((i) => i.id === "investor_kitas")?.quantity).toBe(5);
    expect(res.complianceSubtotalIdr).toBe(0);
    expect(formatIdr(25_000_000)).toBe("IDR 25,000,000");
  });
});

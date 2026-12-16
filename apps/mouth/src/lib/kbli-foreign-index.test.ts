import { describe, expect, it } from "vitest";
import { getAllCodes, getCode } from "@/lib/kbli-data.server";
import {
  TOP_50_FOREIGN_KBLI_CODES,
  buildForeignOwnershipIndex,
  deriveForeignOwnershipEntry,
} from "@/lib/kbli-foreign-index";

describe("kbli-foreign-index (canonical dataset, zero mocks)", () => {
  const index = buildForeignOwnershipIndex();
  const allCodes = getAllCodes();
  const allCodeSet = new Set(allCodes.map((c) => c.code));

  it("curates exactly 50 unique 5-digit KBLI 2025 codes present in getAllCodes()", () => {
    expect(TOP_50_FOREIGN_KBLI_CODES).toHaveLength(50);
    expect(new Set(TOP_50_FOREIGN_KBLI_CODES).size).toBe(50);
    for (const code of TOP_50_FOREIGN_KBLI_CODES) {
      expect(code).toMatch(/^\d{5}$/);
      expect(allCodeSet.has(code)).toBe(true);
    }
    expect(index.entries).toHaveLength(50);
  });

  it("computes live summary counters across all 1,559 canonical codes", () => {
    expect(index.summary.totalCodes).toBe(1559);
    expect(index.summary.pmaVerifiedCount).toBe(722);
    expect(index.summary.pmaUnverifiedCount).toBe(837);
    expect(
      index.summary.pmaVerifiedCount + index.summary.pmaUnverifiedCount,
    ).toBe(1559);
    expect(index.summary.ossScopedCount).toBe(1350);
    expect(index.summary.baliClosedCount).toBeGreaterThan(0);
    expect(index.summary.baliRestrictedCount).toBeGreaterThan(0);
    expect(index.summary.datasetLastModified).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("enforces explicit 0% cap on 55203 (TERBATAS / 0%, never 100%)", () => {
    const villa = index.entries.find((e) => e.code === "55203");
    expect(villa).toBeDefined();
    expect(villa?.pmaDisplayStatus).toBe("TERBATAS");
    expect(villa?.pmaMaxForeignDisplay).toContain("0%");
    expect(villa?.pmaMaxForeignDisplay).not.toContain("100%");
    expect(villa?.baliTone).toBe("closed");
  });

  it("withholds unverified PMA claims on 70209 (NOT_VERIFIED / Not verified, never 100%)", () => {
    const consulting = index.entries.find((e) => e.code === "70209");
    expect(consulting).toBeDefined();
    expect(consulting?.pmaDisplayStatus).toBe("NOT_VERIFIED");
    expect(consulting?.pmaMaxForeignDisplay).toBe("Not verified");
    expect(consulting?.pmaMaxForeignDisplay).not.toContain("100%");
  });

  it("enforces explicit 0% on closed TERTUTUP codes and protects unverified caps", () => {
    const filmProd = getCode("59111");
    expect(filmProd).toBeDefined();
    const closedEntry = deriveForeignOwnershipEntry(filmProd!);
    expect(closedEntry.pmaDisplayStatus).toBe("TERTUTUP");
    expect(closedEntry.pmaMaxForeignDisplay).toBe("0% (Closed to PMA)");

    const restaurant = getCode("56101");
    expect(restaurant).toBeDefined();
    const unverifiedCapEntry = deriveForeignOwnershipEntry({
      ...restaurant!,
      pma: { ...restaurant!.pma, capVerified: false },
    });
    expect(unverifiedCapEntry.pmaDisplayStatus).toBe("TERBUKA");
    expect(unverifiedCapEntry.pmaMaxForeignDisplay).toBe("Not verified");
  });

  it("lists every distinct risk tier on multi-tier codes and Not classified when per_skala is empty", () => {
    const brokerage = index.entries.find((e) => e.code === "68210");
    expect(brokerage?.riskTiers).toBe("Rendah / Tinggi / Menengah Tinggi");

    const restaurant = index.entries.find((e) => e.code === "56101");
    expect(restaurant?.riskTiers).toBe("Menengah Rendah / Menengah Tinggi");

    const leasingOwn = index.entries.find((e) => e.code === "68112");
    expect(leasingOwn?.riskTiers).toBe("Not classified");

    const headOffice = getCode("70100");
    expect(headOffice).toBeDefined();
    expect(deriveForeignOwnershipEntry(headOffice!).riskTiers).toBe(
      "Not classified",
    );
  });

  it("frames l4_bali.status as conservative Bali posture with hotel 6,000 m2 qualifier and zero raw enums", () => {
    for (const entry of index.entries) {
      expect(entry.baliPosture).not.toMatch(
        /OK_or_HIGHER_RISK|CHIUSO_|ATTENZIONE_|BLOCCATO_|NON_CLASSIFICABILE/,
      );
      if (entry.baliTone !== "unverified") {
        expect(entry.baliPosture.toLowerCase()).toContain("conservative bali posture");
      }
    }
    for (const hotelCode of ["55101", "55102", "55103"]) {
      const hotel = index.entries.find((e) => e.code === hotelCode);
      expect(hotel?.baliPosture).toContain("6,000 m");
    }

    const sample = getCode("56101")!;
    const restricted100 = deriveForeignOwnershipEntry({
      ...sample,
      pma: { ...sample.pma, status: "restricted", maxForeign: 100, capVerified: true, verificationStatus: "located" },
    });
    expect(restricted100.pmaMaxForeignDisplay).toBe("Conditions apply");
  });
});

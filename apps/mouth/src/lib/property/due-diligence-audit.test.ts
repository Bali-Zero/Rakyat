import { describe, expect, it } from "vitest";
import {
  evaluatePropertyDueDiligence,
  PROPERTY_AUDIT_CHECKS,
  resetZoneDependentChecks,
} from "./due-diligence-audit";

describe("due-diligence-audit", () => {
  it("flags nominee structures and Green Zone/LP2B parcels as DEAL_BREAKER regardless of checked boxes", () => {
    const allIds = new Set(PROPERTY_AUDIT_CHECKS.map((c) => c.id));
    const nominee = evaluatePropertyDueDiligence({ structure: "nominee", zone: "pink_tourism", checkedIds: allIds });
    expect(nominee.verdict).toBe("DEAL_BREAKER");
    expect(nominee.dealBreakers.some((d) => d.includes("UU 5/1960 Arts. 21(1) & 26(2)"))).toBe(true);
    expect(nominee.dealBreakers.some((d) => d.includes("Perda Bali 4/2026"))).toBe(true);
    expect(nominee.dealBreakers.some((d) => d.includes("separately voids nominee PT shareholdings"))).toBe(true);

    const green = evaluatePropertyDueDiligence({ structure: "leasehold", zone: "green_lp2b", checkedIds: allIds });
    expect(green.verdict).toBe("DEAL_BREAKER");
    expect(green.dealBreakers.some((d) => d.includes("Perda Bali 4/2026"))).toBe(true);
  });

  it("requires explicit LP2B/RDTR zoning confirmation and clears zoning_kkpr on zone change", () => {
    const zoningCheck = PROPERTY_AUDIT_CHECKS.find((c) => c.id === "zoning_kkpr");
    expect(zoningCheck?.label).toContain("LP2B");
    expect(zoningCheck?.critical).toBe(true);

    const allIds = new Set(PROPERTY_AUDIT_CHECKS.map((c) => c.id));
    const withoutZoning = new Set([...allIds].filter((id) => id !== "zoning_kkpr"));
    const blockedWithoutLp2b = evaluatePropertyDueDiligence({
      structure: "pt_pma_hgb",
      zone: "pink_tourism",
      checkedIds: withoutZoning,
    });
    expect(blockedWithoutLp2b.verdict).toBe("RESOLVE_BEFORE_DEPOSIT");

    const afterZoneChange = resetZoneDependentChecks(allIds);
    expect(afterZoneChange.has("zoning_kkpr")).toBe(false);
    expect(afterZoneChange.has("bpn_original")).toBe(true);
    const reEval = evaluatePropertyDueDiligence({
      structure: "pt_pma_hgb",
      zone: "yellow_residential",
      checkedIds: afterZoneChange,
    });
    expect(reEval.verdict).toBe("RESOLVE_BEFORE_DEPOSIT");
  });

  it("requires zoning verification and all applicable checks before returning READY_FOR_PPAT", () => {
    const unverifiedZone = evaluatePropertyDueDiligence({
      structure: "pt_pma_hgb",
      zone: "unverified",
      checkedIds: new Set(PROPERTY_AUDIT_CHECKS.map((c) => c.id)),
    });
    expect(unverifiedZone.verdict).toBe("RESOLVE_BEFORE_DEPOSIT");

    const ready = evaluatePropertyDueDiligence({
      structure: "pt_pma_hgb",
      zone: "pink_tourism",
      checkedIds: new Set(PROPERTY_AUDIT_CHECKS.map((c) => c.id)),
    });
    expect(ready.verdict).toBe("READY_FOR_PPAT");
    expect(ready.applicableChecks.some((c) => c.id === "extension_formula")).toBe(false);
    expect(ready.applicableChecks.some((c) => c.id === "kbli_oss_match")).toBe(true);
  });
});

import { describe, expect, it } from "vitest";
import { isR19Route } from "./routePolicy";

describe("R19 public presentation boundary", () => {
  it.each([
    "/",
    "/id",
    "/it",
    "/ru",
    "/fr",
    "/news",
    "/team/",
    "/v",
    "/v/activity-code-trap",
    "/v/the-bali-firm-ep01-part1-zero-sales",
    "/id/tax-legal/example",
    "/it/visas/example",
    "/fr/business/example",
    "/ru/property/example",
    "/contact",
    "/services",
    "/services/visa",
    "/services/compliance",
    "/visas",
    "/visas/example",
    "/visas/page/2",
    "/property/example",
    "/property/eligibility",
    "/property",
    "/property/",
    "/tech/example",
    "/taxes/example",
    "/privacy",
    "/terms",
    "/cookies",
    "/about",
    "/careers",
    "/press",
  ])("converts %s", (path) => {
    expect(isR19Route(path)).toBe(true);
  });
  it.each([
    "/v2",
    "/v2/news",
    "/v/a/b",
    "/id/unknown/x",
    "/visa-oracle",
    "/visa/second-home/studio",
    "/visa",
    "/kbli",
    "/taxes/gap",
    "/portal",
    "/login",
    "/unknown",
    "/visas/example/2",
    "/unknown/page/2",
    "/services/visa/engine",
    "/v2/privacy",
    "/v2/terms",
    "/v2/cookies",
    "/v2/company/about",
    "/v2/company/careers",
    "/v2/company/press",
  ])("preserves %s", (path) => {
    expect(isR19Route(path)).toBe(false);
  });
});

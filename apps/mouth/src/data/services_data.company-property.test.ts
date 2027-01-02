import { describe, expect, it } from "vitest";

import { SERVICES_DATA } from "./services_data";
import { getExactSnapshotPrice } from "@/lib/pricing-snapshot";

describe("/services company, property & tax SSOT alignment", () => {
  it("wires PT PMA Setup and Alcohol License (SKPL / NPPBKC) to exact SSOT prices", () => {
    const pma = SERVICES_DATA.company.packages.find(
      (pkg) => pkg.name === "PT PMA Setup",
    );
    expect(pma?.livePriceCategory).toBe("company_services");
    expect(pma?.livePriceKey).toBe("New Company (PT PMA)");
    expect(
      getExactSnapshotPrice(pma!.livePriceCategory!, pma!.livePriceKey!),
    ).toBe("25.000.000 IDR");

    const alcohol = SERVICES_DATA.company.packages.find(
      (pkg) => pkg.name === "Alcohol License (SKPL / NPPBKC)",
    );
    expect(alcohol?.livePriceCategory).toBe("company_services");
    expect(alcohol?.livePriceKey).toBe("Alcohol License — Golongan A + B + C");
    expect(
      getExactSnapshotPrice(
        alcohol!.livePriceCategory!,
        alcohol!.livePriceKey!,
      ),
    ).toBe("12.000.000 IDR");

    const slhs = SERVICES_DATA.company.packages.find(
      (pkg) => pkg.name === "SLHS (Hygiene Certificate)",
    );
    expect(slhs?.livePriceCategory).toBe("company_services");
    expect(slhs?.livePriceKey).toBe(
      "SLHS (Sertifikat Laik Higiene Sanitasi)",
    );
    expect(
      getExactSnapshotPrice(slhs!.livePriceCategory!, slhs!.livePriceKey!),
    ).toBe("10.000.000 IDR");
  });

  it("excludes retired SKLD / standalone re-entry, auto-tax-resident, and 80y Hak Sewa myths", () => {
    const visaIncluded = SERVICES_DATA.visa.included.join(" ");
    expect(visaIncluded).not.toContain("SKLD");
    expect(visaIncluded).not.toContain("Re-entry permit arrangement");

    const taxText = JSON.stringify(SERVICES_DATA.tax);
    expect(taxText).not.toContain("automatically tax residents");
    expect(taxText).not.toContain("KITAS holders must file taxes");
    expect(taxText).toContain("more than 183 days");
    expect(taxText).toContain("Double Taxation Agreement");

    const propText = JSON.stringify(SERVICES_DATA.property);
    expect(propText).not.toContain("Hak Sewa up to 80 years");
    expect(propText).not.toContain("can lease (up to 80 years total)");
    expect(propText).toContain("25-30 years initial term");
  });

  it("states PP 18/2021 80-year HGB and PP 16/2021 PBG/SLF via SIMBG", () => {
    const hgbFaq = SERVICES_DATA.property.faqs.find((f) =>
      f.question.includes("Hak Guna Bangunan"),
    );
    expect(hgbFaq?.answer).toContain("80 years");
    expect(hgbFaq?.answer).toMatch(/30.*20.*30/);

    const pbgFaq = SERVICES_DATA.property.faqs.find((f) =>
      f.question.includes("IMB and PBG"),
    );
    expect(pbgFaq?.answer).toContain("SIMBG");
    expect(pbgFaq?.answer).toContain("SLF");
  });

  it("states PMK 81/2024 monthly tax deadlines (15th payment, 20th filing, end of following month PPN)", () => {
    const deadlineFaq = SERVICES_DATA.tax.faqs.find((f) =>
      f.question.includes("tax filing deadline"),
    );
    expect(deadlineFaq?.answer).toContain("15th");
    expect(deadlineFaq?.answer).toContain("20th");
    expect(deadlineFaq?.answer).toContain("end of the following month");
  });

  it("enforces 2027 factual rules for E33G, E28A UU 27/2026, Bali virtual office prudence, Hak Sewa BPN, and SKPL/NPPBKC", () => {
    const e33gFaq = SERVICES_DATA.visa.faqs.find((f) =>
      f.question.includes("E33G"),
    );
    expect(e33gFaq?.answer).not.toContain("employers/clients");
    expect(e33gFaq?.answer).toContain("formal employment contract");

    const rptkaFaq = SERVICES_DATA.visa.faqs.find((f) =>
      f.question.includes("RPTKA"),
    );
    expect(rptkaFaq?.answer).toContain("UU 27/2026");

    const voFaq = SERVICES_DATA.company.faqs.find((f) =>
      f.question.includes("physical office"),
    );
    expect(voFaq?.answer).not.toContain("solutions that meet legal requirements");
    expect(voFaq?.answer).toContain("not settled");
    expect(voFaq?.answer).toContain("DPMPTSP");

    const leasehold = SERVICES_DATA.property.packages.find((pkg) =>
      pkg.name.includes("Hak Sewa"),
    );
    expect(leasehold?.features.join(" ")).not.toContain(
      "Registration at land office",
    );
    expect(leasehold?.features.join(" ")).toContain("not BPN-registered");

    expect(JSON.stringify(SERVICES_DATA.company)).not.toContain("NPBBKC");
  });
});

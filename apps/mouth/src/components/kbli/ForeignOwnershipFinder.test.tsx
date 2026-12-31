import { fireEvent, render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  buildAllForeignOwnershipEntries,
  buildForeignOwnershipIndex,
} from "@/lib/kbli-foreign-index";
import { ForeignOwnershipFinder } from "./ForeignOwnershipFinder";

describe("ForeignOwnershipFinder (1,559-code KBLI 2025 + BPS 2020 crosswalk)", () => {
  const { entries: featuredEntries } = buildForeignOwnershipIndex();
  const allEntries = buildAllForeignOwnershipEntries();

  it("exposes all 1,559 canonical KBLI 2025 codes with BPS 2020 crosswalk ancestry", () => {
    expect(allEntries).toHaveLength(1559);
    const villa = allEntries.find((e) => e.code === "55203");
    expect(villa?.kbli2020Ancestors).toContain("55193");
    expect(villa?.pmaDisplayStatus).toBe("TERBATAS");
    expect(villa?.pmaMaxForeignDisplay).toContain("0%");
  });

  it("renders Top 50 codes in initial SSR HTML without JS and links /services/company", () => {
    const html = renderToStaticMarkup(
      <ForeignOwnershipFinder
        featuredEntries={featuredEntries}
        allEntries={allEntries}
      />,
    );
    expect(html).toContain('href="/kbli/55203"');
    expect(html).toContain("55193");
    expect(html).toContain('href="/services/company"');
    expect(html).not.toMatch(
      /OK_or_HIGHER_RISK|CHIUSO_|ATTENZIONE_|BLOCCATO_|NON_CLASSIFICABILE/,
    );
  });

  it("finds KBLI 2025 code 55203 when searching legacy KBLI 2020 code 55193", () => {
    render(
      <ForeignOwnershipFinder
        featuredEntries={featuredEntries}
        allEntries={allEntries}
      />,
    );
    const search = screen.getByLabelText(
      /Search KBLI 2025, Legacy KBLI 2020 Code, or Activity/i,
    );
    fireEvent.change(search, { target: { value: "55193" } });
    expect(screen.getByRole("link", { name: "55203" })).toBeInTheDocument();
  });

  it("filters full 1,559-code corpus by TERTUTUP status and surfaces non-featured closed codes like 59111", () => {
    render(
      <ForeignOwnershipFinder
        featuredEntries={featuredEntries}
        allEntries={allEntries}
      />,
    );
    const pmaSelect = screen.getByLabelText(/National PMA Status/i);
    fireEvent.change(pmaSelect, { target: { value: "TERTUTUP" } });
    expect(screen.getByRole("link", { name: "59111" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "56101" })).toBeNull();
  });
});

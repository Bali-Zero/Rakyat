import { fireEvent, render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  buildAllForeignOwnershipEntries,
  buildForeignOwnershipIndex,
  toFinderRow,
} from "@/lib/kbli-foreign-index";
import { generateMetadata as generatePageMetadata } from "@/app/kbli/foreign-ownership-index/page";
import { ForeignOwnershipFinder } from "./ForeignOwnershipFinder";

describe("ForeignOwnershipFinder (1,559-code KBLI 2025 + BPS 2020 crosswalk)", () => {
  const { entries: featuredEntries } = buildForeignOwnershipIndex();
  const allEntries = buildAllForeignOwnershipEntries();
  const featuredRows = featuredEntries.map(toFinderRow);
  const allRows = allEntries.map(toFinderRow);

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
        featuredEntries={featuredRows}
        allEntries={allRows}
      />,
    );
    expect(html).toContain('href="/kbli/55203"');
    expect(html).toContain("55193");
    expect(html).toContain('href="/services/company"');
    expect(html).toContain('aria-live="polite"');
    expect(html).not.toMatch(
      /OK_or_HIGHER_RISK|CHIUSO_|ATTENZIONE_|BLOCCATO_|NON_CLASSIFICABILE/,
    );
  });

  it("strips unused section and sectionName fields via toFinderRow and exposes OG/Twitter metadata", async () => {
    const pageMetadata = await generatePageMetadata();
    const row = toFinderRow(featuredEntries[0]);
    expect("section" in row).toBe(false);
    expect("sectionName" in row).toBe(false);

    const ogImages = Array.isArray(pageMetadata.openGraph?.images)
      ? pageMetadata.openGraph.images
      : [];
    expect(JSON.stringify(ogImages)).toContain("/static/og-image.jpg");
    // Omitting bare twitter.images lets Next.js inherit full openGraph.images (incl. twitter:image:alt/width/height).
    expect(pageMetadata.twitter).not.toHaveProperty("images");
    expect(pageMetadata.openGraph?.description).toContain("1,559");
  });

  it("surfaces a matched legacy 2020 code even when a KBLI 2025 code has more than 3 ancestors", () => {
    const multiAncestor = allRows.find((e) => e.kbli2020Ancestors.length > 3);
    expect(multiAncestor).toBeDefined();
    const fourthCode = multiAncestor!.kbli2020Ancestors[3];
    render(
      <ForeignOwnershipFinder
        featuredEntries={featuredRows}
        allEntries={allRows}
      />,
    );
    const search = screen.getByLabelText(
      /Search KBLI 2025, Legacy KBLI 2020 Code, or Activity/i,
    );
    fireEvent.change(search, { target: { value: fourthCode } });
    expect(screen.getByRole("link", { name: multiAncestor!.code })).toBeInTheDocument();
    expect(screen.getAllByText(new RegExp(fourthCode)).length).toBeGreaterThan(0);
  });

  it("filters all 0%-capped codes (both TERTUTUP and 0% TERBATAS like 55203) and resets via Top 50 Featured", () => {
    render(
      <ForeignOwnershipFinder
        featuredEntries={featuredRows}
        allEntries={allRows}
      />,
    );
    const pmaSelect = screen.getByLabelText(/National PMA Status/i);
    fireEvent.change(pmaSelect, { target: { value: "ZERO_CAP" } });
    expect(screen.getByRole("link", { name: "55203" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "56101" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /Top 50 Featured/i }));
    expect(screen.getByRole("link", { name: "56101" })).toBeInTheDocument();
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

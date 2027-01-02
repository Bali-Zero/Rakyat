import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { getPricingSnapshotEntry } from "@/lib/pricing-snapshot";
import LayananPlaybookPage from "./page";
import { PLAYBOOK_SERVICES_2027 } from "./_lib/playbook-data";

describe("Playbook Layanan 2027 (/layanan)", () => {
  it("renders all 20 verified 2027 service cards", () => {
    render(<LayananPlaybookPage />);
    expect(
      screen.getByRole("heading", { name: "Playbook Layanan 2027" }),
    ).toBeInTheDocument();
    expect(PLAYBOOK_SERVICES_2027).toHaveLength(20);
    expect(
      screen.getByText(/Menampilkan 20 dari 20 layanan terverifikasi 2027/),
    ).toBeInTheDocument();
  });

  it("maps every referenced SKU to a real entry in bali-zero-prices.json", () => {
    for (const card of PLAYBOOK_SERVICES_2027) {
      for (const sku of card.skus) {
        const entry = getPricingSnapshotEntry(sku.category, sku.key);
        expect(
          entry,
          `Missing live pricing entry for ${card.id}: ${sku.category} / ${sku.key}`,
        ).toBeDefined();
      }
    }
  });

  it("filters instantly by search keyword including legacy terms and new 2026 laws", () => {
    render(<LayananPlaybookPage />);
    const input = screen.getByRole("searchbox", {
      name: "Cari layanan di Playbook 2027",
    });

    fireEvent.change(input, { target: { value: "Perpres 117" } });
    expect(screen.getByText(/Working KITAS \(E23\)/)).toBeInTheDocument();
    expect(screen.getByText(/SKTT, Lapor Lahir Bayi WNA/)).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "SLHS" } });
    expect(screen.getByText(/Menampilkan 1 dari 20 layanan/)).toBeInTheDocument();
    expect(
      screen.getByText(/SLHS \(F&B\), SLS \(Vila\/Hotel\)/),
    ).toBeInTheDocument();
  });

  it("filters by category pill and expands card details on click", () => {
    render(<LayananPlaybookPage />);
    fireEvent.click(screen.getByRole("button", { name: /Pajak & CoreTax/ }));
    expect(screen.getByText(/Menampilkan 1 dari 20 layanan/)).toBeInTheDocument();

    const trigger = screen.getByRole("button", {
      name: /Pajak Bulanan & Tahunan, CoreTax DJP, NPWP & LKPM/,
    });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/PER-3\/PJ\/2026 Pasal 3–8/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Salin daftar dokumen/ }),
    ).toBeInTheDocument();
  });
});

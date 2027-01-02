import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";
import React from "react";

let mockLang = "en";
vi.mock("@/hooks/useLanguage", () => ({
  useLanguage: () => ({ language: mockLang }),
}));

import { DOCUMENT_TYPE_OPTIONS } from "@/lib/types/required-documents";
import DocumentTypePicker, {
  DOCUMENT_TYPES,
  documentTypeLabel,
} from "./DocumentTypePicker";

describe("DocumentTypePicker", () => {
  beforeEach(() => {
    mockLang = "en";
  });
  it("shows every stored type as a tile at once, nothing behind a toggle", () => {
    render(<DocumentTypePicker value="" onPick={vi.fn()} />);
    for (const o of DOCUMENT_TYPE_OPTIONS) {
      expect(screen.getByTestId(`doc-type-${o.value}`)).toBeTruthy();
    }
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.queryByText(/More document types/)).toBeNull();
  });

  it("puts the common types in their own first group", () => {
    render(<DocumentTypePicker value="" onPick={vi.fn()} />);
    const common = screen.getByTestId("doc-type-common");
    expect(within(common).getByTestId("doc-type-passport")).toBeTruthy();
    expect(within(common).queryByTestId("doc-type-sk_kemenkumham")).toBeNull();
    expect(
      within(screen.getByTestId("doc-type-rest")).getByTestId(
        "doc-type-sk_kemenkumham",
      ),
    ).toBeTruthy();
  });

  it("keeps the stored values: one face per DOCUMENT_TYPE_OPTIONS entry", () => {
    expect(DOCUMENT_TYPES.map((t) => t.value)).toEqual(
      DOCUMENT_TYPE_OPTIONS.map((o) => o.value),
    );
    expect(documentTypeLabel("nib")).not.toBe("Document");
    expect(documentTypeLabel("unknown_type")).toBe("Document");
  });

  it("search narrows the grid by plain words and local terms", () => {
    render(<DocumentTypePicker value="" onPick={vi.fn()} />);
    fireEvent.change(screen.getByTestId("doc-type-search"), {
      target: { value: "akta" },
    });
    expect(screen.getByTestId("doc-type-deed_of_establishment")).toBeTruthy();
    expect(screen.queryByTestId("doc-type-passport")).toBeNull();
    // Other is always reachable.
    expect(screen.getByTestId("doc-type-other")).toBeTruthy();

    fireEvent.change(screen.getByTestId("doc-type-search"), {
      target: { value: "zzzz" },
    });
    expect(screen.getByTestId("doc-type-no-match")).toBeTruthy();
  });

  it("the info button opens a panel that explains the type and can choose it", () => {
    const onPick = vi.fn();
    render(<DocumentTypePicker value="" onPick={onPick} />);
    expect(screen.queryByTestId("doc-type-info-panel")).toBeNull();
    fireEvent.click(screen.getByTestId("doc-type-info-sk_kemenkumham"));
    const panel = screen.getByTestId("doc-type-info-panel");
    expect(panel.textContent).toContain("Ministry of Law");
    expect(onPick).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("doc-type-info-choose"));
    expect(onPick).toHaveBeenCalledWith("sk_kemenkumham");
  });

  it("clicking a tile picks it", () => {
    const onPick = vi.fn();
    render(<DocumentTypePicker value="" onPick={onPick} />);
    fireEvent.click(screen.getByTestId("doc-type-npwp"));
    expect(onPick).toHaveBeenCalledWith("npwp");
  });

  it("shows Kemenkum (ex Kemenkumham) label and retains legacy search keywords", () => {
    render(<DocumentTypePicker value="" onPick={vi.fn()} />);
    expect(screen.getByTestId("doc-type-sk_kemenkumham").textContent).toContain(
      "SK Kemenkum (ex Kemenkumham)",
    );
    fireEvent.change(screen.getByTestId("doc-type-search"), {
      target: { value: "kemenkumham" },
    });
    expect(screen.getByTestId("doc-type-sk_kemenkumham")).toBeTruthy();
  });

  it("localizes labels, headings, and search results in IT", () => {
    mockLang = "it";
    render(<DocumentTypePicker value="" onPick={vi.fn()} />);
    expect(screen.getByText("Più comuni")).toBeTruthy();
    expect(screen.getByTestId("doc-type-passport").textContent).toContain(
      "Passaporto",
    );
    fireEvent.change(screen.getByTestId("doc-type-search"), {
      target: { value: "kemenkumham" },
    });
    expect(screen.getByTestId("doc-type-sk_kemenkumham")).toBeTruthy();
  });
});

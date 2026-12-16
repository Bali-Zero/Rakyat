import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import type { ClientDocument, ClientProfile } from "@/lib/api/crm/crm.types";
import { ImmigrationTab } from "./ImmigrationTab";
import { VisaCard } from "./VisaCard";
import { permitLine } from "./header-facts";
import { buildLedger } from "./attention";
import { isImmigrationDocument } from "./immigration-doc-type";
import { pickCurrentVisa } from "./pickCurrentVisa";

vi.mock("@/lib/api", () => ({
  api: {
    post: vi.fn(),
    crm: { getClientRecap: vi.fn().mockResolvedValue(null) },
  },
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("./AiSummaryCard", () => ({ AiSummaryCard: () => null }));
afterEach(() => cleanup());

const day = "2026-12-16";
const permit = {
  id: 12,
  client_id: 7,
  document_type: "visa",
  document_category: "immigration",
  file_name: "scan.pdf",
  status: "active",
  created_at: "2026-11-06",
  issue_date: "2026-11-05",
  expiry_date: "2027-05-14",
  permit_family: "itk",
  permit_code: "D12",
  permit_stay_index: "2B15",
  permit_label: "D12 — Pre-Investment (Multiple Entry)",
  permit_number: "TEST00001",
  permit_sponsor: "PT EXAMPLE",
  permit_address: "TEST STREET EXAMPLE CITY",
  ocr_status: "completed",
} as ClientDocument;

function show(doc: ClientDocument) {
  const props = {
    clientId: 7,
    documents: [doc],
    day,
    onRefresh: vi.fn(),
    formatDate: String,
  };
  return render(
    <>
      <VisaCard
        {...props}
        client={{ id: 7 } as ClientProfile["client"]}
        activePractices={[]}
        formatCurrency={String}
      />
      <ImmigrationTab {...props} onAddClick={vi.fn()} onEditClick={vi.fn()} />
    </>,
  );
}

it("shows the same indexed document and holder fields on both surfaces without posting", () => {
  show(permit);
  for (const text of [
    "D12 · Pre-Investment",
    "TEST00001",
    "PT EXAMPLE",
    "TEST STREET EXAMPLE CITY",
  ]) {
    expect(screen.getAllByText(text).length).toBeGreaterThanOrEqual(2);
  }
  expect(api.post).not.toHaveBeenCalled();
});

it("uses a review state instead of a generic document type, including for an already dated file", () => {
  const doc = {
    ...permit,
    permit_label: undefined,
    permit_code: undefined,
    ocr_status: "review",
  };
  expect(permitLine([doc], day)).toBe("Visa index needs review");
  show(doc);
  expect(
    screen.getAllByText("Visa index needs review").length,
  ).toBeGreaterThanOrEqual(2);
  expect(api.post).not.toHaveBeenCalled();
});

it("keeps the grant deadline separate from permission to stay", () => {
  const grant = {
    ...permit,
    permit_family: "evisa",
    document_type: "evisa",
    expiry_date: undefined,
    entry_deadline: "2027-01-09",
    file_id: "synthetic-drive-grant",
  } as ClientDocument;
  show(grant);
  expect(buildLedger([], [grant], Date.parse(day)).rows[0].title).toContain(
    "use for entry before",
  );
  expect(
    screen.getAllByText(/Use for entry before/).length,
  ).toBeGreaterThanOrEqual(2);
  expect(screen.queryByText(/Days to expiry/)).toBeNull();
  expect(screen.queryByText(/Days on this permit/)).toBeNull();
  expect(screen.queryByTestId("visa-extract-dates")).toBeNull();
});

it("a re-entry permit cannot displace the indexed stay", () => {
  const imk = {
    ...permit,
    id: 99,
    permit_family: "merp",
    permit_code: "C1",
    permit_label: "C1 — Tourism",
    expiry_date: "2029-01-01",
  };
  expect(permitLine([imk, permit], day)).toBe("D12 · Pre-Investment");
});

it("keeps delayed reads queued without exposing manual extraction", () => {
  const doc = {
    ...permit,
    file_id: "synthetic-drive-waiting",
    permit_label: undefined,
    permit_code: undefined,
    ocr_status: "pending",
    permit_reading: true,
    permit_delayed: true,
  };
  show(doc);
  expect(
    screen.getAllByText("Queued for visa reading").length,
  ).toBeGreaterThanOrEqual(2);
  expect(screen.queryByTestId("visa-extract-dates")).toBeNull();
  expect(api.post).not.toHaveBeenCalled();
});

it.each([
  ["other", "kitas", undefined],
  ["document", "kitap", undefined],
  ["misc_document", "evisa", undefined],
  ["", "itk", undefined],
  ["other", "kitas", "other"],
] as const)(
  "shows the resolved %s / %s after intake on both views",
  (type, family, category) => {
    const doc = {
      ...permit,
      document_type: type,
      document_category: category,
      permit_family: family,
    } as ClientDocument;
    expect(isImmigrationDocument(doc)).toBe(true);
    expect(pickCurrentVisa([doc], day)).toBe(doc);
    show(doc);
    expect(
      screen.getAllByText("D12 · Pre-Investment").length,
    ).toBeGreaterThanOrEqual(2);
  },
);

it("never promotes a passport, family, void or standalone re-entry record", () => {
  const doc = {
    ...permit,
    document_type: "other",
    document_category: undefined,
  };
  const passport = { ...doc, document_type: "passport" };
  expect(isImmigrationDocument(passport)).toBe(false);
  expect(isImmigrationDocument({ ...doc, permit_family: "merp" })).toBe(true);
  for (const candidate of [
    passport,
    { ...doc, family_member_id: 8 },
    { ...doc, status: "rejected" },
    { ...doc, permit_family: "merp" },
  ]) {
    expect(pickCurrentVisa([candidate as ClientDocument], day)).toBeUndefined();
  }
});

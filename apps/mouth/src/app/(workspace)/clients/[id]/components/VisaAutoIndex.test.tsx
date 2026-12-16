import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { familyPermit } from "./familyValidity";
import type {
  ClientDocument,
  ClientProfile,
  FamilyMember,
} from "@/lib/api/crm/crm.types";
import { permitFact } from "./overview-brief";
import { ImmigrationTab, isRenewable } from "./ImmigrationTab";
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

function show(doc: ClientDocument, ...other: ClientDocument[]) {
  const props = {
    clientId: 7,
    documents: [doc, ...other],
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
  expect(screen.getByTestId("visa-card-title")).toHaveTextContent(/^ITK$/);
  expect(screen.getAllByText("Address on permit")).toHaveLength(2);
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

it("shows the complete stay index alongside its product on both tabs only after verification", () => {
  const confirmed = { ...permit, permit_kind: "itk" } as ClientDocument;
  show(confirmed);
  expect(screen.getAllByText("D122B15")).toHaveLength(2);
  expect(
    screen.getAllByText("D12 · Pre-Investment").length,
  ).toBeGreaterThanOrEqual(2);
  cleanup();
  show({ ...confirmed, ocr_status: "review" });
  expect(screen.queryByText("D122B15")).toBeNull();
  cleanup();
  show({
    ...confirmed,
    permit_family: "evisa",
    permit_kind: "evisa",
    entry_deadline: "2027-01-01",
  });
  expect(screen.queryByText("D122B15")).toBeNull();
});

it("never displays a practice start date as a document issue date while reading", () => {
  const props = {
    clientId: 7,
    client: { id: 7 } as ClientProfile["client"],
    activePractices: [
      {
        practice_type_code: "visa",
        status: "in_progress",
        start_date: "2026-03-19",
      },
    ] as ClientProfile["practices"],
    formatDate: String,
    formatCurrency: String,
    day,
    onRefresh: vi.fn(),
  };
  const { rerender } = render(<VisaCard {...props} documents={[]} />);
  expect(screen.getByText("2026-03-19")).toBeInTheDocument();
  const reading = {
    ...permit,
    issue_date: undefined,
    permit_reading: true,
    ocr_status: "pending",
  };
  rerender(<VisaCard {...props} documents={[reading]} />);
  expect(screen.queryByText("2026-03-19")).toBeNull();
  rerender(<VisaCard {...props} documents={[permit]} />);
  expect(screen.getByText("2026-11-05")).toBeInTheDocument();
});

it("uses a review state instead of a generic document type, including for an already dated file", () => {
  const doc = {
    ...permit,
    permit_label: undefined,
    permit_code: undefined,
    file_id: "synthetic-file-review",
    ocr_status: "review",
  };
  expect(permitLine([doc], day)).toBe("Visa index needs review");
  show(doc);
  expect(
    screen.getByRole("button", { name: "Retry reading this document" }),
  ).toBeEnabled();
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
  expect(screen.getByTestId("visa-card-title")).toHaveTextContent(/^e-Visa$/);
  expect(buildLedger([], [grant], Date.parse(day)).rows[0].title).toContain(
    "entry deadline",
  );
  expect(screen.getAllByText(/Entry deadline/).length).toBeGreaterThanOrEqual(
    2,
  );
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

it.each(["pending", "review"])(
  "holds a prefilled date apart from stay validity on a %s upload",
  (status) => {
    const doc: ClientDocument = {
      ...permit,
      id: 96,
      issue_date: undefined,
      expiry_date: "2027-01-19",
      permit_family: undefined,
      permit_code: undefined,
      permit_label: undefined,
      ocr_status: status,
      permit_tracked: true,
      permit_reading: status === "pending",
    };
    show(doc);
    expect(screen.queryByText(/Days to expiry/)).toBeNull();
    expect(screen.queryByText("Current permit")).toBeNull();
    expect(screen.getAllByText("2027-01-19")).toHaveLength(2);
    expect(isRenewable(doc, day)).toBe(false);
    expect(permitFact([doc], [], Date.parse(day)).days).toBeNull();
    expect(buildLedger([], [doc], Date.parse(day)).rows[0].word).toBe(
      status === "pending" ? "Reading" : "Review",
    );
    const holder = { id: 9 } as FamilyMember;
    const own = { ...doc, family_member_id: 9 };
    expect(familyPermit(holder, [own], day).expiry).toBeNull();
    expect(
      familyPermit({ ...holder, visa_expiry: "2028-01-01" }, [own], day).expiry,
    ).toBe("2028-01-01");
    cleanup();
    const stay: ClientDocument = {
      ...permit,
      permit_kind: "itk",
      expiry_date: "2027-01-01",
    };
    expect(pickCurrentVisa([doc, stay], day)).toBe(stay);
    show(stay, doc);
    expect(screen.getByTestId("visa-permit-name").textContent).toBe(
      "D12 · Pre-Investment",
    );
    expect(screen.getByText("Days to expiry")).toBeInTheDocument();
    const state =
      status === "pending" ? "Reading visa index…" : "Visa index needs review";
    expect(screen.getAllByText(state).length).toBeGreaterThanOrEqual(2);
  },
);

it("shows queued neutral files on both tabs before their type is available", () => {
  const doc: ClientDocument = {
    ...permit,
    document_type: "other",
    document_category: undefined,
    permit_family: undefined,
    permit_code: undefined,
    permit_label: undefined,
    ocr_status: "pending",
    permit_tracked: true,
    permit_reading: true,
  };
  expect(isImmigrationDocument(doc)).toBe(true);
  expect(pickCurrentVisa([doc], day)).toBe(doc);
  show(doc);
  expect(
    screen.getAllByText("Reading visa index…").length,
  ).toBeGreaterThanOrEqual(2);
  expect(api.post).not.toHaveBeenCalled();
});

it("keeps a verified active stay current across practices and a later grant", () => {
  const stay: ClientDocument = {
    ...permit,
    permit_kind: "itk",
    practice_id: 14,
  };
  const grant: ClientDocument = {
    ...permit,
    id: 94,
    permit_code: "C1",
    permit_label: "C1 — Tourism",
    permit_kind: "evisa",
    permit_family: "evisa",
    practice_id: 19,
    issue_date: "2026-12-01",
    created_at: "2026-12-05",
    entry_deadline: "2027-08-18",
    expiry_date: "2027-08-18",
  };
  const previous: ClientDocument = {
    ...stay,
    id: 55,
    subfolder: "Previous Visa ",
    expiry_date: "2027-10-08",
  };
  expect(pickCurrentVisa([previous], day)).toBeUndefined();
  expect(pickCurrentVisa([grant, stay, previous], day)).toBe(stay);
  expect(pickCurrentVisa([stay, grant], day)).toBe(stay);
  expect(pickCurrentVisa([grant, stay], "2027-06-10")).toBe(grant);
  show(stay, grant, previous);
  expect(screen.getByTestId("visa-permit-name").textContent).toBe(
    "D12 · Pre-Investment",
  );
  expect(screen.getAllByText(/Entry deadline/).length).toBeGreaterThan(0);
});

it("never counts an entry deadline as stay expiry even when the upload had a date", () => {
  const doc: ClientDocument = {
    ...permit,
    permit_kind: "evisa",
    permit_family: "evisa",
    entry_deadline: permit.expiry_date,
  };
  show(doc);
  expect(screen.getAllByText(/Entry deadline/).length).toBeGreaterThanOrEqual(
    2,
  );
  expect(screen.queryByText(/Days to expiry/)).toBeNull();
  expect(screen.queryByText(/Days on this permit/)).toBeNull();
  expect(screen.queryByText("Expires")).toBeNull();
});

it("keeps the IMK visible on both views without creating a current stay", () => {
  const imk: ClientDocument = {
    ...permit,
    id: 31,
    permit_family: "merp",
    permit_kind: "imk",
    permit_number: "REENTRY001",
  };
  expect(pickCurrentVisa([imk], day)).toBeUndefined();
  show(imk, {
    ...imk,
    id: 32,
    family_member_id: 9,
    permit_number: "FAMILY002",
  });
  expect(screen.getByTestId("visa-card-title")).toHaveTextContent(/^IMK$/);
  expect(screen.getAllByText(/REENTRY001/).length).toBeGreaterThanOrEqual(2);
  expect(screen.queryByText(/FAMILY002/)).toBeNull();
  expect(
    screen.getAllByText(/D12 · Pre-Investment/).length,
  ).toBeGreaterThanOrEqual(2);
  expect(screen.queryByText(/Days on this permit/)).toBeNull();
});

it("keeps the document's second re-entry date distinct from stay expiry", () => {
  const itas: ClientDocument = {
    ...permit,
    permit_kind: "itas",
    permit_family: "kitas",
    permit_code: "E28A",
    permit_label: "E28A — Investor KITAS",
    reentry_expiry_date: "2027-03-21",
  };
  show(itas);
  expect(screen.getAllByText("2027-03-21").length).toBeGreaterThanOrEqual(2);
  expect(
    screen.getAllByText("E28A · Investor KITAS").length,
  ).toBeGreaterThanOrEqual(2);
});

it.each(["D12", "C1", "E28A", "F4"])(
  "retains a known %s without a generic label",
  (code) => {
    const doc: ClientDocument = {
      ...permit,
      permit_code: code,
      permit_label: "Visa",
    };
    expect(permitLine([doc], day)).toBe(code);
    show(doc);
    expect(screen.getAllByText(code).length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText(/^visa$/i)).toBeNull();
  },
);

it("distinguishes a family-only classification from an index", () => {
  const doc: ClientDocument = {
    ...permit,
    permit_tracked: true,
    document_type: "ITK",
    permit_label: "Visit stay permit",
    permit_code: undefined,
  };
  expect(permitLine([doc], day)).toMatch(/index needs review/i);
});

it("keeps a dependent's indexed grant out of the stay countdown and principal", () => {
  const grant: ClientDocument = {
    ...permit,
    permit_kind: "evisa",
    family_member_id: 9,
    permit_family: "evisa",
    entry_deadline: "2027-01-09",
    expiry_date: "2027-01-09",
    permit_tracked: true,
  };
  const holder = { id: 9, current_visa_type: "VISA" } as FamilyMember;
  const facts = familyPermit(holder, [grant], day);
  expect(facts.label).toBe("D12 · Pre-Investment");
  expect(facts.entryDeadline).toBe("2027-01-09");
  expect(facts.expiry).toBeNull();
  expect(facts.urgent).toBe(false);
  expect(pickCurrentVisa([grant], day)).toBeUndefined();
  const edited = familyPermit(
    { ...holder, current_visa_type: "E28A", visa_expiry: "2028-01-01" },
    [grant],
    day,
  );
  expect(edited.expiry).toBe("2028-01-01");
  expect(edited.label).toBe("E28A");
  expect(edited.entryDeadline).toBeUndefined();
});

it("keeps a dated legacy ITK when a later entry grant arrives on another practice", () => {
  const stay = { ...permit, practice_id: 11 };
  const entry: ClientDocument = {
    ...permit,
    id: 112,
    practice_id: 12,
    permit_number: "GRANT002",
    permit_kind: "evisa",
    permit_family: "evisa",
    permit_code: "C1",
    permit_label: "C1 — Tourism",
    issue_date: "2026-12-11",
    created_at: "2026-12-14",
    entry_deadline: "2027-07-21",
  };
  expect(pickCurrentVisa([entry, stay], day)).toBe(stay);
  expect(pickCurrentVisa([stay, entry], day)).toBe(stay);
  expect(pickCurrentVisa([stay, entry], "2027-06-01")).toBe(entry);
});

it("does not start a stay countdown for a dated e-Visa being read", () => {
  const entry: ClientDocument = {
    ...permit,
    document_type: "e_visa",
    permit_family: undefined,
    permit_code: undefined,
    permit_label: undefined,
    permit_tracked: true,
    permit_reading: true,
    ocr_status: "pending",
  };
  show(entry);
  expect(screen.queryByText(/Days to expiry/)).toBeNull();
  expect(screen.queryByText(/Days on this permit/)).toBeNull();
  expect(screen.queryByText("Expires")).toBeNull();
  expect(screen.queryByTestId("visa-extract-dates")).toBeNull();
});

it.each(["pending", "review"])(
  "keeps a date on an unconfirmed IMK neutral in both views (%s)",
  (status) => {
    const upload: ClientDocument = {
      ...permit,
      id: 65,
      document_type: "imk",
      permit_code: undefined,
      permit_label: undefined,
      permit_number: undefined,
      permit_family: "merp",
      permit_tracked: true,
      permit_reading: status === "pending",
      ocr_status: status,
      expiry_date: "2027-09-21",
    };
    show(permit, upload);
    expect(screen.getByTestId("visa-permit-name")).toHaveTextContent(
      "D12 · Pre-Investment",
    );
    expect(
      screen.queryByText(/Re-entry valid until|Exp 2027-09-21/),
    ).toBeNull();
    expect(screen.getAllByText(/Date on file 2027-09-21/)).toHaveLength(2);
    expect(screen.getByText(/IMK · (Reading|Visa index)/)).toBeInTheDocument();
  },
);

it("shows a separate current entry deadline alongside a confirmed stay", () => {
  const grant: ClientDocument = {
    ...permit,
    id: 66,
    permit_kind: "evisa",
    permit_family: "evisa",
    permit_code: "C1",
    permit_label: "C1 — Tourism",
    permit_number: "GRANT006",
    entry_deadline: "2027-08-15",
    expiry_date: undefined,
  };
  show(
    permit,
    grant,
    { ...grant, id: 67, family_member_id: 8, permit_number: "FAMILY001" },
    { ...grant, id: 68, subfolder: "Previous Visa", permit_number: "OLD002" },
    { ...grant, id: 69, entry_deadline: "2026-01-03", permit_number: "OLD003" },
  );
  const card = screen.getByTestId("visa-card");
  expect(card).toHaveTextContent("D12 · Pre-Investment");
  expect(card).toHaveTextContent("C1 · Tourism");
  expect(card).toHaveTextContent("GRANT006");
  const row = screen
    .getAllByText("GRANT006")
    .find((node) => !card.contains(node));
  expect(row?.closest("[data-hgrid]")).toHaveTextContent("e-Visa");
  expect(card).toHaveTextContent("Entry deadline 2027-08-15");
  expect(card).not.toHaveTextContent(/FAMILY001|OLD002|OLD003/);
});

it.each(["skipped", "not_applicable"])(
  "keeps an undated filing marked %s out of the current stay and manual retry",
  (ocr_status) => {
    const filing = {
      id: 150,
      client_id: 7,
      file_id: "synthetic-filing-01",
      created_at: "2026-12-12",
      document_type: "visa",
      document_category: "immigration",
      status: "active",
      ocr_status,
    } as ClientDocument;
    expect(pickCurrentVisa([filing, permit], day)).toBe(permit);
    expect(pickCurrentVisa([filing], day)).toBeUndefined();
    show(filing);
    expect(screen.queryByTestId("visa-extract-dates")).toBeNull();
    expect(api.post).not.toHaveBeenCalled();
  },
);

it("keeps a receipt filed under a generic visa bucket in Documents", () => {
  const receipt = {
    id: 250,
    client_id: 7,
    created_at: "2026-12-14",
    file_id: "synthetic-receipt-id",
    document_type: "visa",
    document_category: "immigration",
    file_name: "D12_receipt.pdf",
    status: "active",
    ocr_status: "pending",
    permit_supporting: true,
  } as ClientDocument;
  expect(isImmigrationDocument(receipt)).toBe(false);
  expect(pickCurrentVisa([receipt, permit], day)).toBe(permit);
  show(receipt, permit);
  expect(screen.getAllByText("TEST00001")).toHaveLength(2);
  expect(screen.queryByTestId("visa-extract-dates")).toBeNull();
});

const legacyStay = {
  id: 731,
  client_id: 7,
  document_type: "kitas",
  document_category: "immigration",
  file_name: "stay.pdf",
  status: "active",
  created_at: "2026-01-01",
  expiry_date: "2027-01-10",
  permit_family: "kitas",
  permit_label: "E28A — Investor KITAS",
  permit_code: "E28A",
} as ClientDocument;

function incoming(document_type: string, status: string): ClientDocument {
  return {
    id: 732,
    client_id: 7,
    document_type,
    document_category: "immigration",
    status: "active",
    file_name: "pas_foto.jpg",
    created_at: "2026-12-16",
    permit_tracked: true,
    ocr_status: status,
    permit_reading: status === "pending",
  } as ClientDocument;
}

it.each([
  ["immigration_document", "pending"],
  ["immigration_document", "review"],
  ["other", "pending"],
  ["other", "review"],
])(
  "preserves a live KITAS without an issue date alongside %s in %s",
  (type, status) => {
    const attachment = incoming(type, status);
    const member = { id: 9 } as FamilyMember;
    const held = { ...legacyStay, family_member_id: 9 };
    for (const newer of [
      attachment,
      { ...attachment, expiry_date: "2028-01-01" },
    ]) {
      const familyFile = { ...newer, family_member_id: 9 };
      for (const pair of [
        [newer, legacyStay],
        [legacyStay, newer],
      ]) {
        expect(pickCurrentVisa(pair, day)).toBe(legacyStay);
        expect(permitFact(pair, [], Date.parse(day)).days).toBe(25);
        const family = familyPermit(
          member,
          pair.map((d) => (d === legacyStay ? held : familyFile)),
          day,
        );
        expect(family.document).toBe(held);
        expect(family.expiry).toBe("2027-01-10");
        expect(family.urgent).toBe(true);
      }
    }
    show(attachment, legacyStay);
    expect(screen.getByTestId("visa-permit-name")).toHaveTextContent(
      "E28A · Investor KITAS",
    );
    expect(screen.getByText("Days to expiry")).toBeInTheDocument();
    expect(screen.getByText("Current permit")).toBeInTheDocument();
    expect(screen.getByText("2027-01-10")).toBeInTheDocument();
    expect(screen.getByText(/2027-01-10 · .*25d left/)).toBeInTheDocument();
    expect(screen.queryByText("Days on this permit")).toBeNull();
    expect(
      screen.getAllByText(
        status === "pending"
          ? "Reading visa index…"
          : "Visa index needs review",
      ).length,
    ).toBeGreaterThanOrEqual(2);
  },
);

it.each(["itk", "itas", "kitas", "itap", "kitap"])(
  "protects a %s through its last day without fabricating issue dates",
  (document_type) => {
    const held = {
      ...legacyStay,
      document_type,
      permit_family: undefined,
      expiry_date: day,
    };
    const file = incoming("other", "review");
    expect(pickCurrentVisa([held, file], day)).toBe(held);
    expect(pickCurrentVisa([file], day)).toBe(file);
    for (const prior of [
      { ...held, expiry_date: "2026-12-15" },
      { ...held, issue_date: "2027-01-01", expiry_date: "2027-05-01" },
      { ...held, family_member_id: 9 },
      { ...held, is_archived: true },
      { ...held, status: "rejected" as const },
    ]) {
      expect(pickCurrentVisa([prior, file], day)).toBe(file);
    }
    const otherMember = { ...file, family_member_id: 12 };
    const facts = familyPermit(
      { id: 12 } as FamilyMember,
      [held, otherMember],
      day,
    );
    expect(facts.document).toBe(otherMember);
    expect(facts.expiry).toBeNull();
  },
);

it("holds the urgent last day even with a later manually dated unread file", () => {
  const current = { ...legacyStay, expiry_date: day };
  const file = {
    ...incoming("immigration_document", "review"),
    expiry_date: "2027-12-16",
  };
  for (const pair of [
    [current, file],
    [file, current],
  ]) {
    const fact = permitFact(pair, [], Date.parse(day));
    expect(fact.days).toBe(0);
    expect(fact.issued).toBeNull();
    const family = familyPermit(
      { id: 14 } as FamilyMember,
      pair.map((doc) => ({ ...doc, family_member_id: 14 })),
      day,
    );
    expect(family.document?.id).toBe(current.id);
    expect(family.expiry).toBe(day);
    expect(family.urgent).toBe(true);
  }
  show(file, current);
  expect(screen.getByTestId("visa-permit-name")).toHaveTextContent(
    "E28A · Investor KITAS",
  );
  expect(screen.getByText("Days past expiry")).toBeInTheDocument();
  expect(screen.getByText(/2026-12-16 · Expired today/)).toBeInTheDocument();
  expect(
    screen.getAllByText("Visa index needs review").length,
  ).toBeGreaterThanOrEqual(2);
});

it.each(["pending", "review"])(
  "keeps a previous expiry live during %s recovery",
  (status) => {
    const document = {
      ...legacyStay,
      permit_tracked: true,
      permit_preexisting_expiry: true,
      permit_reading: status === "pending",
      ocr_status: status,
    } as ClientDocument;
    const attachment = incoming("other", "review");
    for (const pair of [
      [document, attachment],
      [attachment, document],
    ]) {
      expect(pickCurrentVisa(pair, day)).toBe(document);
      expect(permitFact(pair, [], Date.parse(day)).days).toBe(25);
      const member = familyPermit(
        { id: 9 } as FamilyMember,
        pair.map((d) => ({ ...d, family_member_id: 9 })),
        day,
      );
      expect(member.expiry).toBe("2027-01-10");
      expect(member.urgent).toBe(true);
    }
    show(attachment, document);
    expect(
      screen.getAllByText(
        /E28A · Investor KITAS · (Reading visa index|Check document)/,
      ).length,
    ).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Days to expiry")).toBeInTheDocument();
    expect(screen.getByText("Current permit")).toBeInTheDocument();
    expect(screen.getByText(/2027-01-10 · .*25d left/)).toBeInTheDocument();
    for (const type of ["e_visa", "IMK"]) {
      const file = {
        ...document,
        document_type: type,
        permit_family: undefined,
        permit_label: undefined,
        permit_code: undefined,
      } as ClientDocument;
      expect(
        familyPermit(
          { id: 9 } as FamilyMember,
          [{ ...file, family_member_id: 9 }],
          day,
        ).expiry,
      ).toBeNull();
    }
  },
);

it.each(["E28A", "Visa E28A", "E28A2C11", "visa"])(
  "retains an existing indexed %s expiry without turning an entry into a stay",
  (caption) => {
    const grant = {
      ...legacyStay,
      id: 981,
      document_type: "e_visa",
      permit_family: "evisa",
      permit_kind: "evisa",
      permit_date_role: "entry",
      ocr_status: "completed",
      entry_deadline: "2027-12-16",
      expiry_date: "2027-12-16",
      issue_date: "2026-11-01",
    } as ClientDocument;
    const old = {
      ...legacyStay,
      document_type: caption,
      expiry_date: day,
      permit_family: "evisa",
      permit_date_role: "stay",
      ocr_status: "completed",
    } as ClientDocument;
    for (const state of ["pending", "review"]) {
      const photo = { ...incoming("other", state), expiry_date: "2028-06-15" };
      const recovery = {
        ...old,
        permit_preexisting_expiry: true,
        permit_tracked: true,
        permit_reading: state === "pending",
        ocr_status: state,
      };
      for (const existing of [old, recovery]) {
        for (const docs of [
          [photo, grant, existing],
          [existing, grant, photo],
        ]) {
          expect(pickCurrentVisa(docs, day)).toBe(existing);
          expect(permitFact(docs, [], Date.parse(day)).days).toBe(0);
          const rel = familyPermit(
            { id: 9 } as FamilyMember,
            docs.map((d) => ({ ...d, family_member_id: 9 })),
            day,
          );
          expect(rel.document?.id).toBe(existing.id);
          expect(rel.expiry).toBe(day);
          expect(rel.urgent).toBe(true);
          expect(rel.label).toContain("E28A · Investor KITAS");
        }
      }
      const view = show(photo, grant, recovery);
      expect(screen.getByTestId("visa-permit-name")).toHaveTextContent(
        "E28A · Investor KITAS",
      );
      expect(screen.getByText("Current permit")).toBeInTheDocument();
      expect(screen.getAllByText(/Expired today/i).length).toBeGreaterThan(1);
      expect(screen.getAllByText(/2028-06-15/).length).toBeGreaterThan(0);
      view.unmount();
    }
    expect(permitFact([grant], [], Date.parse(day)).days).toBeNull();
    expect(api.post).not.toHaveBeenCalled();
  },
);

it.each(["KITAP-INV", "KITAP-RET", "KITAP-DEP", "BRIDGING"])(
  "displays an exact catalogue service %s without a synthetic printed index",
  (code) => {
    const service = {
      ...legacyStay,
      document_type: code,
      permit_code: code,
      permit_label: code + " — Sample service",
      permit_family: code === "BRIDGING" ? "bridging" : "kitap",
      ocr_status: "review",
      permit_tracked: true,
    } as ClientDocument;
    expect(permitLine([service], day)).toContain(code + " · Sample service");
    show(service);
    expect(
      screen.getAllByText(new RegExp(code + " · Sample service")).length,
    ).toBeGreaterThan(1);
    expect(screen.queryByText("Current permit")).toBeNull();
    expect(screen.queryByText("Days to expiry")).toBeNull();
  },
);

it.each(["pending", "review"])(
  "keeps a recorded visit ahead of provisional dates in %s",
  (stage) => {
    const visit = {
      ...permit,
      document_type: "D12",
      permit_date_role: "visit",
      permit_family: "evisa",
      expiry_date: "2027-01-10",
    } as ClientDocument;
    for (const created_at of ["2026-11-01", "2026-12-12"]) {
      const upload = {
        ...incoming("other", stage),
        created_at,
        expiry_date: "2028-05-05",
      };
      for (const docs of [
        [visit, upload],
        [upload, visit],
      ]) {
        expect(pickCurrentVisa(docs, day)).toBe(visit);
        expect(permitFact(docs, [], Date.parse(day)).expiry).toBe(
          visit.expiry_date,
        );
        const family = familyPermit(
          { id: 5 } as FamilyMember,
          docs.map((d) => ({ ...d, family_member_id: 5 })),
          day,
        );
        expect(family.document?.id).toBe(visit.id);
        expect(family.expiry).toBe(visit.expiry_date);
      }
    }
  },
);

it.each(["D12", "C1"])(
  "shows the %s entry deadline after a newer stay has ended",
  (code) => {
    const stay = {
      ...permit,
      permit_code: code,
      permit_kind: "itk",
      expiry_date: "2026-12-15",
    } as ClientDocument;
    const grant = {
      ...permit,
      id: 331,
      document_type: "evisa",
      permit_tracked: true,
      permit_number: "GRANT001",
      permit_code: code,
      permit_kind: "evisa",
      permit_family: "evisa",
      permit_date_role: "entry",
      issue_date: "2026-08-01",
      created_at: "2026-08-02",
      expiry_date: undefined,
      entry_deadline: "2027-07-01",
    } as ClientDocument;
    for (const docs of [
      [grant, stay],
      [stay, grant],
    ]) {
      expect(pickCurrentVisa(docs, day)).toBe(grant);
      expect(pickCurrentVisa(docs, "2026-12-15")).toBe(stay);
      expect(pickCurrentVisa(docs, "2027-07-02")).toBe(stay);
      expect(permitFact(docs, [], Date.parse(day)).expiry).toBeNull();
      const family = familyPermit(
        { id: 5 } as FamilyMember,
        docs.map((d) => ({ ...d, family_member_id: 5 })),
        day,
      );
      expect(family.entryDeadline).toBe(grant.entry_deadline);
      expect(family.expiry).toBeNull();
    }
    show(stay, grant);
    expect(screen.getByTestId("visa-card-title")).toHaveTextContent("e-Visa");
    expect(screen.queryByText(/Days to expiry|Days on this permit/)).toBeNull();
    expect(screen.getAllByText(/2027-07-01/).length).toBeGreaterThanOrEqual(2);
  },
);

it("keeps the settled index visible while a manual retry runs", () => {
  const retry: ClientDocument = {
    ...permit,
    permit_kind: "itk",
    permit_tracked: true,
    permit_reading: true,
    permit_date_role: "itk",
  };
  expect(permitLine([retry], day)).toMatch(
    /D12 · Pre-Investment · Reading visa index/,
  );
  show(retry);
  expect(
    screen.getAllByText(/D12 · Pre-Investment · Reading visa index/).length,
  ).toBeGreaterThanOrEqual(2);
  expect(permitFact([retry], [], Date.parse(day)).expiry).toBe(
    retry.expiry_date,
  );
});

it("does not recover a different holder's, past, pending or superseded entry", () => {
  const expired: ClientDocument = {
    ...permit,
    permit_kind: "itk",
    expiry_date: "2026-12-15",
  };
  const grant: ClientDocument = {
    ...permit,
    id: 42,
    document_type: "evisa",
    permit_kind: "evisa",
    permit_family: "evisa",
    issue_date: "2026-01-01",
    created_at: "2026-01-02",
    expiry_date: undefined,
    entry_deadline: "2027-07-21",
  };
  const controls: ClientDocument[] = [
    { ...grant, family_member_id: 5 },
    { ...grant, subfolder: "Previous Visa" },
    { ...grant, entry_deadline: "2026-12-15" },
    { ...grant, permit_reading: true, ocr_status: "pending" },
    { ...grant, ocr_status: "review" },
    { ...grant, status: "rejected" },
  ];
  for (const control of controls) {
    expect(pickCurrentVisa([control, expired], day)).toBe(expired);
  }
});

it.each([undefined, 5])(
  "keeps noncurrent entry records out of a dated stay comparison for holder %s",
  (holder) => {
    const ended: ClientDocument = {
      ...legacyStay,
      permit_kind: "itas",
      ocr_status: "completed",
      family_member_id: holder,
      issue_date: "2025-12-01",
      created_at: "2025-12-16",
      expiry_date: "2026-12-15",
    };
    const grant: ClientDocument = {
      ...permit,
      id: 740,
      document_type: "e_visa",
      family_member_id: holder,
      permit_kind: "evisa",
      permit_date_role: "entry",
      permit_family: "evisa",
      permit_tracked: true,
      expiry_date: undefined,
      issue_date: "2026-02-01",
      created_at: "2026-02-03",
      entry_deadline: "2027-05-01",
      permit_number: "GOOD001",
    };
    const later: ClientDocument = {
      ...grant,
      id: 741,
      issue_date: "2026-03-01",
      created_at: "2026-12-12",
      permit_code: "C1",
      permit_label: "C1 — Tourism",
      permit_number: "OTHER002",
    };
    const decoys: ClientDocument[] = [
      { ...later, entry_deadline: "2026-06-01" },
      { ...later, issue_date: "2026-12-20" },
      { ...later, ocr_status: "review" },
      { ...later, ocr_status: "pending", permit_reading: true },
      { ...later, permit_reading: true },
      { ...later, entry_deadline: undefined },
      { ...later, issue_date: undefined },
      { ...later, issue_date: "2026-02-30" },
      { ...later, entry_deadline: "2027-02-30" },
      { ...later, family_member_id: holder ? undefined : 5 },
      { ...later, subfolder: "Previous Visa" },
      { ...later, is_archived: true },
    ];
    function check(docs: ClientDocument[], selected: ClientDocument) {
      for (const batch of [docs, [...docs].reverse()]) {
        if (holder === undefined) {
          expect(pickCurrentVisa(batch, day)).toBe(selected);
          expect(permitFact(batch, [], Date.parse(day)).expiry).toBe(
            selected.expiry_date ?? null,
          );
          const ledger = buildLedger([], batch, Date.parse(day));
          expect(ledger.rows[0]?.word).toBe(
            selected === ended ? "Expired" : "Entry",
          );
        } else {
          const family = familyPermit(
            { id: holder } as FamilyMember,
            batch,
            day,
          );
          expect(family.document).toBe(selected);
          expect(family.expiry).toBe(selected.expiry_date ?? null);
          expect(family.urgent).toBe(selected === ended);
        }
      }
    }
    for (const decoy of decoys) {
      check([decoy, ended], ended);
      check([decoy, grant, ended], grant);
      check([decoy, grant], grant);
    }
    check([later, grant, ended], later);
    const lastDay = { ...later, entry_deadline: day };
    check([ended, lastDay], lastDay);
    const tie = { ...later, id: 742 };
    check([ended, later, tie], tie);
  },
);

it("labels a registered address accurately when the document has only whitespace", () => {
  render(
    <VisaCard
      clientId={7}
      client={{ id: 7, address: "TEST ROAD" } as ClientProfile["client"]}
      documents={[{ ...permit, permit_address: " \t " }]}
      activePractices={[]}
      day={day}
      formatDate={String}
      onRefresh={vi.fn()}
      formatCurrency={String}
    />,
  );
  const address = screen.getByTestId("visa-address");
  expect(address).toHaveTextContent("Registered address");
  expect(address).toHaveTextContent("TEST ROAD");
  expect(address).not.toHaveTextContent("Address on permit");
});

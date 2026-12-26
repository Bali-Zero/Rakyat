import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EditDocumentModal } from "./EditDocumentModal";
import { viewerCanChangeDocumentVisibility } from "./document-visibility";
import type { ClientDocument, FamilyMember } from "@/lib/api/crm/crm.types";

const { updateDocument } = vi.hoisted(() => ({ updateDocument: vi.fn() }));

vi.mock("@/lib/api", () => ({ api: { crm: { updateDocument } } }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

function makeDoc(overrides: Partial<ClientDocument> = {}): ClientDocument {
  return {
    id: 501,
    client_id: 12414,
    document_type: "notes",
    file_name: "notes.txt",
    document_category: "other",
    client_visible: true,
    ...overrides,
  } as ClientDocument;
}

function makeMember(overrides: Partial<FamilyMember> = {}): FamilyMember {
  return {
    id: 77,
    client_id: 12414,
    full_name: "Example Relative",
    relationship: "spouse",
    ...overrides,
  } as FamilyMember;
}

function renderModal(
  doc: ClientDocument,
  canChangeVisibility: boolean,
  familyMembers: FamilyMember[] = [],
) {
  return render(
    <EditDocumentModal
      clientId={12414}
      document={doc}
      categories={[]}
      familyMembers={familyMembers}
      canChangeVisibility={canChangeVisibility}
      onClose={vi.fn()}
      onSave={vi.fn()}
    />,
  );
}

function lastPayload(): Record<string, unknown> {
  const calls = updateDocument.mock.calls;
  return (calls[calls.length - 1]?.[2] ?? {}) as Record<string, unknown>;
}

async function clickSave() {
  await userEvent.click(screen.getByRole("button", { name: /save/i }));
  await waitFor(() => expect(updateDocument).toHaveBeenCalled());
}

describe("EditDocumentModal — visible to client (contract: Comm Log 192)", () => {
  beforeEach(() => {
    updateDocument.mockReset();
    updateDocument.mockResolvedValue({ success: true });
  });

  it("GUILT: flipping the toggle sends client_visible=false", async () => {
    renderModal(makeDoc({ client_visible: true }), true);
    const toggle = screen.getByRole("checkbox", { name: /visible to client/i });
    expect(toggle).toBeChecked();
    await userEvent.click(toggle);
    await clickSave();
    expect(lastPayload()).toHaveProperty("client_visible", false);
  });

  it("GUILT: a hidden document can be made visible again", async () => {
    renderModal(makeDoc({ client_visible: false }), true);
    const toggle = screen.getByRole("checkbox", { name: /visible to client/i });
    expect(toggle).not.toBeChecked();
    await userEvent.click(toggle);
    await clickSave();
    expect(lastPayload()).toHaveProperty("client_visible", true);
  });

  it("INNOCENCE: saving without touching the toggle never sends the field", async () => {
    renderModal(makeDoc({ client_visible: true }), true);
    await clickSave();
    expect(lastPayload()).not.toHaveProperty("client_visible");
    expect(lastPayload()).toHaveProperty("file_name", "notes.txt");
  });

  it("INNOCENCE: a viewer outside the allowed roles gets no toggle and never sends the field", async () => {
    renderModal(makeDoc({ client_visible: false }), false);
    expect(
      screen.queryByRole("checkbox", { name: /visible to client/i }),
    ).toBeNull();
    expect(screen.getByText(/hidden from the client/i)).toBeInTheDocument();
    await clickSave();
    expect(lastPayload()).not.toHaveProperty("client_visible");
  });

  it("INNOCENCE: a backend without the field shows no visibility row at all", () => {
    renderModal(makeDoc({ client_visible: undefined }), true);
    expect(
      screen.queryByRole("checkbox", { name: /visible to client/i }),
    ).toBeNull();
    expect(screen.queryByText(/hidden from the client/i)).toBeNull();
  });
});

describe("EditDocumentModal — clearing the expiry date", () => {
  beforeEach(() => {
    updateDocument.mockReset();
    updateDocument.mockResolvedValue({ success: true });
  });

  function dateInput(container: HTMLElement): HTMLInputElement {
    const el = container.querySelector('input[type="date"]');
    if (!(el instanceof HTMLInputElement)) {
      throw new Error("expiry date input not found");
    }
    return el;
  }

  it("GUILT: clearing an existing expiry date sends expiry_date=null", async () => {
    const { container } = renderModal(
      makeDoc({ expiry_date: "2030-01-31T00:00:00" }),
      true,
    );
    fireEvent.change(dateInput(container), { target: { value: "" } });
    await clickSave();
    expect(lastPayload()).toHaveProperty("expiry_date", null);
  });

  it("INNOCENCE: saving without touching the expiry date sends it unchanged", async () => {
    renderModal(makeDoc({ expiry_date: "2030-01-31T00:00:00" }), true);
    await clickSave();
    expect(lastPayload()).toHaveProperty("expiry_date", "2030-01-31");
  });

  it("INNOCENCE: a document without expiry never sends expiry_date (never null)", async () => {
    renderModal(makeDoc(), true);
    await clickSave();
    expect(lastPayload().expiry_date).toBeUndefined();
    expect(JSON.parse(JSON.stringify(lastPayload()))).not.toHaveProperty("expiry_date");
  });
});

describe("EditDocumentModal — Belongs To (be-crm-h43b)", () => {
  beforeEach(() => {
    updateDocument.mockReset();
    updateDocument.mockResolvedValue({ success: true });
  });

  function belongsToSelect(): HTMLSelectElement {
    const el = screen
      .getAllByRole("combobox")
      .find(
        (s) =>
          s.querySelector('option[value=""]')?.textContent === "Main Client",
      );
    if (!(el instanceof HTMLSelectElement)) {
      throw new Error("Belongs To select not found");
    }
    return el;
  }

  it("choosing a family member sends the member id", async () => {
    renderModal(makeDoc(), true, [makeMember({ id: 77 })]);
    await userEvent.selectOptions(belongsToSelect(), "77");
    await clickSave();
    expect(lastPayload()).toHaveProperty("family_member_id", 77);
  });

  it("GUILT: switching back to Main Client sends family_member_id=null", async () => {
    renderModal(makeDoc({ family_member_id: 77 }), true, [
      makeMember({ id: 77 }),
    ]);
    await userEvent.selectOptions(belongsToSelect(), "");
    await clickSave();
    expect(lastPayload()).toHaveProperty("family_member_id", null);
  });

  it("INNOCENCE: saving without touching the select sends no family_member_id key", async () => {
    renderModal(makeDoc({ family_member_id: 77 }), true, [
      makeMember({ id: 77 }),
    ]);
    await clickSave();
    expect(lastPayload()).not.toHaveProperty("family_member_id");
    expect(lastPayload()).toHaveProperty("file_name", "notes.txt");
  });

  it("INNOCENCE: a stored member no longer listed stays selected and is not sent", async () => {
    renderModal(makeDoc({ family_member_id: 99 }), true, [
      makeMember({ id: 77 }),
    ]);
    const fallback = screen.getByRole("option", {
      name: "Family member no longer listed",
    });
    expect(fallback).toBeInTheDocument();
    expect(belongsToSelect().value).toBe("99");
    await clickSave();
    expect(lastPayload()).not.toHaveProperty("family_member_id");
  });
});

describe("viewerCanChangeDocumentVisibility — mirrors crm_utils.py gate", () => {
  it.each([
    "admin",
    "Founder",
    "CEO",
    "board member",
    "Team Leader",
    "tax lead",
    " Supervisor ",
  ])("allows %s", (role) => {
    expect(viewerCanChangeDocumentVisibility(role)).toBe(true);
  });

  it.each([
    "consultant",
    "junior consultant",
    "tax care",
    "reception",
    "",
    undefined,
  ])("refuses %s", (role) => {
    expect(viewerCanChangeDocumentVisibility(role)).toBe(false);
  });
});

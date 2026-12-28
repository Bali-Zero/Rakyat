import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { EditDocumentModal } from "./EditDocumentModal";
import type { ClientDocument } from "@/lib/api/crm/crm.types";

const { updateDocument } = vi.hoisted(() => ({ updateDocument: vi.fn() }));

vi.mock("@/lib/api", () => ({ api: { crm: { updateDocument } } }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

function renderModal(overrides: Partial<ClientDocument> = {}) {
  const doc = {
    id: 501,
    client_id: 1,
    document_type: "visa",
    document_category: "immigration",
    file_name: "zz-visa.pdf",
    ...overrides,
  } as ClientDocument;
  render(
    <EditDocumentModal
      clientId={1}
      document={doc}
      categories={[]}
      familyMembers={[]}
      onClose={vi.fn()}
      onSave={vi.fn()}
    />,
  );
}

const setIssueDate = (value: string) =>
  fireEvent.change(screen.getByLabelText("Issue Date"), { target: { value } });

const save = () =>
  userEvent.click(screen.getByRole("button", { name: /save/i }));

async function savedPayload(): Promise<Record<string, unknown>> {
  await save();
  await waitFor(() => expect(updateDocument).toHaveBeenCalled());
  return updateDocument.mock.calls[0][2] as Record<string, unknown>;
}

describe("EditDocumentModal — issue date", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    updateDocument.mockResolvedValue({ success: true });
  });

  it("sends the issue date the user typed", async () => {
    renderModal({ expiry_date: "2027-11-09" });
    setIssueDate("2026-11-10");
    expect(await savedPayload()).toMatchObject({
      issue_date: "2026-11-10",
      expiry_date: "2027-11-09",
    });
  });

  it("clearing a stored issue date sends null", async () => {
    renderModal({ issue_date: "2026-11-10T00:00:00" });
    expect(screen.getByLabelText("Issue Date")).toHaveValue("2026-11-10");
    setIssueDate("");
    expect(await savedPayload()).toHaveProperty("issue_date", null);
  });

  it("an untouched issue date is not sent", async () => {
    renderModal({ issue_date: "2026-11-10" });
    expect(await savedPayload()).not.toHaveProperty("issue_date");
  });

  it("refuses an issue date after the expiry date", async () => {
    renderModal({ expiry_date: "2026-11-09" });
    setIssueDate("2026-11-10");
    await save();
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(updateDocument).not.toHaveBeenCalled();
  });
});

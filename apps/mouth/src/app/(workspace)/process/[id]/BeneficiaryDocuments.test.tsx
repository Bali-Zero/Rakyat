import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Practice } from "@/lib/api/crm/crm.types";
import { BeneficiaryDocuments } from "./BeneficiaryDocuments";

const mocks = vi.hoisted(() => ({ post: vi.fn(), docs: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: { post: mocks.post, crm: { getClientDocuments: mocks.docs } },
}));
vi.mock("../../second-home/components/ClientPicker", () => ({
  ClientPicker: ({ onSelect }: { onSelect: (c: { id: number }) => void }) => (
    <button onClick={() => onSelect({ id: 9 })}>Select holder</button>
  ),
}));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

it("links only the selected person's file and presents the reconciled invoice separately", async () => {
  const refresh = vi.fn().mockResolvedValue(undefined);
  mocks.docs.mockResolvedValue([
    { id: 8, client_id: 9, file_name: "Permit" },
    { id: 6, client_id: 5, file_name: "Other holder" },
  ]);
  render(
    <BeneficiaryDocuments
      practice={
        {
          id: 2,
          confirmed_company_payments: [
            {
              confirmation_id: 1,
              payer_name: "PT Example",
              invoice_number: "INV-TEST",
              amount_idr: 90,
              txn_date: "2025-02-01",
            },
          ],
          beneficiary_documents: [
            {
              document_id: 3,
              client_id: 9,
              client_name: "Holder",
              document_name: "Previous",
              file_id: "previous",
            },
          ],
        } as Practice
      }
      refresh={refresh}
    />,
  );
  expect(screen.getByText(/PT Example paid/).textContent).toContain(
    "toward invoice INV-TEST",
  );
  expect(
    screen.getByRole("link", { name: "Holder" }).getAttribute("href"),
  ).toBe("/clients/9");
  fireEvent.click(screen.getByRole("button", { name: /Link a beneficiary/ }));
  fireEvent.click(screen.getByText("Select holder"));
  await screen.findByRole("option", { name: "Permit" });
  expect(screen.queryByRole("option", { name: "Other holder" })).toBeNull();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "8" } });
  fireEvent.click(screen.getByText("Confirm beneficiary and link"));
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(mocks.post.mock.calls).toEqual([
    [
      "/api/crm/practices/2/beneficiary-documents",
      { client_id: 9, document_id: 8 },
    ],
  ]);
});

it("warns before permanent withdrawal and does nothing on cancellation", async () => {
  const refresh = vi.fn().mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  render(
    <BeneficiaryDocuments
      practice={
        {
          id: 2,
          beneficiary_documents: [
            {
              document_id: 3,
              client_id: 9,
              client_name: "Holder",
              document_name: "Permit",
              file_id: "original",
            },
          ],
        } as Practice
      }
      refresh={refresh}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Remove link" }));
  expect(confirm.mock.calls[0][0]).toContain(
    "cannot be linked to this process again",
  );
  expect(mocks.post).not.toHaveBeenCalled();
  confirm.mockReturnValue(true);
  fireEvent.click(screen.getByRole("button", { name: "Remove link" }));
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(mocks.post.mock.calls).toEqual([
    ["/api/crm/practices/2/beneficiary-documents/3/withdraw", {}],
  ]);
});

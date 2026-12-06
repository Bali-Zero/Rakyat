import {
  act,
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  RequiredDocument,
  ReuseProposal,
  WaitingSlot,
} from "@/lib/types/required-documents";

const apiMock = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()),
  api: apiMock,
}));
vi.mock("sonner", () => ({
  toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }),
}));
import { RequiredDocumentsCard } from "./RequiredDocumentsCard";

const doc = (
  id = 1,
  status: RequiredDocument["status"] = "pending",
): RequiredDocument => ({
  id,
  practice_id: 1,
  document_type: `zz_${id}`,
  document_label: `Zz paper ${id}`,
  description: null,
  is_required: true,
  uploaded_by_client: false,
  uploaded_file_id: null,
  uploaded_at: null,
  client_notes: null,
  team_member_notes: null,
  status,
  created_at: "2026-01-01",
  updated_at: "2026-01-01",
});
const wait = (id = 1, over: Partial<WaitingSlot> = {}): WaitingSlot => ({
  slot_id: id,
  document_type: `zz_${id}`,
  document_label: `Zz paper ${id}`,
  from_practice_id: 7,
  from_service: "Zz Sponsor Permit",
  from_status: "on_process",
  from_person: "Zz Holder",
  from_is_client: true,
  ...over,
});
const proposal = (id = 1): ReuseProposal => ({
  slot_id: id,
  document_type: `zz_${id}`,
  document_label: `Zz paper ${id}`,
  from_practice_id: 2,
  source: "case",
  from_service: "Zz service",
  document_id: null,
  file_name: null,
});
function serve(
  docs: RequiredDocument[],
  slots: WaitingSlot[],
  proposals: ReuseProposal[] = [],
) {
  apiMock.get.mockImplementation(async (url: string) =>
    url === "/api/crm/practices/1/required-documents"
      ? docs
      : url === "/api/crm/practices/1/waits-for"
        ? { available: true, slots }
        : url === "/api/crm/practices/1/reuse-proposals"
          ? { available: true, proposals }
          : [],
  );
}
beforeEach(() => {
  vi.resetAllMocks();
});
afterEach(cleanup);

describe.each([
  ["cockpit", true],
  ["classic", false],
] as const)("comes from in %s", (_look, cockpit) => {
  const mount = () =>
    render(
      <RequiredDocumentsCard practiceId={1} cockpit={cockpit} staffUpload />,
    );
  it("names the practice and its person on the row of the waiting slot, with a link", async () => {
    serve([doc(1), doc(2)], [wait(2)]);
    mount();
    const line = await screen.findByTestId("comes-from");
    expect(line.textContent).toBe("Comes from Zz Sponsor Permit of Zz Holder");
    expect(
      within(line).getByRole("link", { name: "Zz Sponsor Permit" }),
    ).toHaveAttribute("href", "/process/7");
    expect(line.parentElement?.textContent).toContain("Zz paper 2");
    expect(line.parentElement?.textContent).not.toContain("Zz paper 1");
    expect(screen.getAllByTestId("comes-from")).toHaveLength(1);
    expect(
      screen.getByRole("button", { name: "Upload Zz paper 2" }),
    ).toBeTruthy();
  });
  it.each([
    [
      { from_service: null },
      "Comes from another practice of this case of Zz Holder",
    ],
    [
      { from_service: "  " },
      "Comes from another practice of this case of Zz Holder",
    ],
    [{ from_person: null }, "Comes from Zz Sponsor Permit"],
    [{ from_person: " " }, "Comes from Zz Sponsor Permit"],
  ])("says %o as %s", async (over, text) => {
    serve([doc(1)], [wait(1, over)]);
    mount();
    expect((await screen.findByTestId("comes-from")).textContent).toBe(text);
  });
  it("draws the proposal, not the wait, when the slot has both", async () => {
    serve([doc(1)], [wait(1)], [proposal(1)]);
    mount();
    await screen.findByTestId("reuse-proposal");
    expect(screen.queryByTestId("comes-from")).toBeNull();
  });
  it.each(["uploaded", "verified", "rejected"] as const)(
    "draws nothing on a %s slot",
    async (status) => {
      serve([doc(1, status), doc(2)], [wait(1), wait(2)]);
      mount();
      const line = await screen.findByTestId("comes-from");
      expect(line.parentElement?.textContent).toContain("Zz paper 2");
      expect(screen.getAllByTestId("comes-from")).toHaveLength(1);
    },
  );
  it("draws nothing for a slot that is not in the list", async () => {
    serve([doc(1)], [wait(9)]);
    mount();
    await screen.findByText("Zz paper 1");
    await waitFor(() =>
      expect(apiMock.get).toHaveBeenCalledWith(
        "/api/crm/practices/1/waits-for",
      ),
    );
    await act(async () => {});
    expect(screen.queryByTestId("comes-from")).toBeNull();
  });
});

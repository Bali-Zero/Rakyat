import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/error-handler";
import type {
  RequiredDocument,
  ReuseProposal,
} from "@/lib/types/required-documents";

const apiMock = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
const toastMock = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()),
  api: apiMock,
}));
vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(), toastMock) }));
const hookOverride = vi.hoisted(() => ({ absent: false }));
vi.mock("@/lib/hooks/useRequiredDocuments", async (original) => {
  const hookModule =
    await original<typeof import("@/lib/hooks/useRequiredDocuments")>();
  return {
    ...hookModule,
    useRequiredDocuments: (
      options: Parameters<typeof hookModule.useRequiredDocuments>[0],
    ) => {
      const result = hookModule.useRequiredDocuments(options);
      return hookOverride.absent
        ? { ...result, confirmReuse: undefined, declineReuse: undefined }
        : result;
    },
  };
});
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
const proposal = (id = 1): ReuseProposal => ({
  slot_id: id,
  document_type: `zz_${id}`,
  document_label: `Zz paper ${id}`,
  from_practice_id: 2,
  source: "case",
  from_service: "Zz service",
  document_id: null,
  file_name: "Zz file",
});
const docsUrl = "/api/crm/practices/1/required-documents";
const reuseUrl = "/api/crm/practices/1/reuse-proposals";
const reads = (url: string) =>
  apiMock.get.mock.calls.filter(([path]) => path === url).length;
function serve(docs = [doc()], proposals = [proposal()]) {
  apiMock.get.mockImplementation(async (url: string) =>
    url === docsUrl
      ? docs
      : url === reuseUrl
        ? { available: true, proposals }
        : [],
  );
}
beforeEach(() => {
  vi.resetAllMocks();
  hookOverride.absent = false;
  serve();
});
afterEach(cleanup);

describe.each([
  ["cockpit", true],
  ["classic", false],
] as const)("reuse in %s", (_look, cockpit) => {
  const mount = (readOnly = false) =>
    render(
      <RequiredDocumentsCard
        practiceId={1}
        cockpit={cockpit}
        readOnly={readOnly}
        staffUpload
      />,
    );
  it("shows service and file on the right row with upload and accessible buttons", async () => {
    serve([doc(1), doc(2)], [proposal(2)]);
    mount();
    const line = await screen.findByTestId("reuse-proposal");
    expect(line.textContent).toContain(
      "Proposed by Kita · from Zz service · Zz file",
    );
    expect(
      within(line).getByRole("button", { name: "Use the proposed Zz paper 2" }),
    ).toBeTruthy();
    expect(
      within(line).getByRole("button", {
        name: "Decline the proposed Zz paper 2",
      }),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Upload Zz paper 2" }),
    ).toBeTruthy();
  });
  it("shows fallback service, omits null file and hides decisions when read only", async () => {
    serve([doc()], [{ ...proposal(), from_service: null, file_name: null }]);
    mount(true);
    const line = await screen.findByTestId("reuse-proposal");
    expect(line.textContent).toBe(
      "Proposed by Kita · from another practice of this client",
    );
    expect(within(line).queryAllByRole("button")).toHaveLength(0);
  });
  it.each([
    ["whatsapp", "Proposed by Kita · from WhatsApp · Zz file"],
    ["drive", "Proposed by Kita · from Drive · Zz file"],
    ["intake", "Proposed by Kita · from an intake document · Zz file"],
  ] as const)(
    "words an intake paper of source %s",
    async (source, sentence) => {
      serve(
        [doc()],
        [
          {
            ...proposal(),
            source,
            from_practice_id: 0,
            from_service: null,
            document_id: 9,
          },
        ],
      );
      mount();
      const line = await screen.findByTestId("reuse-proposal");
      expect(line.textContent).toContain(sentence);
      expect(within(line).getAllByRole("button")).toHaveLength(2);
    },
  );
  it("shows the line without buttons when both writers are absent", async () => {
    hookOverride.absent = true;
    mount();
    const line = await screen.findByTestId("reuse-proposal");
    expect(within(line).queryAllByRole("button")).toHaveLength(0);
  });
  it("does not show proposals for a non-pending or missing row", async () => {
    serve([doc(1, "verified")], [proposal(1), proposal(2)]);
    mount();
    await screen.findByText("Zz paper 1");
    await act(async () => {});
    expect(screen.queryByTestId("reuse-proposal")).toBeNull();
  });
  it("confirms, reloads verified, and announces success", async () => {
    apiMock.post.mockImplementation(async () => {
      serve([doc(1, "verified")], []);
      return { available: true, proposals: [] };
    });
    mount();
    fireEvent.click(await screen.findByTestId("reuse-confirm"));
    await waitFor(() =>
      expect(toastMock.success).toHaveBeenCalledWith(
        "Zz paper 1: verified with the paper already on file",
      ),
    );
    expect(apiMock.post).toHaveBeenCalledWith(`${reuseUrl}/zz_1/confirm`, {
      from_practice_id: 2,
      document_id: null,
    });
    expect(screen.queryByTestId("reuse-proposal")).toBeNull();
  });
  it("declines and replaces the source without a toast", async () => {
    apiMock.post.mockResolvedValue({
      available: true,
      proposals: [{ ...proposal(), from_service: "Zz next" }],
    });
    mount();
    fireEvent.click(await screen.findByTestId("reuse-decline"));
    await screen.findByText(/Zz next/);
    expect(toastMock.success).not.toHaveBeenCalled();
    expect(toastMock.error).not.toHaveBeenCalled();
  });
  it("disables every decision while busy and enables them after failure", async () => {
    serve([doc(1), doc(2)], [proposal(1), proposal(2)]);
    let reject!: (reason: Error) => void;
    apiMock.post.mockReturnValue(
      new Promise((_r, fail) => {
        reject = fail;
      }),
    );
    mount();
    const first = (await screen.findAllByTestId("reuse-confirm"))[0];
    fireEvent.click(first);
    fireEvent.click(first);
    expect(first.textContent).toBe("Using…");
    expect(first.getAttribute("aria-busy")).toBe("true");
    for (const button of [
      ...screen.getAllByTestId("reuse-confirm"),
      ...screen.getAllByTestId("reuse-decline"),
    ])
      expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(apiMock.post).toHaveBeenCalledTimes(1);
    await act(async () => {
      reject(new Error("Zz offline"));
    });
    await waitFor(() =>
      expect((first as HTMLButtonElement).disabled).toBe(false),
    );
    for (const button of [
      ...screen.getAllByTestId("reuse-confirm"),
      ...screen.getAllByTestId("reuse-decline"),
    ])
      expect((button as HTMLButtonElement).disabled).toBe(false);
  });
  it("posts once for two presses made before the card draws again", async () => {
    serve([doc(1), doc(2)], [proposal(1), proposal(2)]);
    apiMock.post.mockReturnValue(new Promise(() => {}));
    mount();
    await screen.findAllByTestId("reuse-proposal");
    const confirm = screen.getAllByTestId("reuse-confirm")[0];
    const decline = screen.getAllByTestId("reuse-decline")[1];
    act(() => {
      confirm.click();
      decline.click();
    });
    expect(apiMock.post).toHaveBeenCalledTimes(1);
    expect(apiMock.post).toHaveBeenCalledWith(`${reuseUrl}/zz_1/confirm`, {
      from_practice_id: 2,
      document_id: null,
    });
  });
  it("says a decline is under way on the pressed button only", async () => {
    serve([doc(1), doc(2)], [proposal(1), proposal(2)]);
    let resolve!: (value: unknown) => void;
    apiMock.post.mockReturnValue(
      new Promise((done) => {
        resolve = done;
      }),
    );
    mount();
    const declines = await screen.findAllByTestId("reuse-decline");
    fireEvent.click(declines[1]);
    expect(declines[1].textContent).toBe("Declining…");
    expect(declines[1].getAttribute("aria-busy")).toBe("true");
    expect(
      screen.getByRole("button", { name: "Declining the proposed Zz paper 2" }),
    ).toBe(declines[1]);
    expect(declines[0].textContent).toBe("Not this one");
    expect(declines[0].getAttribute("aria-busy")).toBeNull();
    expect(screen.getAllByTestId("reuse-confirm")[1].textContent).toBe(
      "Use it",
    );
    await act(async () => {
      resolve({ available: true, proposals: [proposal(1)] });
    });
    await waitFor(() =>
      expect(screen.getAllByTestId("reuse-proposal")).toHaveLength(1),
    );
  });
  it.each([
    ["proposal_changed", 409, "This proposal changed. Look again.", true],
    [
      "practice_closed",
      409,
      "This practice is closed: no document can be added.",
      true,
    ],
    [
      "no_card",
      409,
      "The card of this service changed. The list is being refreshed.",
      true,
    ],
    ["other", 409, "Could not save. Try again.", true],
    ["forbidden", 403, "You cannot change documents on this practice.", false],
    ["missing", 404, "This practice is no longer available.", false],
    ["offline", 0, "Could not save. Try again.", false],
  ])(
    "words %s and refreshes when stale",
    async (code, status, message, refresh) => {
      apiMock.post.mockRejectedValue(
        status
          ? new ApiError("Zz error", status, { detail: { code } })
          : new Error("Zz offline"),
      );
      mount();
      const button = await screen.findByTestId("reuse-confirm");
      const beforeDocs = reads(docsUrl);
      const beforeReuse = reads(reuseUrl);
      fireEvent.click(button);
      await waitFor(() =>
        expect(toastMock.error).toHaveBeenCalledWith(message),
      );
      await waitFor(() =>
        expect((button as HTMLButtonElement).disabled).toBe(false),
      );
      expect(reads(docsUrl)).toBe(beforeDocs + (refresh ? 1 : 0));
      expect(reads(reuseUrl)).toBe(beforeReuse + (refresh ? 1 : 0));
    },
  );
});

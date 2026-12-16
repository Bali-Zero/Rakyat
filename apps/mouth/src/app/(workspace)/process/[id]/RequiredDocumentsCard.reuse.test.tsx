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

const companyUrl = (slot: number, action: "confirm" | "decline") =>
  `/api/crm/practices/1/company-reuse/zz_${slot}/${action}`;
const paper = (id: number, extra: Record<string, unknown> = {}) => ({
  company_document_id: id,
  company_document_type: "akta_pendirian",
  file_name: `Zz deed ${id}`,
  fiscal_year: null,
  expiry_date: null,
  ...extra,
});
const companyGroup = (slot = 1, extra: Record<string, unknown> = {}) => ({
  slot_id: slot,
  document_type: `zz_${slot}`,
  label: `Zz paper ${slot}`,
  company_id: 9,
  options: [paper(5), paper(6)],
  total: 2,
  amendments: [],
  ...extra,
});
const filled = (slot = 1, extra: Record<string, unknown> = {}) => ({
  slot_id: slot,
  document_type: `zz_${slot}`,
  company_document_type: "akta_pendirian",
  file_name: "Zz deed 5",
  removed: false,
  ...extra,
});
function serveCompany(
  docs: RequiredDocument[],
  company: unknown[],
  confirmed: unknown[] = [],
  proposals: ReuseProposal[] = [],
) {
  apiMock.get.mockImplementation(async (url: string) =>
    url === docsUrl
      ? docs
      : url === reuseUrl
        ? {
            available: true,
            proposals,
            company_proposals: company,
            company_confirmed: confirmed,
          }
        : [],
  );
}

describe.each([
  ["cockpit", true],
  ["classic", false],
] as const)("company file in %s", (_look, cockpit) => {
  const mount = (readOnly = false, refreshToken?: number) =>
    render(
      <RequiredDocumentsCard
        practiceId={1}
        cockpit={cockpit}
        readOnly={readOnly}
        staffUpload
        refreshToken={refreshToken}
      />,
    );
  const select = () =>
    screen.getByLabelText(/pick the paper/) as HTMLSelectElement;
  const use = () => screen.getByTestId("company-confirm") as HTMLButtonElement;
  const decline = () =>
    screen.getByTestId("company-decline") as HTMLButtonElement;

  it("shows one paper as a line with Use it and Not this one, acting on that paper", async () => {
    serveCompany([doc()], [companyGroup(1, { options: [paper(5)], total: 1 })]);
    apiMock.post.mockResolvedValue({ available: true, proposals: [] });
    mount();
    const line = await screen.findByTestId("company-proposal");
    expect(line.textContent).toContain(
      "Proposed by Kita · from the company file · Deed of establishment · Zz deed 5",
    );
    expect(screen.queryByTestId("company-paper-select")).toBeNull();
    expect(use().disabled).toBe(false);
    fireEvent.click(use());
    await waitFor(() =>
      expect(apiMock.post).toHaveBeenCalledWith(companyUrl(1, "confirm"), {
        company_id: 9,
        company_document_id: 5,
      }),
    );
  });
  it("preselects nothing among several papers and keeps both buttons off until one is picked", async () => {
    serveCompany([doc()], [companyGroup()]);
    mount();
    await screen.findByTestId("company-proposal");
    expect(select().value).toBe("");
    expect(use().disabled).toBe(true);
    expect(decline().disabled).toBe(true);
    fireEvent.click(use());
    expect(apiMock.post).not.toHaveBeenCalled();
    fireEvent.change(select(), { target: { value: "6" } });
    expect(use().disabled).toBe(false);
    expect(decline().disabled).toBe(false);
  });
  it("confirms the paper picked, not the first one", async () => {
    serveCompany([doc()], [companyGroup()]);
    apiMock.post.mockResolvedValue({ available: true, proposals: [] });
    mount();
    await screen.findByTestId("company-proposal");
    fireEvent.change(select(), { target: { value: "6" } });
    fireEvent.click(use());
    await waitFor(() =>
      expect(apiMock.post).toHaveBeenCalledWith(companyUrl(1, "confirm"), {
        company_id: 9,
        company_document_id: 6,
      }),
    );
    await waitFor(() => expect(toastMock.success).toHaveBeenCalled());
  });
  it("declines the paper picked and takes the new state from the answer", async () => {
    serveCompany([doc()], [companyGroup()]);
    apiMock.post.mockResolvedValue({
      available: true,
      proposals: [],
      company_proposals: [companyGroup(1, { options: [paper(5)], total: 1 })],
      company_confirmed: [],
    });
    mount();
    await screen.findByTestId("company-proposal");
    const before = reads(reuseUrl);
    fireEvent.change(select(), { target: { value: "6" } });
    fireEvent.click(decline());
    await waitFor(() =>
      expect(apiMock.post).toHaveBeenCalledWith(companyUrl(1, "decline"), {
        company_id: 9,
        company_document_id: 6,
      }),
    );
    await waitFor(() =>
      expect(screen.getByTestId("company-proposal").textContent).toContain(
        "Zz deed 5",
      ),
    );
    expect(screen.queryByTestId("company-paper-select")).toBeNull();
    expect(reads(reuseUrl)).toBe(before);
  });
  it("shows the year and expiry in an option, a raw key for an unknown type, and the count when capped", async () => {
    serveCompany(
      [doc()],
      [
        companyGroup(1, {
          options: [
            paper(5, { fiscal_year: 2025, expiry_date: "2027-03-01" }),
            paper(6, { company_document_type: "zz_unknown", file_name: null }),
          ],
          total: 7,
        }),
      ],
    );
    mount();
    await screen.findByTestId("company-proposal");
    const options = Array.from(select().options).map((o) => o.textContent);
    expect(options).toEqual([
      "Choose a paper",
      "Deed of establishment · Zz deed 5 · FY 2025 · expires 2027-03-01",
      "zz_unknown",
    ]);
    expect(screen.getByTestId("company-proposal").textContent).toContain(
      "Showing the newest 2 of 7.",
    );
  });
  it("names the amendments in a note and does not let them be chosen", async () => {
    serveCompany(
      [doc()],
      [
        companyGroup(1, {
          amendments: [
            paper(8, {
              company_document_type: "akta_perubahan",
              file_name: "Zz amendment",
            }),
          ],
        }),
      ],
    );
    mount();
    await screen.findByTestId("company-proposal");
    expect(screen.getByTestId("company-amendments").textContent).toContain(
      "Zz amendment",
    );
    expect(Array.from(select().options).some((o) => o.value === "8")).toBe(
      false,
    );
  });
  it("falls back to the placeholder when the picked paper is no longer offered", async () => {
    serveCompany([doc()], [companyGroup()]);
    mount();
    await screen.findByTestId("company-proposal");
    fireEvent.change(select(), { target: { value: "6" } });
    expect(use().disabled).toBe(false);
    serveCompany([doc()], [companyGroup(1, { options: [paper(5), paper(7)] })]);
    apiMock.post.mockRejectedValue(
      new ApiError("Conflict", 409, {
        detail: { code: "proposal_changed", message: "changed" },
      }),
    );
    fireEvent.click(use());
    await waitFor(() => expect(toastMock.error).toHaveBeenCalled());
    await waitFor(() =>
      expect(Array.from(select().options).some((o) => o.value === "7")).toBe(
        true,
      ),
    );
    expect(select().value).toBe("");
    expect(use().disabled).toBe(true);
  });
  it("reads again quietly after a 409 and retries nothing", async () => {
    serveCompany([doc()], [companyGroup()]);
    apiMock.post.mockRejectedValue(
      new ApiError("Conflict", 409, {
        detail: { code: "proposal_changed", message: "changed" },
      }),
    );
    mount();
    await screen.findByTestId("company-proposal");
    const before = reads(docsUrl);
    fireEvent.change(select(), { target: { value: "5" } });
    fireEvent.click(use());
    await waitFor(() => expect(reads(docsUrl)).toBe(before + 1));
    expect(apiMock.post).toHaveBeenCalledTimes(1);
    expect(toastMock.error).toHaveBeenCalledWith(
      "This proposal changed. Look again.",
    );
  });
  it("posts once for two presses made before the card draws again", async () => {
    serveCompany([doc()], [companyGroup(1, { options: [paper(5)], total: 1 })]);
    apiMock.post.mockReturnValue(new Promise(() => {}));
    mount();
    await screen.findByTestId("company-proposal");
    fireEvent.click(use());
    fireEvent.click(decline());
    expect(apiMock.post).toHaveBeenCalledTimes(1);
  });
  it("draws only the company line when an intake paper is proposed for the same slot", async () => {
    serveCompany(
      [doc(), doc(2)],
      [companyGroup(1, { options: [paper(5)], total: 1 })],
      [],
      [
        {
          ...proposal(1),
          source: "whatsapp",
          from_practice_id: 0,
          document_id: 7,
          from_service: null,
        },
        {
          ...proposal(2),
          source: "whatsapp",
          from_practice_id: 0,
          document_id: 8,
          from_service: null,
        },
      ],
    );
    mount();
    await screen.findByTestId("company-proposal");
    const lines = screen.getAllByTestId("reuse-proposal");
    expect(lines).toHaveLength(1);
    expect(lines[0].textContent).toContain("WhatsApp");
  });
  it("names the paper of a verified slot, with no comma when the file has no name", async () => {
    serveCompany(
      [doc(1, "verified"), doc(2, "verified")],
      [],
      [filled(1), filled(2, { file_name: null })],
    );
    mount();
    const lines = await screen.findAllByTestId("company-confirmed");
    expect(lines.map((l) => l.textContent)).toEqual([
      "From the company file: Deed of establishment, Zz deed 5",
      "From the company file: Deed of establishment",
    ]);
    expect(within(lines[0]).queryAllByRole("button")).toHaveLength(0);
  });
  it.each([
    [false, "From the company file: Deed of establishment, Zz deed 5"],
    [true, "The company paper was removed."],
  ])(
    "names the paper on a closed practice, removed %s",
    async (removed, sentence) => {
      apiMock.get.mockImplementation(async (url: string) =>
        url === docsUrl
          ? [doc(1, "verified")]
          : url === reuseUrl
            ? {
                available: false,
                proposals: [],
                company_proposals: [],
                company_confirmed: [filled(1, { removed })],
              }
            : [],
      );
      mount(true);
      const line = await screen.findByTestId("company-confirmed");
      expect(line.textContent).toBe(sentence);
    },
  );
  it("says the company paper was removed, and not a stale name", async () => {
    serveCompany([doc(1, "verified")], [], [filled(1, { removed: true })]);
    mount();
    const line = await screen.findByTestId("company-confirmed");
    expect(line.textContent).toBe("The company paper was removed.");
  });
  it("draws no company line on a verified slot that is not listed, nor on a pending one's confirmed entry", async () => {
    serveCompany([doc(1, "verified"), doc(2)], [], [filled(2)]);
    mount();
    await waitFor(() => expect(reads(reuseUrl)).toBeGreaterThan(0));
    await screen.findByText("Zz paper 1");
    expect(screen.queryByTestId("company-confirmed")).toBeNull();
  });
  it("gives a reader one paper by name and no control", async () => {
    serveCompany([doc()], [companyGroup(1, { options: [paper(5)], total: 1 })]);
    mount(true);
    const line = await screen.findByTestId("company-proposal");
    expect(line.textContent).toContain(
      "Proposed by Kita · from the company file · Deed of establishment · Zz deed 5",
    );
    expect(screen.queryByTestId("company-paper-select")).toBeNull();
    expect(within(line).queryAllByRole("button")).toHaveLength(0);
  });
  it("tells a reader only how many papers there are when there are several", async () => {
    serveCompany([doc()], [companyGroup(1, { total: 7 })]);
    mount(true);
    const line = await screen.findByTestId("company-proposal");
    expect(line.textContent).toBe(
      "Proposed by Kita · from the company file · 7 papers to pick from",
    );
    expect(line.textContent).not.toContain("Zz deed");
    expect(line.textContent).not.toContain("Showing the newest");
    expect(screen.queryByTestId("company-paper-select")).toBeNull();
    expect(within(line).queryAllByRole("button")).toHaveLength(0);
  });
  it.each([
    ["akta_pendirian", "Deed of establishment"],
    ["akta_perubahan", "Deed of amendment"],
    ["nib", "NIB"],
    ["npwp", "NPWP"],
    ["sk_decree", "Establishment decree"],
    ["sk_menhumkam", "Establishment decree"],
  ])("labels the paper type %s as %s", async (type, label) => {
    serveCompany(
      [doc()],
      [
        companyGroup(1, {
          options: [paper(5, { company_document_type: type, file_name: null })],
          total: 1,
        }),
      ],
    );
    mount();
    const line = await screen.findByTestId("company-proposal");
    expect(line.textContent).toContain(`from the company file · ${label}`);
    expect(line.textContent).not.toContain(type === "nib" ? "zzz" : type);
  });
  it("reads the documents again, quietly, each time the token rises, and not at first", async () => {
    serveCompany([doc()], [companyGroup()]);
    const view = mount(false, 0);
    await screen.findByTestId("company-proposal");
    await act(async () => {});
    const first = reads(docsUrl);
    expect(first).toBe(1);
    const again = (token: number) =>
      view.rerender(
        <RequiredDocumentsCard
          practiceId={1}
          cockpit={cockpit}
          staffUpload
          refreshToken={token}
        />,
      );
    again(0);
    await act(async () => {});
    expect(reads(docsUrl)).toBe(first);
    again(1);
    await waitFor(() => expect(reads(docsUrl)).toBe(first + 1));
    // the rows stay drawn: no spinner replaces them
    expect(screen.getByTestId("company-proposal")).toBeTruthy();
    again(1);
    await act(async () => {});
    expect(reads(docsUrl)).toBe(first + 1);
    again(2);
    await waitFor(() => expect(reads(docsUrl)).toBe(first + 2));
  });
});

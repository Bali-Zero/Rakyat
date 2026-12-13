import { ApiError } from "@/lib/api/error-handler";
import {
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ReviewPage from "./page";

// Pins the body the review page POSTs on approve, and what the reviewer is
// told afterwards. Placeholder ids/names only (public repo, intake is PII-L2).

const createClientMock = vi.hoisted(() => vi.fn());
const getProfileMock = vi.hoisted(() => vi.fn());
const getUserProfileMock = vi.hoisted(() => vi.fn());

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  getToken: vi.fn(() => null),
  getProfile: getProfileMock,
  getUserProfile: getUserProfileMock,
  crm: { createClient: createClientMock },
}));

vi.mock("@/lib/api", () => ({ api: apiMock }));

vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

const SUMMARY = {
  proposal_id: 1,
  doc_type: "passport",
  decision: "AUTO_ATTACH",
  source: "whatsapp",
  status: "review_pending",
  received_by: "staff@example.test",
  entity_candidates: [{ client_id: 21, full_name: "Client One" }],
  extracted_fields: { name: "Client One" },
  created_at: "2026-06-15T09:00:00Z",
};
const DETAIL = { ...SUMMARY, routing: {} };
const NO_CANDIDATE_DETAIL = {
  ...SUMMARY,
  decision: "NO_MATCH",
  entity_candidates: [],
  routing: {},
  extracted_fields: { name: "New Client" },
};
const DETAIL_WITH_PRACTICE = {
  ...SUMMARY,
  routing: { client_id: 21, practice_id: 7 },
};
const PRACTICES = {
  items: [{ practice_id: 7, practice_type_code: "KITAS", status: "active" }],
};

let detailBody: Record<string, unknown> = DETAIL;

function approveCalls(): Array<Record<string, unknown>> {
  return apiMock.post.mock.calls
    .filter((c: unknown[]) => String(c[0]).endsWith("/approve"))
    .map((c: unknown[]) => c[1] as Record<string, unknown>);
}

function queueGets(): number {
  return apiMock.get.mock.calls.filter((c: unknown[]) =>
    String(c[0]).startsWith("/api/intake/review/queue"),
  ).length;
}

async function openDetail() {
  render(<ReviewPage />);
  fireEvent.click(
    (await screen.findAllByRole("button", { name: "Review" }))[0],
  );
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled(),
  );
}

describe("ReviewPage approve (decide)", () => {
  let approveImpl: () => Promise<unknown>;

  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.clear();
    window.localStorage.clear();
    detailBody = DETAIL;
    approveImpl = async () => ({
      proposal_id: 1,
      dry_run: false,
      outcome: "committed",
      status: "routed",
    });
    getUserProfileMock.mockReturnValue({
      email: "staff@example.test",
      role: "admin",
    });
    getProfileMock.mockResolvedValue({ email: "staff@example.test" });
    apiMock.get.mockImplementation(async (endpoint: string) => {
      if (endpoint.startsWith("/api/intake/review/queue"))
        return { items: [SUMMARY] };
      if (endpoint === "/api/intake/review/document-categories")
        return { items: [] };
      if (endpoint === "/api/intake/review/1") return detailBody;
      if (/\/clients\/21\/practices$/.test(endpoint)) return PRACTICES;
      if (/\/clients\/\d+\/practices$/.test(endpoint)) return { items: [] };
      throw new Error(`Unexpected GET ${endpoint}`);
    });
    apiMock.post.mockImplementation(async (endpoint: string) => {
      if (endpoint.endsWith("/claim"))
        return {
          proposal_id: 1,
          claim_token: "tok-1",
          lease_expires_at: "2026-06-15T10:15:00Z",
        };
      if (endpoint.endsWith("/approve")) return approveImpl();
      return {};
    });
  });

  it("(a) approves with claim_token, client_id, practice_id null and no final_fields", async () => {
    await openDetail();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    const body = approveCalls()[0];
    expect(
      apiMock.post.mock.calls.find((c: unknown[]) =>
        String(c[0]).endsWith("/approve"),
      )![0],
    ).toBe("/api/intake/review/1/approve");
    expect(body.claim_token).toBe("tok-1");
    expect(body.client_id).toBe(21);
    expect(body).toHaveProperty("practice_id", null);
    expect(body).toHaveProperty("document_category");
    expect(body).not.toHaveProperty("final_fields");
    expect(
      await screen.findByText(/Document filed to Client One/),
    ).toBeVisible();
  });

  it("(b) sends only the edited field in final_fields", async () => {
    detailBody = {
      ...DETAIL,
      extracted_fields: { name: "Client One", nationality: "US" },
    };
    await openDetail();
    fireEvent.change(screen.getByLabelText("nationality"), {
      target: { value: "ID" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    expect(approveCalls()[0].final_fields).toEqual({ nationality: "ID" });
  });

  it("(c) an approve refused as already routed shows the already-filed notice and refetches, no red failure", async () => {
    approveImpl = async () => {
      throw new Error("Proposal must be review_claimed (status=routed).");
    };
    await openDetail();
    const before = queueGets();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(
      await screen.findByText(
        /already approved \(by you or someone else\) — refreshing the queue\. Check in Kita that it arrived\./,
      ),
    ).toBeVisible();
    expect(screen.queryByText(/already filed/)).not.toBeInTheDocument();
    await waitFor(() => expect(queueGets()).toBeGreaterThan(before));
    expect(screen.queryByText(/failed/i)).not.toBeInTheDocument();
  });

  it("(d) a dry-run response shows the dry-run notice", async () => {
    approveImpl = async () => ({
      proposal_id: 1,
      dry_run: true,
      outcome: "committed",
      status: "review_claimed",
    });
    await openDetail();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText(/Approved in dry-run mode/)).toBeVisible();
  });

  it("(e) a committed-but-undelivered response warns and does NOT say the document was filed", async () => {
    approveImpl = async () => ({
      proposal_id: 1,
      dry_run: false,
      outcome: "committed",
      status: "committed_local_delivery_failed",
      crm_push: { status: "server_error" },
    });
    await openDetail();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(
      await screen.findByText(/NOT delivered to Kita\/Drive/),
    ).toBeVisible();
    expect(screen.queryByText(/Document filed/)).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(
      /do not approve it again/,
    );
  });

  async function createFromSecondaryLink() {
    createClientMock.mockResolvedValue({
      id: 999,
      full_name: "New Client",
      assigned_to: "staff@example.test",
    });
    fireEvent.click(
      await screen.findByText("➕ None of these — create a new client"),
    );
    fireEvent.click(
      await screen.findByRole("button", {
        name: "➕ Create new client + file this document",
      }),
    );
  }

  it("(f) files a newly created client with practice_id null, not the previous candidate's practice", async () => {
    detailBody = DETAIL_WITH_PRACTICE;
    await openDetail();
    // The routing hint's practice is selected for the existing candidate.
    await waitFor(() =>
      expect(
        (
          screen.getByRole("option", { name: /archive only/ })
            .parentElement as HTMLSelectElement
        ).value,
      ).toBe("7"),
    );
    await createFromSecondaryLink();
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    const body = approveCalls()[0];
    expect(body.client_id).toBe(999);
    expect(body).toHaveProperty("practice_id", null);
  });

  it("(g) an approve failing after the client was created does not create a second client on retry", async () => {
    let calls = 0;
    approveImpl = async () => {
      calls += 1;
      if (calls === 1) throw new ApiError("boom", 422);
      return {
        proposal_id: 1,
        dry_run: false,
        outcome: "committed",
        status: "routed",
      };
    };
    await openDetail();
    await createFromSecondaryLink();
    expect(
      await screen.findByText(/Client created; filing failed/),
    ).toBeVisible();
    // Retry through the secondary link too: still no second create.
    fireEvent.click(
      await screen.findByText("➕ None of these — create a new client"),
    );
    fireEvent.click(
      await screen.findByRole("button", {
        name: "➕ Create new client + file this document",
      }),
    );
    await waitFor(() => expect(approveCalls()).toHaveLength(2));
    expect(createClientMock).toHaveBeenCalledTimes(1);
    expect(approveCalls()[1].client_id).toBe(999);
    expect(approveCalls()[1]).toHaveProperty("practice_id", null);
  });

  it("(h) a practice re-selected after opening the create form still files the new client with practice_id null", async () => {
    detailBody = DETAIL_WITH_PRACTICE;
    await openDetail();
    const select = () =>
      screen.getByRole("option", { name: /archive only/ })
        .parentElement as HTMLSelectElement;
    await waitFor(() => expect(select().value).toBe("7"));
    createClientMock.mockResolvedValue({
      id: 999,
      full_name: "New Client",
      assigned_to: "staff@example.test",
    });
    fireEvent.click(
      await screen.findByText("➕ None of these — create a new client"),
    );
    fireEvent.change(select(), { target: { value: "7" } });
    expect(select().value).toBe("7");
    fireEvent.click(
      await screen.findByRole("button", {
        name: "➕ Create new client + file this document",
      }),
    );
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    expect(approveCalls()[0].client_id).toBe(999);
    expect(approveCalls()[0]).toHaveProperty("practice_id", null);
  });

  async function createThenLeaseExpires() {
    detailBody = NO_CANDIDATE_DETAIL;
    let calls = 0;
    approveImpl = async () => {
      calls += 1;
      if (calls === 1) throw new Error("Claim lease expired - re-claim first.");
      return {
        proposal_id: 1,
        dry_run: false,
        outcome: "committed",
        status: "routed",
      };
    };
    createClientMock.mockResolvedValue({
      id: 999,
      full_name: "New Client",
      assigned_to: "staff@example.test",
    });
    render(<ReviewPage />);
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Review" }))[0],
    );
    fireEvent.click(
      await screen.findByRole("button", {
        name: "➕ Create new client + file this document",
      }),
    );
    expect(
      await screen.findByText(/Reopen the document and press Approve/),
    ).toBeVisible();
    expect(createClientMock).toHaveBeenCalledTimes(1);
  }

  async function reopenAndApproveToFirstClient() {
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Review" }))[0],
    );
    // No create form, a plain note, and Approve is ready.
    expect(
      await screen.findByText(/A client was already created for this document/),
    ).toBeVisible();
    expect(
      screen.queryByRole("button", {
        name: "➕ Create new client + file this document",
      }),
    ).not.toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveCalls()).toHaveLength(2));
    expect(createClientMock).toHaveBeenCalledTimes(1);
    expect(approveCalls()[1].client_id).toBe(999);
    expect(approveCalls()[1]).toHaveProperty("practice_id", null);
  }

  it("(i) close + reopen after a lease-expired 409 files to the first created client, no second create", async () => {
    await createThenLeaseExpires();
    fireEvent.click(screen.getByRole("button", { name: "✕" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    await reopenAndApproveToFirstClient();
  });

  it("(j) a page reload (localStorage) does not lose the created client", async () => {
    await createThenLeaseExpires();
    expect(window.localStorage.getItem("review:created-client:1")).toBe(
      JSON.stringify({ client_id: 999, full_name: "New Client" }),
    );
    cleanup();
    await reopenAfterReload();
  });

  async function reopenAfterReload() {
    render(<ReviewPage />);
    await reopenAndApproveToFirstClient();
  }

  it("(k) the approve call carries a timeout above the backend delivery budget", async () => {
    await openDetail();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    const call = apiMock.post.mock.calls.find((c: unknown[]) =>
      String(c[0]).endsWith("/approve"),
    )!;
    // Two pushes of up to 60 + 5 + 60 s each, under the 300 s proxy maxDuration.
    expect(call[2]).toBeGreaterThanOrEqual(250_000);
    expect(call[2]).toBeLessThan(300_000);
  });

  it("(g2) a timeout on approve after the create says the filing is not confirmed, never 'not filed', and the retry files to the same client", async () => {
    let calls = 0;
    approveImpl = async () => {
      calls += 1;
      if (calls === 1) throw new Error("Request timeout");
      return {
        proposal_id: 1,
        dry_run: false,
        outcome: "committed",
        status: "routed",
      };
    };
    await openDetail();
    await createFromSecondaryLink();
    expect(
      await screen.findByText(/Client created; filing not confirmed/),
    ).toBeVisible();
    expect(screen.queryByText(/was not filed/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveCalls()).toHaveLength(2));
    expect(createClientMock).toHaveBeenCalledTimes(1);
    expect(approveCalls()[1].client_id).toBe(999);
  });

  it("(D1) a second tab (fresh render sharing only localStorage) reuses the created client", async () => {
    await createThenLeaseExpires();
    window.sessionStorage.clear(); // a new tab has its own sessionStorage
    cleanup();
    await reopenAfterReload();
  });

  it("(D1b) after closeDetail, a fresh render in a new tab still reuses it", async () => {
    await createThenLeaseExpires();
    fireEvent.click(screen.getByRole("button", { name: "✕" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    window.sessionStorage.clear();
    cleanup();
    await reopenAfterReload();
  });

  async function openNoCandidateAndCreate() {
    detailBody = NO_CANDIDATE_DETAIL;
    render(<ReviewPage />);
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Review" }))[0],
    );
    fireEvent.click(
      await screen.findByRole("button", {
        name: "➕ Create new client + file this document",
      }),
    );
  }
  const CREATE_NAME = "➕ Create new client + file this document";
  const UNKNOWN_SENTENCE =
    /The client may have been created\. Search for them in the client picker before creating a new one\./;

  it("(F1b) a timeout on create invites no retry, disables create (also in a fresh render), and picking a client lets Approve proceed", async () => {
    createClientMock.mockRejectedValue(new Error("Request timeout"));
    await openNoCandidateAndCreate();
    expect(await screen.findByText(UNKNOWN_SENTENCE)).toBeVisible();
    expect(screen.queryByText(/Please retry/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: CREATE_NAME })).toBeDisabled();
    expect(
      window.localStorage.getItem("review:create-unknown:1"),
    ).not.toBeNull();
    expect(createClientMock).toHaveBeenCalledTimes(1);

    cleanup();
    window.sessionStorage.clear();
    render(<ReviewPage />);
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Review" }))[0],
    );
    expect(await screen.findByText(UNKNOWN_SENTENCE)).toBeVisible();
    expect(screen.getByRole("button", { name: CREATE_NAME })).toBeDisabled();

    // Pick an existing client from the picker.
    const baseGet = apiMock.get.getMockImplementation()!;
    apiMock.get.mockImplementation(async (endpoint: string) => {
      if (endpoint.startsWith("/api/intake/review/clients/search"))
        return {
          items: [{ client_id: 55, full_name: "Found Client", score: 1 }],
        };
      return baseGet(endpoint);
    });
    fireEvent.change(
      screen.getByPlaceholderText("Search client by name, phone or email…"),
      { target: { value: "Found" } },
    );
    fireEvent.click(await screen.findByText("Found Client"));
    expect(window.localStorage.getItem("review:create-unknown:1")).toBeNull();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    expect(approveCalls()[0].client_id).toBe(55);
    expect(createClientMock).toHaveBeenCalledTimes(1);
  });

  it("(F1b) a 5xx on create is also an unknown outcome", async () => {
    createClientMock.mockRejectedValue(new ApiError("boom", 503));
    await openNoCandidateAndCreate();
    expect(await screen.findByText(UNKNOWN_SENTENCE)).toBeVisible();
    expect(screen.getByRole("button", { name: CREATE_NAME })).toBeDisabled();
  });

  it("(F1b) a clear 4xx refusal keeps the plain retry message and no marker", async () => {
    createClientMock.mockRejectedValue(new ApiError("bad", 422));
    await openNoCandidateAndCreate();
    expect(
      await screen.findByText("Could not create the client. Please retry."),
    ).toBeVisible();
    expect(screen.queryByText(UNKNOWN_SENTENCE)).not.toBeInTheDocument();
    expect(window.localStorage.getItem("review:create-unknown:1")).toBeNull();
    expect(screen.getByRole("button", { name: CREATE_NAME })).toBeEnabled();
  });

  it("(terminal) opening an already-terminal document drops both keys", async () => {
    window.localStorage.setItem(
      "review:created-client:1",
      JSON.stringify({ client_id: 999, full_name: "New Client" }),
    );
    window.localStorage.setItem("review:create-unknown:1", "1");
    detailBody = { ...DETAIL, status: "routed" };
    render(<ReviewPage />);
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Review" }))[0],
    );
    await screen.findAllByText(/This proposal is .* — view only\./);
    expect(window.localStorage.getItem("review:created-client:1")).toBeNull();
    expect(window.localStorage.getItem("review:create-unknown:1")).toBeNull();
  });

  it.each([
    ["D3 a 200 outcome blocked", { outcome: "blocked", dry_run: false }],
    ["D4 a dry run", { outcome: "committed", dry_run: true }],
  ])("(%s) keeps the created-client record", async (_n, resp) => {
    approveImpl = async () => ({
      proposal_id: 1,
      status: "review_claimed",
      ...resp,
    });
    createClientMock.mockResolvedValue({
      id: 999,
      full_name: "New Client",
      assigned_to: "staff@example.test",
    });
    await openNoCandidateAndCreate();
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(window.localStorage.getItem("review:created-client:1")).toBe(
      JSON.stringify({ client_id: 999, full_name: "New Client" }),
    );
  });

  it("(D6) a record for another proposal id is never applied to this one", async () => {
    window.localStorage.setItem(
      "review:created-client:2",
      JSON.stringify({ client_id: 999, full_name: "New Client" }),
    );
    window.localStorage.setItem("review:create-unknown:2", "1");
    detailBody = NO_CANDIDATE_DETAIL;
    render(<ReviewPage />);
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Review" }))[0],
    );
    expect(
      await screen.findByRole("button", { name: CREATE_NAME }),
    ).toBeEnabled();
    expect(
      screen.queryByText(/A client was already created/),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(UNKNOWN_SENTENCE)).not.toBeInTheDocument();
  });

  it("(W1) the marker is written before the create call: a tab closed mid-create reopens with create disabled", async () => {
    createClientMock.mockReturnValue(new Promise(() => {}));
    await openNoCandidateAndCreate();
    await waitFor(() => expect(createClientMock).toHaveBeenCalledTimes(1));
    expect(
      window.localStorage.getItem("review:create-unknown:1"),
    ).not.toBeNull();
    cleanup();
    window.sessionStorage.clear();
    render(<ReviewPage />);
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Review" }))[0],
    );
    expect(await screen.findByText(UNKNOWN_SENTENCE)).toBeVisible();
    expect(screen.getByRole("button", { name: CREATE_NAME })).toBeDisabled();
    expect(createClientMock).toHaveBeenCalledTimes(1);
  });

  it("(W2) a create that answers replaces the marker with the created-client record", async () => {
    approveImpl = async () => ({
      proposal_id: 1,
      status: "review_claimed",
      outcome: "committed",
      dry_run: true,
    });
    createClientMock.mockResolvedValue({
      id: 999,
      full_name: "New Client",
      assigned_to: "staff@example.test",
    });
    await openNoCandidateAndCreate();
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    expect(window.localStorage.getItem("review:create-unknown:1")).toBeNull();
    expect(window.localStorage.getItem("review:created-client:1")).toBe(
      JSON.stringify({ client_id: 999, full_name: "New Client" }),
    );
  });

  it("(W3) a tab opened before another tab's create reads the marker at click time and does not create", async () => {
    detailBody = NO_CANDIDATE_DETAIL;
    render(<ReviewPage />);
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Review" }))[0],
    );
    const create = await screen.findByRole("button", { name: CREATE_NAME });
    await waitFor(() => expect(create).toBeEnabled());
    window.localStorage.setItem("review:create-unknown:1", "1");
    fireEvent.click(create);
    expect(await screen.findByText(UNKNOWN_SENTENCE)).toBeVisible();
    expect(screen.getByRole("button", { name: CREATE_NAME })).toBeDisabled();
    expect(createClientMock).not.toHaveBeenCalled();
  });

  it("(W4) a duplicate-company warning drops the marker, so the confirming second press creates", async () => {
    createClientMock
      .mockRejectedValueOnce({
        data: {
          detail: {
            error: "possible_duplicate_company_name",
            message: "A company with this name exists.",
          },
        },
      })
      .mockResolvedValueOnce({
        id: 999,
        full_name: "New Client",
        assigned_to: "staff@example.test",
      });
    await openNoCandidateAndCreate();
    expect(
      await screen.findByText(/Submit again to create it anyway\./),
    ).toBeVisible();
    expect(window.localStorage.getItem("review:create-unknown:1")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: CREATE_NAME }));
    await waitFor(() => expect(createClientMock).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    expect(approveCalls()[0].client_id).toBe(999);
  });
});

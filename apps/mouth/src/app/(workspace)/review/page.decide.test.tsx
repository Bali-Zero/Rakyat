import { ApiError } from "@/lib/api/error-handler";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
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

  it("a decision being sent keeps the editor shut, and says so only meanwhile", async () => {
    const listed = apiMock.get.getMockImplementation()!;
    const clients = [{ client_id: 21, full_name: "Client One" }];
    const waiting = { proposal_id: 2, doc_type: "nib", why: "Why.", clients };
    apiMock.get.mockImplementation(async (endpoint: string) =>
      endpoint.includes("/ready")
        ? { items: [waiting], total: 1 }
        : listed(endpoint),
    );
    let answer = (_: unknown) => {};
    approveImpl = () => new Promise((resolve) => (answer = resolve));
    render(<ReviewPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Client One" }));
    const yes = screen.getByRole("button", { name: "Yes, file it" });
    await waitFor(() => expect(yes).toBeEnabled(), { timeout: 2000 });
    fireEvent.click(yes);
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    expect(screen.getByText(/is still being sent/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    answer({ outcome: "blocked", status: "review_claimed", dry_run: false });
    expect(await screen.findByRole("alert")).toHaveTextContent("not filed.");
    expect(screen.queryByText(/is still being sent/)).toBeNull();
  });

  it("a notice of the quick review goes when its document opens in the editor", async () => {
    const listed = apiMock.get.getMockImplementation()!;
    const clients = [{ client_id: 21, full_name: "Client One" }];
    const waiting = { proposal_id: 1, doc_type: "nib", why: "Why.", clients };
    apiMock.get.mockImplementation(async (endpoint: string) =>
      endpoint.includes("/ready")
        ? { items: [waiting], total: 1 }
        : listed(endpoint),
    );
    approveImpl = async () => ({
      outcome: "blocked",
      status: "review_claimed",
      dry_run: false,
    });
    render(<ReviewPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Client One" }));
    const yes = screen.getByRole("button", { name: "Yes, file it" });
    await waitFor(() => expect(yes).toBeEnabled(), { timeout: 2000 });
    fireEvent.click(yes);
    expect(await screen.findByRole("alert")).toHaveTextContent("not filed.");
    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    await screen.findByRole("button", { name: "Approve" });
    expect(screen.queryByText(/not filed\./)).toBeNull();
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
    // A 5xx or a timeout may still have written: the retry guidance is the
    // same for both, and never claims "no answer arrived" (a 5xx answers).
    expect(
      screen.getByText(
        /Press Approve: it files to the created client \(no second client is made\); if the document was already filed, the page says it was already approved\./,
      ),
    ).toBeVisible();
    expect(screen.queryByText(/no answer arrived/)).not.toBeInTheDocument();
    expect(screen.queryByText(/was not filed/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveCalls()).toHaveLength(2));
    expect(createClientMock).toHaveBeenCalledTimes(1);
    expect(approveCalls()[1].client_id).toBe(999);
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

  it.each([
    ["a timeout", new Error("Request timeout")],
    ["a 5xx", new ApiError("boom", 503)],
  ])(
    "an unknown-outcome create (%s) shows the search sentence, never 'Please retry', and the button stays available",
    async (_n, createError) => {
      createClientMock.mockRejectedValue(createError);
      await openNoCandidateAndCreate();
      expect(await screen.findByText(UNKNOWN_SENTENCE)).toBeVisible();
      expect(screen.queryByText(/Please retry/)).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: CREATE_NAME })).toBeEnabled();
      expect(createClientMock).toHaveBeenCalledTimes(1);
    },
  );

  it("a clear 4xx refusal on create keeps the plain retry message", async () => {
    createClientMock.mockRejectedValue(new ApiError("bad", 422));
    await openNoCandidateAndCreate();
    expect(
      await screen.findByText("Could not create the client. Please retry."),
    ).toBeVisible();
    expect(screen.queryByText(UNKNOWN_SENTENCE)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: CREATE_NAME })).toBeEnabled();
  });

  it.each([
    ["D3 a 200 outcome blocked", { outcome: "blocked", dry_run: false }],
    ["D4 a dry run", { outcome: "committed", dry_run: true }],
  ])(
    "(%s) keeps the created-client record in memory: a retry files to it with one create",
    async (_n, resp) => {
      let calls = 0;
      approveImpl = async () => {
        calls += 1;
        if (calls === 1)
          return {
            proposal_id: 1,
            status: "review_claimed",
            ...(resp as Record<string, unknown>),
          };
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
      await openNoCandidateAndCreate();
      await waitFor(() => expect(approveCalls()).toHaveLength(1));
      await waitFor(() =>
        expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
      );
      await reopenAndApproveToFirstClient();
    },
  );

  it("a committed approve drops the created-client record: reopening the document offers the create form again", async () => {
    createClientMock.mockResolvedValue({
      id: 999,
      full_name: "New Client",
      assigned_to: "staff@example.test",
    });
    await openNoCandidateAndCreate();
    await waitFor(() => expect(approveCalls()).toHaveLength(1));
    expect(
      await screen.findByText(/Document filed to New Client/),
    ).toBeVisible();
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    // Reopen the same document from the refreshed queue: the record is gone,
    // so the create form leads again.
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Review" }))[0],
    );
    expect(
      await screen.findByRole("button", { name: CREATE_NAME }),
    ).toBeVisible();
    expect(
      screen.queryByText(/A client was already created/),
    ).not.toBeInTheDocument();
  });
});

// ── Two documents: a created-client record belongs to ONE proposal ─────────
// Doc 1 ("New Client") and doc 2 ("Client One") are both NO_MATCH rows with
// no candidates, so each leads with its own create form. Created client ids
// are handed out from 901 up, in create order.
describe("ReviewPage across two documents", () => {
  const CREATE_BUTTON = "➕ Create new client + file this document";
  const OK = { dry_run: false, outcome: "committed", status: "routed" };
  const row = (id: number, name: string) => ({
    proposal_id: id,
    doc_type: "passport",
    decision: "NO_MATCH",
    source: "whatsapp",
    status: "review_pending",
    received_by: "staff@example.test",
    entity_candidates: [] as unknown[],
    extracted_fields: { name },
    created_at: "2026-06-15T09:00:00Z",
  });

  let details: Record<number, Record<string, unknown>>;
  let approveImpl: (id: number) => Promise<unknown>;

  function approveCallsFor(id?: number): Array<Record<string, unknown>> {
    return apiMock.post.mock.calls
      .filter(
        (c: unknown[]) =>
          String(c[0]).endsWith("/approve") &&
          (id === undefined || String(c[0]).includes(`/${id}/`)),
      )
      .map((c: unknown[]) => c[1] as Record<string, unknown>);
  }

  async function openRow(index: number) {
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Review" }))[index],
    );
  }

  async function closeOpenDoc() {
    fireEvent.click(screen.getByRole("button", { name: "✕" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  }

  beforeEach(() => {
    vi.clearAllMocks();
    details = {
      1: { ...row(1, "New Client"), routing: {} },
      2: { ...row(2, "Client One"), routing: {} },
    };
    approveImpl = async (id) => ({ proposal_id: id, ...OK });
    getUserProfileMock.mockReturnValue({
      email: "staff@example.test",
      role: "admin",
    });
    getProfileMock.mockResolvedValue({ email: "staff@example.test" });
    apiMock.get.mockImplementation(async (endpoint: string) => {
      if (endpoint.startsWith("/api/intake/review/queue"))
        return { items: [row(1, "New Client"), row(2, "Client One")] };
      if (endpoint === "/api/intake/review/document-categories")
        return { items: [] };
      const m = endpoint.match(/^\/api\/intake\/review\/(\d+)$/);
      if (m) return details[Number(m[1])];
      if (/\/clients\/\d+\/practices$/.test(endpoint)) return { items: [] };
      throw new Error(`Unexpected GET ${endpoint}`);
    });
    apiMock.post.mockImplementation(async (endpoint: string) => {
      const m = endpoint.match(/review\/(\d+)\//);
      const id = m ? Number(m[1]) : 0;
      if (endpoint.endsWith("/claim"))
        return {
          proposal_id: id,
          claim_token: `tok-${id}`,
          lease_expires_at: "2026-06-15T10:15:00Z",
        };
      if (endpoint.endsWith("/approve")) return approveImpl(id);
      return {};
    });
    let nextId = 900;
    createClientMock.mockImplementation(async (p: { full_name: string }) => ({
      id: ++nextId,
      full_name: p.full_name,
      assigned_to: "staff@example.test",
    }));
  });

  it("a client created for doc 1 is never offered or applied when doc 2 is opened", async () => {
    let calls = 0;
    approveImpl = async (id) => {
      calls += 1;
      if (calls === 1) throw new ApiError("boom", 422);
      return { proposal_id: id, ...OK };
    };
    render(<ReviewPage />);
    // Doc 1: the client is created but the filing fails, so the record stays.
    await openRow(0);
    fireEvent.click(await screen.findByRole("button", { name: CREATE_BUTTON }));
    expect(
      await screen.findByText(/Client created; filing failed/),
    ).toBeVisible();
    await closeOpenDoc();

    // Doc 2 leads with its own create form and shows no trace of doc 1's
    // client; its create files doc 2 to a SECOND, new client.
    await openRow(1);
    expect(
      await screen.findByRole("button", { name: CREATE_BUTTON }),
    ).toBeVisible();
    expect(
      screen.queryByText(/A client was already created/),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: CREATE_BUTTON }));
    await waitFor(() => expect(approveCallsFor(2)).toHaveLength(1));
    expect(createClientMock).toHaveBeenCalledTimes(2);
    expect(approveCallsFor(2)[0].client_id).toBe(902);
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );

    // Doc 1 still files to its own client, with no third create.
    await openRow(0);
    expect(
      await screen.findByText(/A client was already created for this document/),
    ).toBeVisible();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveCallsFor(1)).toHaveLength(2));
    expect(approveCallsFor(1)[1].client_id).toBe(901);
    expect(approveCallsFor(1)[1]).toHaveProperty("practice_id", null);
    expect(createClientMock).toHaveBeenCalledTimes(2);
  });

  it("a create resolving after the reviewer moved to doc 2 never writes into doc 2's panel", async () => {
    let release!: (v: unknown) => void;
    createClientMock.mockImplementationOnce(
      () =>
        new Promise((r) => {
          release = r;
        }),
    );
    render(<ReviewPage />);
    // Start the create on doc 1, then leave before it resolves.
    await openRow(0);
    fireEvent.click(await screen.findByRole("button", { name: CREATE_BUTTON }));
    await waitFor(() => expect(createClientMock).toHaveBeenCalledTimes(1));
    await closeOpenDoc();
    await openRow(1);
    // Doc 2 is open with its own form while doc 1's create is still in flight.
    await screen.findByRole("button", { name: "Creating…" });
    release({
      id: 901,
      full_name: "New Client",
      assigned_to: "staff@example.test",
    });
    // The late create finishes: doc 2's form is usable again, and untouched —
    // no created-for-doc note, no retry text, no doc-1 client as destination.
    await waitFor(() =>
      expect(screen.getByRole("button", { name: CREATE_BUTTON })).toBeEnabled(),
    );
    expect(
      screen.queryByText(/A client was already created/),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Press Approve to retry/),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Client created; filing/),
    ).not.toBeInTheDocument();
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe(
      "Client One",
    );
    expect(
      screen.getByText(/No destination — pick a client/),
    ).toBeInTheDocument();
    expect(approveCallsFor()).toHaveLength(0);
    expect(createClientMock).toHaveBeenCalledTimes(1);

    // The record was still kept for doc 1: reopening it offers the filing.
    await closeOpenDoc();
    await openRow(0);
    expect(
      await screen.findByText(/A client was already created for this document/),
    ).toBeVisible();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(approveCallsFor(1)).toHaveLength(1));
    expect(approveCallsFor(1)[0].client_id).toBe(901);
    expect(approveCallsFor(1)[0]).toHaveProperty("practice_id", null);
    expect(createClientMock).toHaveBeenCalledTimes(1);
  });
  it("a late delivery-failed approve of doc 1 is reported at page level naming it, never on doc 2's panel", async () => {
    let release!: (v: unknown) => void;
    approveImpl = (id) =>
      id === 1
        ? new Promise((r) => {
            release = r;
          })
        : Promise.resolve({ proposal_id: id, ...OK });
    render(<ReviewPage />);
    await openRow(0);
    fireEvent.click(await screen.findByRole("button", { name: CREATE_BUTTON }));
    await waitFor(() => expect(approveCallsFor(1)).toHaveLength(1));
    await closeOpenDoc();
    // Doc 1's row is busy while its approve is in flight: open doc 2, the last row.
    const rows = await screen.findAllByRole("button", { name: "Review" });
    fireEvent.click(rows[rows.length - 1]);
    // Doc 2 is open with its own form while doc 1's create+approve is in flight.
    await screen.findByRole("button", { name: "Creating…" });
    release({
      proposal_id: 1,
      dry_run: false,
      outcome: "committed",
      status: "committed_local_delivery_failed",
    });
    expect(
      await screen.findByText(
        /Saved, but NOT delivered to Kita\/Drive: the passport document you approved before switching\./,
      ),
    ).toBeVisible();
    expect(screen.queryByText(/Document filed to/)).not.toBeInTheDocument();
    expect(
      screen.queryByText(/A client was already created for this document/),
    ).not.toBeInTheDocument();
    expect(approveCallsFor(2)).toHaveLength(0);
  });
});

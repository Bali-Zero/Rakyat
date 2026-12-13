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
      if (calls === 1) throw new Error("boom");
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

  it("(j) a page reload (sessionStorage) does not lose the created client", async () => {
    await createThenLeaseExpires();
    expect(window.sessionStorage.getItem("review:created-client:1")).toBe(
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
    expect(call[2]).toBeGreaterThanOrEqual(120_000);
  });
});

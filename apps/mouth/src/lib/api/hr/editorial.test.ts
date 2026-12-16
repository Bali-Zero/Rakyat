import { beforeEach, describe, expect, it, vi } from "vitest";

const { get, post, put, del } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  del: vi.fn(),
}));
vi.mock("@/lib/api", () => ({ api: { get, post, put, delete: del } }));

import { ApiError } from "@/lib/api/error-handler";
import {
  entryBonus,
  entryStatusView,
  editorialMonths,
  runLabel,
} from "@/lib/hr/editorial-format";
import * as editorial from "./editorial";

const BASE = "/api/hr/editorial";
const ENTRY_ID = "0b6f3f0e-6a52-4f0e-9a43-5d1f6a2c7e11";

describe("editorial client", () => {
  beforeEach(() => vi.clearAllMocks());

  it("calls every endpoint of the contract", () => {
    editorial.getEditorialAccess();
    editorial.listEditorialEntries({ month: "2026-11", status: "pending" });
    editorial.listEditorialCandidates();
    editorial.getEditorialQueue();
    editorial.getEditorialQueue("2026-11");
    editorial.listEditorialHistorical({ q: "tax rule", limit: 50, offset: 0 });
    editorial.getEditorialConfig();
    expect(get.mock.calls.map((c) => c[0])).toEqual([
      `${BASE}/access`,
      `${BASE}/entries?month=2026-11&status=pending`,
      `${BASE}/candidates`,
      `${BASE}/queue`,
      `${BASE}/queue?month=2026-11`,
      `${BASE}/historical?q=tax+rule&limit=50&offset=0`,
      `${BASE}/config`,
    ]);

    const entry: editorial.EditorialEntryCreate = {
      id: ENTRY_ID,
      published_on: "2026-11-20",
      kind: "article",
      title: "T",
      proof_url: "https://example.com/a",
    };
    editorial.createEditorialEntry(entry);
    editorial.createEditorialEntriesBulk([entry]);
    editorial.reviewEditorialEntry(ENTRY_ID, {
      decision: "approved",
      version: 3,
    });
    editorial.reopenEditorialEntry(ENTRY_ID, 4);
    expect(post.mock.calls).toEqual([
      [`${BASE}/entries`, entry],
      [`${BASE}/entries/bulk`, { entries: [entry] }],
      [
        `${BASE}/entries/${ENTRY_ID}/review`,
        { decision: "approved", version: 3 },
      ],
      [`${BASE}/entries/${ENTRY_ID}/reopen`, { version: 4 }],
    ]);

    const rates = {
      article_approved: 1,
      carousel_good: 2,
      carousel_excellent: 3,
    };
    const update: editorial.EditorialEntryUpdate = {
      published_on: "2026-11-20",
      kind: "article",
      title: "T",
      proof_url: "https://example.com/a",
      version: 2,
    };
    editorial.updateEditorialEntry(ENTRY_ID, update);
    editorial.setEditorialContributor("member-a", false);
    editorial.setEditorialRates(rates);
    expect(put.mock.calls).toEqual([
      [`${BASE}/entries/${ENTRY_ID}`, update],
      [`${BASE}/config/contributors/member-a`, { enabled: false }],
      [`${BASE}/config/rates`, rates],
    ]);

    editorial.deleteEditorialEntry(ENTRY_ID);
    expect(del).toHaveBeenCalledWith(`${BASE}/entries/${ENTRY_ID}`);
  });
});

describe("editorial error codes", () => {
  it.each(["constructor", "__proto__", "toString", "hasOwnProperty"])(
    "does not read %s as a code of the map",
    (code) => {
      const error = new ApiError("server text", 409, { code });
      expect(editorial.editorialErrorMessage(error)).toBe("server text");
    },
  );

  it.each([
    "duplicate_url",
    "batch_duplicate_url",
    "version_conflict",
    "already_reviewed",
    "not_reviewed",
    "not_reopenable",
    "id_conflict",
    "not_contributor",
    "bonus_period_locked",
    "off_payroll",
    "self_approval",
    "bonus_run_editorial_pending",
    "forbidden",
    "not_found",
    "validation_error",
    "unauthorized",
    "rate_limited",
    "payload_too_large",
    "bad_request",
  ])("maps %s to its English message", (code) => {
    const error = new ApiError("server text", 409, { code });
    const message = editorial.editorialErrorMessage(error);
    expect(message).toBe(editorial.EDITORIAL_ERROR_MESSAGES[code]);
    expect(message).not.toBe("server text");
  });

  it("keeps the server detail of a validation refusal", () => {
    const error = new ApiError("Title is too long", 422, {
      code: "validation_error",
      detail: "Title is too long",
    });
    expect(editorial.editorialErrorMessage(error)).toBe(
      `${editorial.EDITORIAL_ERROR_MESSAGES.validation_error} (Title is too long)`,
    );
  });

  it.each([
    ["The database connection pool is not initialized.", 503],
    ["HTTP 503", 503],
    ["Internal server error", 500],
  ])("shows the caller's fallback instead of %s", (text, status) => {
    const error = new ApiError(text, status, {
      detail: text,
      correlation_id: "corr-1",
    });
    expect(editorial.editorialErrorInfo(error)).toEqual({
      code: null,
      rows: [],
    });
    expect(editorial.editorialErrorMessage(error, "Fallback")).toBe("Fallback");
    expect(editorial.editorialErrorMessage(error)).toBe(
      "Something went wrong. Please try again.",
    );
  });

  it("keeps the server message for an unknown code and reads the batch rows", () => {
    const error = new ApiError("Title is too long", 422, { rows: [0, 2] });
    expect(editorial.editorialErrorMessage(error)).toBe("Title is too long");
    expect(editorial.editorialErrorInfo(error)).toEqual({
      code: null,
      rows: [0, 2],
    });
    expect(editorial.editorialErrorMessage("boom", "Fallback")).toBe(
      "Fallback",
    );
  });
});

describe("editorial status derivation", () => {
  const view = (
    status: editorial.EditorialStatus,
    decision: editorial.EditorialDecision | null,
    ledger_id: number | null = 708,
  ) => entryStatusView({ status, decision, ledger_id }).label;

  it("labels from the derived status, not from the decision alone", () => {
    expect(view("pending", null, null)).toBe("Pending");
    expect(view("approved", "excellent")).toBe("Excellent · #708");
    expect(view("approved", "good")).toBe("Good · #708");
    expect(view("approved", "approved")).toBe("Approved · #708");
    expect(view("paid", "good")).toBe("Paid · #708");
    expect(view("reversed", "excellent")).toBe("Reversed · #708");
    expect(view("cancelled", "good")).toBe("Cancelled · #708");
    expect(view("rejected", "rejected", null)).toBe("Rejected");
  });

  it("voids the amount of a reversed bonus and keeps a paid one", () => {
    expect(entryBonus({ status: "reversed", approved_idr: 5000 })).toEqual({
      amount: 5000,
      voided: true,
    });
    expect(entryBonus({ status: "paid", approved_idr: 5000 })).toEqual({
      amount: 5000,
      voided: false,
    });
    expect(entryBonus({ status: "pending", approved_idr: null })).toBeNull();
    expect(entryBonus({ status: "rejected", approved_idr: null })).toBeNull();
  });

  it("lists months from November 2026 to the current one, newest first", () => {
    expect(editorialMonths("2026-11-30")).toEqual(["2026-11"]);
    expect(editorialMonths("2027-01-02")).toEqual([
      "2027-01",
      "2026-12",
      "2026-11",
    ]);
    expect(editorialMonths("2026-10-01")).toEqual(["2026-11"]);
  });

  it("words the bonus run state", () => {
    const run = {
      bonus_month: "2026-11-01",
      closed: false,
      approval_opens_on: "2026-12-05",
    };
    expect(runLabel(run)).toBe("OPEN · Closes 5 Dec 2026");
    expect(runLabel({ ...run, closed: true })).toBe("CLOSED");
  });
});

describe("editorial errors that carry no wording of their own", () => {
  it("maps a 401 to the sign-in message", () => {
    const error = new ApiError("Not authenticated", 401, {
      code: "unauthorized",
    });
    expect(editorial.editorialErrorMessage(error)).toBe(
      "Your session has expired. Sign in again.",
    );
  });

  it.each([
    ["service_unavailable", 503],
    ["internal_error", 500],
    ["bad_gateway", 502],
    ["gateway_timeout", 504],
  ])(
    "gives the caller's fallback for a coded %s, never the detail",
    (code, status) => {
      const error = new ApiError("database password rejected", status, {
        code,
        detail: "database password rejected",
      });
      expect(editorial.editorialErrorMessage(error, "Could not load.")).toBe(
        "Could not load.",
      );
    },
  );

  it("keeps an unknown 4xx code on the server's own text, as before", () => {
    const error = new ApiError("Teapot refused", 418, { code: "teapot" });
    expect(editorial.editorialErrorMessage(error)).toBe("Teapot refused");
  });
});

describe("editorial error rows", () => {
  it("reads every conflicting row of a duplicate_url", () => {
    const error = new ApiError("dup", 409, {
      code: "duplicate_url",
      rows: [0, 1],
    });
    expect(editorial.editorialErrorInfo(error)).toEqual({
      code: "duplicate_url",
      rows: [0, 1],
    });
  });
});

import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import * as layoutModule from "../layout";
import type {
  AssistantsControlBoardOut,
  FinanceReadOnlyQueueOut,
} from "@/lib/api/assistants/assistants.api";

const mocks = vi.hoisted(() => ({
  sessionState: "authenticated" as "pending" | "authenticated" | "anonymous",
  isAdmin: vi.fn(() => true),
  router: {
    push: vi.fn(),
    back: vi.fn(),
    replace: vi.fn(),
  },
  getAssistantsControlBoard: vi.fn(),
  getFinanceReadOnlyQueue: vi.fn(),
}));

vi.mock("@/hooks/useSessionState", () => ({
  useSessionState: () => mocks.sessionState,
}));

vi.mock("@/lib/api", () => ({
  api: {
    isAdmin: () => mocks.isAdmin(),
  },
}));

vi.mock("@/lib/api/assistants/assistants.api", async (importOriginal) => {
  const actual =
    await importOriginal<
      typeof import("@/lib/api/assistants/assistants.api")
    >();
  return {
    ...actual,
    getAssistantsControlBoard: (...args: unknown[]) =>
      mocks.getAssistantsControlBoard(...args),
    getFinanceReadOnlyQueue: (...args: unknown[]) =>
      mocks.getFinanceReadOnlyQueue(...args),
  };
});

vi.mock("next/navigation", () => ({
  useRouter: () => mocks.router,
}));

vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

import AssistantsControlBoardPage from "../page";

const SAMPLE_BOARD: AssistantsControlBoardOut = {
  generated_at: "2026-12-08T06:00:00Z",
  engines_supported: [
    "dot_openai",
    "remote_antigravity",
    "grokbot",
    "kimi_claw",
    "local_worker",
  ],
  boundaries: [
    {
      security_boundary: "narsil:eng",
      code_name: "Narsil",
      domain: "Engineering & Rakyat PR Gates",
      primary_engines: ["dot_openai", "remote_antigravity"],
      default_host: "Pro",
      legge5_mode: "no_send_no_unapproved_merge",
      live_status: "healthy",
      is_stale: false,
      workers: [
        {
          assistant_id: "narsil-main",
          display_name: "Narsil DOT OpenAI",
          engine: "dot_openai",
          security_boundary: "narsil:eng",
          host: "Pro",
          status: "healthy",
          last_run_at: "2026-12-08T05:55:00Z",
          last_outcome: "0 blockers",
          actions_count: 2,
          queue_depth: 0,
          meta_json: {},
          is_stale: false,
          updated_at: "2026-12-08T05:55:00Z",
        },
      ],
    },
    {
      security_boundary: "naga:ops",
      code_name: "Naga",
      domain: "Business Ops, Practices & Client Drafts",
      primary_engines: ["dot_openai", "local_worker"],
      default_host: "Mini",
      legge5_mode: "drafts_only_human_approve_send",
      live_status: "acted",
      is_stale: false,
      workers: [
        {
          assistant_id: "naga-ops-worker",
          display_name: "Naga Ops Worker",
          engine: "local_worker",
          security_boundary: "naga:ops",
          host: "Mini-Pro2",
          status: "acted",
          last_run_at: "2026-12-08T05:50:00Z",
          last_outcome: "5 drafts queued live",
          actions_count: 5,
          queue_depth: 5,
          meta_json: { dry_run: false },
          is_stale: false,
          updated_at: "2026-12-08T05:50:00Z",
        },
      ],
    },
    {
      security_boundary: "vulcano:sre",
      code_name: "Vulcano",
      domain: "Fleet SRE, Disk, Launchd & Healers",
      primary_engines: ["remote_antigravity", "local_worker"],
      default_host: "Pro/Mini",
      legge5_mode: "healer_coordination_only",
      live_status: "planned",
      is_stale: false,
      workers: [],
    },
    {
      security_boundary: "athena:team",
      code_name: "Athena",
      domain: "Team SLA, WA Triage & Leave Coverage",
      primary_engines: ["kimi_claw", "local_worker"],
      default_host: "Mini",
      legge5_mode: "internal_notes_and_drafts_only",
      live_status: "planned",
      is_stale: false,
      workers: [],
    },
    {
      security_boundary: "hermes:growth",
      code_name: "Hermes",
      domain: "Regulatory Pulse, News Room & SEO/GEO",
      primary_engines: ["grokbot", "kimi_claw"],
      default_host: "Cloud/Mini",
      legge5_mode: "drafted_only_on_command",
      live_status: "planned",
      is_stale: false,
      workers: [],
    },
    {
      security_boundary: "finance:ops",
      code_name: "Finance",
      domain: "Read-Only Reconciliation & Billing Queue",
      primary_engines: ["remote_antigravity", "local_worker"],
      default_host: "Mini",
      legge5_mode: "read_only_human_accountant_only",
      live_status: "planned",
      is_stale: false,
      workers: [],
    },
  ],
  drafts_summary: {
    total_actionable: 2,
    by_status: {
      pending_review: 1,
      needs_reconciliation: 1,
      send_failed: 0,
      queued: 0,
      approved_sending: 0,
    },
    by_team: { visa: 1, accounting: 1 },
    recent_actionable: [
      {
        id: 11,
        client_id: 101,
        client_name: "Synthetic Client A",
        practice_id: 501,
        channel: "whatsapp",
        language: "en",
        owner_team: "visa",
        status: "pending_review",
        created_by: "naga-ops-worker",
        created_at: "2026-12-08T05:50:00Z",
      },
    ],
  },
  finance_summary: {
    read_only: true,
    unpaid_practices_count: 1,
    unmatched_credit_count: 1,
    unmatched_credit_idr: 15000000,
    unmatched_debit_count: 1,
    unmatched_debit_idr: 2500000,
  },
  legge5_notice:
    "Legge 5 active: assistants never send external client messages or confirm accounting movements.",
};

const SAMPLE_FINANCE_ALL: FinanceReadOnlyQueueOut = {
  generated_at: "2026-12-08T06:00:00Z",
  read_only: true,
  legge5_notice: "Read-only Finance queue (Legge 5).",
  summary: SAMPLE_BOARD.finance_summary,
  unpaid_practices: [
    {
      practice_id: 502,
      client_id: 102,
      client_name: "Synthetic Client B",
      practice_type: "KITAS E33",
      status: "sending_invoice",
      payment_status: "unpaid",
      quoted_price_idr: 15000000,
      paid_amount_idr: 0,
      assigned_to: "accounting-staff",
      has_active_draft: true,
      updated_at: "2026-12-05T06:00:00Z",
    },
  ],
  unmatched_transactions: [
    {
      id: 9001,
      txn_date: "2026-12-07",
      direction: "credit",
      amount_idr: 15000000,
      bank_account_id: "bca-main",
      description: "INCOMING TRANSFER REF 502",
      reconciled_status: "unmatched",
    },
  ],
};

describe("admin/assistants control board", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.sessionState = "authenticated";
    mocks.isAdmin.mockReturnValue(true);
    mocks.getAssistantsControlBoard.mockResolvedValue(SAMPLE_BOARD);
    mocks.getFinanceReadOnlyQueue.mockResolvedValue(SAMPLE_FINANCE_ALL);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("forces dynamic rendering so authenticated route is never prerendered", () => {
    expect(layoutModule.dynamic).toBe("force-dynamic");
  });

  it("redirects anonymous sessions to /login without fetching", async () => {
    mocks.sessionState = "anonymous";
    render(<AssistantsControlBoardPage />);

    await waitFor(() => {
      expect(mocks.router.push).toHaveBeenCalledWith("/login");
    });
    expect(mocks.getAssistantsControlBoard).not.toHaveBeenCalled();
  });

  it("blocks non-admin sessions fail-closed without calling backend endpoints", async () => {
    mocks.isAdmin.mockReturnValue(false);
    render(<AssistantsControlBoardPage />);

    expect(
      await screen.findByText(/Admin access required/i),
    ).toBeInTheDocument();
    expect(mocks.getAssistantsControlBoard).not.toHaveBeenCalled();
    expect(mocks.getFinanceReadOnlyQueue).not.toHaveBeenCalled();
  });

  it("shows fail-closed admin required notice when backend responds 403", async () => {
    const err = Object.assign(new Error("Access denied"), { status: 403 });
    mocks.getAssistantsControlBoard.mockRejectedValueOnce(err);

    render(<AssistantsControlBoardPage />);

    expect(
      await screen.findByText(/Admin access required/i),
    ).toBeInTheDocument();
  });

  it("renders all 6 boundaries, drafts links, read-only finance queue, and zero mutation buttons", async () => {
    render(<AssistantsControlBoardPage />);

    expect(
      await screen.findByText("Assistants Control Board"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Legge 5 — Read-Only Control Plane/i),
    ).toBeInTheDocument();
    expect(screen.getByText("narsil:eng")).toBeInTheDocument();
    expect(screen.getByText("naga:ops")).toBeInTheDocument();
    expect(screen.getByText("vulcano:sre")).toBeInTheDocument();
    expect(screen.getByText("athena:team")).toBeInTheDocument();
    expect(screen.getByText("hermes:growth")).toBeInTheDocument();
    expect(screen.getByText("finance:ops")).toBeInTheDocument();
    expect(screen.getByText("5 drafts queued live")).toBeInTheDocument();

    // Switch to Drafts Inbox tab
    fireEvent.click(screen.getByRole("tab", { name: /Drafts Inbox/i }));
    const clientDeskLink = await screen.findByRole("link", {
      name: /Review in Client Desk/i,
    });
    expect(clientDeskLink).toHaveAttribute("href", "/clients/101");

    // Switch to Finance Queue (Read-Only) tab
    fireEvent.click(
      screen.getByRole("tab", { name: /Finance Queue \(Read-Only\)/i }),
    );
    await waitFor(() => {
      expect(mocks.getFinanceReadOnlyQueue).toHaveBeenCalledWith({
        direction: "all",
        limit: 25,
      });
    });
    expect(
      await screen.findByText(/INCOMING TRANSFER REF 502/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Open \/accounting Workspace/i }),
    ).toHaveAttribute("href", "/accounting");

    // Switch direction filter to Credits
    fireEvent.click(screen.getByRole("button", { name: "Credits" }));
    await waitFor(() => {
      expect(mocks.getFinanceReadOnlyQueue).toHaveBeenCalledWith({
        direction: "credit",
        limit: 25,
      });
    });

    // Legge 5 invariant: zero mutating / send / confirm buttons anywhere on page
    expect(
      screen.queryByRole("button", { name: /Approve & Send/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Confirm|Reconcile|Justify/i }),
    ).not.toBeInTheDocument();
  });
});

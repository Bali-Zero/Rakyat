import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import * as layoutModule from "../layout";
import type {
  AssistantsControlBoardOut,
  DuxCommandDeckOut,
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
  getDuxCommandDeck: vi.fn(),
  rateDuxCard: vi.fn(),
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
    getDuxCommandDeck: (...args: unknown[]) => mocks.getDuxCommandDeck(...args),
    rateDuxCard: (...args: unknown[]) => mocks.rateDuxCard(...args),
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

const SAMPLE_DUX_DECK: DuxCommandDeckOut = {
  generated_at: "2026-12-09T00:34:40Z",
  latest_brief: {
    wita_day: "2026-12-09",
    generated_at: "2026-12-08T16:34:40Z",
    brain_family: "gpt-6.1-sol",
    status: "degraded",
    pro_ok: true,
    pro_disk_free_gib: 45.07,
    pro_load_1m: 290.43,
    summary_markdown:
      "# Dux Daily Risk & Command Brief\n- Capacita Pro: load 290.43, free disk 45.07 GiB",
    write_calls: 0,
    updated_at: "2026-12-08T16:34:40Z",
  },
  cards: [
    {
      card_id: "dux-2026-12-08-aaaaaaaaaaaa",
      utc_day: "2026-12-08",
      created_at: "2026-12-08T16:34:40Z",
      signal_key: "naga_drafts_backlog",
      tier: "discretionary",
      target_boundary: "naga:ops",
      title: "Naga review backlog: 50 drafts (oldest 17h)",
      recommended_action: "Review pending_review drafts batch in Kita queue",
      reason: "Actionable draft count exceeded shadow threshold",
      evidence_keys: ["drafts:total=50", "drafts:oldest_h=17"],
      tainted: false,
      payload_hash: "a".repeat(64),
      brain_family: "gpt-6.1-sol",
      shadow_only: true,
      touched_by_general: false,
      write_calls: 0,
      owner_feedback: null,
      owner_feedback_note: null,
      rated_by: null,
      rated_at: null,
      updated_at: "2026-12-08T16:34:40Z",
    },
  ],
  scorecard: {
    total_cards: 1,
    rated_cards: 0,
    useful_cards: 0,
    noise_cards: 0,
    unrated_cards: 1,
    useful_ratio: 0,
    threshold: 0.7,
    observed_days: 1,
    min_days: 7,
    min_rated_cards: 10,
    threshold_met: false,
  },
  legge5_notice:
    "Dux v1 Shadow Advisor (Legge 5): cards are strictly advisory.",
};

describe("admin/assistants control board", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.sessionState = "authenticated";
    mocks.isAdmin.mockReturnValue(true);
    mocks.getAssistantsControlBoard.mockResolvedValue(SAMPLE_BOARD);
    mocks.getFinanceReadOnlyQueue.mockResolvedValue(SAMPLE_FINANCE_ALL);
    mocks.getDuxCommandDeck.mockResolvedValue(SAMPLE_DUX_DECK);
    mocks.rateDuxCard.mockResolvedValue({
      ...SAMPLE_DUX_DECK.cards[0],
      owner_feedback: "useful",
    });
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

  it("shows the error banner, not the forbidden panel, for a 500 whose text mentions admin, and Refresh calls the API again", async () => {
    const err = Object.assign(
      new Error("Failed to query admin roster: upstream timeout"),
      { status: 500 },
    );
    mocks.getAssistantsControlBoard.mockRejectedValueOnce(err);

    render(<AssistantsControlBoardPage />);

    expect(
      await screen.findByText(/Failed to query admin roster/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Admin access required/i)).toBeNull();

    const callsBefore = mocks.getAssistantsControlBoard.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: /Refresh/i }));
    await waitFor(() => {
      expect(mocks.getAssistantsControlBoard.mock.calls.length).toBe(
        callsBefore + 1,
      );
    });
    await waitFor(() => {
      expect(screen.queryByText(/Failed to query admin roster/)).toBeNull();
    });
    expect(screen.queryByText(/Admin access required/i)).toBeNull();
  });

  it("decides on statusCode too: a 502 mentioning denied/403 is not forbidden", async () => {
    const err = Object.assign(new Error("gateway denied 403 upstream"), {
      statusCode: 502,
    });
    mocks.getAssistantsControlBoard.mockRejectedValueOnce(err);

    render(<AssistantsControlBoardPage />);

    expect(await screen.findByText(/gateway denied/)).toBeInTheDocument();
    expect(screen.queryByText(/Admin access required/i)).toBeNull();
  });

  it("falls back to the message only when the error has no numeric status", async () => {
    mocks.getAssistantsControlBoard.mockRejectedValueOnce(
      new Error("403 Forbidden"),
    );
    render(<AssistantsControlBoardPage />);
    expect(
      await screen.findByText(/Admin access required/i),
    ).toBeInTheDocument();
  });

  it("a status-less error that only says admin is a plain failure", async () => {
    mocks.getAssistantsControlBoard.mockRejectedValueOnce(
      new Error("Failed to query admin roster"),
    );
    render(<AssistantsControlBoardPage />);
    expect(
      await screen.findByText(/Failed to query admin roster/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Admin access required/i)).toBeNull();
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

  it("keeps 403 denial sticky when concurrent 200 resolves after 403 (both orders)", async () => {
    function deferred<T>() {
      let resolve!: (value: T) => void;
      let reject!: (reason?: unknown) => void;
      const promise = new Promise<T>((res, rej) => {
        resolve = res;
        reject = rej;
      });
      return { promise, resolve, reject };
    }

    // Order A: initial load succeeds, switch to Finance tab, trigger Refresh ->
    // board rejects 403 first, then finance resolves 200 later -> MUST remain forbidden.
    const { unmount } = render(<AssistantsControlBoardPage />);
    expect(
      await screen.findByText("Assistants Control Board"),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("tab", { name: /Finance Queue \(Read-Only\)/i }),
    );
    expect(
      await screen.findByText(/INCOMING TRANSFER REF 502/i),
    ).toBeInTheDocument();

    const boardReqA = deferred<AssistantsControlBoardOut>();
    const financeReqA = deferred<FinanceReadOnlyQueueOut>();
    mocks.getAssistantsControlBoard.mockReturnValueOnce(boardReqA.promise);
    mocks.getFinanceReadOnlyQueue.mockReturnValueOnce(financeReqA.promise);

    fireEvent.click(screen.getByRole("button", { name: /Refresh/i }));

    boardReqA.reject(Object.assign(new Error("Forbidden"), { status: 403 }));
    expect(
      await screen.findByText(/Admin access required/i),
    ).toBeInTheDocument();

    financeReqA.resolve(SAMPLE_FINANCE_ALL);
    await waitFor(() => {
      expect(screen.getByText(/Admin access required/i)).toBeInTheDocument();
    });
    expect(
      screen.queryByText(/INCOMING TRANSFER REF 502/i),
    ).not.toBeInTheDocument();
    unmount();

    // Order B: finance resolves 200 first (or board resolves 200 first), then the other rejects 403 ->
    // MUST lock into Admin access required and drop prior data.
    render(<AssistantsControlBoardPage />);
    expect(
      await screen.findByText("Assistants Control Board"),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("tab", { name: /Finance Queue \(Read-Only\)/i }),
    );
    expect(
      await screen.findByText(/INCOMING TRANSFER REF 502/i),
    ).toBeInTheDocument();

    const boardReqB = deferred<AssistantsControlBoardOut>();
    const financeReqB = deferred<FinanceReadOnlyQueueOut>();
    mocks.getAssistantsControlBoard.mockReturnValueOnce(boardReqB.promise);
    mocks.getFinanceReadOnlyQueue.mockReturnValueOnce(financeReqB.promise);

    fireEvent.click(screen.getByRole("button", { name: /Refresh/i }));

    boardReqB.resolve(SAMPLE_BOARD);
    await waitFor(() => {
      expect(screen.getByText("Assistants Control Board")).toBeInTheDocument();
    });

    financeReqB.reject(Object.assign(new Error("Forbidden"), { status: 403 }));
    expect(
      await screen.findByText(/Admin access required/i),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/INCOMING TRANSFER REF 502/i),
    ).not.toBeInTheDocument();
  });

  it("ignores stale out-of-order finance direction responses", async () => {
    function deferred<T>() {
      let resolve!: (value: T) => void;
      const promise = new Promise<T>((res) => {
        resolve = res;
      });
      return { promise, resolve };
    }

    render(<AssistantsControlBoardPage />);
    expect(
      await screen.findByText("Assistants Control Board"),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("tab", { name: /Finance Queue \(Read-Only\)/i }),
    );
    expect(
      await screen.findByText(/INCOMING TRANSFER REF 502/i),
    ).toBeInTheDocument();

    const slowCredit = deferred<FinanceReadOnlyQueueOut>();
    const fastDebit = deferred<FinanceReadOnlyQueueOut>();
    mocks.getFinanceReadOnlyQueue
      .mockReturnValueOnce(slowCredit.promise)
      .mockReturnValueOnce(fastDebit.promise);

    fireEvent.click(screen.getByRole("button", { name: "Credits" }));
    fireEvent.click(screen.getByRole("button", { name: "Debits" }));

    fastDebit.resolve({
      ...SAMPLE_FINANCE_ALL,
      unmatched_transactions: [
        {
          id: 9099,
          txn_date: "2026-12-08",
          direction: "debit",
          amount_idr: 2500000,
          bank_account_id: "bca-main",
          description: "NEWEST DEBIT PNBP FEE",
          reconciled_status: "unmatched",
        },
      ],
    });
    expect(
      await screen.findByText(/NEWEST DEBIT PNBP FEE/i),
    ).toBeInTheDocument();

    // Now the older slow credit response arrives late — MUST be ignored!
    slowCredit.resolve({
      ...SAMPLE_FINANCE_ALL,
      unmatched_transactions: [
        {
          id: 9098,
          txn_date: "2026-12-06",
          direction: "credit",
          amount_idr: 9999000,
          bank_account_id: "bca-main",
          description: "STALE CREDIT RESPONSE",
          reconciled_status: "unmatched",
        },
      ],
    });

    await waitFor(() => {
      expect(screen.getByText(/NEWEST DEBIT PNBP FEE/i)).toBeInTheDocument();
    });
    expect(
      screen.queryByText(/STALE CREDIT RESPONSE/i),
    ).not.toBeInTheDocument();
  });

  it("renders Dux Command Deck scorecard, 7-day brief, filters, and saves useful/noise feedback", async () => {
    render(<AssistantsControlBoardPage />);
    expect(
      await screen.findByText("Dux Meta-Orchestrator"),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /Dux Command Deck/i }));

    expect(
      await screen.findByText(
        /Dux Shadow Exit Gate \(70% Usefulness Threshold\)/i,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Capacita Pro: load 290.43, free disk 45.07 GiB/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Naga review backlog: 50 drafts \(oldest 17h\)/i),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", {
        name: "Mark dux-2026-12-08-aaaaaaaaaaaa useful",
      }),
    );

    await waitFor(() => {
      expect(mocks.rateDuxCard).toHaveBeenCalledWith(
        "dux-2026-12-08-aaaaaaaaaaaa",
        { feedback: "useful" },
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Unrated" }));
    await waitFor(() => {
      expect(mocks.getDuxCommandDeck).toHaveBeenCalledWith({
        feedback: "unrated",
        limit: 50,
      });
    });
  });

  it("refreshes the active Dux filter when switched while a rating request is in flight", async () => {
    function deferred<T>() {
      let resolve!: (value: T) => void;
      const promise = new Promise<T>((res) => {
        resolve = res;
      });
      return { promise, resolve };
    }

    render(<AssistantsControlBoardPage />);
    expect(
      await screen.findByText("Dux Meta-Orchestrator"),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /Dux Command Deck/i }));
    expect(
      await screen.findByText(/Naga review backlog: 50 drafts \(oldest 17h\)/i),
    ).toBeInTheDocument();

    mocks.getDuxCommandDeck.mockClear();
    const pendingRate = deferred<DuxCommandDeckOut["cards"][number]>();
    mocks.rateDuxCard.mockReturnValueOnce(pendingRate.promise);
    mocks.getDuxCommandDeck.mockResolvedValue({
      ...SAMPLE_DUX_DECK,
      cards: [],
    });

    fireEvent.click(
      screen.getByRole("button", {
        name: "Mark dux-2026-12-08-aaaaaaaaaaaa useful",
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "Unrated" }));
    await waitFor(() => {
      expect(mocks.getDuxCommandDeck).toHaveBeenCalledTimes(1);
      expect(mocks.getDuxCommandDeck).toHaveBeenCalledWith({
        feedback: "unrated",
        limit: 50,
      });
    });

    pendingRate.resolve({
      ...SAMPLE_DUX_DECK.cards[0],
      owner_feedback: "useful",
    });

    await waitFor(() => {
      expect(mocks.getDuxCommandDeck).toHaveBeenCalledTimes(2);
    });
    expect(
      mocks.getDuxCommandDeck.mock.calls.every(
        ([params]) => params?.feedback === "unrated",
      ),
    ).toBe(true);
  });

  it("isolates busy state per Dux card and blocks duplicate clicks while a card is pending", async () => {
    function deferred<T>() {
      let resolve!: (value: T) => void;
      const promise = new Promise<T>((res) => {
        resolve = res;
      });
      return { promise, resolve };
    }

    const cardA = SAMPLE_DUX_DECK.cards[0];
    const cardB = {
      ...cardA,
      card_id: "dux-2026-12-08-bbbbbbbbbbbb",
      signal_key: "pro_capacity_pressure",
      title: "Pro capacity pressure: load 290.43",
      payload_hash: "b".repeat(64),
    };
    mocks.getDuxCommandDeck.mockResolvedValue({
      ...SAMPLE_DUX_DECK,
      cards: [cardA, cardB],
      scorecard: {
        ...SAMPLE_DUX_DECK.scorecard,
        total_cards: 2,
        unrated_cards: 2,
      },
    });

    render(<AssistantsControlBoardPage />);
    expect(
      await screen.findByText("Dux Meta-Orchestrator"),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /Dux Command Deck/i }));
    expect(
      await screen.findByText(/Pro capacity pressure: load 290.43/i),
    ).toBeInTheDocument();

    const rateA = deferred<DuxCommandDeckOut["cards"][number]>();
    const rateB = deferred<DuxCommandDeckOut["cards"][number]>();
    mocks.rateDuxCard
      .mockReturnValueOnce(rateA.promise)
      .mockReturnValueOnce(rateB.promise);

    const usefulA = screen.getByRole("button", {
      name: "Mark dux-2026-12-08-aaaaaaaaaaaa useful",
    });
    const noiseA = screen.getByRole("button", {
      name: "Mark dux-2026-12-08-aaaaaaaaaaaa noise",
    });
    const usefulB = screen.getByRole("button", {
      name: "Mark dux-2026-12-08-bbbbbbbbbbbb useful",
    });
    const noiseB = screen.getByRole("button", {
      name: "Mark dux-2026-12-08-bbbbbbbbbbbb noise",
    });

    fireEvent.click(usefulA);
    fireEvent.click(usefulA);
    expect(mocks.rateDuxCard).toHaveBeenCalledTimes(1);
    expect(usefulA).toBeDisabled();
    expect(noiseA).toBeDisabled();

    fireEvent.click(usefulB);
    expect(mocks.rateDuxCard).toHaveBeenCalledTimes(2);
    expect(usefulA).toBeDisabled();
    expect(usefulB).toBeDisabled();
    expect(noiseB).toBeDisabled();

    rateA.resolve({ ...cardA, owner_feedback: "useful" });
    await waitFor(() => {
      expect(usefulA).not.toBeDisabled();
      expect(noiseA).not.toBeDisabled();
    });
    expect(usefulB).toBeDisabled();
    expect(noiseB).toBeDisabled();

    rateB.resolve({ ...cardB, owner_feedback: "useful" });
    await waitFor(() => {
      expect(usefulB).not.toBeDisabled();
      expect(noiseB).not.toBeDisabled();
    });
  });
});

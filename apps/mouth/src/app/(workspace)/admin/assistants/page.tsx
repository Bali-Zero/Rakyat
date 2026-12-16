"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  Bot,
  Crown,
  ExternalLink,
  Inbox,
  Landmark,
  RefreshCw,
  Shield,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { DuxCommandDeckPanel } from "@/components/admin/DuxCommandDeckPanel";
import { api } from "@/lib/api";
import {
  ENGINE_LABELS,
  getAssistantsControlBoard,
  getDuxCommandDeck,
  getFinanceReadOnlyQueue,
  rateDuxCard,
  type AssistantsControlBoardOut,
  type DuxCommandDeckOut,
  type DuxDecisionCardOut,
  type DuxFeedbackFilter,
  type DuxFeedbackValue,
  type FinanceDirectionFilter,
  type FinanceReadOnlyQueueOut,
} from "@/lib/api/assistants/assistants.api";
import { useSessionState } from "@/hooks/useSessionState";
import { logger } from "@/lib/logger";

type BoardTab = "fleet" | "drafts" | "finance" | "dux";

const DIRECTION_OPTIONS: ReadonlyArray<{
  value: FinanceDirectionFilter;
  label: string;
}> = [
  { value: "all", label: "All" },
  { value: "credit", label: "Credits" },
  { value: "debit", label: "Debits" },
];

function formatIdr(amount: number | null | undefined): string {
  if (amount === null || amount === undefined || !Number.isFinite(amount)) {
    return "—";
  }
  return `IDR ${Math.round(amount).toLocaleString("en-US")}`;
}

// Forbidden is decided on the numeric HTTP status whenever the error has one
// (ApiError carries `status` and `statusCode`, lib/api/error-handler.ts): only
// 403 is forbidden, so a 5xx whose text happens to mention "admin" is an
// ordinary failure. A 401 is left to the API client's own session handling and
// shows the normal banner here. The message regex is the fallback for errors
// that carry no numeric status at all.
function isForbiddenError(err: unknown): boolean {
  if (!err || typeof err !== "object") return false;
  const e = err as { status?: unknown; statusCode?: unknown };
  const numeric =
    typeof e.status === "number"
      ? e.status
      : typeof e.statusCode === "number"
        ? e.statusCode
        : null;
  if (numeric !== null) return numeric === 403;
  return err instanceof Error && /\b403\b|denied/i.test(err.message);
}

export default function AssistantsControlBoardPage() {
  const router = useRouter();
  const session = useSessionState();
  const [activeTab, setActiveTab] = useState<BoardTab>("fleet");
  const [board, setBoard] = useState<AssistantsControlBoardOut | null>(null);
  const [financeQueue, setFinanceQueue] =
    useState<FinanceReadOnlyQueueOut | null>(null);
  const [duxDeck, setDuxDeck] = useState<DuxCommandDeckOut | null>(null);
  const [duxFilter, setDuxFilter] = useState<DuxFeedbackFilter>("all");
  const [direction, setDirection] = useState<FinanceDirectionFilter>("all");
  const [isLoading, setIsLoading] = useState(true);
  const [isFinanceLoading, setIsFinanceLoading] = useState(false);
  const [isDuxLoading, setIsDuxLoading] = useState(false);
  const [ratingCardIds, setRatingCardIds] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [duxError, setDuxError] = useState<string | null>(null);

  const boardEpoch = useRef(0);
  const financeEpoch = useRef(0);
  const duxEpoch = useRef(0);
  const duxFilterRef = useRef<DuxFeedbackFilter>("all");
  const pendingCardIdsRef = useRef<Set<string>>(new Set());
  const forbiddenRef = useRef(false);

  const markForbidden = useCallback(() => {
    forbiddenRef.current = true;
    boardEpoch.current += 1;
    financeEpoch.current += 1;
    duxEpoch.current += 1;
    pendingCardIdsRef.current.clear();
    setBoard(null);
    setFinanceQueue(null);
    setDuxDeck(null);
    setRatingCardIds(new Set());
    setError(null);
    setDuxError(null);
    setIsLoading(false);
    setIsFinanceLoading(false);
    setIsDuxLoading(false);
    setForbidden(true);
  }, []);

  const loadBoard = useCallback(async () => {
    if (forbiddenRef.current) return;
    const reqId = ++boardEpoch.current;
    setIsLoading(true);
    setError(null);
    try {
      const data = await getAssistantsControlBoard(25);
      if (forbiddenRef.current || reqId !== boardEpoch.current) return;
      setBoard(data);
    } catch (err) {
      if (forbiddenRef.current) return;
      if (isForbiddenError(err)) {
        logger.error(
          "Assistants control board access denied",
          {},
          err as Error,
        );
        markForbidden();
        return;
      }
      if (reqId !== boardEpoch.current) return;
      logger.error("Failed to load assistants control board", {}, err as Error);
      setError(
        err instanceof Error
          ? err.message
          : "Failed to load assistants control board",
      );
    } finally {
      if (!forbiddenRef.current && reqId === boardEpoch.current) {
        setIsLoading(false);
      }
    }
  }, [markForbidden]);

  const loadFinance = useCallback(
    async (dir: FinanceDirectionFilter) => {
      if (forbiddenRef.current) return;
      const reqId = ++financeEpoch.current;
      setIsFinanceLoading(true);
      setError(null);
      try {
        const data = await getFinanceReadOnlyQueue({
          direction: dir,
          limit: 25,
        });
        if (forbiddenRef.current || reqId !== financeEpoch.current) return;
        setFinanceQueue(data);
      } catch (err) {
        if (forbiddenRef.current) return;
        if (isForbiddenError(err)) {
          logger.error(
            "Read-only finance queue access denied",
            {},
            err as Error,
          );
          markForbidden();
          return;
        }
        if (reqId !== financeEpoch.current) return;
        logger.error(
          "Failed to load read-only finance queue",
          {},
          err as Error,
        );
        setError(
          err instanceof Error ? err.message : "Failed to load finance queue",
        );
      } finally {
        if (!forbiddenRef.current && reqId === financeEpoch.current) {
          setIsFinanceLoading(false);
        }
      }
    },
    [markForbidden],
  );

  const loadDuxDeck = useCallback(
    async (filterVal: DuxFeedbackFilter) => {
      if (forbiddenRef.current) return;
      const reqId = ++duxEpoch.current;
      setIsDuxLoading(true);
      setDuxError(null);
      try {
        const data = await getDuxCommandDeck({
          feedback: filterVal,
          limit: 50,
        });
        if (forbiddenRef.current || reqId !== duxEpoch.current) return;
        setDuxDeck(data);
      } catch (err) {
        if (forbiddenRef.current) return;
        if (isForbiddenError(err)) {
          logger.error("Dux Command Deck access denied", {}, err as Error);
          markForbidden();
          return;
        }
        if (reqId !== duxEpoch.current) return;
        logger.error("Failed to load Dux Command Deck", {}, err as Error);
        setDuxError(
          err instanceof Error
            ? err.message
            : "Failed to load Dux Command Deck",
        );
      } finally {
        if (!forbiddenRef.current && reqId === duxEpoch.current) {
          setIsDuxLoading(false);
        }
      }
    },
    [markForbidden],
  );

  const handleDuxFilterChange = useCallback((nextFilter: DuxFeedbackFilter) => {
    duxFilterRef.current = nextFilter;
    setDuxFilter(nextFilter);
  }, []);

  const handleRateDuxCard = useCallback(
    async (card: DuxDecisionCardOut, nextFeedback: DuxFeedbackValue | null) => {
      if (forbiddenRef.current || pendingCardIdsRef.current.has(card.card_id)) {
        return;
      }
      pendingCardIdsRef.current.add(card.card_id);
      setRatingCardIds(new Set(pendingCardIdsRef.current));
      setDuxError(null);
      try {
        await rateDuxCard(card.card_id, { feedback: nextFeedback });
        if (!forbiddenRef.current) {
          await loadDuxDeck(duxFilterRef.current);
        }
      } catch (err) {
        if (forbiddenRef.current) return;
        if (isForbiddenError(err)) {
          markForbidden();
          return;
        }
        logger.error("Failed to rate Dux card", {}, err as Error);
        setDuxError(
          err instanceof Error ? err.message : "Failed to save card feedback",
        );
      } finally {
        pendingCardIdsRef.current.delete(card.card_id);
        setRatingCardIds(new Set(pendingCardIdsRef.current));
      }
    },
    [loadDuxDeck, markForbidden],
  );

  useEffect(() => {
    if (session === "anonymous") {
      router.push("/login");
      return;
    }
    if (session !== "authenticated") return;
    if (!api.isAdmin()) {
      markForbidden();
      return;
    }
    void loadBoard();
    void loadDuxDeck("all");
  }, [session, router, loadBoard, loadDuxDeck, markForbidden]);

  useEffect(() => {
    if (
      session !== "authenticated" ||
      forbidden ||
      forbiddenRef.current ||
      !api.isAdmin() ||
      activeTab !== "finance"
    ) {
      return;
    }
    void loadFinance(direction);
  }, [session, forbidden, activeTab, direction, loadFinance]);

  useEffect(() => {
    if (
      session !== "authenticated" ||
      forbidden ||
      forbiddenRef.current ||
      !api.isAdmin() ||
      activeTab !== "dux"
    ) {
      return;
    }
    void loadDuxDeck(duxFilter);
  }, [session, forbidden, activeTab, duxFilter, loadDuxDeck]);

  const handleRefresh = () => {
    if (forbiddenRef.current) return;
    void loadBoard();
    void loadDuxDeck(duxFilterRef.current);
    if (activeTab === "finance") {
      void loadFinance(direction);
    }
  };

  if (session === "pending" || (isLoading && !board && !forbidden && !error)) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center p-6 text-[var(--foreground-muted)]">
        <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
        <span>Loading Assistants Control Board…</span>
      </div>
    );
  }

  if (forbidden) {
    return (
      <div className="mx-auto max-w-xl p-6">
        <div className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-6 text-center">
          <Shield className="mx-auto mb-3 h-8 w-8 text-[var(--foreground-muted)]" />
          <h1 className="text-lg font-semibold text-[var(--foreground)]">
            Admin access required
          </h1>
          <p className="mt-2 text-sm text-[var(--foreground-muted)]">
            The Assistants Control Board and read-only Finance Queue are
            restricted to CRM administrators.
          </p>
          <div className="mt-4">
            <Button
              variant="outline"
              size="sm"
              onClick={() => router.push("/admin")}
            >
              <ArrowLeft className="mr-2 h-4 w-4" />
              Back to Admin
            </Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[var(--background)] text-[var(--foreground)]">
      <header className="flex flex-wrap items-center gap-3 border-b border-[var(--border)] px-6 py-4">
        <Button
          variant="outline"
          size="sm"
          aria-label="Back to Admin Dashboard"
          onClick={() => router.push("/admin")}
        >
          <ArrowLeft className="mr-2 h-4 w-4" />
          Admin
        </Button>
        <div className="flex items-center gap-2">
          <Bot className="h-5 w-5 text-[var(--foreground)]" />
          <h1 className="text-lg font-semibold text-[var(--foreground)]">
            Assistants Control Board
          </h1>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={handleRefresh}
            disabled={isLoading || isFinanceLoading || isDuxLoading}
          >
            <RefreshCw
              className={`mr-2 h-4 w-4 ${isLoading || isFinanceLoading || isDuxLoading ? "animate-spin" : ""}`}
            />
            Refresh
          </Button>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 p-6">
        {/* Legge 5 read-only notice */}
        <section
          aria-label="Legge 5 governance notice"
          className="flex items-start gap-3 rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4"
        >
          <Shield className="mt-0.5 h-5 w-5 shrink-0 text-[var(--foreground)]" />
          <div className="text-sm">
            <p className="font-medium text-[var(--foreground)]">
              Legge 5 — Read-Only Control Plane
            </p>
            <p className="mt-0.5 text-[var(--foreground-muted)]">
              {board?.legge5_notice ??
                "Assistants never send external client messages or confirm accounting movements. Human staff approves drafts in /clients/{id} and reconciles in /accounting."}
            </p>
          </div>
        </section>

        {error && (
          <div
            role="alert"
            className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4 text-sm text-[var(--error)]"
          >
            {error}
          </div>
        )}

        {/* Top KPI strip */}
        {board && (
          <section className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-[var(--foreground-muted)]">
                Security Boundaries
              </p>
              <p className="mt-1 text-2xl font-semibold text-[var(--foreground)]">
                {board.boundaries.length}
              </p>
              <p className="mt-1 text-xs text-[var(--foreground-muted)]">
                {board.engines_supported
                  .map((e) => ENGINE_LABELS[e])
                  .join(" · ")}
              </p>
            </div>
            <div className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-[var(--foreground-muted)]">
                Actionable Client Drafts
              </p>
              <p className="mt-1 text-2xl font-semibold text-[var(--foreground)]">
                {board.drafts_summary.total_actionable}
              </p>
              <p className="mt-1 text-xs text-[var(--foreground-muted)]">
                Pending review:{" "}
                {board.drafts_summary.by_status.pending_review ?? 0} · Needs
                reconciliation:{" "}
                {board.drafts_summary.by_status.needs_reconciliation ?? 0}
              </p>
            </div>
            <div className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4">
              <p className="text-xs font-medium uppercase tracking-wide text-[var(--foreground-muted)]">
                Finance Queue (Read-Only)
              </p>
              <p className="mt-1 text-2xl font-semibold text-[var(--foreground)]">
                {board.finance_summary.unpaid_practices_count} unpaid ·{" "}
                {board.finance_summary.unmatched_credit_count +
                  board.finance_summary.unmatched_debit_count}{" "}
                unmatched
              </p>
              <p className="mt-1 text-xs text-[var(--foreground-muted)]">
                Credits: {formatIdr(board.finance_summary.unmatched_credit_idr)}{" "}
                · Debits: {formatIdr(board.finance_summary.unmatched_debit_idr)}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab("dux")}
              className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4 text-left transition-colors hover:border-[var(--foreground-muted)]"
            >
              <p className="text-xs font-medium uppercase tracking-wide text-[var(--foreground-muted)]">
                Dux Meta-Orchestrator
              </p>
              <p className="mt-1 text-2xl font-semibold text-[var(--foreground)]">
                {duxDeck
                  ? `${Math.round(duxDeck.scorecard.useful_ratio * 100)}%`
                  : "—"}
              </p>
              <p className="mt-1 text-xs text-[var(--foreground-muted)]">
                {duxDeck
                  ? `${duxDeck.scorecard.rated_cards}/${duxDeck.scorecard.min_rated_cards} rated · ${duxDeck.scorecard.total_cards} cards (gate 70%)`
                  : "Loading shadow scorecard…"}
              </p>
            </button>
          </section>
        )}

        {/* Section switcher */}
        <div
          role="tablist"
          aria-label="Assistants control board sections"
          className="flex flex-wrap gap-2 border-b border-[var(--border)] pb-3"
        >
          <Button
            role="tab"
            aria-selected={activeTab === "fleet"}
            variant={activeTab === "fleet" ? "default" : "outline"}
            size="sm"
            onClick={() => setActiveTab("fleet")}
          >
            <Bot className="mr-2 h-4 w-4" />
            Fleet &amp; Engines
          </Button>
          <Button
            role="tab"
            aria-selected={activeTab === "drafts"}
            variant={activeTab === "drafts" ? "default" : "outline"}
            size="sm"
            onClick={() => setActiveTab("drafts")}
          >
            <Inbox className="mr-2 h-4 w-4" />
            Drafts Inbox ({board?.drafts_summary.total_actionable ?? 0})
          </Button>
          <Button
            role="tab"
            aria-selected={activeTab === "finance"}
            variant={activeTab === "finance" ? "default" : "outline"}
            size="sm"
            onClick={() => setActiveTab("finance")}
          >
            <Landmark className="mr-2 h-4 w-4" />
            Finance Queue (Read-Only)
          </Button>
          <Button
            role="tab"
            aria-selected={activeTab === "dux"}
            variant={activeTab === "dux" ? "default" : "outline"}
            size="sm"
            onClick={() => setActiveTab("dux")}
          >
            <Crown className="mr-2 h-4 w-4" />
            Dux Command Deck ({duxDeck?.scorecard.total_cards ?? 0})
          </Button>
        </div>

        {/* Tab 4: Dux Command Deck (Shadow Scorecard, 7-Day Risk Brief, Useful/Noise Rating) */}
        {activeTab === "dux" && (
          <DuxCommandDeckPanel
            deck={duxDeck}
            isLoading={isDuxLoading}
            error={duxError}
            filter={duxFilter}
            ratingCardIds={ratingCardIds}
            onFilterChange={handleDuxFilterChange}
            onRateCard={handleRateDuxCard}
          />
        )}

        {/* Tab 1: 6-boundary x 4-engine fleet status */}
        {activeTab === "fleet" && board && (
          <section
            aria-label="Fleet status by security boundary"
            className="grid grid-cols-1 gap-4 md:grid-cols-2"
          >
            {board.boundaries.map((entry) => (
              <article
                key={entry.security_boundary}
                className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="text-base font-semibold text-[var(--foreground)]">
                      {entry.code_name}{" "}
                      <span className="font-mono text-xs font-normal text-[var(--foreground-muted)]">
                        {entry.security_boundary}
                      </span>
                    </h2>
                    <p className="text-xs text-[var(--foreground-muted)]">
                      {entry.domain}
                    </p>
                  </div>
                  <span className="rounded border border-[var(--border)] px-2 py-0.5 text-xs font-medium text-[var(--foreground)]">
                    {entry.live_status}
                    {entry.is_stale ? " (stale)" : ""}
                  </span>
                </div>

                <div className="mt-3 flex flex-wrap gap-1.5">
                  {entry.primary_engines.map((eng) => (
                    <span
                      key={eng}
                      className="rounded border border-[var(--border)] px-2 py-0.5 text-xs text-[var(--foreground-muted)]"
                    >
                      {ENGINE_LABELS[eng]}
                    </span>
                  ))}
                  <span className="rounded border border-[var(--border)] px-2 py-0.5 text-xs text-[var(--foreground-muted)]">
                    Host: {entry.default_host}
                  </span>
                </div>

                <p className="mt-2 font-mono text-xs text-[var(--foreground-muted)]">
                  Guard: {entry.legge5_mode}
                </p>

                {entry.workers.length > 0 ? (
                  <ul className="mt-3 space-y-2 border-t border-[var(--border)] pt-3">
                    {entry.workers.map((w) => (
                      <li
                        key={`${w.security_boundary}:${w.engine}:${w.assistant_id}`}
                        className="rounded border border-[var(--border)] p-2 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-[var(--foreground)]">
                            {w.display_name} ({ENGINE_LABELS[w.engine]})
                          </span>
                          <span className="font-mono text-[var(--foreground-muted)]">
                            {w.status} · {w.host}
                          </span>
                        </div>
                        {w.last_outcome && (
                          <p className="mt-1 text-[var(--foreground-muted)]">
                            {w.last_outcome}
                          </p>
                        )}
                        <p className="mt-1 font-mono text-[var(--foreground-muted)]">
                          actions: {w.actions_count} · queue: {w.queue_depth} ·
                          last: {w.last_run_at}
                        </p>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-3 border-t border-[var(--border)] pt-3 text-xs text-[var(--foreground-muted)]">
                    No live heartbeats recorded yet for this boundary.
                  </p>
                )}
              </article>
            ))}
          </section>
        )}

        {/* Tab 2: Global actionable drafts inbox (review links to /clients/{id} only) */}
        {activeTab === "drafts" && board && (
          <section
            aria-label="Global client drafts inbox"
            className="space-y-4"
          >
            <div className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4">
              <h2 className="text-sm font-semibold text-[var(--foreground)]">
                Actionable Client Drafts (
                {board.drafts_summary.total_actionable})
              </h2>
              <p className="mt-1 text-xs text-[var(--foreground-muted)]">
                Open a client desk to review, edit, approve &amp; send, or
                dismiss drafts under human supervision.
              </p>

              {board.drafts_summary.recent_actionable.length === 0 ? (
                <p className="mt-4 text-sm text-[var(--foreground-muted)]">
                  No actionable client drafts in the queue.
                </p>
              ) : (
                <ul className="mt-4 divide-y divide-[var(--border)]">
                  {board.drafts_summary.recent_actionable.map((draft) => (
                    <li
                      key={draft.id}
                      className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"
                    >
                      <div>
                        <p className="font-medium text-[var(--foreground)]">
                          {draft.client_name ?? `Client #${draft.client_id}`}
                        </p>
                        <p className="text-xs text-[var(--foreground-muted)]">
                          #{draft.id} · {draft.channel} ({draft.language}) ·{" "}
                          {draft.status} · by {draft.created_by}
                          {draft.owner_team
                            ? ` · team: ${draft.owner_team}`
                            : ""}
                        </p>
                      </div>
                      <Link
                        href={`/clients/${draft.client_id}`}
                        className="inline-flex items-center gap-1 rounded border border-[var(--border)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--background)]"
                      >
                        Review in Client Desk
                        <ExternalLink className="h-3.5 w-3.5" />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>
        )}

        {/* Tab 3: Strictly read-only Finance Queue (zero mutation buttons) */}
        {activeTab === "finance" && (
          <section aria-label="Read-only finance queue" className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                {DIRECTION_OPTIONS.map((opt) => (
                  <Button
                    key={opt.value}
                    variant={direction === opt.value ? "default" : "outline"}
                    size="sm"
                    onClick={() => setDirection(opt.value)}
                  >
                    {opt.label}
                  </Button>
                ))}
              </div>
              <Link
                href="/accounting"
                className="inline-flex items-center gap-1 rounded border border-[var(--border)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--background-secondary)]"
              >
                Open /accounting Workspace
                <ExternalLink className="h-3.5 w-3.5" />
              </Link>
            </div>

            {isFinanceLoading && !financeQueue ? (
              <div className="flex items-center gap-2 p-6 text-sm text-[var(--foreground-muted)]">
                <RefreshCw className="h-4 w-4 animate-spin" />
                <span>Loading read-only Finance queue…</span>
              </div>
            ) : financeQueue ? (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                {/* Unpaid practices */}
                <div className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4">
                  <h2 className="text-sm font-semibold text-[var(--foreground)]">
                    Unpaid Sending-Invoice Practices (
                    {financeQueue.summary.unpaid_practices_count})
                  </h2>
                  {financeQueue.unpaid_practices.length === 0 ? (
                    <p className="mt-3 text-xs text-[var(--foreground-muted)]">
                      No unpaid practices waiting on invoice settlement.
                    </p>
                  ) : (
                    <ul className="mt-3 divide-y divide-[var(--border)]">
                      {financeQueue.unpaid_practices.map((p) => (
                        <li
                          key={p.practice_id}
                          className="flex items-start justify-between gap-2 py-2.5 text-xs"
                        >
                          <div>
                            <p className="font-medium text-[var(--foreground)]">
                              {p.client_name ?? `Client #${p.client_id}`} —{" "}
                              {p.practice_type ?? `Practice #${p.practice_id}`}
                            </p>
                            <p className="text-[var(--foreground-muted)]">
                              Quoted: {formatIdr(p.quoted_price_idr)} · Paid:{" "}
                              {formatIdr(p.paid_amount_idr)} ·{" "}
                              {p.has_active_draft ? "Draft ready" : "No draft"}
                            </p>
                          </div>
                          <Link
                            href={`/clients/${p.client_id}`}
                            className="shrink-0 rounded border border-[var(--border)] px-2 py-1 text-xs text-[var(--foreground)]"
                          >
                            Client Desk
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                {/* Unmatched bank transactions */}
                <div className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4">
                  <h2 className="text-sm font-semibold text-[var(--foreground)]">
                    Unmatched Bank Transactions (
                    {financeQueue.unmatched_transactions.length} shown)
                  </h2>
                  {financeQueue.unmatched_transactions.length === 0 ? (
                    <p className="mt-3 text-xs text-[var(--foreground-muted)]">
                      No unmatched transactions for the selected filter.
                    </p>
                  ) : (
                    <ul className="mt-3 divide-y divide-[var(--border)]">
                      {financeQueue.unmatched_transactions.map((tx) => (
                        <li key={tx.id} className="py-2.5 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium text-[var(--foreground)]">
                              {tx.direction.toUpperCase()} ·{" "}
                              {formatIdr(tx.amount_idr)}
                            </span>
                            <span className="font-mono text-[var(--foreground-muted)]">
                              {tx.txn_date ?? "—"}
                              {tx.bank_account_id
                                ? ` · ${tx.bank_account_id}`
                                : ""}
                            </span>
                          </div>
                          {tx.description && (
                            <p className="mt-0.5 text-[var(--foreground-muted)]">
                              {tx.description}
                            </p>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            ) : null}
          </section>
        )}
      </main>
    </div>
  );
}

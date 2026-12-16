"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Crown,
  FileText,
  RefreshCw,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import type {
  DuxCommandDeckOut,
  DuxDecisionCardOut,
  DuxFeedbackFilter,
  DuxFeedbackValue,
} from "@/lib/api/assistants/assistants.api";

interface DuxCommandDeckPanelProps {
  deck: DuxCommandDeckOut | null;
  isLoading: boolean;
  error: string | null;
  filter: DuxFeedbackFilter;
  ratingCardIds: ReadonlySet<string>;
  onFilterChange: (filter: DuxFeedbackFilter) => void;
  onRateCard: (
    card: DuxDecisionCardOut,
    nextFeedback: DuxFeedbackValue | null,
  ) => void;
}

const FILTER_OPTIONS: ReadonlyArray<{
  value: DuxFeedbackFilter;
  label: string;
}> = [
  { value: "all", label: "All Cards" },
  { value: "unrated", label: "Unrated" },
  { value: "useful", label: "Useful" },
  { value: "noise", label: "Noise" },
];

export function DuxCommandDeckPanel({
  deck,
  isLoading,
  error,
  filter,
  ratingCardIds,
  onFilterChange,
  onRateCard,
}: DuxCommandDeckPanelProps) {
  if (isLoading && !deck) {
    return (
      <div className="flex items-center gap-2 p-6 text-sm text-[var(--foreground-muted)]">
        <RefreshCw className="h-4 w-4 animate-spin" />
        <span>Loading Dux Command Deck…</span>
      </div>
    );
  }

  const scorecard = deck?.scorecard;
  const pct = scorecard ? Math.round(scorecard.useful_ratio * 100) : 0;
  const gatePct = scorecard ? Math.round(scorecard.threshold * 100) : 70;

  return (
    <section aria-label="Dux Command Deck" className="space-y-4">
      {error && (
        <div
          role="alert"
          className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4 text-sm text-[var(--error)]"
        >
          {error}
        </div>
      )}

      {/* 70% Shadow-to-Active Exit Gate Scorecard */}
      {scorecard && (
        <div className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Crown className="h-4 w-4 text-[var(--foreground)]" />
              <h2 className="text-sm font-semibold text-[var(--foreground)]">
                Dux Shadow Exit Gate ({gatePct}% Usefulness Threshold)
              </h2>
            </div>
            <span
              className="rounded px-2 py-0.5 text-xs font-medium"
              style={{
                backgroundColor: scorecard.threshold_met
                  ? "var(--state-success)"
                  : "var(--background)",
                color: scorecard.threshold_met
                  ? "var(--background)"
                  : "var(--foreground-muted)",
                border: "1px solid var(--border)",
              }}
            >
              {scorecard.threshold_met
                ? "Fase 2 Gate Met"
                : "Shadow Advisor (Calibrating)"}
            </span>
          </div>

          <div className="mt-3 grid grid-cols-2 gap-3 text-xs md:grid-cols-5">
            <div>
              <p className="text-[var(--foreground-muted)]">Useful Ratio</p>
              <p className="mt-0.5 text-lg font-semibold text-[var(--foreground)]">
                {pct}%
              </p>
            </div>
            <div>
              <p className="text-[var(--foreground-muted)]">Rated Cards</p>
              <p className="mt-0.5 text-lg font-semibold text-[var(--foreground)]">
                {scorecard.rated_cards} / {scorecard.min_rated_cards}
              </p>
            </div>
            <div>
              <p className="text-[var(--foreground-muted)]">Observed Days</p>
              <p className="mt-0.5 text-lg font-semibold text-[var(--foreground)]">
                {scorecard.observed_days} / {scorecard.min_days}
              </p>
            </div>
            <div>
              <p className="text-[var(--foreground-muted)]">Breakdown</p>
              <p className="mt-0.5 font-mono text-sm text-[var(--foreground)]">
                {scorecard.useful_cards} useful · {scorecard.noise_cards} noise
              </p>
            </div>
            <div>
              <p className="text-[var(--foreground-muted)]">Authority Guard</p>
              <p className="mt-0.5 font-mono text-sm text-[var(--foreground)]">
                write_calls=0
              </p>
            </div>
          </div>

          <div
            className="mt-3 h-2 w-full overflow-hidden rounded-full bg-[var(--background)]"
            aria-label="Usefulness progress bar"
          >
            <div
              className="h-full transition-all"
              style={{
                width: `${Math.min(100, Math.max(0, pct))}%`,
                backgroundColor: scorecard.threshold_met
                  ? "var(--state-success)"
                  : "var(--state-info)",
              }}
            />
          </div>
          <p className="mt-2 text-xs text-[var(--foreground-muted)]">
            {deck.legge5_notice}
          </p>
        </div>
      )}

      {/* Latest 7-Day Risk Brief */}
      <div className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-[var(--foreground)]" />
            <h2 className="text-sm font-semibold text-[var(--foreground)]">
              Latest 7-Day Risk Brief
            </h2>
          </div>
          {deck?.latest_brief && (
            <span className="font-mono text-xs text-[var(--foreground-muted)]">
              {deck.latest_brief.wita_day} · {deck.latest_brief.brain_family} ·
              status: {deck.latest_brief.status}
              {deck.latest_brief.pro_disk_free_gib !== null
                ? ` · Pro disk ${deck.latest_brief.pro_disk_free_gib} GiB`
                : ""}
              {deck.latest_brief.pro_load_1m !== null
                ? ` · load ${deck.latest_brief.pro_load_1m}`
                : ""}
            </span>
          )}
        </div>
        {deck?.latest_brief ? (
          <pre className="mt-3 whitespace-pre-wrap font-sans text-xs leading-relaxed text-[var(--foreground)]">
            {deck.latest_brief.summary_markdown}
          </pre>
        ) : (
          <p className="mt-2 text-xs text-[var(--foreground-muted)]">
            No Dux 7-day risk brief synced yet from Mini.
          </p>
        )}
      </div>

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {FILTER_OPTIONS.map((opt) => (
            <Button
              key={opt.value}
              variant={filter === opt.value ? "default" : "outline"}
              size="sm"
              onClick={() => onFilterChange(opt.value)}
            >
              {opt.label}
            </Button>
          ))}
        </div>
        <span className="font-mono text-xs text-[var(--foreground-muted)]">
          Showing {deck?.cards.length ?? 0} decision cards
        </span>
      </div>

      {/* Decision Cards List */}
      {!deck || deck.cards.length === 0 ? (
        <div className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-6 text-center text-sm text-[var(--foreground-muted)]">
          No Dux decision cards match the selected filter.
        </div>
      ) : (
        <div className="space-y-3">
          {deck.cards.map((card) => {
            const isUseful = card.owner_feedback === "useful";
            const isNoise = card.owner_feedback === "noise";
            const isBusy = ratingCardIds.has(card.card_id);
            return (
              <article
                key={card.card_id}
                className="rounded-lg border border-[var(--border)] bg-[var(--background-secondary)] p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span
                        className="rounded px-2 py-0.5 font-mono uppercase"
                        style={{
                          backgroundColor: "var(--background)",
                          border: "1px solid var(--border)",
                          color:
                            card.tier === "critical"
                              ? "var(--state-danger)"
                              : "var(--foreground)",
                        }}
                      >
                        {card.tier}
                      </span>
                      <span className="font-mono text-[var(--foreground-muted)]">
                        {card.target_boundary}
                      </span>
                      <span className="font-mono text-[var(--foreground-muted)]">
                        {card.utc_day} · {card.brain_family} · hash=
                        {card.payload_hash.slice(0, 12)}
                      </span>
                      {card.tainted && (
                        <span
                          className="inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono"
                          style={{
                            backgroundColor: "var(--background)",
                            border: "1px solid var(--border)",
                            color: "var(--state-info)",
                          }}
                        >
                          <AlertTriangle className="h-3 w-3" />
                          tainted-enum
                        </span>
                      )}
                      {card.owner_feedback && (
                        <span
                          className="inline-flex items-center gap-1 rounded px-2 py-0.5 font-medium"
                          style={{
                            backgroundColor: "var(--background)",
                            border: "1px solid var(--border)",
                            color: isUseful
                              ? "var(--state-success)"
                              : "var(--state-danger)",
                          }}
                        >
                          {isUseful ? (
                            <CheckCircle2 className="h-3 w-3" />
                          ) : (
                            <ThumbsDown className="h-3 w-3" />
                          )}
                          Rated: {card.owner_feedback}
                        </span>
                      )}
                    </div>
                    <h3 className="text-sm font-semibold text-[var(--foreground)]">
                      {card.title}
                    </h3>
                    <p className="text-xs text-[var(--foreground)]">
                      Recommended: {card.recommended_action}
                    </p>
                    <p className="text-xs text-[var(--foreground-muted)]">
                      {card.reason}
                    </p>
                    {card.evidence_keys.length > 0 && (
                      <p className="font-mono text-xs text-[var(--foreground-muted)]">
                        evidence: {card.evidence_keys.join(" · ")}
                      </p>
                    )}
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <Button
                      variant={isUseful ? "default" : "outline"}
                      size="sm"
                      disabled={isBusy}
                      aria-label={`Mark ${card.card_id} useful`}
                      onClick={() =>
                        onRateCard(card, isUseful ? null : "useful")
                      }
                    >
                      <ThumbsUp className="mr-1.5 h-3.5 w-3.5" />
                      Useful
                    </Button>
                    <Button
                      variant={isNoise ? "default" : "outline"}
                      size="sm"
                      disabled={isBusy}
                      aria-label={`Mark ${card.card_id} noise`}
                      onClick={() => onRateCard(card, isNoise ? null : "noise")}
                    >
                      <ThumbsDown className="mr-1.5 h-3.5 w-3.5" />
                      Noise
                    </Button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

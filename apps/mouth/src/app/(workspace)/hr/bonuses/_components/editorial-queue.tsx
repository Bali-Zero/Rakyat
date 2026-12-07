"use client";

import React, { useCallback, useState } from "react";
import { toast } from "sonner";
import { Money } from "@balizero/core";
import { formatIDRCompact } from "@balizero/core/utils";

import {
  editorialErrorMessage,
  reviewEditorialEntry,
  type EditorialDecision,
  type EditorialQueue,
  type EditorialQueueItem,
  type EditorialRates,
  type EditorialReview,
} from "@/lib/api/hr/editorial";
import {
  DECISION_LABEL,
  editorialDate,
  editorialMonthLabel,
  groupedIdr,
  KIND_LABEL,
  memberLabel,
  ORIGIN_LABEL,
  parseIdr,
} from "@/lib/hr/editorial-format";
import {
  BTN_PRIMARY,
  BTN_SECONDARY,
  CARD,
  FIELD,
  ProofLink,
} from "../../editorial/_components/entry-ui";

const CHIP =
  "rounded-full bg-[var(--bz-glass-rim)] px-2.5 py-0.5 text-xs font-medium text-[var(--bz-text-1)]";

const BTN_DANGER =
  "rounded-xl border border-[var(--state-danger)] px-4 py-2 text-sm font-medium text-[var(--state-danger)] disabled:opacity-50";

function QueueCard({
  item,
  rates,
  onReview,
}: {
  item: EditorialQueueItem;
  rates: EditorialRates;
  onReview: (
    item: EditorialQueueItem,
    review: EditorialReview,
  ) => Promise<void>;
}) {
  const article = item.kind === "article";
  const defaultRate = article
    ? rates.article_approved
    : rates.carousel_excellent;
  // null = untouched: each button then pays its own rate.
  const [typed, setTyped] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const custom = typed === null ? null : parseIdr(typed);
  const invalid = typed !== null && custom === null;
  const amountFor = (rate: number) => (typed === null ? rate : custom);

  const send = async (review: Omit<EditorialReview, "version">) => {
    setBusy(true);
    try {
      await onReview(item, { ...review, version: item.version });
    } finally {
      setBusy(false);
    }
  };

  const approve = (decision: EditorialDecision, rate: number) => {
    const amount = amountFor(rate);
    if (amount !== null) void send({ decision, amount_idr: amount });
  };

  const carouselButton = (
    decision: "good" | "excellent",
    rate: number,
    className: string,
  ) => {
    const amount = amountFor(rate);
    return (
      <button
        type="button"
        className={className}
        disabled={busy || invalid}
        onClick={() => approve(decision, rate)}
      >
        {DECISION_LABEL[decision]}
        {amount !== null && ` (${formatIDRCompact(amount)})`}
      </button>
    );
  };

  return (
    <li className="rounded-xl border p-4" style={CARD}>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className={CHIP}>{KIND_LABEL[item.kind]}</span>
            <span className={CHIP}>{ORIGIN_LABEL[item.origin]}</span>
            {item.has_visa_hold && (
              <span className="rounded-full border border-[var(--state-warning)] px-2.5 py-0.5 text-xs font-semibold text-[var(--state-warning)]">
                Payout may be held (visa)
              </span>
            )}
          </div>
          <div className="text-sm text-[var(--bz-text-2)]">
            {memberLabel(item.member_name)} · {editorialDate(item.published_on)}
          </div>
          <div className="break-words font-semibold text-[var(--bz-text-1)]">
            {item.title}
          </div>
          <div className="break-all text-sm text-[var(--state-info)]">
            <ProofLink
              href={item.proof_url}
              label={`${item.proof_url.replace(/^https?:\/\/(www\.)?/i, "")} →`}
            />
          </div>
        </div>
        <div className="flex flex-col items-end gap-2">
          <label className="flex items-center gap-2 text-sm text-[var(--bz-text-2)]">
            <input
              inputMode="numeric"
              aria-label={`Bonus amount for ${item.title}`}
              aria-invalid={invalid}
              value={typed ?? groupedIdr(defaultRate)}
              disabled={busy}
              onFocus={(e) => e.target.select()}
              onChange={(e) => setTyped(e.target.value)}
              className="w-32 rounded-xl border px-3 py-2 text-right text-sm"
              style={FIELD}
            />
            IDR
          </label>
          {invalid && (
            <p role="alert" className="text-xs text-[var(--state-danger)]">
              Enter whole rupiah from 1 to 100.000.000.
            </p>
          )}
          {!article && (
            <p className="text-xs text-[var(--bz-text-2)]">
              {typed === null
                ? "Each button pays the amount on it."
                : "Your amount applies to Good or Excellent."}
            </p>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            {article ? (
              <button
                type="button"
                className={BTN_PRIMARY}
                disabled={busy || invalid}
                onClick={() => approve("approved", rates.article_approved)}
              >
                Approve → Ledger
              </button>
            ) : (
              <>
                {carouselButton("good", rates.carousel_good, BTN_SECONDARY)}
                {carouselButton(
                  "excellent",
                  rates.carousel_excellent,
                  BTN_PRIMARY,
                )}
              </>
            )}
            <button
              type="button"
              className={BTN_DANGER}
              disabled={busy}
              aria-expanded={rejecting}
              onClick={() => setRejecting((open) => !open)}
            >
              Reject
            </button>
          </div>
        </div>
      </div>
      {rejecting && (
        <div className="mt-3 space-y-2 border-t border-[var(--bz-border)] pt-3">
          <textarea
            aria-label="Rejection note (optional)"
            placeholder="Note (optional)"
            maxLength={300}
            rows={2}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            className="w-full rounded-xl border px-3 py-2 text-sm"
            style={FIELD}
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className={BTN_SECONDARY}
              onClick={() => setRejecting(false)}
            >
              Keep
            </button>
            <button
              type="button"
              className={BTN_DANGER}
              disabled={busy}
              onClick={() =>
                void send({
                  decision: "rejected",
                  note: note.trim() || undefined,
                })
              }
            >
              Confirm reject
            </button>
          </div>
        </div>
      )}
    </li>
  );
}

const decisionKey = (item: EditorialQueueItem) => `${item.id}:${item.version}`;

/**
 * The entry versions this screen sent a decision for. A version in flight or decided is never
 * offered again, whatever an older or superseded read still lists; a refused one comes back.
 * Held by the caller, so it outlives the cards (a month switch unmounts them).
 */
export function useSentDecisions() {
  const [sent, setSent] = useState<ReadonlySet<string>>(() => new Set());
  const mark = useCallback((key: string, on: boolean) => {
    setSent((prev) => {
      if (prev.has(key) === on) return prev;
      const next = new Set(prev);
      if (on) next.add(key);
      else next.delete(key);
      return next;
    });
  }, []);
  return { sent, mark };
}

export type SentDecisions = ReturnType<typeof useSentDecisions>;

/** The pending cards and their decisions: the Editorial Queue tab and /hr/editorial show the same. */
export function PendingEditorialApprovals({
  queue,
  onReviewed,
  sent,
  hideWhenEmpty = false,
}: {
  queue: EditorialQueue;
  /** Re-reads whatever the caller shows after a decision. */
  onReviewed: () => Promise<void>;
  sent: SentDecisions;
  hideWhenEmpty?: boolean;
}) {
  const pending = queue.items.filter(
    (i) => i.status === "pending" && !sent.sent.has(decisionKey(i)),
  );

  // Refused or not, the server's state is read again: a 409 means this one is old.
  const review = async (item: EditorialQueueItem, body: EditorialReview) => {
    const key = decisionKey(item);
    sent.mark(key, true);
    let decided = false;
    try {
      await reviewEditorialEntry(item.id, body);
      decided = true;
      toast.success(
        body.decision === "rejected"
          ? "Entry rejected"
          : "Approved and booked in the bonus ledger",
      );
    } catch (error) {
      toast.error(editorialErrorMessage(error));
    }
    await onReviewed();
    if (!decided) sent.mark(key, false);
  };

  if (hideWhenEmpty && pending.length === 0) return null;

  return (
    <section
      aria-label="Pending editorial approvals"
      className="space-y-3 rounded-2xl border p-4"
      style={CARD}
    >
      <h2 className="text-lg font-semibold text-[var(--bz-text-1)]">
        Pending Editorial Approvals — {pending.length}{" "}
        {pending.length === 1 ? "item" : "items"}
      </h2>
      {pending.length === 0 ? (
        <p className="text-sm text-[var(--bz-text-2)]">
          Nothing is waiting for a decision.
        </p>
      ) : (
        <ul className="space-y-3">
          {pending.map((item) => (
            <QueueCard
              key={`${item.id}:${item.version}`}
              item={item}
              rates={queue.rates}
              onReview={review}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

export function EditorialQueueView({
  queue,
  failed,
  onRetry,
  onReviewed,
}: {
  queue: EditorialQueue | null;
  failed: boolean;
  onRetry: () => void;
  /** Re-reads the queue and the ledger. */
  onReviewed: () => Promise<void>;
}) {
  const sent = useSentDecisions();
  if (failed) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4 text-sm text-[var(--bz-text-1)]"
        style={CARD}
      >
        <span>The editorial queue could not be loaded.</span>
        <button type="button" className={BTN_SECONDARY} onClick={onRetry}>
          Retry
        </button>
      </div>
    );
  }
  if (!queue) {
    return (
      <p className="text-sm text-[var(--bz-text-2)]">
        Loading editorial queue…
      </p>
    );
  }

  return (
    <div className="space-y-5">
      <PendingEditorialApprovals
        queue={queue}
        onReviewed={onReviewed}
        sent={sent}
      />

      <section
        aria-label="Booked in the bonus ledger"
        className="space-y-3 rounded-2xl border p-4"
        style={CARD}
      >
        <h2 className="text-lg font-semibold text-[var(--bz-text-1)]">
          Booked in hr_bonus_ledger
        </h2>
        {queue.booked.length === 0 ? (
          <p className="text-sm text-[var(--bz-text-2)]">
            No editorial bonus is booked yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-[var(--bz-text-1)]">
              <thead className="sr-only">
                <tr>
                  <th>Ledger ID</th>
                  <th>Member</th>
                  <th>Decision</th>
                  <th>Amount</th>
                  <th>Ledger status</th>
                </tr>
              </thead>
              <tbody>
                {queue.booked.map((row) => (
                  <tr
                    key={row.ledger_id}
                    className="border-t border-[var(--bz-border)]"
                  >
                    <td className="py-2 pr-3">#{row.ledger_id}</td>
                    <td className="py-2 pr-3">
                      {memberLabel(row.member_name)}
                    </td>
                    <td className="py-2 pr-3">
                      {KIND_LABEL[row.kind]} {DECISION_LABEL[row.decision]}
                    </td>
                    <td className="whitespace-nowrap py-2 pr-3 text-right">
                      <Money value={row.amount_idr} />
                    </td>
                    <td className="whitespace-nowrap py-2 text-right">
                      <span className={`${CHIP} capitalize`}>
                        {row.ledger_status}
                      </span>{" "}
                      <span className="text-xs text-[var(--bz-text-2)]">
                        {editorialMonthLabel(row.bonus_month.slice(0, 7), true)}{" "}
                        run
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

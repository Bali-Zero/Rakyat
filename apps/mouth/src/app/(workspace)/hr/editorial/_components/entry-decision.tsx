import React, { useState } from "react";
import type {
  EditorialDecision,
  EditorialEntry,
  EditorialRates,
} from "@/lib/api/hr/editorial";
import { formatIDRCompact } from "@balizero/core/utils";
import { groupedIdr, parseIdr } from "@/lib/hr/editorial-format";
import { BTN_PRIMARY, BTN_SECONDARY, FIELD } from "./entry-ui";

const BTN_DANGER =
  "rounded-xl border border-[var(--state-danger)] px-4 py-2 text-sm font-medium text-[var(--state-danger)] disabled:opacity-50";

export interface EntryDecisionBody {
  decision: EditorialDecision;
  amount_idr?: number;
  note?: string;
}

/** A reviewer's decision on one pending row: the result replaces the row, nothing else moves. */
export function EntryDecision({
  entry,
  rates,
  saving,
  onDecide,
}: {
  entry: EditorialEntry;
  rates: EditorialRates | null;
  saving: boolean;
  onDecide: (entry: EditorialEntry, body: EntryDecisionBody) => void;
}) {
  const article = entry.kind === "article";
  const [typed, setTyped] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");

  const invalid = typed !== null && parseIdr(typed) === null;
  const disabled = saving || !rates || invalid;
  const amountFor = (rate: number) =>
    typed === null ? rate : (parseIdr(typed) ?? rate);

  // Rendered before the rates arrive (disabled), so nothing shifts under the cursor when they do.
  const approve = (
    decision: EditorialDecision,
    rate: number | undefined,
    label: string,
    className: string,
  ) => (
    <button
      type="button"
      className={className}
      disabled={disabled || rate === undefined}
      onClick={() => {
        if (rate !== undefined)
          onDecide(entry, { decision, amount_idr: amountFor(rate) });
      }}
    >
      {saving
        ? "Saving…"
        : rate === undefined
          ? label
          : `${label} · ${formatIDRCompact(amountFor(rate))}`}
    </button>
  );

  const defaultRate = rates
    ? article
      ? rates.article_approved
      : rates.carousel_excellent
    : 0;

  return (
    <div className="flex flex-col items-start gap-2">
      <div className="flex flex-wrap gap-2">
        {article ? (
          approve("approved", rates?.article_approved, "Approve", BTN_PRIMARY)
        ) : (
          <>
            {approve("good", rates?.carousel_good, "Good", BTN_SECONDARY)}
            {approve(
              "excellent",
              rates?.carousel_excellent,
              "Excellent",
              BTN_PRIMARY,
            )}
          </>
        )}
        <button
          type="button"
          className={BTN_DANGER}
          disabled={saving}
          aria-expanded={rejecting}
          onClick={() => setRejecting((open) => !open)}
        >
          Reject
        </button>
      </div>
      <button
        type="button"
        className="text-xs font-medium text-[var(--bz-text-2)] underline-offset-2 hover:underline"
        aria-expanded={editing}
        onClick={() => setEditing((open) => !open)}
      >
        Amount
      </button>
      {editing && (
        <label className="flex items-center gap-2 text-xs text-[var(--bz-text-2)]">
          <input
            inputMode="numeric"
            aria-label={`Bonus amount for ${entry.title}`}
            aria-invalid={invalid}
            value={typed ?? groupedIdr(defaultRate)}
            disabled={saving}
            onFocus={(e) => e.target.select()}
            onChange={(e) => setTyped(e.target.value)}
            className="w-28 rounded-xl border px-3 py-1.5 text-right text-sm"
            style={FIELD}
          />
          IDR
        </label>
      )}
      {invalid && (
        <p role="alert" className="text-xs text-[var(--state-danger)]">
          Enter whole rupiah from 1 to 100.000.000.
        </p>
      )}
      {rejecting && (
        <div className="w-full min-w-48 space-y-2">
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
          <div className="flex gap-2">
            <button
              type="button"
              className={BTN_DANGER}
              disabled={saving}
              onClick={() =>
                onDecide(entry, {
                  decision: "rejected",
                  note: note.trim() || undefined,
                })
              }
            >
              {saving ? "Saving…" : "Confirm reject"}
            </button>
            <button
              type="button"
              className={BTN_SECONDARY}
              disabled={saving}
              onClick={() => setRejecting(false)}
            >
              Keep
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
/**
 * A reviewer's way back from a decision: "Change" asks once, in the row, then the entry is
 * pending again and the decision buttons take its place.
 */
export function EntryReopen({
  entry,
  saving,
  onReopen,
}: {
  entry: EditorialEntry;
  saving: boolean;
  onReopen: (entry: EditorialEntry) => void;
}) {
  const [asking, setAsking] = useState(false);
  const link = "font-medium underline-offset-2 hover:underline";
  if (saving) {
    return (
      <button type="button" className={link} disabled>
        Saving…
      </button>
    );
  }
  if (!asking) {
    return (
      <button type="button" className={link} onClick={() => setAsking(true)}>
        Change
      </button>
    );
  }
  return (
    <div className="flex flex-col items-start gap-2">
      <p className="text-xs text-[var(--bz-text-2)]">
        {entry.decision === "rejected"
          ? "Decide again?"
          : "Withdraw the booked bonus and decide again?"}
      </p>
      <span className="inline-flex gap-2 whitespace-nowrap">
        <button
          type="button"
          className={`${link} text-[var(--state-danger)]`}
          onClick={() => {
            setAsking(false);
            onReopen(entry);
          }}
        >
          Yes, change
        </button>
        <button type="button" className={link} onClick={() => setAsking(false)}>
          Keep
        </button>
      </span>
    </div>
  );
}

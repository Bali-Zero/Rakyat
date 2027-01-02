import { Fragment, type ReactNode, useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import {
  accountingApi,
  type AccountingCompany,
  type InvoiceSearchResponse,
  type MatchCandidate,
  type MatchCandidatesResponse,
  type ReconciliationInboxItem,
} from "@/lib/api/workspace/accounting.api";
import { candidateIdentityParts, NO_INVOICE_NUMBER } from "./CandidateIdentity";
import { InvoiceEvidence } from "./InvoiceEvidence";
import { CcAmount } from "./CcAmount";
import {
  ccD,
  ccDayDate,
  ccDaysFrom,
  ccDaysWords,
  ccHasDate,
  ccInv,
  ccShort,
} from "./ccFormat";
import { fxDifference, linkVerdict, rp, signedRp } from "./fxDifference";
import { CcGlyph, CC_PRIMARY, CC_SECONDARY, CC_TEXT } from "./CcGlyph";
import { SITUATION_CLASS, type Situation } from "./ReconciliationTabs";
import {
  accountingMessage,
  IGNORE_NOTE,
  LINK_NOTE,
  LINK_STARTS_NOTE,
  LINK_WAITS_NOTE,
  setAsideNote,
} from "./accountingMessages";
import {
  isDateReason,
  isExactAmount,
  isSameAmount,
  plainTransferReason,
  tiesToClient,
} from "./plainTransferReason";
import {
  type DifferenceAnswer,
  OtherCompanyQuestion,
  PaymentEmailQuestion,
  PaymentDifference,
  PaymentNote,
  hasDifferenceLines,
  isOldPayment,
  paymentReview,
  useConfirmPayment,
} from "./PaymentReview";
import {
  classificationReason,
  emptyClassification,
  TransferClassification,
  type Classification,
} from "./TransferClassification";
import { dismissUndoToasts } from "./useUndoToast";
import { TransferProofs } from "./TransferProofs";
import { useVisit } from "./useVisit";

const SELECTED = "bg-[var(--cc-sel)]";
const NOT_SELECTED = "has-[input:enabled]:hover:bg-[var(--cc-wash)]"; // a locked row offers nothing
/** The days between an invoice and the transfer: quiet, or set apart when the matcher doubts them. */
const DAYS = "text-sm text-[var(--cc-tx-2)]";
const DAYS_DOUBTED = "text-sm font-semibold text-[var(--cc-choose-ink)]";
/** The hairline under a candidate row; a row with its question under it has none of its own. */
const ROW_LINE = "border-b border-[var(--cc-hair)] last:border-b-0";
/** The state an answer belongs to: what decides the default answer and what is left to match,
    and the page's refresh epoch (it moves when an undo of a confirmation or a reopen of a link
    in this tab, or a refusal that says the invoice changed, made what the panel shows untrue).
    When the state changes, the panel and the candidates read for it start again. */
export const answerKey = (item: ReconciliationInboxItem, epoch = 0): string =>
  `${item.txn_id}:${item.light}:${item.suggestion?.invoice_id ?? ""}:${item.applied_idr ?? 0}:${epoch}`;

/** A long list of invoices scrolls inside its own box, so the answer below it stays in reach. */
const PICK_BOX = "max-h-[22rem] overflow-y-auto";
/** Two lists share the panel: each box is shorter, so both stay in view with their headings. */
const PICK_BOX_PAIR = "max-h-[13rem] overflow-y-auto";

/** Why a link is refused: with the money already on the invoice when the backend says it. */
function refusalSentence(attached: number | null, excess: number | null) {
  // The excess is over the ALLOWED amount (the backend's ceiling), not over the invoice: say so.
  const by = excess === null ? "" : ` by ${rp(excess)}`;
  if (attached !== null && attached > 0) {
    return `This invoice already has ${rp(attached)} recorded. With this transfer it would pass the allowed amount${by}.`;
  }
  return `This transfer would pass the allowed amount for this invoice${by}.`;
}

export type CandidatePick = {
  txnId: number;
  group: "open" | "recorded";
  candidate: MatchCandidate;
};

/** "Rp Y of Rp X still to match": a transfer partly applied by earlier confirmations. */
function StillToMatch({ item }: { item: ReconciliationInboxItem }) {
  const applied = item.applied_idr ?? 0;
  if (applied <= 0) return null;
  return (
    <p className="text-sm text-[var(--state-warning)]">
      <CcAmount value={item.amount_idr - applied} /> of{" "}
      <CcAmount value={item.amount_idr} /> still to match
    </p>
  );
}

/** The invoice's date as the list of transfers draws one: the day large, the month under it. */
function InvoiceDate({
  date,
  transferDate,
}: {
  date: string | null;
  transferDate: string;
}) {
  if (!ccHasDate(date))
    return (
      <span className="text-xs leading-tight text-[var(--cc-tx-2)]">
        {/* A date that is on no calendar is shown as it is stored, never as a missing one. */}
        {date || "No date"}
      </span>
    );
  // The month, and the year with it when it is not the transfer's.
  const [, ...month] = ccInv(date, transferDate).split(" ");
  return (
    <span className="flex flex-col items-start leading-none">
      <b className="font-serif text-xl font-semibold leading-none">
        {ccD(date)}
      </b>{" "}
      <span className="mt-[3px] text-xs text-[var(--cc-tx-2)]">
        {month.join(" ")}
      </span>
    </span>
  );
}

/** The columns of an invoice after its first cell (the radio, or the tick of the suggested one). */
const INVOICE_COLUMNS =
  "grid-cols-[18px_36px_minmax(0,1fr)] items-start gap-x-3 gap-y-1 md:grid-cols-[18px_36px_minmax(0,1fr)_auto] md:gap-x-4";

/** One invoice as she reads it: its date, whose it is and for what, why it may be this one, and
 *  how far its date is from the transfer's. The list and the suggested card draw it the same. */
function InvoiceFacts({
  candidate,
  transferDate,
  sameAmount,
  mark,
}: {
  candidate: MatchCandidate;
  transferDate: string;
  /** The transfer's amount, when the heading above already says that the invoice has it. */
  sameAmount?: number;
  /** A word beside the client's name. */
  mark?: string;
}) {
  const identity = candidateIdentityParts(candidate);
  const days = ccDaysFrom(identity.date, transferDate);
  const far = days !== null && candidate.reasons.some(isDateReason);
  // The matcher calls "exact" a difference of up to Rp 1.000 too: only the very same figure, the
  // one she reads at the top, goes without saying.
  const showAmount =
    candidate.invoice_amount_idr !== sameAmount ||
    !candidate.reasons.some(isExactAmount);
  const said = candidate.reasons.filter(
    (reason) =>
      !(days !== null && isDateReason(reason)) &&
      !(sameAmount !== undefined && isExactAmount(reason)),
  );
  const details = [
    identity.service,
    identity.number ?? NO_INVOICE_NUMBER,
    candidate.bill_to_company !== candidate.client_name &&
      candidate.bill_to_company,
  ].filter((detail): detail is string => !!detail);
  return (
    <>
      <InvoiceDate date={identity.date} transferDate={transferDate} />{" "}
      <span className="flex min-w-0 flex-col gap-0.5">
        <span>
          <strong>{candidate.client_name}</strong>{" "}
          {mark && (
            <span className="ml-1 text-xs font-semibold text-[var(--cc-ink)]">
              {mark}
            </span>
          )}
        </span>{" "}
        <span className="text-sm text-[var(--cc-tx-2)]">
          {details.map((detail, i) => (
            <Fragment key={i}>
              {i > 0 && " "}
              {/* Whole on its line, its dot with it; one longer than the line still wraps. */}
              <span className="inline-block max-w-full">
                {detail}
                {i < details.length - 1 && " ·"}
              </span>
            </Fragment>
          ))}
        </span>
        {candidate.other_company && (
          <span className="text-sm text-[var(--cc-tx-2)]">
            Invoice of {candidate.issuer_company_name}
            {candidate.receiver_company_name &&
              ` — the money arrived at ${candidate.receiver_company_name}`}
          </span>
        )}
        {said.length > 0 && (
          <span
            data-testid={`cc-reasons-${candidate.invoice_id}`}
            className="flex flex-col gap-0.5 text-sm text-[var(--cc-tx-2)]"
          >
            {said.map((reason, i) =>
              tiesToClient([reason]) ? (
                <span
                  key={i}
                  className="flex items-start gap-1.5 font-semibold text-[var(--cc-confirm-ink)]"
                >
                  <CcGlyph name="tick" className="mt-0.5 h-4 w-4 shrink-0" />
                  {plainTransferReason(reason, candidate)}
                </span>
              ) : (
                <span key={i}>{plainTransferReason(reason, candidate)}</span>
              ),
            )}
          </span>
        )}
      </span>{" "}
      {(showAmount || days !== null) && (
        <span className="flex gap-x-3 max-md:col-start-3 max-md:flex-wrap max-md:items-baseline md:flex-col md:items-end md:gap-0.5">
          {showAmount && (
            <span className="font-semibold">
              <CcAmount value={candidate.invoice_amount_idr} />
            </span>
          )}{" "}
          {days !== null && (
            <span className={far ? DAYS_DOUBTED : DAYS}>
              {ccDaysWords(days)}
            </span>
          )}
        </span>
      )}
    </>
  );
}

function SuggestedInvoice({
  pick,
  transferDate,
}: {
  pick: CandidatePick;
  transferDate: string;
}) {
  return (
    <div
      className={`grid rounded-xl border border-[var(--cc-edge)] bg-[var(--cc-sel)] px-4 py-3.5 text-base ${INVOICE_COLUMNS}`}
    >
      <CcGlyph
        name="tick"
        className="mt-0.5 h-5 w-5 shrink-0 text-[var(--cc-ink)]"
      />
      <InvoiceFacts
        candidate={pick.candidate}
        transferDate={transferDate}
        mark={pick.group === "recorded" ? "Already marked paid" : undefined}
      />
    </div>
  );
}

/** Whether the rows run from the invoice dated nearest to the transfer to the farthest, undated
 *  last. The heading says so only then: an evidence on the payer can put a farther one first. */
function nearestFirst(rows: MatchCandidate[], transferDate: string): boolean {
  const days = rows.map((c) => {
    const d = ccDaysFrom(candidateIdentityParts(c).date, transferDate);
    return d === null ? Infinity : Math.abs(d);
  });
  return (
    rows.length > 1 &&
    days[0] !== Infinity &&
    days.every((d, i) => i === 0 || days[i - 1] <= d)
  );
}

function CandidateGroup({
  title,
  rows,
  count,
  group,
  item,
  situation,
  pick,
  onPick,
  locked,
  box = PICK_BOX,
  hideCount = false,
  note,
  answer,
  sameAmount,
  whole = true,
}: {
  title?: string;
  /** False when a list was cut before it came here: more invoices fit than it holds. */
  whole?: boolean;
  /** The transfer's amount, when the heading says that these invoices have it. */
  sameAmount?: number;
  /** One line under the heading, before the rows. */
  note?: ReactNode;
  /** What the pick asks before Confirm: shown right under the picked row. */
  answer?: ReactNode;
  rows: MatchCandidate[];
  count: number;
  group: CandidatePick["group"];
  item: ReconciliationInboxItem;
  situation: Situation;
  pick: CandidatePick | null;
  onPick: (pick: CandidatePick) => void;
  locked: boolean;
  box?: string;
  hideCount?: boolean;
}) {
  const [hideRefused, setHideRefused] = useState(false);
  if (rows.length === 0 && count === 0) return null;
  // Filter only explicit refusals on this list. Leave a pick and any suggestion in view.
  const refused = (c: MatchCandidate) =>
    group === "recorded" && c.link_allowed === false;
  const blocked = rows.filter(refused);
  const canNarrow =
    blocked.length > 0 &&
    blocked.length < rows.length &&
    !item.applied_idr &&
    !item.suggestion &&
    !blocked.some(
      (c) =>
        pick?.group === group && pick.candidate.invoice_id === c.invoice_id,
    );
  const narrow = canNarrow && hideRefused;
  const visible = narrow ? rows.filter((c) => !refused(c)) : rows;
  return (
    <div>
      {title && (
        <header className="mt-5 flex flex-wrap items-baseline gap-x-2 text-[var(--cc-tx-2)]">
          <h3 className="text-sm font-semibold text-[var(--cc-tx)]">{title}</h3>
          {!hideCount && rows.length > 1 && (
            <span className="text-xs">
              {rows.length}
              <span className="sr-only"> invoices</span>
            </span>
          )}
          {/* Said of a whole list only: an invoice cut from it, or behind a link, may be nearer. */}
          {whole &&
            !narrow &&
            rows.length === count &&
            nearestFirst(rows, item.txn_date) && (
              <span data-testid="cc-nearest-first" className="ml-auto text-xs">
                Dated closest to {ccShort(item.txn_date)} first
              </span>
            )}
        </header>
      )}
      {note}
      {canNarrow && (
        <label className="mt-2 flex items-center gap-2 text-sm text-[var(--cc-tx-2)]">
          <input
            type="checkbox"
            checked={narrow}
            disabled={locked}
            onChange={(e) => setHideRefused(e.currentTarget.checked)}
          />
          Hide {blocked.length} {blocked.length === 1 ? "invoice" : "invoices"}{" "}
          that cannot take this transfer
        </label>
      )}
      {rows.length > 0 && (
        <div
          className={`mt-3 rounded-[12px] border border-[var(--cc-edge)] ${box || "overflow-hidden"}`}
        >
          {visible.map((candidate) => {
            const picked =
              pick?.group === group &&
              pick.candidate.invoice_id === candidate.invoice_id;
            const suggested =
              item.suggestion?.invoice_id === candidate.invoice_id &&
              ((situation === "confirm" && group === "open") ||
                (situation === "link" && group === "recorded"));
            const asks = picked && !!answer;
            return (
              <Fragment key={`${group}-${candidate.invoice_id}`}>
                <label
                  data-testid={`cc-cand-${candidate.invoice_id}`}
                  className={`grid min-h-16 px-4 has-[input:enabled]:cursor-pointer py-3.5 text-base transition-colors ${INVOICE_COLUMNS} ${asks ? "" : ROW_LINE} ${picked ? SELECTED : NOT_SELECTED}`}
                >
                  <input
                    type="radio"
                    name={`cc-pick-${item.txn_id}`}
                    disabled={locked}
                    checked={picked}
                    onChange={() =>
                      onPick({ txnId: item.txn_id, group, candidate })
                    }
                    className="mt-0.5 h-[18px] w-[18px] appearance-none enabled:cursor-pointer rounded-full border-[1.5px] border-[var(--cc-line-control)] bg-[var(--cc-card)] checked:border-[5.5px] checked:border-[var(--cc-act)]"
                  />
                  <InvoiceFacts
                    candidate={candidate}
                    transferDate={item.txn_date}
                    sameAmount={sameAmount}
                    mark={
                      refused(candidate)
                        ? "Cannot link"
                        : suggested
                          ? "Suggested"
                          : undefined
                    }
                  />
                </label>
                {asks && answer}
              </Fragment>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** How many invoices a transfer shows before the accountant asks for more. */
const TOP_INVOICES = 5;

/** The most invoices one list can hold: the backend's CANDIDATE_LIMIT (routers/accounting.py) cuts match-candidates there. */
const LIST_LIMIT = 20;

const CUT_NOTE = "mt-2 text-xs text-[var(--cc-tx-2)]";

// A link-styled button that takes her to the search field.
const SEARCH_LINK =
  "py-1 text-left font-semibold text-[var(--cc-tx)] underline decoration-1 underline-offset-4";

// The lists hold the receiving company's invoices; the search finds every company's, and an
// invoice of another company is confirmed there with the accountant's word.
const SEARCH_EVERY_COMPANY =
  "Search by name: it also finds the other companies' invoices.";

/** The company that received the transfer, said while the company list has not given its name. */
const RECEIVING_COMPANY = "the receiving company";

/** A text button whose label wraps on a narrow phone instead of running off the screen. */
export const MORE_LINK =
  "-ml-2 mt-3 inline-flex min-h-10 max-w-full items-center whitespace-normal break-words px-2 py-1 text-left text-sm font-bold text-[var(--cc-tx)] underline decoration-1 underline-offset-4";

function MoreLink({
  label,
  onClick,
  testId,
}: {
  label: string;
  onClick: () => void;
  testId: string;
}) {
  return (
    <button
      type="button"
      data-testid={testId}
      className={MORE_LINK}
      onClick={onClick}
    >
      {label}
    </button>
  );
}

function TableGroups({
  item,
  situation,
  candidates,
  pick,
  onPick,
  locked,
  live,
  onSearch,
  answer,
  receiver,
}: {
  /** What the pick asks before Confirm, shown under the picked row. */
  answer?: ReactNode;
  /** The company whose account received the transfer, whose invoices the lists hold; absent
   *  for an account no company of the registry owns, whose lists hold none. */
  receiver?: string;
  item: ReconciliationInboxItem;
  situation: Situation;
  candidates: MatchCandidatesResponse;
  pick: CandidatePick | null;
  onPick: (pick: CandidatePick) => void;
  locked: boolean;
  /** A link kept from an earlier visit of the transfer does nothing in this one. */
  live: () => boolean;
  /** Takes her to the search field; absent where the panel shows none. */
  onSearch?: () => void;
}) {
  const open = candidates.candidates;
  const recorded = candidates.recorded_candidates;
  // A row to link starts with its recorded invoices open; every other row starts with the best few.
  const [moreOpen, setMoreOpen] = useState(false);
  const [paidOpen, setPaidOpen] = useState(
    situation === "link" && recorded.length > 0,
  );
  // Nothing is hidden by the evidence: the invoices of the transfer's amount come first, whole, the
  // ones the transfer ties to the client at their head; the others follow, the best few first.
  const same = [
    ...open.filter((c) => isSameAmount(c.reasons) && tiesToClient(c.reasons)),
    ...open.filter((c) => isSameAmount(c.reasons) && !tiesToClient(c.reasons)),
  ];
  const different = open.filter((c) => !isSameAmount(c.reasons));
  // No open invoice of the amount while some already marked paid have it: those come first, shown,
  // under a line that counts them, the ones the transfer ties to the client at their head.
  const paidOfAmount = [
    ...recorded.filter(
      (c) => isSameAmount(c.reasons) && tiesToClient(c.reasons),
    ),
    ...recorded.filter(
      (c) => isSameAmount(c.reasons) && !tiesToClient(c.reasons),
    ),
  ];
  const paidFirst = same.length === 0 && paidOfAmount.length > 0;
  // The paid invoices that line does not count keep their place behind their link.
  const paidRest = paidFirst
    ? recorded.filter((c) => !isSameAmount(c.reasons))
    : recorded;
  const room = Math.max(TOP_INVOICES - same.length, 0);
  const pickedDifferentAt =
    pick?.group === "open"
      ? different.findIndex((c) => c.invoice_id === pick.candidate.invoice_id)
      : -1;
  // A picked invoice never disappears behind a link.
  const allOpen = moreOpen || pickedDifferentAt >= room;
  const showPaid =
    paidOpen ||
    (pick?.group === "recorded" &&
      !(paidFirst && isSameAmount(pick.candidate.reasons)));
  const shownDifferent = allOpen ? different : different.slice(0, room);
  const hidden = different.length - shownDifferent.length;
  // Invoices of this amount and nothing on the transfer that points to their client. One alone
  // would read as the answer, so it carries the line too.
  const untold = same.length > 0 && !same.some((c) => tiesToClient(c.reasons));
  // A full list may have been cut by the server: "none fits" is said only of a list that was not.
  const full = open.length === LIST_LIMIT;
  // A cut list still holds every invoice of the amount when it has as many of the company's own
  // as the server counted before the cut, in this same answer.
  const sameWhole =
    !full ||
    same.filter((c) => !c.other_company).length === candidates.open_same_amount;
  // A list that arrived full may have been cut by the server, and the page says so.
  const openCut = open.length === LIST_LIMIT && hidden === 0;
  // The server says whether it cut the paid list (recorded_cut); an older backend does not,
  // and then a list that arrived full is taken as possibly cut.
  const paidWasCut =
    typeof candidates.recorded_cut === "boolean"
      ? candidates.recorded_cut
      : recorded.length === LIST_LIMIT;
  const paidCut = paidWasCut && showPaid;
  // The same doubt before a Link: nothing on the transfer ties a paid invoice of the amount to it.
  const paidUntold =
    paidFirst && !paidOfAmount.some((c) => tiesToClient(c.reasons));
  // A paid list the server cut (or, from an older backend, one that arrived full) may hold more
  // of the amount than it shows — unless the backend counted them: recorded_same_amount is the
  // count over the WHOLE ranking, before the cut, so the line says it exactly, never "At least".
  const paidSame = candidates.recorded_same_amount;
  const paidCounted = typeof paidSame === "number";
  const paidAtLeast = paidWasCut && !paidCounted;
  // What the line counts: the server's exact count when it came (never below the rows listed,
  // whatever an older or disagreeing backend sends), else the rows the list holds. A count
  // above the rows listed means more than twenty have the amount; the cut note says the rest.
  const paidCount =
    typeof paidSame === "number"
      ? Math.max(paidSame, paidOfAmount.length)
      : paidOfAmount.length;
  const searchOthers = (
    testId: string,
    label = "Search by name for the others.",
  ) =>
    onSearch ? (
      <button
        type="button"
        data-testid={testId}
        className={SEARCH_LINK}
        onClick={() => {
          if (live()) onSearch();
        }}
      >
        {label}
      </button>
    ) : (
      label
    );
  const shared = {
    item,
    situation,
    pick,
    locked,
    onPick,
    box: "",
    hideCount: true,
    answer,
  };
  // One cut note, right after the last paid list shown: under the first list of a paid-first
  // panel unless the rest block is open below it (the note then ends that block), and inside
  // the paid block otherwise. Same element and test id wherever it stands, never twice.
  // The words depend on the server's count over the whole ranking: with it the note says
  // whether every invoice of the amount is listed, without it (older backend) it stays plain.
  const paidMissing = paidCounted ? paidSame - paidOfAmount.length : 0;
  // Rows of the amount listed decide the wording: with none listed, "more" and "every one"
  // would say something about rows that are not there.
  const paidListed = paidOfAmount.length;
  const paidNoteWords = !paidCounted
    ? "Only the 20 likeliest are listed."
    : paidListed === 0
      ? paidSame <= 0
        ? "Only the 20 likeliest are listed; no invoice already marked paid has this amount."
        : paidSame === 1
          ? "Only the 20 likeliest are listed; one with this amount is not."
          : `Only the 20 likeliest are listed; ${paidSame} with this amount are not.`
      : paidMissing <= 0
        ? "Only the 20 likeliest are listed; every one with this amount is among them."
        : paidMissing === 1
          ? "Only the 20 likeliest are listed; one more with this amount is not."
          : `Only the 20 likeliest are listed; ${paidMissing} more with this amount are not.`;
  // Closing the different-amount block of a paid-first panel, "among them" would point at that
  // heading's rows, which hold another amount: say where the rows of the amount stand instead.
  const paidRestNoteWords =
    paidFirst && paidCounted && paidMissing <= 0
      ? paidListed === 1
        ? "Only the 20 likeliest are listed; the one with this amount is listed above."
        : paidListed === 2
          ? "Only the 20 likeliest are listed; both with this amount are listed above."
          : `Only the 20 likeliest are listed; all ${paidListed} with this amount are listed above.`
      : paidNoteWords;
  const paidNoteOf = (words: string) => (
    <p data-testid="cc-cut-paid" className={CUT_NOTE}>
      {words}
    </p>
  );
  const paidNote = paidNoteOf(paidNoteWords);
  const restShown = paidRest.length > 0 && showPaid;
  // The line naming them stands first, unless open invoices are counted whose rows did not come.
  const paidOnTop =
    paidFirst && (open.length > 0 || item.open_candidates === 0);
  const paidTop = paidFirst && (
    <>
      <CandidateGroup
        title="Already marked paid"
        note={
          paidUntold && (
            <p data-testid="cc-paid-untold" className={CUT_NOTE}>
              {paidOfAmount.length === 1
                ? "Nothing on the transfer points to this client."
                : "Nothing on the transfer points to one of these clients."}{" "}
              Check the client before you link.
            </p>
          )
        }
        rows={paidOfAmount}
        count={paidOfAmount.length}
        whole={!paidWasCut}
        group="recorded"
        sameAmount={paidOnTop ? item.amount_idr : undefined} // else no line above says it
        {...shared}
      />
      {paidWasCut && !restShown && paidNote}
    </>
  );
  const paidBlock =
    (paidRest.length > 0 || (!paidFirst && item.recorded_candidates > 0)) &&
    (showPaid || recorded.length === 0 ? (
      <>
        <CandidateGroup
          title={
            paidFirst
              ? "Already marked paid, different amount"
              : "Already marked paid"
          }
          rows={paidRest}
          count={paidFirst ? paidRest.length : item.recorded_candidates}
          whole={!paidWasCut}
          group="recorded"
          {...shared}
        />
        {paidCut && paidNoteOf(paidRestNoteWords)}
      </>
    ) : (
      <MoreLink
        testId="cc-show-paid"
        label={
          paidFirst
            ? `Show other invoices already marked paid (${paidRest.length})`
            : `Show invoices already marked paid (${recorded.length})`
        }
        onClick={() => {
          if (live()) setPaidOpen(true);
        }}
      />
    ));
  // The light counted the company's open invoices of the amount over the WHOLE pool (exact, net
  // or in the FX band, no date window, no cut). So 0 settles it even when the list arrived full:
  // no open invoice of the company has the amount and a search cannot find one. A positive count
  // whose same-amount rows are not among the 20 keeps the doubt and the way to search.
  const fullDoubt = full && item.open_candidates !== 0;
  return (
    <>
      {paidOnTop ? (
        <>
          <p data-testid="cc-no-same-amount" className="mt-3.5 text-sm">
            {fullDoubt ? (
              <>
                {receiver
                  ? `None of the 20 likeliest open invoices of ${receiver} has this amount.`
                  : "None of the 20 likeliest open invoices has this amount."}{" "}
                {searchOthers("cc-no-same-search")}
              </>
            ) : receiver ? (
              `No open invoice of ${receiver} has this amount.`
            ) : (
              "No open invoice has this amount."
            )}{" "}
            {paidCount === 1
              ? `${paidAtLeast ? "At least one" : "One"} invoice already marked paid has it:`
              : `${paidAtLeast ? "At least " : ""}${paidCount} invoices already marked paid have it:`}
          </p>
          {paidTop}
        </>
      ) : open.length === 0 ? (
        // A positive count whose rows did not come keeps its heading, never "nothing fits".
        <CandidateGroup
          title="Open invoices"
          rows={open}
          count={item.open_candidates}
          group="open"
          {...shared}
        />
      ) : same.length > 0 ? (
        <CandidateGroup
          title={`Same amount (${same.length})`}
          note={
            untold && (
              <p data-testid="cc-same-untold" className={CUT_NOTE}>
                {same.length === 1
                  ? "Nothing on the transfer points to this client."
                  : "Nothing on the transfer points to one of these clients."}{" "}
                Check the client before you confirm.
              </p>
            )
          }
          rows={same}
          count={same.length}
          whole={sameWhole}
          group="open"
          sameAmount={item.amount_idr}
          {...shared}
        />
      ) : fullDoubt ? (
        <p data-testid="cc-no-same-amount" className="mt-3.5 text-sm">
          {receiver
            ? `None of the 20 likeliest open invoices of ${receiver} has this amount.`
            : "None of the 20 likeliest invoices has this amount."}{" "}
          {searchOthers("cc-no-same-search")}
        </p>
      ) : (
        <p data-testid="cc-no-same-amount" className="mt-3.5 text-sm">
          {receiver ? (
            <>
              No open invoice of {receiver} fits this amount.{" "}
              {searchOthers("cc-no-same-search", SEARCH_EVERY_COMPANY)}
            </>
          ) : (
            "No open invoice fits this amount."
          )}
        </p>
      )}
      {shownDifferent.length > 0 && (
        <CandidateGroup
          title={`Different amount (${different.length})`}
          rows={shownDifferent}
          count={different.length}
          whole={!full}
          group="open"
          {...shared}
        />
      )}
      {openCut && (
        <p data-testid="cc-cut-open" className={CUT_NOTE}>
          Only the 20 likeliest invoices are listed.{" "}
          {searchOthers("cc-cut-search")}
        </p>
      )}
      {hidden > 0 && (
        <MoreLink
          testId="cc-more-open"
          label={
            shownDifferent.length > 0
              ? `Show ${hidden} more invoice${hidden === 1 ? "" : "s"}`
              : `Show ${hidden} invoice${hidden === 1 ? "" : "s"} with a different amount`
          }
          onClick={() => {
            if (live()) setMoreOpen(true);
          }}
        />
      )}
      {!paidOnTop && paidTop}
      {paidBlock}
    </>
  );
}

type Props = {
  situation: Situation;
  item: ReconciliationInboxItem;
  company?: AccountingCompany | null;
  rowsCount: number;
  candidates: MatchCandidatesResponse | null;
  loading: boolean;
  failed: boolean;
  pair: boolean;
  nothing: boolean;
  pick: CandidatePick | null;
  setAsideLabel?: string | null;
  locked: boolean;
  isFree?: () => boolean;
  rowError: string | null;
  /** The page's refresh epoch: part of the state the panel's answer belongs to. */
  epoch?: number;
  /** A confirmation refused because the invoice changed since the candidates were read:
      the notice to keep, and the invoice the refused confirmation was for. */
  onInvoiceChanged?: (message: string, invoiceId: number) => void;
  onRetry: () => void;
  onChooseAnother: () => void;
  onPick: (pick: CandidatePick | null) => void;
  onConfirmed: () => void;
  onUndo?: () => unknown;
  exclusive: (write: () => Promise<unknown>) => Promise<unknown>;
  /** The link of the picked paid invoice, with the answer to the 'payment received' question
      when the panel asked it. */
  onLink: (sendEmails?: boolean) => void;
  onSkip: () => void;
  onClassify: (reason: string, setAside: boolean) => void;
};

export function OpenedTransfer({
  situation,
  item,
  company,
  rowsCount,
  candidates,
  loading,
  failed,
  pair,
  nothing: noProposals,
  pick,
  setAsideLabel = null,
  locked,
  isFree = () => !locked,
  rowError,
  epoch = 0,
  onInvoiceChanged,
  onRetry,
  onChooseAnother,
  onPick,
  onConfirmed,
  onUndo,
  exclusive,
  onLink,
  onSkip,
  onClassify,
}: Props) {
  const activePick = pick?.txnId === item.txn_id ? pick : null;
  const [query, setQuery] = useState("");
  const [answer, setAnswer] = useState<InvoiceSearchResponse | string | null>(
    null,
  );
  const [showBank, setShowBank] = useState(false);
  const [manualQuestion, setManualQuestion] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  // The cut line's link: on a phone the search field sits thousands of pixels above a long list.
  function focusSearch() {
    const field = searchRef.current;
    if (!field) return;
    field.scrollIntoView?.({ block: "center" });
    field.focus({ preventScroll: true });
  }
  const [draft, setDraft] = useState(emptyClassification);
  // Event handlers must see a tile change, edit or cancellation immediately, even in the same tick.
  const draftRef = useRef(draft);
  function changeDraft(value: Classification) {
    draftRef.current = value;
    setDraft(value);
  }
  const [difference, setDifference] = useState<DifferenceAnswer | null>(null);
  const stateKey = answerKey(item, epoch);
  const [answeredKey, setAnsweredKey] = useState(stateKey);
  const [approvedQuestion, setApprovedQuestion] = useState<string | null>(null);
  const [answeredEmailQuestion, setAnsweredEmailQuestion] = useState<
    string | null
  >(null);
  const [sendPaymentEmails, setSendPaymentEmails] = useState(false);
  if (answeredKey !== stateKey) {
    setAnsweredKey(stateKey);
    setQuery("");
    setAnswer(null);
    setShowBank(false);
    setManualQuestion(false);
    changeDraft(emptyClassification);
    setDifference(null);
    setApprovedQuestion(null);
  }
  // A handler rendered in an earlier visit of the transfer does nothing in this one: every
  // onClick and onChange of the panel, its children's included, asks this first.
  const live = useVisit(stateKey);
  const pickNow = (next: CandidatePick | null) => {
    if (live()) onPick(next);
  };
  const term = query.trim();
  const searching = term.length >= 2;
  const nothing = noProposals && !term;
  useEffect(() => {
    if (!searching) return;
    let current = true;
    const timer = setTimeout(async () => {
      try {
        const response = await accountingApi.searchInvoices(item.txn_id, term);
        if (current) setAnswer(response);
      } catch (err) {
        if (current) setAnswer(accountingMessage(err));
      }
    }, 250);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [item.txn_id, searching, term]);

  const ready = !failed && !loading && candidates?.txn_id === item.txn_id;
  const formOpen = ready && (nothing || manualQuestion);
  const sure = ready && pair && activePick && !term;
  const review =
    ready && activePick?.group === "open"
      ? paymentReview(item, activePick.candidate, difference)
      : null;
  const companyQuestion = review?.candidate.other_company
    ? review.question
    : null;
  if (approvedQuestion !== null && approvedQuestion !== companyQuestion)
    setApprovedQuestion(null);
  const approved =
    companyQuestion !== null &&
    !!company?.company_name &&
    !!review?.candidate.issuer_company_name &&
    approvedQuestion === companyQuestion;
  const companyPending = companyQuestion !== null && !approved;
  // Every confirmation paid in full asks whether the 'payment received' emails go out, right above
  // the button. Each answer starts as the page did before it asked: a recent payment sends them,
  // an old one (more than 7 days) sends none.
  const asksPaymentEmails =
    review !== null && !review.pending && review.newStatus === "paid";
  const verdict =
    activePick?.group === "recorded" ? linkVerdict(activePick.candidate) : null;
  // A link asks the same, with the same start, when it would start a case waiting for this payment
  // and nobody was told of the payment yet (the backend's link_asks_emails): Yes starts the case
  // with the emails, No leaves it waiting (owner 2026-12-06).
  const linkAsks =
    activePick?.group === "recorded" &&
    verdict?.kind !== "refused" &&
    activePick.candidate.link_asks_emails === true;
  const oldPayment = isOldPayment(item.txn_date);
  // The age is part of the question: a transfer that turns old while open (its eighth day starts)
  // is asked again, with the old payment's start.
  const emailsOf = asksPaymentEmails
    ? `open|${review.candidate.invoice_id}`
    : linkAsks
      ? `recorded|${activePick.candidate.invoice_id}`
      : null;
  const emailQuestionKey =
    emailsOf !== null && !formOpen
      ? `${stateKey}|${emailsOf}|${oldPayment ? "old" : "recent"}`
      : null;
  if (answeredEmailQuestion !== emailQuestionKey) {
    setAnsweredEmailQuestion(emailQuestionKey);
    setSendPaymentEmails(!oldPayment);
  }
  const historical = asksPaymentEmails && !sendPaymentEmails;
  const payment = useConfirmPayment(
    approved && !formOpen ? companyQuestion : null,
  );
  const fx = review
    ? fxDifference(review.txn.amount_idr, review.candidate)
    : verdict?.kind === "fx"
      ? verdict.delta
      : null;
  const reason = classificationReason(draft, setAsideLabel);
  const setAside = draft.tile === "agent" && !!setAsideLabel;
  const payer =
    typeof item.payer_name === "string" ? item.payer_name.trim() : "";
  const memo = item.description?.trim() ? item.description : "";
  const unassigned = item.company_key === null || item.company_key === "other";
  // Only a company of the registry has invoices on the lists: an account it does not hold (no key,
  // "other", or "account:<digits>") gets none, and the search finds none for it either.
  const owned =
    item.company_key !== null &&
    item.company_key !== "other" &&
    !item.company_key.startsWith("account:");
  // The lists hold that company's invoices alone, so their lines speak of it even before the
  // company list gives its name (still loading, or failed), and keep the search of every company.
  const receiver = owned
    ? company?.company_name || RECEIVING_COMPANY
    : undefined;
  const metadata = [
    ccDayDate(item.txn_date),
    company?.bank_name,
    unassigned ? "Unassigned bank account" : company?.company_name,
  ]
    .filter(Boolean)
    .join(" · ");
  // The button says whose invoice it marks paid: the client of the picked invoice.
  const client = review?.candidate.client_name?.trim() ?? "";
  const primary = formOpen
    ? setAside
      ? `Set aside for ${setAsideLabel}`
      : "Save"
    : activePick?.group === "recorded"
      ? "Link payment"
      : review?.pending || companyPending
        ? "Choose one above"
        : client
          ? `Confirm payment for ${client}`
          : "Confirm payment";
  const longLabel = setAside || primary.startsWith("Confirm payment for ");
  const disabled =
    locked ||
    !ready ||
    (formOpen
      ? !reason || Array.from(reason).length > 200
      : !activePick ||
        review?.pending ||
        companyPending ||
        verdict?.kind === "refused");
  const results = typeof answer === "object" ? answer?.results : undefined;
  const ownInvoices =
    results?.filter((invoice) => !invoice.other_company) ?? [];
  const otherInvoices =
    results?.filter((invoice) => invoice.other_company) ?? [];
  const searchBox =
    ownInvoices.length && otherInvoices.length ? PICK_BOX_PAIR : PICK_BOX;
  const foot = (
    <footer
      data-testid="cc-foot"
      className="space-y-2 border-t border-[var(--cc-hair)] pt-4"
    >
      {rowError && (
        <p role="alert" className="text-sm text-[var(--state-danger)]">
          {rowError}
        </p>
      )}
      {!formOpen && review && payment.failure?.question === review.question && (
        <p role="alert" className="text-sm text-[var(--state-danger)]">
          {payment.failure.message}
        </p>
      )}
      <div className="flex flex-col items-stretch gap-2 md:flex-row md:flex-wrap md:items-center md:justify-end">
        <button
          type="button"
          className={`${CC_TEXT} max-md:-ml-2 max-md:self-start`}
          disabled={locked || rowsCount <= 1}
          onClick={() => {
            if (live()) onSkip();
          }}
        >
          Not sure, skip
        </button>
        {!formOpen && (
          <button
            type="button"
            className={`${CC_TEXT} max-md:-ml-2 max-md:self-start`}
            disabled={locked || !ready}
            onClick={() => {
              if (!isFree() || !live()) return;
              dismissUndoToasts();
              setManualQuestion(true);
            }}
          >
            Not a client payment
          </button>
        )}
        <button
          type="button"
          className={
            longLabel
              ? `${CC_PRIMARY} !h-auto min-h-11 max-w-full !whitespace-normal py-2`
              : CC_PRIMARY
          }
          disabled={disabled}
          onClick={(event) => {
            if (event.detail > 1) return;
            submit();
          }}
        >
          {primary}
        </button>
      </div>
      <p
        data-testid="cc-note"
        className="text-sm text-[var(--cc-tx-2)] md:text-right"
      >
        {formOpen ? (
          setAside && setAsideLabel ? (
            setAsideNote(setAsideLabel)
          ) : (
            IGNORE_NOTE
          )
        ) : activePick?.group === "recorded" ? (
          linkAsks ? (
            sendPaymentEmails ? (
              LINK_STARTS_NOTE
            ) : (
              LINK_WAITS_NOTE
            )
          ) : (
            LINK_NOTE
          )
        ) : (
          <>
            <PaymentNote
              review={review}
              historical={historical}
              showEmailNote={!asksPaymentEmails}
              caseWaits={activePick?.candidate.case_waits !== false}
            />
            {approved && " It is marked as paid on another company's account."}
          </>
        )}
      </p>
      {ready && !formOpen && activePick && (
        <InvoiceEvidence
          key={`${stateKey}:${activePick.candidate.invoice_id}:${activePick.candidate.practice_id}`}
          invoiceId={activePick.candidate.invoice_id}
          practiceId={activePick.candidate.practice_id}
          live={live}
        />
      )}
    </footer>
  );
  // What the pick asks before Confirm sits right under the picked invoice, where her eyes already
  // are; only a pick that no list shows keeps it below the lists.
  const asksEmails = !formOpen && review !== null && asksPaymentEmails;
  const asksLinkEmails = !formOpen && linkAsks;
  const asks =
    !formOpen &&
    ((review !== null &&
      (hasDifferenceLines(review) || companyQuestion !== null)) ||
      verdict?.kind === "refused" ||
      fx !== null ||
      asksEmails ||
      asksLinkEmails);
  const pickId = activePick?.candidate.invoice_id;
  const listed = (rows?: MatchCandidate[]) =>
    !!rows?.some((row) => row.invoice_id === pickId);
  const pickListed = listed(
    activePick?.group === "recorded"
      ? candidates?.recorded_candidates
      : candidates?.candidates,
  );
  // A pick in the lists takes its questions and the foot, Confirm with it, right under its row. A
  // search result keeps them under the results, whose box scrolls; a sure card, under the card.
  const inRow = ready && !formOpen && !sure && !searching && pickListed;
  const place = inRow ? "row" : asks && ready && sure ? "card" : "end";
  const answerBlock = (asks || place === "row") && (
    <div
      data-testid="cc-answer"
      className={
        place === "row"
          ? `space-y-3 border-b border-[var(--cc-hair)] px-4 pb-4 last:border-b-0 md:pl-[46px] ${SELECTED}`
          : "space-y-3"
      }
    >
      {review && (
        <PaymentDifference
          review={review}
          locked={locked}
          onAnswer={(answer) => {
            if (live()) setDifference(answer);
          }}
        />
      )}
      {companyQuestion && review && (
        <OtherCompanyQuestion
          issuer={review.candidate.issuer_company_name}
          receiver={company?.company_name}
          approved={approved}
          locked={locked}
          onChange={(checked) => {
            if (live()) setApprovedQuestion(checked ? companyQuestion : null);
          }}
        />
      )}
      {verdict?.kind === "refused" && (
        <p
          data-testid="cc-link-refused"
          className="text-sm text-[var(--state-danger)]"
        >
          {refusalSentence(verdict.attached, verdict.excess)}
        </p>
      )}
      {fx !== null && (
        <p data-testid="cc-fx-line" className="text-sm text-[var(--cc-tx-2)]">
          A small difference of {signedRp(fx)} is accepted (within 2%, at most{" "}
          {rp(100_000)}). The invoice counts as paid.
        </p>
      )}
      {(asksEmails || asksLinkEmails) && (
        <PaymentEmailQuestion
          movementDate={oldPayment ? item.txn_date : null}
          txnId={item.txn_id}
          sendEmails={sendPaymentEmails}
          locked={locked}
          onChange={(send) => {
            if (live()) setSendPaymentEmails(send);
          }}
        />
      )}
      {place === "row" && foot}
    </div>
  );
  const groupProps = {
    item,
    situation,
    pick: activePick,
    onPick: pickNow,
    locked,
    answer: place === "row" ? answerBlock : undefined,
  };

  function submit() {
    if (disabled || !live()) return;
    if (formOpen) {
      const current = classificationReason(draftRef.current, setAsideLabel);
      if (current && Array.from(current).length <= 200)
        onClassify(current, draftRef.current.tile === "agent");
    } else if (activePick?.group === "recorded") {
      if (linkAsks) onLink(sendPaymentEmails);
      else onLink();
    } else if (review)
      void payment.confirm(
        review,
        historical,
        exclusive,
        onConfirmed,
        onUndo,
        onInvoiceChanged,
      );
  }

  const card = (
    <section
      id="cc-opened"
      data-testid="cc-opened"
      aria-label="Opened transfer"
      className={`${SITUATION_CLASS[situation]} min-w-0 scroll-mt-16 space-y-5 rounded-[14px] border border-[var(--cc-edge)] bg-[var(--cc-card)] p-4 text-[var(--cc-tx)] [overflow-wrap:anywhere] md:p-7`}
    >
      <header className="space-y-1 border-b border-[var(--cc-hair)] pb-4">
        <h2 className="text-xs font-semibold text-[var(--cc-tx-2)]">
          Money received
        </h2>
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <h3
            className="min-w-0 text-xl font-semibold"
            data-testid={!payer && memo ? "cc-bank-memo" : undefined}
          >
            {payer || memo || "(no memo)"}
          </h3>
          <span className="text-2xl font-semibold">
            <CcAmount value={item.amount_idr} />
          </span>
        </div>
        <StillToMatch item={item} />
        <p className="text-sm text-[var(--cc-tx-2)]">{metadata}</p>
        <TransferProofs txnId={item.txn_id} />
        {payer && memo && (
          <>
            <button
              type="button"
              className={`${CC_TEXT} -ml-2`}
              aria-expanded={showBank}
              onClick={() => {
                if (live()) setShowBank(!showBank);
              }}
            >
              {showBank ? "Hide bank line" : "Show bank line"}
            </button>
            {showBank && (
              <p data-testid="cc-bank-memo" className="text-sm">
                {memo}
              </p>
            )}
          </>
        )}
      </header>

      {(!manualQuestion || !ready) && (
        <div className="space-y-3">
          <h3 id="cc-pays-for" className="font-semibold">
            This pays for
          </h3>
          {!sure && (
            <input
              ref={searchRef}
              type="search"
              aria-label="Search a client, a company or an invoice number"
              placeholder="Client, company or invoice number"
              maxLength={80}
              value={query}
              disabled={locked || !ready}
              className="h-10 w-full min-w-0 rounded-[10px] border border-[var(--cc-line-control)] bg-[var(--cc-card)] px-3 text-sm"
              onChange={(event) => {
                if (!live()) return;
                const value = event.target.value;
                if (value.trim() !== term) {
                  setAnswer(null);
                  if (searching || value.trim().length >= 2) onPick(null);
                  changeDraft(emptyClassification);
                }
                setQuery(value);
              }}
            />
          )}
          {failed ? (
            <div>
              <p role="alert" className="text-sm text-[var(--state-danger)]">
                Could not load the invoices for this transfer.
              </p>
              <button
                type="button"
                className={`${CC_SECONDARY} mt-2`}
                disabled={locked}
                onClick={() => {
                  if (live()) onRetry();
                }}
              >
                Try again
              </button>
            </div>
          ) : !ready ? (
            <p role="status" className="flex items-center text-sm">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              Looking for invoices…
            </p>
          ) : sure ? (
            <>
              <SuggestedInvoice
                pick={activePick}
                transferDate={item.txn_date}
              />
              {place === "card" && answerBlock}
              <button
                type="button"
                className={`${CC_TEXT} -ml-2`}
                disabled={locked}
                onClick={() => {
                  if (live()) onChooseAnother();
                }}
              >
                Choose a different invoice
              </button>
            </>
          ) : nothing ? (
            <p data-testid="cc-nothing" className="text-sm">
              {receiver ? (
                <>
                  No open invoice of {receiver} fits this amount.{" "}
                  <button
                    type="button"
                    data-testid="cc-nothing-search"
                    className={SEARCH_LINK}
                    onClick={() => {
                      if (live()) focusSearch();
                    }}
                  >
                    {SEARCH_EVERY_COMPANY}
                  </button>
                </>
              ) : (
                "No open invoice fits this amount."
              )}
            </p>
          ) : searching ? (
            <div className="space-y-2">
              <h4 className="text-xs font-semibold">Search results</h4>
              {answer === null ? (
                <p role="status">Searching…</p>
              ) : typeof answer === "string" ? (
                <p role="alert" className="text-sm text-[var(--state-danger)]">
                  {answer}
                </p>
              ) : !answer.results.length ? (
                <p className="text-sm">
                  No open invoice matches. Check the spelling, or the invoice
                  may already be paid.
                </p>
              ) : (
                <>
                  <div role="radiogroup" aria-labelledby="cc-pays-for">
                    <CandidateGroup
                      rows={ownInvoices}
                      count={ownInvoices.length}
                      box={searchBox}
                      group="open"
                      {...groupProps}
                    />
                    <CandidateGroup
                      title="Invoices of another company"
                      rows={otherInvoices}
                      count={otherInvoices.length}
                      whole={answer.more === 0}
                      box={searchBox}
                      group="open"
                      {...groupProps}
                    />
                  </div>
                  {answer.more > 0 && (
                    <p className="text-sm">
                      {answer.more} more match. Type more letters.
                    </p>
                  )}
                </>
              )}
            </div>
          ) : noProposals && term.length === 1 ? (
            <p className="text-sm text-[var(--cc-tx-2)]">
              Type one more letter to search.
            </p>
          ) : (
            <div role="radiogroup" aria-labelledby="cc-pays-for">
              <TableGroups
                key={stateKey}
                candidates={candidates}
                live={live}
                receiver={receiver}
                onSearch={
                  sure
                    ? undefined
                    : () => {
                        if (live()) focusSearch();
                      }
                }
                {...groupProps}
              />
            </div>
          )}
        </div>
      )}
      {formOpen ? (
        <>
          <TransferClassification
            agent={setAsideLabel}
            draft={draft}
            onChange={(next) => {
              if (live()) changeDraft(next);
            }}
            locked={locked}
          />
          {!nothing && (
            <button
              type="button"
              className={`${CC_TEXT} -ml-2`}
              disabled={locked}
              onClick={() => {
                if (!isFree() || !live()) return;
                changeDraft(emptyClassification);
                setManualQuestion(false);
              }}
            >
              Back to the invoices
            </button>
          )}
        </>
      ) : (
        place === "end" && answerBlock
      )}
      {place !== "row" && foot}
    </section>
  );
  // On a phone the tap on a transfer scrolls the card's top to 16 px under the 48 px header
  // (scroll-mt-16). The room is at least a screen tall there, so that place can be reached even
  // while the page is short: the scroll starts before the tapped transfer's card replaces the
  // previous one, and that card is short while it loads. The card keeps the height of its
  // content and never scrolls inside itself.
  return (
    <div data-testid="cc-opened-room" className="min-w-0 max-md:min-h-lvh">
      {card}
    </div>
  );
}

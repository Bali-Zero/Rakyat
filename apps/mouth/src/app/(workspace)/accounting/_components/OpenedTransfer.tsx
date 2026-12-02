import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import {
  accountingApi,
  type InvoiceSearchResponse,
  type MatchCandidate,
  type MatchCandidatesResponse,
  type ReconciliationInboxItem,
} from "@/lib/api/workspace/accounting.api";
import { candidateIdentityParts, NO_INVOICE_NUMBER } from "./CandidateIdentity";
import { CcAmount } from "./CcAmount";
import { ccFull, ccInv, ccShort } from "./ccFormat";
import { fxDifference, linkVerdict, rp, signedRp } from "./fxDifference";
import {
  CcGlyph,
  CC_PRIMARY,
  CC_SECONDARY,
  CC_TEXT,
  type CcGlyphName,
} from "./CcGlyph";
import { SITUATION_CLASS, type Situation } from "./ReconciliationTabs";
import { accountingMessage, IGNORE_NOTE, LINK_NOTE, SET_ASIDE_NOTE } from "./accountingMessages";

// A control that carries the agent's label: the label can be long, so its text wraps at 390 px
// instead of pushing the row wider (CC_TEXT and CC_PRIMARY never wrap).
const CC_TEXT_WRAP =
  "inline-flex min-h-10 max-w-full min-w-0 items-center whitespace-normal [overflow-wrap:anywhere] px-2 text-left text-sm font-bold text-[var(--cc-tx)] underline decoration-1 underline-offset-4";
const CC_PRIMARY_WRAP =
  "inline-flex min-h-11 max-w-full min-w-0 items-center justify-center gap-2 whitespace-normal [overflow-wrap:anywhere] rounded-[10px] bg-[var(--cc-act)] px-[22px] py-2 text-center text-sm font-bold text-[var(--cc-act-on)] disabled:opacity-50";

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

const PICKED_ROW = "bg-[var(--cc-sel)]";

const BAND: Record<Situation, { title: string; glyph: CcGlyphName }> = {
  confirm: { title: "One invoice matches this transfer", glyph: "confirm" },
  link: { title: "This payment looks already recorded", glyph: "link" },
  choose: { title: "Which invoice is this payment for?", glyph: "choose" },
  nomatch: { title: "No invoice has this amount", glyph: "nomatch" },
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

function BankSide({ item }: { item: ReconciliationInboxItem }) {
  return (
    <div className="rounded-[12px] bg-[var(--cc-wash)] px-6 pb-6 pt-[22px]">
      <p className="text-xs font-semibold text-[var(--cc-tx-2)]">
        From the bank
      </p>
      <span className="mb-4 mt-2 block text-[26px] font-medium leading-[1.1]">
        <CcAmount value={item.amount_idr} />
      </span>
      <StillToMatch item={item} />
      <p className="text-sm font-bold">{item.description || "(no memo)"}</p>
      <p className="mt-0.5 text-sm text-[var(--cc-tx-2)]">
        Received {ccFull(item.txn_date)}
      </p>
    </div>
  );
}

function PairView({
  item,
  pick,
  situation,
}: {
  item: ReconciliationInboxItem;
  pick: CandidatePick;
  situation: Situation;
}) {
  const identity = candidateIdentityParts(pick.candidate);
  const secondary = [
    identity.service,
    identity.date ? `issued ${ccShort(identity.date)}` : null,
  ].filter((part): part is string => part !== null);
  return (
    <>
      <div className="grid grid-cols-1 items-stretch gap-3 md:grid-cols-[1fr_40px_1fr] md:gap-0">
        <BankSide item={item} />
        <span className="mx-auto flex h-[30px] w-[30px] items-center justify-center self-center rounded-full bg-[var(--cc-solid)] font-serif text-lg font-semibold leading-none text-[var(--cc-on)]">
          =
        </span>
        <div className="rounded-[12px] border border-[var(--cc-edge)] px-6 pb-6 pt-[22px]">
          <p className="text-xs font-semibold text-[var(--cc-tx-2)]">
            Our invoice
          </p>
          <span className="mb-4 mt-2 block text-[26px] font-medium leading-[1.1]">
            <CcAmount value={pick.candidate.invoice_amount_idr} />
          </span>
          <p className="text-sm font-bold">
            {identity.number ?? NO_INVOICE_NUMBER} ·{" "}
            {pick.candidate.client_name}
          </p>
          {secondary.length > 0 && (
            <p className="mt-0.5 text-sm text-[var(--cc-tx-2)]">
              {secondary.join(" · ")}
            </p>
          )}
          {situation === "link" && (
            <p className="mt-0.5 text-sm text-[var(--cc-tx-2)]">Already paid</p>
          )}
        </div>
      </div>
      <p className="mt-[22px] flex items-center gap-2.5 text-base">
        <CcGlyph
          name="tick"
          className="h-5 w-5 flex-none text-[var(--cc-ink)]"
        />
        {pick.candidate.reasons.join(" · ")}
      </p>
      {situation === "link" && (
        <p className="mt-2 text-sm text-[var(--cc-tx-2)]">
          Link it instead of confirming it again.
        </p>
      )}
    </>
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
}: {
  title?: string;
  rows: MatchCandidate[];
  count: number;
  group: CandidatePick["group"];
  item: ReconciliationInboxItem;
  situation: Situation;
  pick: CandidatePick | null;
  onPick: (pick: CandidatePick) => void;
}) {
  const truncated = count > 20 && count > rows.length;
  if (rows.length === 0 && count === 0) return null;
  return (
    <div>
      {title && (
        <h3 className="mt-3.5 text-xs font-semibold text-[var(--cc-tx-2)]">
          {title}
        </h3>
      )}
      {rows.length > 0 && (
        <div className="mt-3 overflow-hidden rounded-[12px] border border-[var(--cc-edge)]">
          {rows.map((candidate) => {
            const identity = candidateIdentityParts(candidate);
            const picked =
              pick?.group === group &&
              pick.candidate.invoice_id === candidate.invoice_id;
            const suggested =
              item.suggestion?.invoice_id === candidate.invoice_id &&
              ((situation === "confirm" && group === "open") ||
                (situation === "link" && group === "recorded"));
            return (
              <label
                key={`${group}-${candidate.invoice_id}`}
                data-testid={`cc-cand-${candidate.invoice_id}`}
                className={`grid min-h-10 grid-cols-[18px_150px_minmax(50px,auto)_minmax(0,1fr)_minmax(0,1.2fr)_auto] items-center gap-x-3.5 border-b max-md:grid-cols-[18px_minmax(0,1fr)_auto] max-md:gap-x-2 max-md:gap-y-0.5 max-md:px-3 max-md:py-2 border-[var(--cc-hair)] px-[18px] py-1 text-sm last:border-b-0 ${picked ? PICKED_ROW : ""}`}
              >
                <input
                  type="radio"
                  name={`cc-pick-${item.txn_id}`}
                  checked={picked}
                  onChange={() =>
                    onPick({ txnId: item.txn_id, group, candidate })
                  }
                  className="h-[18px] w-[18px] appearance-none rounded-full border-[1.5px] border-[var(--cc-line-control)] bg-[var(--cc-card)] checked:border-[5.5px] checked:border-[var(--cc-ink)] max-md:col-start-1 max-md:row-span-2 max-md:row-start-1 max-md:self-start"
                />
                <span className="font-serif font-semibold max-md:col-start-2 max-md:row-start-1 max-md:min-w-0 max-md:[overflow-wrap:anywhere]">
                  {identity.number ?? NO_INVOICE_NUMBER}
                </span>
                <span className="text-[var(--cc-tx-2)] max-md:col-start-3 max-md:row-start-1 max-md:text-right">
                  {identity.date ? ccInv(identity.date, item.txn_date) : ""}
                </span>
                <span className="truncate max-md:hidden">
                  {identity.service ?? ""}
                </span>
                <span className="truncate font-semibold max-md:col-start-2 max-md:row-start-2 max-md:min-w-0">
                  {candidate.client_name}
                  {suggested && (
                    <span className="ml-2 rounded bg-[var(--cc-pill)] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[var(--cc-ink)]">
                      Suggested
                    </span>
                  )}
                  {candidate.bill_to_company &&
                    candidate.bill_to_company !== candidate.client_name && (
                      <span className="block truncate text-xs font-normal text-[var(--cc-tx-2)]">
                        {candidate.bill_to_company}
                      </span>
                    )}
                </span>
                <span className="text-right font-medium max-md:col-start-3 max-md:row-start-2">
                  <CcAmount value={candidate.invoice_amount_idr} />
                </span>
                {candidate.reasons.length > 0 && (
                  <span
                    data-testid={`cc-reasons-${candidate.invoice_id}`}
                    className="col-span-5 col-start-2 text-xs leading-4 text-[var(--cc-tx-2)] [overflow-wrap:anywhere] max-md:col-span-2 max-md:row-start-3"
                  >
                    {candidate.reasons.join(" · ")}
                  </span>
                )}
              </label>
            );
          })}
        </div>
      )}
      {truncated && (
        <p className="mt-1 text-xs text-[var(--cc-tx-2)]">
          {count} invoices have this amount; the {rows.length} closest are
          shown.
        </p>
      )}
    </div>
  );
}

function TableGroups({
  item,
  situation,
  candidates,
  pick,
  onPick,
}: {
  item: ReconciliationInboxItem;
  situation: Situation;
  candidates: MatchCandidatesResponse;
  pick: CandidatePick | null;
  onPick: (pick: CandidatePick) => void;
}) {
  const empty =
    candidates.candidates.length === 0 &&
    candidates.recorded_candidates.length === 0 &&
    item.open_candidates <= 0 &&
    item.recorded_candidates <= 0;
  return (
    <>
      {empty && (
        <p className="py-2 text-center text-sm text-[var(--cc-tx-2)]">
          No plausible invoice match. Leave unmatched or handle manually.
        </p>
      )}
      <CandidateGroup
        title="Open invoices"
        rows={candidates.candidates}
        count={item.open_candidates}
        group="open"
        item={item}
        situation={situation}
        pick={pick}
        onPick={onPick}
      />
      <CandidateGroup
        title="Already paid"
        rows={candidates.recorded_candidates}
        count={item.recorded_candidates}
        group="recorded"
        item={item}
        situation={situation}
        pick={pick}
        onPick={onPick}
      />
    </>
  );
}

export function OpenedTransfer({
  situation,
  item,
  rowsCount,
  candidates,
  loading,
  failed,
  pair,
  nothing: noProposals,
  pick,
  ignoreForm,
  setAsideLabel = null,
  reasonOk,
  locked,
  rowError,
  onRetry,
  onChooseAnother,
  onPick,
  onConfirm,
  onLink,
  onSkip,
  onIgnore,
  onSetAside,
  onIgnoreReason,
  onSendIgnore,
  onCancelIgnore,
}: {
  situation: Situation;
  item: ReconciliationInboxItem;
  rowsCount: number;
  candidates: MatchCandidatesResponse | null;
  loading: boolean;
  failed: boolean;
  pair: boolean;
  nothing: boolean;
  pick: CandidatePick | null;
  ignoreForm: {
    txnId: number;
    reason: string;
    kind?: "ignore" | "set_aside";
  } | null;
  /** The label of the set-aside place; null hides every "Set aside" control. */
  setAsideLabel?: string | null;
  reasonOk: boolean;
  locked: boolean;
  rowError: string | null;
  onRetry: () => void;
  onChooseAnother: () => void;
  onPick: (pick: CandidatePick | null) => void;
  onConfirm: () => void;
  onLink: () => void;
  onSkip: () => void;
  onIgnore: () => void;
  onSetAside?: () => void;
  onIgnoreReason: (value: string) => void;
  onSendIgnore: () => void;
  onCancelIgnore: () => void;
}) {
  const [query, setQuery] = useState("");
  const [answer, setAnswer] = useState<InvoiceSearchResponse | string | null>(null);
  // Another transfer starts with an empty search. Reset while rendering, not by remounting:
  // the keyboard focus stays on the button that moved to the next transfer.
  const [searchedTxn, setSearchedTxn] = useState(item.txn_id);
  if (searchedTxn !== item.txn_id) {
    setSearchedTxn(item.txn_id);
    setQuery("");
    setAnswer(null);
  }
  const term = query.trim();
  const searching = term.length >= 2;
  const nothing = noProposals && !searching;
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

  const formOpen = ignoreForm?.txnId === item.txn_id;
  const setAside = formOpen && ignoreForm.kind === "set_aside";
  // Offered inside Ignore's form, never in the foot: on md+ the opened card is a fixed 550 px and
  // its foot never wraps, so one more control there pushed Confirm, Link and Ignore out of view.
  const setAsideButton = setAsideLabel !== null && (
    <button
      type="button"
      className={CC_TEXT_WRAP}
      disabled={locked}
      onClick={onSetAside}
    >
      Set aside for {setAsideLabel} instead
    </button>
  );
  const table = !pair && !nothing && candidates !== null;
  const note =
    pick?.group === "recorded"
      ? LINK_NOTE
      : nothing
        ? IGNORE_NOTE
        : "Confirming records this payment on the practice, the invoice and the cashout. You can undo it today from Done today. Paid in full, a case waiting for payment moves to On Process.";
  const primaryLabel =
    pick?.group === "recorded" ? "Link payment" : "Confirm payment";
  // The Ignore button sits in the foot of the pair and the table: say what it is for next to it
  // (the no-match note already says it).
  const ignoreHint = !nothing && (pair || table);
  const noteGlyph = pick?.group === "recorded" || nothing ? "undo" : "lock";
  // A recorded candidate is judged by what the backend says linking would do (money already
  // attached to the invoice counts); an open one by its balance.
  const verdict =
    pick?.group === "recorded" ? linkVerdict(pick.candidate) : null;
  const fx =
    pick === null
      ? null
      : pick.group === "recorded"
        ? verdict?.kind === "fx"
          ? verdict.delta
          : null
        : fxDifference(
            item.amount_idr - (item.applied_idr ?? 0),
            pick.candidate,
          );
  const linkRefused = verdict?.kind === "refused";
  return (
    <section
      data-testid="cc-opened"
      aria-label="Opened transfer"
      className={`${SITUATION_CLASS[situation]} flex min-h-0 flex-col overflow-hidden rounded-[14px] border border-[var(--cc-edge)] bg-[var(--cc-card)] text-[var(--cc-tx)]`}
    >
      <div
        data-testid="cc-band"
        className="flex h-16 flex-none items-center gap-3.5 bg-[var(--cc-solid)] px-7 text-[var(--cc-on)]"
      >
        <CcGlyph
          name={BAND[situation].glyph}
          className="h-[26px] w-[26px] flex-none"
        />
        <h2 className="text-xl font-semibold">{BAND[situation].title}</h2>
      </div>
      <div
        className={
          table
            ? "flex min-h-0 flex-1 flex-col px-7 py-5 max-md:px-4"
            : "flex min-h-0 flex-1 flex-col px-7 pb-6 pt-[26px] max-md:px-4"
        }
      >
        {table && (
          <div
            data-testid="cc-bank-box"
            className="grid flex-none grid-cols-[1fr_auto] items-center gap-5 rounded-[12px] bg-[var(--cc-wash)] px-[22px] py-3 max-[480px]:grid-cols-1 max-[480px]:gap-2 max-[480px]:px-4"
          >
            <div className="min-w-0">
              <p className="text-xs font-semibold text-[var(--cc-tx-2)]">
                From the bank
              </p>
              <p data-testid="cc-bank-memo" className="text-sm font-bold [overflow-wrap:anywhere]">
                {item.description || "(no memo)"}
              </p>
              <p className="text-sm text-[var(--cc-tx-2)]">
                Received {ccFull(item.txn_date)}
              </p>
              <StillToMatch item={item} />
            </div>
            <span className="text-[26px] font-medium leading-none">
              <CcAmount value={item.amount_idr} />
            </span>
          </div>
        )}
        {!pair && !loading && !failed && candidates !== null && (
          <input
            type="search"
            aria-label="Search a client, a company or an invoice number"
            placeholder="Search a client, a company or an invoice number"
            maxLength={80}
            value={query}
            disabled={locked}
            onChange={(event) => {
              const value = event.target.value;
              if (value.trim() !== term) {
                setAnswer(null);
                if (searching || value.trim().length >= 2) onPick(null);
              }
              setQuery(value);
            }}
            className="mt-3 h-10 w-full flex-none rounded-[10px] border border-[var(--cc-line-control)] bg-[var(--cc-card)] px-3 text-sm"
          />
        )}
        <div
          data-testid="cc-scroll"
          className={`min-h-0 flex-1 overflow-y-auto${table ? " max-md:max-h-[50vh]" : ""}`}
        >
          {failed ? (
            <div>
              <p className="text-sm text-[var(--state-danger)]">
                Could not load the invoices for this transfer.
              </p>
              <button
                type="button"
                className={`${CC_SECONDARY} mt-3`}
                onClick={onRetry}
              >
                Try again
              </button>
            </div>
          ) : loading || candidates === null ? (
            <div className="flex items-center justify-center py-4 text-[var(--cc-tx-2)]">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Ranking
              candidates…
            </div>
          ) : pair && pick ? (
            <PairView item={item} pick={pick} situation={situation} />
          ) : searching ? (
            <>
              <h3 className="mt-3.5 text-xs font-semibold text-[var(--cc-tx-2)]">
                Search results
              </h3>
              {answer === null ? (
                <p role="status" className="mt-3 text-sm text-[var(--cc-tx-2)]">
                  Searching…
                </p>
              ) : typeof answer === "string" ? (
                <p
                  role="alert"
                  className="mt-3 text-sm text-[var(--state-danger)]"
                >
                  {answer}
                </p>
              ) : answer.results.length === 0 ? (
                <p className="mt-3 text-sm text-[var(--cc-tx-2)]">
                  No open invoice of this company matches. Check the spelling,
                  or the invoice may already be paid.
                </p>
              ) : (
                <>
                  <CandidateGroup
                    rows={answer.results}
                    count={answer.results.length}
                    group="open"
                    item={item}
                    situation={situation}
                    pick={pick}
                    onPick={onPick}
                  />
                  {answer.more > 0 && (
                    <p className="mt-3 text-sm text-[var(--cc-tx-2)]">
                      {answer.more} more match. Type more letters.
                    </p>
                  )}
                </>
              )}
            </>
          ) : nothing ? (
            <div className="grid grid-cols-1 items-stretch gap-3 md:grid-cols-[1fr_40px_1fr] md:gap-0">
              <BankSide item={item} />
              <span className="mx-auto flex h-[30px] w-[30px] items-center justify-center self-center rounded-full bg-[var(--cc-solid)] font-serif text-lg font-semibold leading-none text-[var(--cc-on)]">
                ≠
              </span>
              <div className="rounded-[12px] border-[1.5px] border-dashed border-[var(--cc-line-control)] px-6 pb-6 pt-[22px]">
                <p className="text-xs font-semibold text-[var(--cc-tx-2)]">
                  Our side
                </p>
                <p className="mb-3.5 mt-2.5 text-xl font-bold leading-[1.2]">
                  Nothing found
                </p>
                <p className="text-sm">
                  No open or paid invoice of{" "}
                  <CcAmount value={item.amount_idr} />.
                </p>
                <p className="mt-0.5 text-sm text-[var(--cc-tx-2)]">
                  If it is not a client payment, ignore it with a reason.
                </p>
              </div>
            </div>
          ) : (
            <TableGroups
              item={item}
              situation={situation}
              candidates={candidates}
              pick={pick}
              onPick={onPick}
            />
          )}
        </div>

        {formOpen && (
          <div
            data-testid="cc-ignore-form"
            className="mt-[22px] flex flex-wrap items-center gap-2.5"
          >
            <p className="basis-full text-base font-semibold [overflow-wrap:anywhere]">
              {setAside
                ? `Set aside for ${setAsideLabel}? Check the reason.`
                : "Not a client payment? Write the reason."}
            </p>
            <input
              type="text"
              aria-label={
                setAside ? "Reason for setting aside" : "Reason for ignoring"
              }
              placeholder={
                setAside
                  ? "Why is this set aside?"
                  : "Why is this not a client payment?"
              }
              value={ignoreForm.reason}
              disabled={locked}
              onChange={(event) => onIgnoreReason(event.target.value)}
              className="h-10 min-w-[240px] flex-1 rounded-[10px] border border-[var(--cc-line-control)] bg-[var(--cc-card)] px-3 text-sm text-[var(--cc-tx)]"
            />
            <button
              type="button"
              className={setAside ? CC_PRIMARY_WRAP : CC_PRIMARY}
              disabled={locked || !reasonOk}
              onClick={onSendIgnore}
            >
              {setAside ? `Set aside for ${setAsideLabel}` : "Ignore transfer"}
            </button>
            <button
              type="button"
              className={CC_TEXT}
              disabled={locked}
              onClick={onCancelIgnore}
            >
              Cancel
            </button>
            {!setAside && setAsideButton}
            <p className="basis-full text-sm text-[var(--cc-tx-2)]">
              {setAside ? SET_ASIDE_NOTE : IGNORE_NOTE}
            </p>
          </div>
        )}

        {verdict?.kind === "refused" && !formOpen && (
          <p
            data-testid="cc-link-refused"
            className="mt-3 flex-none text-sm text-[var(--state-danger)]"
          >
            {refusalSentence(verdict.attached, verdict.excess)}
          </p>
        )}

        {fx !== null && pick !== null && !formOpen && (
          <p
            data-testid="cc-fx-line"
            className="mt-3 flex-none text-sm text-[var(--cc-tx-2)]"
          >
            FX difference: {signedRp(fx)} — accepted (within 2%, max{" "}
            {rp(100_000)}). The invoice counts as paid.
          </p>
        )}

        {!formOpen && !loading && !failed && candidates !== null && (
          <div
            data-testid="cc-foot"
            className={
              table
                ? "mt-4 flex flex-none items-center gap-4 border-t border-[var(--cc-hair)] pt-4 max-md:flex-col max-md:items-stretch"
                : "mt-[26px] flex flex-none items-center gap-4 border-t border-[var(--cc-hair)] pt-[22px] max-md:flex-col max-md:items-stretch"
            }
          >
            <div className="min-w-0 flex-1 text-sm text-[var(--cc-tx-2)] [text-wrap:pretty]">
              <p data-testid="cc-note" className="flex items-start gap-2">
                <CcGlyph
                  name={noteGlyph}
                  className="mt-0.5 h-4 w-4 flex-none"
                />
                {note}
              </p>
              {ignoreHint && (
                <p data-testid="cc-ignore-note" className="mt-1 pl-6">
                  {IGNORE_NOTE}
                </p>
              )}
            </div>
            <div className="ml-auto flex flex-none items-center gap-1 max-md:ml-0 max-md:flex-wrap">
              {pair ? (
                <>
                  <button
                    type="button"
                    className={CC_TEXT}
                    disabled={locked}
                    onClick={onChooseAnother}
                  >
                    Choose another
                  </button>
                  <button
                    type="button"
                    className={CC_TEXT}
                    disabled={locked}
                    onClick={onIgnore}
                  >
                    Ignore
                  </button>
                  <button
                    type="button"
                    className={CC_PRIMARY}
                    disabled={locked || linkRefused}
                    onClick={situation === "link" ? onLink : onConfirm}
                  >
                    {situation === "link" ? "Link payment" : "Confirm payment"}
                  </button>
                </>
              ) : nothing ? (
                <>
                  <button
                    type="button"
                    className={CC_TEXT}
                    disabled={locked || rowsCount === 1}
                    onClick={onSkip}
                  >
                    Skip for now
                  </button>
                  <button
                    type="button"
                    className={CC_PRIMARY}
                    disabled={locked}
                    onClick={onIgnore}
                  >
                    Ignore with a reason
                  </button>
                </>
              ) : table ? (
                <>
                  <button
                    type="button"
                    className={CC_TEXT}
                    disabled={locked || rowsCount === 1}
                    onClick={onSkip}
                  >
                    Skip for now
                  </button>
                  <button
                    type="button"
                    className={CC_TEXT}
                    disabled={locked}
                    onClick={onIgnore}
                  >
                    Ignore
                  </button>
                  <button
                    type="button"
                    className={CC_PRIMARY}
                    disabled={locked || pick === null || linkRefused}
                    onClick={pick?.group === "recorded" ? onLink : onConfirm}
                  >
                    {primaryLabel}
                  </button>
                </>
              ) : null}
            </div>
          </div>
        )}
        {rowError && (
          <p role="alert" className="mt-3 text-sm text-[var(--state-danger)]">
            {rowError}
          </p>
        )}
      </div>
    </section>
  );
}

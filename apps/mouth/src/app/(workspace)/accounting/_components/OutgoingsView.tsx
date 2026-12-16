"use client";

/**
 * Outgoings — every debit of the imported statements, newest first, with what the bank's text
 * says (payee and purpose of a transfer, the e-billing code of a PNBP payment, the transfer a
 * fee belongs to). The accountant justifies a debit (category, optional case, note, and for a
 * cash withdrawal the recipient and a breakdown that sums to the debit) and can undo it the
 * same day (WITA). The PNBP debits can be justified in one go and that batch undone the same day;
 * a PNBP whose e-billing code was debited more than once is flagged and left to justify by hand.
 * Nothing here goes into the cash book.
 */

import { useAccountingPeriod } from "./accountingPeriod";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { Money } from "@balizero/core";
import { useToast } from "@/components/ui/toast";
import {
  accountingApi,
  type JustifyOutgoingRequest,
  type OutgoingCase,
  type OutgoingItem,
  type OutgoingsResponse,
  type OutgoingState,
} from "@/lib/api/workspace/accounting.api";
import { logger } from "@/lib/logger";
import { caseText } from "./CasePicker";
import { ccShort } from "./ccFormat";
import { CATEGORY_LABELS, JustifyDialog } from "./JustifyDialog";
import { PNBP_BATCH_LIMIT } from "./pnbpBatch";
import { accountingMessage } from "./accountingMessages";
import { dismissUndoToasts, useUndoToast } from "./useUndoToast";
import { CompanyStrip, useCompanies } from "./CompanyStrip";

const ALL = "all";
const COMPANY_STORAGE_KEY = "accounting-outgoings-company";
const PHONE_BORDERED_BUTTON_CLASSES =
  "max-sm:inline-flex max-sm:min-h-11 max-sm:min-w-11 max-sm:items-center max-sm:justify-center";
const PHONE_TEXT_ACTION_CLASSES =
  "max-sm:inline-flex max-sm:min-h-11 max-sm:min-w-11 max-sm:items-center max-sm:justify-center max-sm:rounded max-sm:border max-sm:border-[var(--bz-border)] max-sm:px-3 max-sm:text-sm max-sm:no-underline";

function timeOf(postedAt: string | null): string {
  const m = postedAt ? /T(\d{2}:\d{2})/.exec(postedAt) : null;
  return m ? m[1] : "";
}

const WITA = "Asia/Makassar";
const dayInWita = (iso: string): string | null => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? null
    : new Intl.DateTimeFormat("en-CA", { timeZone: WITA }).format(d);
};
/** [day, HH:MM] of an ISO instant in Bali time, or null when it does not parse. */
const witaDayAndTime = (iso: string): [string, string, string] | null => {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const time = new Intl.DateTimeFormat("en-GB", {
    timeZone: WITA,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(d);
  return [iso, dayInWita(iso) ?? "", time];
};
/** « · Client — Service» for a case, its number only when the case is gone. */
const caseNote = (x: {
  practice_id?: number | null;
  case?: OutgoingCase | null;
}): string =>
  x.case
    ? ` · ${caseText(x.case)}`
    : x.practice_id
      ? ` · case ${x.practice_id}`
      : "";

function JustificationBlock({ item }: { item: OutgoingItem }) {
  const j = item.justification;
  if (!j) return null;
  const when = witaDayAndTime(j.at);
  return (
    <div
      data-testid={`justification-${item.id}`}
      className="mt-1 space-y-0.5 text-xs text-[var(--bz-text-1)]"
    >
      <p className="font-semibold">
        {CATEGORY_LABELS[j.category] ?? j.category}
        {caseNote(j)}
        {j.recipient ? ` · to ${j.recipient}` : ""}
      </p>
      {j.note && <p>{j.note}</p>}
      {j.lines.length > 0 && (
        <ul className="list-disc pl-4">
          {j.lines.map((l, i) => (
            <li key={i}>
              <Money value={l.amount_idr} /> · {CATEGORY_LABELS[l.category]} ·{" "}
              {l.note}
              {caseNote(l)}
            </li>
          ))}
        </ul>
      )}
      <p className="text-[var(--bz-text-2)]">
        {j.follows_txn_id ? "With its transfer · " : ""}
        {j.batch_id ? "Justified together · " : ""}
        {j.by}
        {when ? ` · ${ccShort(when[1])} ${when[2]}` : ""}
      </p>
    </div>
  );
}

function KindButton({
  label,
  n,
  total,
  active,
  onClick,
}: {
  label: string;
  n: number;
  total: number;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={`rounded-full border px-3 py-1.5 text-sm ${PHONE_BORDERED_BUTTON_CLASSES} ${
        active
          ? "border-[var(--bz-text-1)] font-semibold text-[var(--bz-text-1)]"
          : "border-[var(--bz-border)] text-[var(--bz-text-2)] hover:text-[var(--bz-text-1)]"
      }`}
    >
      {/* In whole rupiah: "Rp 24M" is 24 million in English and 24 miliar in Indonesian. */}
      <span>{label} · {n} · <Money value={total} /></span>
    </button>
  );
}

/** The question that stands in place of an Undo: nothing is sent until she says yes. */
function UndoAsk({
  testId,
  sentence,
  yes,
  keep,
  busy,
  onYes,
  onKeep,
}: {
  testId: string;
  sentence: string;
  yes: string;
  keep: string;
  busy: boolean;
  onYes: () => void;
  onKeep: () => void;
}) {
  const keepRef = useRef<HTMLButtonElement>(null);
  const textId = `${testId}-text`;
  useEffect(() => {
    keepRef.current?.focus();
  }, []);
  const buttonClass =
    `text-xs font-semibold underline underline-offset-4 disabled:opacity-50 ${PHONE_TEXT_ACTION_CLASSES}`;
  return (
    <span
      role="group"
      aria-labelledby={textId}
      data-testid={testId}
      onKeyDown={(e) => {
        if (e.key !== "Escape" || busy) return;
        e.stopPropagation();
        onKeep();
      }}
      className="inline-flex max-w-md flex-wrap items-center gap-x-3 gap-y-1 whitespace-normal text-xs max-sm:gap-y-2"
    >
      <span id={textId}>{sentence}</span>
      <button type="button" disabled={busy} onClick={onYes} className={buttonClass}>
        {busy ? "Undoing…" : yes}
      </button>
      <button
        type="button"
        ref={keepRef}
        disabled={busy}
        onClick={onKeep}
        className={buttonClass}
      >
        {keep}
      </button>
    </span>
  );
}

const batchSentence = (n: number): string =>
  n === 1
    ? "Undo this one? It goes back to To justify, and has to be justified again."
    : `Undo all ${n}? They go back to To justify, and each one has to be justified again.`;

export function OutgoingsView() {
  const period = useAccountingPeriod();
  const companies = useCompanies();
  const { success, error } = useToast();
  const undoToast = useUndoToast();
  const [data, setData] = useState<OutgoingsResponse | null>(null);
  const [status, setStatus] = useState<"loading" | "ok" | "failed">("loading");
  const [kind, setKind] = useState<string>(ALL);
  const [company, setCompany] = useState<string | null>(() =>
    typeof window === "undefined" ? null : window.sessionStorage.getItem(COMPANY_STORAGE_KEY),
  );
  const selectCompany = useCallback((key: string | null) => {
    setCompany(key);
    if (key) window.sessionStorage.setItem(COMPANY_STORAGE_KEY, key);
    else window.sessionStorage.removeItem(COMPANY_STORAGE_KEY);
  }, []);
  const [tab, setTab] = useState<OutgoingState>("to_justify");
  const [justifying, setJustifying] = useState<OutgoingItem | null>(null);
  const [undoError, setUndoError] = useState<{
    id: number;
    message: string;
  } | null>(null);
  const [undoing, setUndoing] = useState(false);
  const [confirmBatch, setConfirmBatch] = useState(false);
  const [batchBusy, setBatchBusy] = useState(false);
  // The one Undo question open on the page: "row:<id>" or "batch:<id>".
  const [askUndo, setAskUndo] = useState<string | null>(null);
  const undoButtons = useRef(new Map<string, HTMLButtonElement | null>());
  const focusBack = useRef<string | null>(null);
  const undoButtonRef = (key: string) => (el: HTMLButtonElement | null) => {
    undoButtons.current.set(key, el);
  };
  const openAsk = (key: string) => {
    dismissUndoToasts();
    setAskUndo(key);
  };
  const keepAsk = (key: string) => {
    focusBack.current = key;
    setAskUndo(null);
  };
  useEffect(() => {
    if (askUndo === null && focusBack.current) {
      undoButtons.current.get(focusBack.current)?.focus();
      focusBack.current = null;
    }
  }, [askUndo]);
  useEffect(() => {
    setAskUndo(null);
  }, [tab, company, period, kind]);
  const [batchError, setBatchError] = useState<string | null>(null);
  const [lastBatch, setLastBatch] = useState<{
    id: string;
    n: number;
    at: string;
    company: string;
  } | null>(null);
  // Token of the latest load: an older one answering late changes nothing.
  const loadReq = useRef(0);

  const load = useCallback(async () => {
    const token = ++loadReq.current;
    setStatus("loading");
    try {
      if (!company) {
        setData(null);
        setStatus("ok");
        return;
      }
      const res = await accountingApi.getOutgoings({ companyKey: company, state: tab, period });
      if (loadReq.current !== token) return;
      setData(res);
      setStatus("ok");
    } catch (err) {
      logger.error("accounting outgoings load failed", {}, err as Error);
      if (loadReq.current !== token) return;
      setStatus("failed");
    }
  }, [company, tab, period]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (company === null && companies.status === "ok" && companies.rows.length === 1)
      selectCompany(companies.rows[0].key);
  }, [companies, company, selectCompany]);

  // A reload can empty the selected kind (its last row was justified): the kind then leaves
  // the buttons, and a filter that names it would show an empty grid under no pressed button.
  // The filter falls back to All.
  const effectiveKind =
    tab === "to_justify" &&
    kind !== ALL &&
    data !== null &&
    !data.by_kind.some((k) => k.kind === kind)
      ? ALL
      : kind;

  const rows = useMemo(
    () =>
      (data?.items ?? []).filter(
        (i) =>
          tab === "justified" ||
          effectiveKind === ALL ||
          i.kind === effectiveKind,
      ),
    [data, effectiveKind, tab],
  );

  // «Justify all PNBP»: the PNBP still to justify whose code no other debit carries, newest first.
  // Offered only where those rows are on screen: the All and PNBP filters (gate r1 on #616).
  const pnbpShown =
    tab === "to_justify" &&
    (effectiveKind === ALL || effectiveKind === "government_fee");
  // The Undo of the set just justified: any day, the server has no day limit.
  const undoable = lastBatch && lastBatch.company === company ? lastBatch : null;
  const pnbp = useMemo(() => {
    const open = (data?.items ?? []).filter(
      (i) => i.kind === "government_fee" && i.state === "to_justify",
    );
    const ready = open
      .filter((i) => i.reading.billing_code && i.reading.code_debits === 1)
      .slice(0, PNBP_BATCH_LIMIT);
    return {
      ready,
      total: ready.reduce((sum, i) => sum + i.amount_idr, 0),
      twice: open.filter((i) => (i.reading.code_debits ?? 0) > 1).length,
    };
  }, [data]);

  // Sets justified together, for their «Undo» on the Justified tab, whatever day they were made.
  const batches = (() => {
    const out = new Map<
      string,
      { n: number; total: number; activeCount?: number }
    >();
    for (const i of data?.items ?? []) {
      const j = i.justification;
      if (i.state !== "justified" || !j?.batch_id || j.follows_txn_id) continue;
      const b = out.get(j.batch_id) ?? {
        n: 0,
        total: 0,
        activeCount: j.batch_active_count,
      };
      b.n += 1;
      b.total += i.amount_idr;
      out.set(j.batch_id, b);
    }
    return [...out.entries()];
  })();

  const justify = async (item: OutgoingItem, body: JustifyOutgoingRequest) => {
    dismissUndoToasts();
    try {
      await accountingApi.justifyOutgoing(item.id, body);
    } catch (err) {
      logger.error(
        `accounting justify failed txn=${item.id}`,
        {},
        err as Error,
      );
      throw err; // the dialog shows the server's message and stays open
    }
    undoToast("Justified", "Undo", () => undo(item.id));
    setJustifying(null);
    void load();
  };

  // Truth is the ref: a toast keeps the closure it was made with, whose `undoing` is stale.
  const undoingRef = useRef(false);
  /** false: another undo is running, nothing was sent (the toast keeps its button). */
  const undo = async (id: number): Promise<boolean> => {
    if (undoingRef.current) return false;
    dismissUndoToasts();
    undoingRef.current = true;
    setUndoing(true);
    setUndoError(null);
    try {
      await accountingApi.undoOutgoingJustification(id);
      success("Justification undone");
      void load();
    } catch (err) {
      const detail = accountingMessage(err);
      setUndoError({ id, message: detail });
      error("Undo failed", detail);
      logger.error(
        `accounting undo justify failed txn=${id}`,
        {},
        err as Error,
      );
    } finally {
      undoingRef.current = false;
      setUndoing(false);
    }
    return true;
  };

  const justifyAllPnbp = async () => {
    if (batchBusy || pnbp.ready.length === 0) return;
    dismissUndoToasts();
    setBatchBusy(true);
    setBatchError(null);
    try {
      const res = await accountingApi.justifyPnbpBatch(
        pnbp.ready.map((i) => i.id),
      );
      success(`${res.n} PNBP justified`);
      setLastBatch({
        id: res.batch_id,
        n: res.n,
        at: new Date().toISOString(),
        company: company!,
      });
      setConfirmBatch(false);
      void load();
    } catch (err) {
      const detail = accountingMessage(err);
      setBatchError(detail);
      logger.error("accounting pnbp batch failed", {}, err as Error);
    } finally {
      setBatchBusy(false);
    }
  };

  const undoBatch = async (batchId: string) => {
    if (batchBusy) return;
    dismissUndoToasts();
    setBatchBusy(true);
    setBatchError(null);
    try {
      const res = await accountingApi.undoOutgoingBatch(batchId);
      success(`${res.n} PNBP back to justify`);
      setLastBatch(null);
      void load();
    } catch (err) {
      const detail = accountingMessage(err);
      setBatchError(detail);
      error("Undo failed", detail);
      logger.error("accounting pnbp batch undo failed", {}, err as Error);
    } finally {
      setBatchBusy(false);
    }
  };

  const tabButton = (
    value: OutgoingState,
    label: string,
    n: number | undefined,
  ) => (
    <button
      type="button"
      aria-pressed={tab === value}
      onClick={() => {
        setTab(value);
        setKind(ALL);
        setConfirmBatch(false);
        setBatchError(null);
      }}
      className={`rounded-full border px-3 py-1.5 text-sm ${PHONE_BORDERED_BUTTON_CLASSES} ${
        tab === value
          ? "border-[var(--bz-text-1)] font-semibold text-[var(--bz-text-1)]"
          : "border-[var(--bz-border)] text-[var(--bz-text-2)] hover:text-[var(--bz-text-1)]"
      }`}
    >
      {label}
      {n !== undefined ? ` (${n})` : ""}
    </button>
  );

  const emptyText =
    tab === "to_justify" ? "Nothing to justify." : "Nothing justified yet.";
  const shownCount = tab === "to_justify" ? data?.n : data?.n_justified;

  return (
    <section data-testid="outgoings" className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Money out</h1>
        <p className="mt-1 text-sm text-[var(--bz-text-2)]">
          Every payment out of the imported statements, newest first, with what
          the bank wrote. Justify each one; nothing here goes into the cash book.
        </p>
      </div>

      <CompanyStrip
        companies={companies}
        selected={company}
        allowAll={false}
        count={false}
        locked={Boolean(justifying) || undoing || batchBusy}
        onSelect={selectCompany}
      />

      {!company && companies.status === "ok" && (
        <p className="text-sm text-[var(--bz-text-2)]">
          Choose a company to see its payments out.
        </p>
      )}

      {company && <div role="group" aria-label="Which payments to show" className="flex gap-2">
        {tabButton("to_justify", "To justify", data?.n)}
        {tabButton("justified", "Justified", data?.n_justified)}
      </div>}

      {status === "ok" &&
        pnbpShown &&
        (undoable || pnbp.ready.length > 0 || pnbp.twice > 0) && (
          <div
            data-testid="pnbp-batch"
            className="space-y-2 rounded-lg border border-[var(--bz-border)] p-3 text-sm"
          >
            {undoable && (
              <p role="status">
                {undoable.n} PNBP justified.{" "}
                {askUndo === `batch:${undoable.id}` ? (
                  <UndoAsk
                    testId={`batch-ask-${undoable.id}`}
                    sentence={batchSentence(undoable.n)}
                    yes={undoable.n === 1 ? "Yes, undo" : `Yes, undo all ${undoable.n}`}
                    keep={undoable.n === 1 ? "Keep it" : "Keep them"}
                    busy={batchBusy}
                    onYes={() =>
                      void undoBatch(undoable.id).then(() => setAskUndo(null))
                    }
                    onKeep={() => keepAsk(`batch:${undoable.id}`)}
                  />
                ) : (
                  <button
                    type="button"
                    ref={undoButtonRef(`batch:${undoable.id}`)}
                    disabled={batchBusy}
                    onClick={() => openAsk(`batch:${undoable.id}`)}
                    className={`font-semibold underline underline-offset-4 disabled:opacity-50 ${PHONE_TEXT_ACTION_CLASSES}`}
                  >
                    Undo
                  </button>
                )}
              </p>
            )}
            {pnbp.ready.length > 0 && !confirmBatch && (
              <button
                type="button"
                onClick={() => {
                  dismissUndoToasts();
                  setConfirmBatch(true);
                }}
                className={`rounded-full border border-[var(--bz-text-1)] px-3 py-1.5 font-semibold ${PHONE_BORDERED_BUTTON_CLASSES}`}
              >
                Justify all PNBP ({pnbp.ready.length})
              </button>
            )}
            {pnbp.ready.length > 0 && confirmBatch && (
              <div className="flex flex-wrap items-center gap-3">
                <span>
                  Mark the {pnbp.ready.length} PNBP payments as justified?{" "}
                  <Money value={pnbp.total} /> · You can undo it.
                </span>
                <button
                  type="button"
                  disabled={batchBusy}
                  onClick={() => void justifyAllPnbp()}
                  className={`rounded-full border border-[var(--bz-text-1)] px-3 py-1.5 font-semibold disabled:opacity-50 ${PHONE_BORDERED_BUTTON_CLASSES}`}
                >
                  {batchBusy ? "Justifying…" : "Yes, justify all"}
                </button>
                <button
                  type="button"
                  disabled={batchBusy}
                  onClick={() => setConfirmBatch(false)}
                  className={`underline underline-offset-4 disabled:opacity-50 ${PHONE_TEXT_ACTION_CLASSES}`}
                >
                  Cancel
                </button>
              </div>
            )}
            {pnbp.twice > 0 && (
              <p className="text-xs text-[var(--state-danger)]">
                {pnbp.twice === 1
                  ? "1 PNBP looks paid twice: check it and justify it by hand."
                  : `${pnbp.twice} PNBP look paid twice: check them and justify them by hand.`}
              </p>
            )}
            {batchError && (
              <p role="alert" className="text-xs text-[var(--state-danger)]">
                {batchError}
              </p>
            )}
          </div>
        )}

      {status === "loading" && (
        <div className="flex items-center p-10 text-[var(--bz-text-2)]">
          <Loader2 className="mr-2 h-5 w-5 animate-spin" /> Loading payments…
        </div>
      )}

      {status === "failed" && (
        <div role="alert" className="flex items-center gap-3 text-sm">
          Could not load the payments.
          <button
            type="button"
            className={`font-semibold underline underline-offset-4 ${PHONE_TEXT_ACTION_CLASSES}`}
            onClick={() => void load()}
          >
            Try again
          </button>
        </div>
      )}

      {status === "ok" && data && data.items.length === 0 && (
        <p className="text-sm text-[var(--bz-text-2)]">{emptyText}</p>
      )}

      {status === "ok" && data && data.items.length > 0 && (
        <>
          {tab === "to_justify" && (
            <div
              role="group"
              aria-label="Filter by kind"
              className="flex flex-wrap gap-2"
            >
              <KindButton
                label="All"
                n={data.n}
                total={data.total_idr}
                active={effectiveKind === ALL}
                onClick={() => setKind(ALL)}
              />
              {data.by_kind.map((k) => (
                <KindButton
                  key={k.kind}
                  label={k.label}
                  n={k.n}
                  total={k.total_idr}
                  active={effectiveKind === k.kind}
                  onClick={() => setKind(k.kind)}
                />
              ))}
            </div>
          )}
          {tab === "justified" && (
            <p className="text-sm text-[var(--bz-text-2)]">
              {data.n_justified} justified ·{" "}
              <Money value={data.justified_total_idr} />
            </p>
          )}
          {tab === "justified" &&
            batches.map(([id, b]) => (
              <div
                key={id}
                data-testid={`batch-${id}`}
                className="flex flex-wrap items-center gap-3 text-sm"
              >
                <span>
                  {b.n} PNBP justified together ·{" "}
                  <Money value={b.total} />
                </span>
                {b.n === b.activeCount || (!period && b.activeCount == null) ? (
                  askUndo === `batch:${id}` ? (
                    <UndoAsk
                      testId={`batch-ask-${id}`}
                      sentence={batchSentence(b.n)}
                      yes={b.n === 1 ? "Yes, undo" : `Yes, undo all ${b.n}`}
                      keep={b.n === 1 ? "Keep it" : "Keep them"}
                      busy={batchBusy}
                      onYes={() => void undoBatch(id).then(() => setAskUndo(null))}
                      onKeep={() => keepAsk(`batch:${id}`)}
                    />
                  ) : (
                    <button
                      type="button"
                      ref={undoButtonRef(`batch:${id}`)}
                      disabled={batchBusy}
                      onClick={() => openAsk(`batch:${id}`)}
                      className={`text-xs font-semibold underline underline-offset-4 disabled:opacity-50 ${PHONE_TEXT_ACTION_CLASSES}`}
                    >
                      Undo
                    </button>
                  )
                ) : (
                  <span>
                    Part of this group is outside the list. Undo individual
                    payments below.
                  </span>
                )}
              </div>
            ))}
          {tab === "justified" && batchError && (
            <p role="alert" className="text-xs text-[var(--state-danger)]">
              {batchError}
            </p>
          )}
          {shownCount !== undefined && data.items.length < shownCount && (
            <p className="text-xs text-[var(--state-warning)]">
              Showing the newest {data.items.length} of {shownCount}.
            </p>
          )}
          {/* Below 640 px each payment is a block of its own: what it is and how much, then
              when, to whom, what the bank wrote and the action. Every class added for that
              starts with max-sm:, so from 640 px it is the table it was. The roles are written
              out for the browsers that stop reading a table as one when its display changes.
              `relative` keeps the hidden label of the last column inside this box where the
              table is wider than the box: outside it, that label made the whole page wider
              than the screen. */}
          <div className="relative overflow-x-auto rounded-lg border border-[var(--bz-border)]">
            <table role="table" className="w-full text-sm max-sm:block">
              <thead
                role="rowgroup"
                className="bg-[var(--bz-surface-2)] text-left text-xs uppercase text-[var(--bz-text-2)] max-sm:sr-only"
              >
                <tr role="row">
                  <th role="columnheader" className="px-3 py-2">Date</th>
                  <th role="columnheader" className="px-3 py-2">What</th>
                  <th role="columnheader" className="px-3 py-2">Paid to</th>
                  <th role="columnheader" className="px-3 py-2">Detail</th>
                  <th role="columnheader" className="px-3 py-2 text-right">Amount</th>
                  <th role="columnheader" className="px-3 py-2">
                    <span className="sr-only">Action</span>
                  </th>
                </tr>
              </thead>
              <tbody role="rowgroup" className="max-sm:block">
                {rows.map((i) => {
                  const followsTransfer =
                    i.kind === "transfer_fee" && i.fee_of_txn_id !== null;
                  const canUndo =
                    i.state === "justified" &&
                    i.justification !== null &&
                    !i.justification.follows_txn_id;
                  return (
                    <tr
                      key={i.id}
                      role="row"
                      data-testid={`outgoing-${i.id}`}
                      className="border-t border-[var(--bz-border)] max-sm:grid max-sm:grid-cols-[minmax(0,1fr)_auto] max-sm:gap-x-3 max-sm:gap-y-0.5 max-sm:px-3 max-sm:py-2.5 max-sm:first:border-t-0"
                    >
                      <td
                        role="cell"
                        className="whitespace-nowrap px-3 py-2 tabular-nums text-[var(--bz-text-2)] max-sm:order-3 max-sm:col-span-2 max-sm:block max-sm:p-0 max-sm:text-xs"
                      >
                        {ccShort(i.txn_date)} {timeOf(i.posted_at)}
                      </td>
                      <td
                        role="cell"
                        className="whitespace-nowrap px-3 py-2 font-medium max-sm:order-1 max-sm:block max-sm:min-w-0 max-sm:whitespace-normal max-sm:p-0"
                      >
                        {i.reading.label}
                        {(i.reading.code_debits ?? 0) > 1 && (
                          <span
                            data-testid={`code-twice-${i.id}`}
                            className="ml-2 rounded bg-[var(--state-danger)] px-1.5 py-0.5 text-[10px] font-semibold text-white"
                          >
                            Paid twice?
                          </span>
                        )}
                      </td>
                      <td
                        role="cell"
                        className={`px-3 py-2 ${
                          i.reading.payee
                            ? "max-sm:order-4 max-sm:col-span-2 max-sm:block max-sm:break-words max-sm:p-0 max-sm:before:text-[var(--bz-text-2)] max-sm:before:content-['Paid_to_']"
                            : "max-sm:sr-only"
                        }`}
                      >
                        {i.reading.payee || "—"}
                      </td>
                      <td
                        role="cell"
                        className="px-3 py-2 text-[var(--bz-text-2)] max-sm:order-5 max-sm:col-span-2 max-sm:block max-sm:break-words max-sm:p-0"
                      >
                        {i.reading.detail}
                        {i.state === "justified" && (
                          <JustificationBlock item={i} />
                        )}
                      </td>
                      <td
                        role="cell"
                        className="whitespace-nowrap px-3 py-2 text-right tabular-nums max-sm:order-2 max-sm:block max-sm:p-0"
                      >
                        <Money value={i.amount_idr} />
                      </td>
                      <td
                        role="cell"
                        className="whitespace-nowrap px-3 py-2 max-sm:order-6 max-sm:col-span-2 max-sm:block max-sm:whitespace-normal max-sm:p-0 max-sm:pt-1"
                      >
                        {i.state === "to_justify" && !followsTransfer && (
                          <button
                            type="button"
                            data-testid={`justify-${i.id}`}
                            onClick={() => {
                              dismissUndoToasts();
                              setJustifying(i);
                            }}
                            className={`text-xs font-semibold underline underline-offset-4 ${PHONE_TEXT_ACTION_CLASSES}`}
                          >
                            Justify
                          </button>
                        )}
                        {i.state === "to_justify" && followsTransfer && (
                          <span className="text-xs text-[var(--bz-text-2)]">
                            Follows its transfer
                          </span>
                        )}
                        {canUndo && askUndo === `row:${i.id}` && (
                          <UndoAsk
                            testId={`undo-ask-${i.id}`}
                            sentence="Undo this justification? The payment goes back to To justify, and what was written for it is cleared."
                            yes="Yes, undo"
                            keep="Keep it"
                            busy={undoing}
                            onYes={() => void undo(i.id).then(() => setAskUndo(null))}
                            onKeep={() => keepAsk(`row:${i.id}`)}
                          />
                        )}
                        {canUndo && askUndo !== `row:${i.id}` && (
                          <button
                            type="button"
                            data-testid={`undo-${i.id}`}
                            ref={undoButtonRef(`row:${i.id}`)}
                            disabled={undoing}
                            onClick={() => openAsk(`row:${i.id}`)}
                            className={`text-xs font-semibold underline underline-offset-4 disabled:opacity-50 ${PHONE_TEXT_ACTION_CLASSES}`}
                          >
                            Undo
                          </button>
                        )}
                        {undoError?.id === i.id && (
                          <p
                            role="alert"
                            className="text-xs text-[var(--state-danger)]"
                          >
                            {undoError.message}
                          </p>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      {justifying && (
        <JustifyDialog
          item={justifying}
          onClose={() => setJustifying(null)}
          onSave={(body) => justify(justifying, body)}
        />
      )}
    </section>
  );
}

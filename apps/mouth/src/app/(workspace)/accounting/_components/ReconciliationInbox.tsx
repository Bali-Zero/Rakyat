"use client";

import { useAccountingPeriod } from "./accountingPeriod";
import {
  Fragment,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import {
  accountingApi,
  type MatchCandidatesResponse,
  type ReconciliationInboxItem,
} from "@/lib/api/workspace/accounting.api";
import { BankStatementUpload, BANK_FILE_INPUT_ID } from "./BankStatementUpload";
import { CompanyStrip, useCompanies } from "./CompanyStrip";
import {
  useDoneToday,
  witaToday,
  type DoneDayNav,
  type DoneUndoRef,
} from "./DoneTodaySection";
import { AgentChannelView } from "./AgentChannelView";
import { LinkedIgnoredSection } from "./LinkedIgnoredSection";
import { useAgentChannel } from "./useAgentChannel";
import { useSetAsideLabel } from "./useSetAsideLabel";
import {
  accountingMessage,
  TRANSFER_REOPENED,
  UNDO_FAILED,
} from "./accountingMessages";
import { useUndoToast } from "./useUndoToast";
import {
  answerKey,
  OpenedTransfer,
  type CandidatePick,
} from "./OpenedTransfer";
import {
  ReconciliationTabs,
  SITUATIONS,
  normalizeLight,
  situationForLight,
  type ReconciliationTab,
  type Situation,
} from "./ReconciliationTabs";
import {
  ReconciliationBody,
  ReconciliationMore,
  type CentreView,
} from "./ReconciliationViews";
import {
  GROUP_KEYS,
  GROUP_TITLES,
  groupCounts,
  inListOrder,
  TransferList,
} from "./TransferList";
import { CC_SECONDARY } from "./CcGlyph";
import { ccDayDate } from "./ccFormat";
import { useBankDate } from "./useBankDate";
import { useWriteLock } from "./useWriteLock";
import { useVisit } from "./useVisit";

// The whole waiting list is loaded, not the newest page: counts per company must be complete.
const INBOX_LIMIT = 1000;

/** The transfer after this one in the list, the first after the last or when it is no longer listed; none when at most one is listed. */
const followingTransfer = (
  rows: ReconciliationInboxItem[],
  txnId: number,
): number | null => {
  if (rows.length < 2) return null;
  const index = rows.findIndex((row) => row.txn_id === txnId);
  return rows[(index + 1) % rows.length].txn_id;
};

export function ReconciliationInbox({
  onConfirmed,
  doneVersion,
  onOpenCashout,
  onOpenOutgoings,
  onRecordCash,
}: {
  onConfirmed: () => void;
  doneVersion: number;
  onOpenCashout: () => void;
  onOpenOutgoings: () => void;
  /** Opens the cash form: a button of the header, beside Upload statement. */
  onRecordCash?: () => void;
}) {
  const period = useAccountingPeriod();
  const { error, success } = useToast();
  const [items, setItems] = useState<ReconciliationInboxItem[]>([]);
  const [loadStatus, setLoadStatus] = useState<"loading" | "ok" | "failed">(
    "loading",
  );
  const [selectedTab, setSelectedTab] = useState<ReconciliationTab | null>(
    null,
  );
  const [selectedTxn, setSelectedTxn] = useState<number | null>(null);
  const [candidates, setCandidates] = useState<MatchCandidatesResponse | null>(
    null,
  );
  const [candLoading, setCandLoading] = useState(false);
  // The state of the open transfer the candidates and the pick were read for.
  const [candKey, setCandKey] = useState<string | null>(null);
  const [candFailed, setCandFailed] = useState(false);
  const [chooseAnotherTxn, setChooseAnotherTxn] = useState<number | null>(null);
  // For each transfer, the invoice its last refused confirmation was for ("the invoice changed").
  // When the candidates of that transfer are read again, an invoice is picked for her only if it
  // is that same one and the row still suggests it to confirm: a suggestion never takes the place
  // of the invoice she chose, whether she had chosen another one or the row now suggests another.
  // With no pick the panel shows the invoices and has nothing to confirm. The entry ends when a
  // write on the transfer goes through.
  const refused = useRef(new Map<number, number>());
  const pickRef = useRef<CandidatePick | null>(null);
  const [pick, setPickState] = useState<CandidatePick | null>(null);
  const setPick = (value: CandidatePick | null) => {
    pickRef.current = value;
    setPickState(value);
  };
  const setAsideLabel = useSetAsideLabel();
  // Bumped when a transfer moves to or from the agent's tab: its count and figures reload.
  const [agentVersion, setAgentVersion] = useState(0);
  const agent = useAgentChannel(setAsideLabel, agentVersion);
  const lock = useWriteLock();
  const [settling, setSettling] = useState(false);
  useEffect(() => {
    if (!settling) return;
    const timer = setTimeout(() => setSettling(false), 500);
    return () => clearTimeout(timer);
  }, [settling]);
  const [rowError, setRowError] = useState<{
    txnId: number;
    message: string;
  } | null>(null);
  const [version, setVersion] = useState(0);
  // The refresh epoch, part of the open transfer's state: it moves when an undo of a confirmation
  // or a reopen of a link in this tab, or a refusal that says the invoice changed, made the
  // candidates on screen untrue. An import, a reload, or an ignored transfer put back does not
  // move it: they change no invoice.
  const [candEpoch, setCandEpoch] = useState(0);
  const candidatesUntrue = () => setCandEpoch((e) => e + 1);
  const loadReq = useRef(0);
  // The list as last shown: a write that ends after a reload still finds the row that follows.
  const rowsRef = useRef<ReconciliationInboxItem[]>([]);
  const candReq = useRef(0);
  const {
    data: done,
    status: doneStatus,
    unavailable,
    retry: retryDone,
  } = useDoneToday(doneVersion);
  // The day the Done tab shows: null is today. An earlier day loads on its own, so the count on
  // the tab and the calm screen keep reading today; while an earlier day is shown the tab drops
  // "today" and the count from its name.
  const [doneDay, setDoneDay] = useState<string | null>(null);
  const earlierDone = useDoneToday(doneVersion, {
    day: doneDay ?? undefined,
    enabled: doneDay !== null,
  });
  const dayNav: DoneDayNav = {
    day: doneDay,
    today: done?.day ?? witaToday(),
    onChange: setDoneDay,
  };
  const bankDate = useBankDate();
  const companies = useCompanies();
  // The company whose transfers the page shows; null shows every company.
  const [company, setCompany] = useState<string | null>(null);

  const load = useCallback(async () => {
    const token = ++loadReq.current;
    setLoadStatus("loading");
    try {
      const rows = await accountingApi.getReconciliationInbox(
        INBOX_LIMIT,
        period,
      );
      if (loadReq.current !== token) return;
      setItems(rows);
      setLoadStatus("ok");
    } catch (err) {
      if (loadReq.current !== token) return;
      setLoadStatus("failed");
      error("Could not load your to-do list", "Please try again");
      logger.error("accounting inbox load failed", {}, err as Error);
    }
  }, [error, period]);

  useEffect(() => {
    void load();
  }, [load]);

  // The ONE place a write path ends: the agent tab's single refresh signal is bumped here, so a
  // path that calls this cannot leave the tab (figures, invoices, set-aside list) stale.
  const refreshAfterWrite = () => {
    setAgentVersion((v) => v + 1);
    void load();
    void companies.reload();
    onConfirmed();
  };

  const afterWrite = (txnId: number) => {
    refused.current.delete(txnId);
    setSettling(true);
    setSelectedTxn(followingTransfer(rowsRef.current, txnId));
    setItems((cur) => cur.filter((it) => it.txn_id !== txnId));
    setVersion((v) => v + 1);
    refreshAfterWrite();
  };

  const undoToast = useUndoToast();
  // A linked or ignored transfer put back to the inbox: the way back the toast offers.
  const putBack = (txnId: number, linked: boolean) =>
    lock.runWrite(async () => {
      try {
        await accountingApi.reopenTransaction(txnId);
        success(TRANSFER_REOPENED);
        setVersion((v) => v + 1);
        // Only a link attached money to an invoice: reopening it gives the invoice room again.
        if (linked) candidatesUntrue();
        refreshAfterWrite();
      } catch (err) {
        error(UNDO_FAILED, accountingMessage(err));
        logger.error(
          `accounting put back failed txn=${txnId}`,
          {},
          err as Error,
        );
      }
    });

  const runAction = (
    txnId: number,
    title: string,
    run: () => Promise<unknown>,
    undoLabel: string,
    // what the log names: never the agent's label, which the title can carry
    logTag: string = title,
    // the action attached the transfer to an invoice (a link)
    linked: boolean = false,
  ) =>
    lock.runWrite(async () => {
      setRowError(null);
      try {
        await run();
        undoToast(title, undoLabel, () => putBack(txnId, linked));
        afterWrite(txnId);
      } catch (err) {
        const detail = accountingMessage(err);
        setRowError({ txnId, message: detail });
        error("Action failed", detail);
        logger.error(
          `accounting ${logTag} failed txn=${txnId}`,
          {},
          err as Error,
        );
      }
    });

  const groups: Record<Situation, ReconciliationInboxItem[]> = {
    confirm: [],
    link: [],
    choose: [],
    nomatch: [],
  };
  for (const item of items) {
    if (company === null || item.company_key === company)
      groups[situationForLight(item.light)].push(item);
  }
  const rows = inListOrder(
    SITUATIONS.flatMap((situation) => groups[situation]),
  );
  const counts = groupCounts(rows);

  let activeTab: ReconciliationTab | null = rows.length ? "todo" : null;
  if (selectedTab === "done" && !unavailable) activeTab = "done";
  else if (selectedTab === "agent" && setAsideLabel !== null)
    activeTab = "agent";

  const opened =
    activeTab === "todo"
      ? (rows.find((item) => item.txn_id === selectedTxn) ?? rows[0])
      : null;
  const activeSituation = opened ? situationForLight(opened.light) : null;
  const openedId = opened?.txn_id ?? null;
  const openedKey = opened ? answerKey(opened, candEpoch) : null;
  // A reload can change the open transfer's state under the panel. Until the candidates of the
  // state now shown are read, the panel gets none, no pick, and no write goes out.
  const fresh = openedKey !== null && candKey === openedKey;
  const shownCandidates = fresh ? candidates : null;
  const shownPick = fresh && pick?.txnId === openedId ? pick : null;
  useLayoutEffect(() => {
    rowsRef.current = rows;
  });
  // Every callback the panel gets that STARTS something asks this first: called after its
  // visit ended (another state, another transfer, another view, the page gone) it does nothing,
  // and coming back to the same state does not revive it. The panel is on screen exactly when
  // a transfer is open, so the open transfer's key is the visit's. What reports the end of a
  // write (onConfirmed, onInvoiceChanged) and the toast's way back (onUndo) are not bound, on
  // purpose.
  const onScreen = useVisit(openedKey);

  const loadCandidates = useCallback(
    async (item: ReconciliationInboxItem, key: string, visiting: () => boolean) => {
      const token = ++candReq.current;
      const refusedInvoice = refused.current.get(item.txn_id);
      setCandKey(key);
      setPick(null);
      setChooseAnotherTxn(null);
      setCandidates(null);
      setCandFailed(false);
      setCandLoading(true);
      try {
        let response: MatchCandidatesResponse;
        try {
          response = await accountingApi.getMatchCandidates(item.txn_id);
        } catch (err) {
          // A temporary server failure can clear on the next read. Never retry
          // an action, a refused request or a transfer the accountant has left.
          const status = (err as { statusCode?: number } | null)?.statusCode;
          if (!status || ![500, 502, 503, 504].includes(status)) throw err;
          await new Promise((resolve) => setTimeout(resolve, 350));
          if (candReq.current !== token) return;
          if (!visiting()) {
            setCandFailed(true);
            return;
          }
          response = await accountingApi.getMatchCandidates(item.txn_id);
        }
        if (candReq.current !== token || response.txn_id !== item.txn_id)
          return;
        setCandidates(response);
        const light = normalizeLight(item.light);
        const defaultCandidate =
          light === "green"
            ? response.candidates.find(
                (candidate) =>
                  candidate.invoice_id === item.suggestion?.invoice_id,
              )
            : light === "recorded"
              ? response.recorded_candidates.find(
                  (candidate) =>
                    candidate.invoice_id === item.suggestion?.invoice_id,
                )
              : undefined;
        const offered =
          defaultCandidate !== undefined &&
          (refusedInvoice === undefined ||
            (light === "green" &&
              defaultCandidate.invoice_id === refusedInvoice));
        // Withheld: the invoices stay on screen whichever she picks, the suggestion included.
        if (defaultCandidate && !offered) setChooseAnotherTxn(item.txn_id);
        setPick(
          defaultCandidate && offered
            ? {
                txnId: item.txn_id,
                group: light === "recorded" ? "recorded" : "open",
                candidate: defaultCandidate,
              }
            : null,
        );
      } catch (err) {
        if (candReq.current !== token) return;
        setCandFailed(true);
        error("Failed to load candidates", "Please try again");
        const status = (err as { statusCode?: number } | null)?.statusCode;
        logger.error("accounting candidates failed", {
          code: status && Number.isInteger(status) && status >= 400 && status < 600 ? status : undefined,
        });
      } finally {
        if (candReq.current === token) setCandLoading(false);
      }
    },
    [error],
  );

  // The candidates are read for one state of the open transfer, and again when it changes.
  useEffect(() => {
    if (opened && openedKey) void loadCandidates(opened, openedKey, onScreen);
    else {
      candReq.current += 1;
      setCandKey(null);
      setPick(null);
      setCandidates(null);
      setCandLoading(false);
      setCandFailed(false);
    }
  }, [openedKey, loadCandidates]);

  const sendClassification = (
    txnId: number,
    text: string,
    setAside: boolean,
  ) => {
    if (!lock.isFree()) return;
    if (setAside) {
      if (!setAsideLabel) return;
      void runAction(
        txnId,
        `Set aside for ${setAsideLabel}`,
        () => accountingApi.setAsideTransaction(txnId, text),
        "Undo",
        "set aside",
      );
      return;
    }
    void runAction(
      txnId,
      "Ignored",
      () =>
        accountingApi.ignoreTransaction({ bank_txn_id: txnId, reason: text }),
      "Undo",
    );
  };

  const link = (sendEmails?: boolean) => {
    const current = pickRef.current;
    if (
      !onScreen() ||
      !opened ||
      !fresh ||
      !current ||
      current !== pick ||
      current.txnId !== opened.txn_id ||
      current.group !== "recorded"
    )
      return;
    void runAction(
      opened.txn_id,
      "Linked",
      () =>
        accountingApi.linkRecorded({
          bank_txn_id: opened.txn_id,
          practice_id: current.candidate.practice_id,
          invoice_id: current.candidate.invoice_id,
          ...(sendEmails === undefined ? {} : { send_emails: sendEmails }),
        }),
      "Undo",
      "Linked",
      true,
    );
  };

  const defaultPick =
    opened && shownCandidates
      ? normalizeLight(opened.light) === "green"
        ? shownCandidates.candidates.find(
            (candidate) =>
              candidate.invoice_id === opened.suggestion?.invoice_id,
          )
        : normalizeLight(opened.light) === "recorded"
          ? shownCandidates.recorded_candidates.find(
              (candidate) =>
                candidate.invoice_id === opened.suggestion?.invoice_id,
            )
          : undefined
      : undefined;
  const pair =
    opened !== null &&
    (activeSituation === "confirm" || activeSituation === "link") &&
    chooseAnotherTxn !== opened.txn_id &&
    defaultPick !== undefined &&
    shownPick?.candidate.invoice_id === defaultPick.invoice_id;
  const nothing =
    shownCandidates !== null &&
    shownCandidates.candidates.length === 0 &&
    shownCandidates.recorded_candidates.length === 0 &&
    (opened?.open_candidates ?? 0) <= 0 &&
    (opened?.recorded_candidates ?? 0) <= 0;

  let view: CentreView;
  if (activeTab === "done") view = "done";
  else if (activeTab === "agent") view = "agent";
  else if (items.length === 0 && loadStatus === "loading") view = "loading";
  else if (items.length === 0 && loadStatus === "failed") view = "failed";
  else if (
    items.length === 0 &&
    loadStatus === "ok" &&
    bankDate.status === "empty"
  )
    view = "dayone";
  // The company filter, not the day, emptied the list: say what still waits elsewhere,
  // never "All done for today" (that card is for an inbox with nothing waiting at all).
  else if (rows.length === 0) view = items.length > 0 ? "companyEmpty" : "calm";
  else view = "work";

  const selectedCompany =
    company === null
      ? null
      : (companies.rows.find((row) => row.key === company) ?? null);
  const hasPartialExport = companies.rows.some((row) => row.has_partial_export);
  const status = selectedCompany ? (
    <p data-testid="cc-bank-date" className="text-sm text-[var(--cc-tx-2)]">
      {selectedCompany.data_through ? (
        <>
          {selectedCompany.company_name}:{" "}
          {selectedCompany.has_partial_export ? "partial export · latest" : "bank data through"}{" "}
          <b className="font-bold text-[var(--cc-tx)]">
            {ccDayDate(selectedCompany.data_through)}
          </b>
        </>
      ) : (
        `${selectedCompany.company_name}: no statement yet`
      )}
    </p>
  ) : bankDate.status === "loading" ? null : (
    <p data-testid="cc-bank-date" className="text-sm text-[var(--cc-tx-2)]">
      {bankDate.status === "ok" ? (
        <>
          {hasPartialExport ? "Includes partial exports · latest" : "Bank data through"}{" "}
          <b className="font-bold text-[var(--cc-tx)]">
            {ccDayDate(bankDate.date)}
          </b>
        </>
      ) : bankDate.status === "empty" ? (
        "No bank data yet"
      ) : (
        "Bank data date could not be loaded."
      )}
    </p>
  );

  // A confirmation or a cash receipt of any day taken back (owner decision 2026-12-01): the
  // service decides, the screen shows its refusal. Same lock and refresh as a reopen.
  const [undoError, setUndoError] = useState<{
    key: string;
    message: string;
  } | null>(null);
  const undoConfirmation = (ref: DoneUndoRef) =>
    lock.runWrite(async () => {
      setUndoError(null);
      try {
        if (ref.reopen) {
          // A link, an ignore or a set-aside of that day: the transfer goes back to the inbox.
          await accountingApi.reopenTransaction(ref.txnId as number);
          success(TRANSFER_REOPENED);
          setVersion((v) => v + 1);
          if (ref.linked) candidatesUntrue();
          refreshAfterWrite();
          return;
        }
        await accountingApi.undoConfirmation(
          ref.logId !== undefined
            ? { logId: ref.logId }
            : (ref.txnId as number),
        );
        success(
          ref.key.startsWith("cash-")
            ? "Cash receipt undone"
            : "Confirmation undone",
        );
        candidatesUntrue();
        refreshAfterWrite();
      } catch (err) {
        const detail = accountingMessage(err);
        setUndoError({ key: ref.key, message: detail });
        error(UNDO_FAILED, detail);
        logger.error(`accounting undo failed ${ref.key}`, {}, err as Error);
      }
    });

  const earlierShown = doneDay !== null && activeTab === "done";
  const linkedIgnored = (
    <LinkedIgnoredSection
      version={version}
      setAsideLabel={setAsideLabel}
      locked={lock.locked}
      exclusive={lock.runWrite}
      onReopened={(linkUndone) => {
        // As in putBack above: only a link held money on an invoice.
        if (linkUndone) candidatesUntrue();
        refreshAfterWrite();
      }}
    />
  );
  const agentView =
    setAsideLabel !== null ? (
      <AgentChannelView
        label={setAsideLabel}
        data={agent.data}
        status={agent.status}
        onRetry={() => void agent.retry()}
        locked={lock.locked}
        exclusive={lock.runWrite}
        version={agentVersion}
        onChanged={() => {
          setVersion((v) => v + 1);
          refreshAfterWrite();
        }}
      />
    ) : null;
  const work =
    activeSituation && opened ? (
      <div
        data-testid="cc-work"
        className="mt-5 grid grid-cols-1 gap-4 items-start md:grid-cols-[344px_minmax(0,1fr)] md:gap-6"
      >
        <TransferList
          rows={rows}
          openedId={opened.txn_id}
          onOpen={(txnId) => {
            // Keep the transfer being written open.
            if (txnId !== opened.txn_id && lock.isFree()) setSelectedTxn(txnId);
          }}
        />
        <OpenedTransfer
          situation={activeSituation}
          item={opened}
          rowsCount={rows.length}
          candidates={shownCandidates}
          loading={candLoading || !fresh}
          failed={fresh && candFailed}
          pair={pair}
          nothing={nothing}
          pick={shownPick}
          company={companies.rows.find(
            (row) => row.key === (opened.company_key ?? "other"),
          )}
          setAsideLabel={setAsideLabel}
          locked={lock.locked || settling}
          isFree={lock.isFree}
          rowError={rowError?.txnId === opened.txn_id ? rowError.message : null}
          epoch={candEpoch}
          onInvoiceChanged={(message, invoiceId) => {
            // The list read again can sort this transfer elsewhere: it stays the open one.
            setSelectedTxn(opened.txn_id);
            refused.current.set(opened.txn_id, invoiceId);
            setRowError({ txnId: opened.txn_id, message });
            candidatesUntrue();
            void load();
          }}
          onRetry={() => {
            if (openedKey && onScreen()) void loadCandidates(opened, openedKey, onScreen);
          }}
          onChooseAnother={() => {
            if (onScreen()) setChooseAnotherTxn(opened.txn_id);
          }}
          onPick={(next) => {
            if (onScreen() && lock.isFree()) {
              setRowError(null);
              setPick(next);
            }
          }}
          onConfirmed={() => afterWrite(opened.txn_id)}
          onUndo={() =>
            undoConfirmation({
              key: `txn-${opened.txn_id}`,
              txnId: opened.txn_id,
            })
          }
          exclusive={async (write) => {
            if (
              !onScreen() ||
              !fresh ||
              pickRef.current !== pick ||
              pick?.group !== "open" ||
              pick.txnId !== opened.txn_id
            )
              return false;
            // A notice kept from an earlier attempt does not stay next to this one's answer;
            // an attempt the write lock refuses is no attempt and clears nothing.
            return lock.runWrite(() => {
              setRowError(null);
              return write();
            });
          }}
          onLink={link}
          onSkip={() => {
            if (!lock.isFree() || !onScreen()) return;
            setSelectedTxn(followingTransfer(rows, opened.txn_id));
          }}
          onClassify={(reason, setAside) => {
            if (onScreen()) sendClassification(opened.txn_id, reason, setAside);
          }}
        />
      </div>
    ) : null;

  return (
    <div className="cc-root flex flex-col">
      <BankStatementUpload
        title="Accounting"
        status={status}
        hideTrigger={view === "dayone"}
        action={
          onRecordCash && (
            <button
              type="button"
              data-testid="cc-record-cash"
              className={CC_SECONDARY}
              onClick={onRecordCash}
            >
              <span aria-hidden="true" className="md:hidden">
                + Cash
              </span>
              <span className="max-md:sr-only">Record cash received</span>
            </button>
          )
        }
        locked={lock.locked}
        exclusive={lock.runWrite}
        selectedCompany={selectedCompany}
        onRecognised={(key) => {
          if (key !== undefined && lock.isFree()) setCompany(key);
        }}
        onImported={(key) => {
          if (key !== undefined) setCompany(key);
          void bankDate.reload();
          refreshAfterWrite();
        }}
      />
      <CompanyStrip
        companies={companies}
        selected={company}
        locked={lock.locked}
        foldOnPhone
        onSelect={(key) => {
          if (lock.isFree()) setCompany(key);
        }}
      />
      {(view !== "dayone" || setAsideLabel !== null) && (
        <ReconciliationTabs
          active={activeTab}
          count={rows.length}
          loaded={items.length > 0 || loadStatus === "ok"}
          done={done}
          doneUnavailable={unavailable}
          otherDay={earlierShown}
          agentLabel={setAsideLabel}
          agentCount={
            agent.data
              ? agent.data.totals.set_aside_count +
                (agent.data.invoices_count ?? agent.data.invoices.length)
              : null
          }
          onSelect={(tab) => {
            if (opened) setSelectedTxn(opened.txn_id);
            // "Done today" opens on today: leaving the tab puts the day back, and a refusal
            // shown on the day she leaves goes with it (a refusal is kept by its row's key, and
            // one transfer can have a row on both days). Not under a running write, whose
            // answer belongs to the day it was asked on.
            if (tab !== "done" && !lock.locked && doneDay !== null) {
              setUndoError(null);
              setDoneDay(null);
            }
            setSelectedTab(tab);
          }}
          onOpenMoneyOut={onOpenOutgoings}
        />
      )}
      {activeTab === "todo" && (
        <p
          data-testid="cc-todo-summary"
          className="my-2 text-sm text-[var(--cc-tx-2)]"
        >
          {/* The list's own group headings, with their counts: on a phone the list scrolls inside
              its box, so this line is where all its groups are seen at once. */}
          {/* Each group stays whole on its line: the line breaks only between groups. */}
          {GROUP_KEYS.map(
            (key) => counts[key] > 0 && `${GROUP_TITLES[key]} (${counts[key]})`,
          )
            .filter((part): part is string => Boolean(part))
            .map((part, i) => (
              <Fragment key={part}>
                {i > 0 && " · "}
                <span className="whitespace-nowrap">{part}</span>
              </Fragment>
            ))}
        </p>
      )}
      <ReconciliationBody
        view={view}
        work={work}
        bankDate={bankDate}
        hasPartialExport={hasPartialExport}
        companyEmpty={{
          name: selectedCompany?.company_name ?? null,
          waiting: items.length - rows.length,
        }}
        done={earlierShown ? earlierDone.data : done}
        doneStatus={
          earlierShown
            ? earlierDone.unavailable
              ? "failed"
              : earlierDone.status
            : doneStatus
        }
        doneUnavailable={unavailable}
        dayNav={{
          ...dayNav,
          locked: lock.locked,
          onChange: (d) => {
            setUndoError(null);
            setDoneDay(d);
          },
        }}
        linkedIgnored={linkedIgnored}
        agent={agentView}
        onRetryInbox={() => void load()}
        onRetryDone={() =>
          void (earlierShown ? earlierDone.retry() : retryDone())
        }
        onShowDone={() => setSelectedTab("done")}
        onUpload={() => document.getElementById(BANK_FILE_INPUT_ID)?.click()}
        undo={{
          onUndo: (ref) => void undoConfirmation(ref),
          locked: lock.locked,
          error: undoError,
        }}
      />
      <ReconciliationMore onOpenCashout={onOpenCashout} />
    </div>
  );
}

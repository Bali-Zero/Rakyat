"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { Money } from "@balizero/core";
import { api } from "@/lib/api";
import {
  deleteEditorialEntry,
  editorialErrorMessage,
  getEditorialQueue,
  listEditorialEntries,
  reopenEditorialEntry,
  reviewEditorialEntry,
  type EditorialEntry,
  type EditorialEntryList,
  type EditorialQueue,
} from "@/lib/api/hr/editorial";
import { bonusDayLabel } from "@/lib/hr/bonus-run-format";
import {
  editorialDate,
  editorialMonthLabel,
  editorialMonths,
  KIND_LABEL,
  memberLabel,
  ORIGIN_LABEL,
  runLabel,
} from "@/lib/hr/editorial-format";
import { useEditorialAccess } from "@/lib/hr/use-editorial-access";
import { useSentDecisions } from "../bonuses/_components/editorial-queue";
import { witaToday } from "../bonuses/_components/manual-bonus-form";
import { BulkPasteDrawer, type DrawerTab } from "./_components/BulkPasteDrawer";
import {
  EntryDecision,
  EntryReopen,
  type EntryDecisionBody,
} from "./_components/entry-decision";
import { EntryDialog } from "./_components/entry-dialog";
import {
  BTN_PRIMARY,
  BTN_SECONDARY,
  CARD,
  EntryActions,
  EntryBonus,
  EntryStatusPill,
  FIELD,
  ProofLink,
} from "./_components/entry-ui";

function Kpi({
  label,
  value,
  hint,
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
}) {
  return (
    <div className="rounded-xl border p-4" style={CARD}>
      <p className="text-sm text-[var(--bz-text-2)]">{label}</p>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {hint && <p className="mt-1 text-xs text-[var(--bz-text-2)]">{hint}</p>}
    </div>
  );
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export default function EditorialPage() {
  const { access, loaded: accessLoaded, failed } = useEditorialAccess();
  const allowed = access.can_contribute || access.can_review;
  const today = witaToday();
  const months = editorialMonths(today);

  const [month, setMonth] = useState(months[0]);
  const [data, setData] = useState<EditorialEntryList | null>(null);
  const [loadError, setLoadError] = useState("");
  const [memberId, setMemberId] = useState<string | null>(null);
  const [profileFailed, setProfileFailed] = useState(false);
  const [dialog, setDialog] = useState<{ entry: EditorialEntry | null } | null>(
    null,
  );
  const [drawer, setDrawer] = useState<DrawerTab | null>(null);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const request = useRef(0);
  // A reviewer decides in the rows: the month's queue supplies the rates.
  const [queue, setQueue] = useState<{
    month: string;
    data: EditorialQueue;
  } | null>(null);
  const [queueFailed, setQueueFailed] = useState(false);
  const queueRequest = useRef(0);
  const sentDecisions = useSentDecisions();
  const [saving, setSaving] = useState<ReadonlySet<string>>(() => new Set());
  // A mutation outlives the render that started it: it refreshes the month on screen NOW.
  const selectedMonth = useRef(month);
  selectedMonth.current = month;

  // A reviewer's list holds other people's rows, so ownership needs the signed-in id.
  // Anyone else is only ever sent their own.
  const loadProfile = useCallback(() => {
    setProfileFailed(false);
    api
      .getProfile()
      .then((user) => setMemberId(String(user.id)))
      .catch(() => setProfileFailed(true));
  }, []);

  useEffect(() => {
    if (access.can_review) loadProfile();
  }, [access.can_review, loadProfile]);

  const load = useCallback(async (target: string) => {
    const mine = ++request.current;
    setLoadError("");
    try {
      const next = await listEditorialEntries({ month: target });
      if (mine === request.current) setData(next);
    } catch (err) {
      if (mine !== request.current) return;
      setData(null);
      setLoadError(editorialErrorMessage(err, "Could not load the entries."));
    }
  }, []);

  useEffect(() => {
    if (allowed) void load(month);
  }, [allowed, month, load]);

  const loadQueue = useCallback(async (target: string) => {
    const mine = ++queueRequest.current;
    setQueueFailed(false);
    try {
      const next = await getEditorialQueue(target);
      if (mine === queueRequest.current)
        setQueue({ month: target, data: next });
    } catch {
      if (mine !== queueRequest.current) return;
      setQueue(null);
      setQueueFailed(true);
    }
  }, []);

  const canReview = access.can_review;
  useEffect(() => {
    if (canReview) void loadQueue(month);
  }, [canReview, month, loadQueue]);

  const refresh = useCallback(() => {
    void load(selectedMonth.current);
    if (canReview) void loadQueue(selectedMonth.current);
  }, [load, loadQueue, canReview]);

  const decide = async (entry: EditorialEntry, body: EntryDecisionBody) => {
    const key = `${entry.id}:${entry.version}`;
    sentDecisions.mark(key, true);
    setSaving((prev) => new Set(prev).add(key));
    let decided = false;
    try {
      const updated = await reviewEditorialEntry(entry.id, {
        ...body,
        version: entry.version,
      });
      decided = true;
      setData(
        (prev) =>
          prev && {
            ...prev,
            items: prev.items.map((i) => (i.id === updated.id ? updated : i)),
          },
      );
      toast.success(
        body.decision === "rejected"
          ? "Entry rejected"
          : "Approved and booked in the bonus ledger",
      );
    } catch (err) {
      toast.error(editorialErrorMessage(err));
    }
    setSaving((prev) => {
      const next = new Set(prev);
      next.delete(key);
      return next;
    });
    await load(selectedMonth.current);
    if (!decided) sentDecisions.mark(key, false);
  };

  const reopen = async (entry: EditorialEntry) => {
    const key = `${entry.id}:${entry.version}`;
    setSaving((prev) => new Set(prev).add(key));
    try {
      const updated = await reopenEditorialEntry(entry.id, entry.version);
      setData(
        (prev) =>
          prev && {
            ...prev,
            items: prev.items.map((i) => (i.id === updated.id ? updated : i)),
          },
      );
      toast.success("Entry reopened: decide it again");
    } catch (err) {
      toast.error(editorialErrorMessage(err));
    }
    setSaving((prev) => {
      const next = new Set(prev);
      next.delete(key);
      return next;
    });
    await load(selectedMonth.current);
    if (canReview) void loadQueue(selectedMonth.current);
  };

  const showMonth = (publishedOn: string) => {
    const target = publishedOn.slice(0, 7);
    if (target === selectedMonth.current || !months.includes(target)) refresh();
    else setMonth(target);
  };

  const remove = async (entry: EditorialEntry) => {
    setDeleting(true);
    try {
      await deleteEditorialEntry(entry.id);
      toast.success("Entry deleted");
    } catch (err) {
      toast.error(editorialErrorMessage(err, "Could not delete the entry."));
    } finally {
      setDeleting(false);
      setConfirmId(null);
      refresh();
    }
  };

  if (!accessLoaded) {
    return <p className="text-sm text-[var(--bz-text-2)]">Loading…</p>;
  }
  if (!allowed) {
    return (
      <p role="alert" className="text-sm text-[var(--bz-text-2)]">
        {failed
          ? "Could not check your access to Editorial. Reload the page to try again."
          : "You do not have access to Editorial."}
      </p>
    );
  }

  const current = data?.month === month ? data : null;
  const rates = queue?.month === month ? queue.data.rates : null;
  const shortMonth = editorialMonthLabel(month, true).split(" ")[0];
  const showMember = access.can_review;
  const actionProps = (entry: EditorialEntry) => ({
    entry,
    owned:
      access.can_contribute &&
      (!access.can_review || entry.team_member_id === memberId),
    confirming: confirmId === entry.id,
    busy: deleting,
    onEdit: (target: EditorialEntry) => setDialog({ entry: target }),
    onAskDelete: setConfirmId,
    onDelete: remove,
  });

  const actions = (entry: EditorialEntry) => {
    const key = `${entry.id}:${entry.version}`;
    const isSaving = saving.has(key);
    const decidable =
      canReview &&
      memberId !== null &&
      entry.status === "pending" &&
      entry.team_member_id !== memberId &&
      (isSaving || !sentDecisions.sent.has(key));
    const changeable =
      canReview &&
      memberId !== null &&
      entry.team_member_id !== memberId &&
      current?.run.closed === false &&
      (entry.status === "approved" ||
        (entry.status === "rejected" && entry.decision === "rejected"));
    if (changeable) {
      return <EntryReopen entry={entry} saving={isSaving} onReopen={reopen} />;
    }
    return decidable ? (
      <EntryDecision
        entry={entry}
        rates={rates}
        saving={isSaving}
        onDecide={decide}
      />
    ) : (
      <EntryActions {...actionProps(entry)} />
    );
  };

  return (
    <div className="space-y-5" style={{ color: "var(--bz-text-1)" }}>
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Editorial Recap</h1>
          <p className="text-sm text-[var(--bz-text-2)]">
            Articles &amp; carousels linked to HR Bonus Ledger
          </p>
        </div>
        <div className="flex flex-col items-start gap-2 md:items-end">
          <select
            aria-label="Month"
            value={month}
            onChange={(e) => {
              setConfirmId(null);
              setMonth(e.target.value);
            }}
            className="rounded-xl border px-3 py-2 text-sm"
            style={FIELD}
          >
            {months.map((key) => (
              <option key={key} value={key}>
                {editorialMonthLabel(key)}
              </option>
            ))}
          </select>
          {access.can_contribute && (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className={BTN_SECONDARY}
                onClick={() => setDrawer("import")}
              >
                Import News / WR2
              </button>
              <button
                type="button"
                className={BTN_SECONDARY}
                onClick={() => setDrawer("paste")}
              >
                Paste from Excel
              </button>
              <button
                type="button"
                className={`${BTN_PRIMARY} inline-flex items-center gap-1`}
                onClick={() => setDialog({ entry: null })}
              >
                <Plus size={14} aria-hidden="true" />
                Add Entry
              </button>
            </div>
          )}
        </div>
      </header>

      {loadError && (
        <div role="alert" className="space-y-2 text-sm">
          <p className="text-[var(--state-danger)]">{loadError}</p>
          <button
            type="button"
            className={BTN_SECONDARY}
            onClick={() => refresh()}
          >
            Try again
          </button>
        </div>
      )}
      {!current && !loadError && (
        <p className="text-sm text-[var(--bz-text-2)]">Loading…</p>
      )}

      {current && (
        <>
          <div
            data-testid="editorial-summary-mobile"
            className="flex flex-wrap items-center justify-between gap-2 rounded-xl border p-3 text-sm md:hidden"
            style={CARD}
          >
            <span>
              {shortMonth} Approved:{" "}
              <Money
                value={current.totals.approved_idr}
                className="font-semibold"
              />
            </span>
            <span className="text-[var(--state-warning)]">
              {current.totals.pending_count} Pending
            </span>
            <span className="w-full text-xs text-[var(--bz-text-2)]">
              Bonus run: {runLabel(current.run)}
            </span>
          </div>

          <div
            data-testid="editorial-kpis"
            className="hidden gap-3 md:grid md:grid-cols-2 xl:grid-cols-4"
          >
            <Kpi
              label="Approved Bonus"
              value={<Money value={current.totals.approved_idr} />}
              hint={`In ${shortMonth} bonus run`}
            />
            <Kpi
              label="Pending Review"
              value={plural(current.totals.pending_count, "item")}
              hint="Awaiting admin"
            />
            <Kpi
              label="Published"
              value={`${plural(current.totals.articles, "Article")} · ${plural(current.totals.carousels, "Carousel")}`}
            />
            <Kpi
              label="Bonus Run Status"
              value={
                <span
                  className="inline-block rounded-full px-3 py-1 text-sm font-semibold"
                  style={{
                    color: current.run.closed
                      ? "var(--bz-text-2)"
                      : "var(--state-success)",
                    background: `color-mix(in srgb, ${current.run.closed ? "var(--bz-text-2)" : "var(--state-success)"} 14%, transparent)`,
                  }}
                >
                  {runLabel(current.run)}
                </span>
              }
              hint={
                current.run.closed
                  ? "No new or changed entries"
                  : `Run approval opens ${bonusDayLabel(current.run.approval_opens_on)}`
              }
            />
          </div>

          {access.can_review && profileFailed && memberId === null && (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4 text-sm"
              style={CARD}
            >
              <span>
                Your profile could not be loaded, so decisions and your own
                entries cannot be acted on yet.
              </span>
              <button
                type="button"
                className={BTN_SECONDARY}
                onClick={loadProfile}
              >
                Retry
              </button>
            </div>
          )}
          {access.can_review && queueFailed && (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4 text-sm"
              style={CARD}
            >
              <span>The bonus rates could not be loaded.</span>
              <button
                type="button"
                className={BTN_SECONDARY}
                onClick={() => void loadQueue(selectedMonth.current)}
              >
                Retry
              </button>
            </div>
          )}
          {current.items.length === 0 ? (
            <p
              className="rounded-xl border p-8 text-center text-sm text-[var(--bz-text-2)]"
              style={CARD}
            >
              No entries for {editorialMonthLabel(month)}.
            </p>
          ) : (
            <>
              <div
                className="hidden overflow-x-auto rounded-xl border md:block"
                style={CARD}
              >
                <table
                  aria-label="Editorial entries"
                  className="w-full text-sm"
                >
                  <thead>
                    <tr className="text-left text-xs uppercase text-[var(--bz-text-2)]">
                      {[
                        "Date",
                        "Type & Source",
                        "Title",
                        "Proof",
                        "Status",
                        "Bonus",
                        "Action",
                      ].map((h) => (
                        <th key={h} scope="col" className="px-3 py-3">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {current.items.map((entry) => (
                      <tr
                        key={entry.id}
                        className="border-t border-[var(--bz-border)]"
                      >
                        <td className="whitespace-nowrap px-3 py-3 tabular-nums">
                          {editorialDate(entry.published_on)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-3">
                          {KIND_LABEL[entry.kind]} ·{" "}
                          {ORIGIN_LABEL[entry.origin]}
                        </td>
                        <td className="min-w-48 break-words px-3 py-3">
                          {entry.title}
                          {showMember && (
                            <span className="block text-xs text-[var(--bz-text-2)]">
                              {memberLabel(entry.member_name)}
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          <ProofLink href={entry.proof_url} />
                        </td>
                        <td className="px-3 py-3">
                          <EntryStatusPill entry={entry} />
                        </td>
                        <td className="whitespace-nowrap px-3 py-3">
                          <EntryBonus entry={entry} />
                        </td>
                        <td className="px-3 py-3">{actions(entry)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <ul
                aria-label="Editorial entry cards"
                className="space-y-3 md:hidden"
              >
                {current.items.map((entry) => (
                  <li
                    key={entry.id}
                    className="space-y-2 rounded-xl border p-4 text-sm"
                    style={CARD}
                  >
                    <div>
                      <p className="break-words text-base font-semibold">
                        {entry.title}
                      </p>
                      <p className="text-[var(--bz-text-2)]">
                        {KIND_LABEL[entry.kind]} · {ORIGIN_LABEL[entry.origin]}{" "}
                        · {editorialDate(entry.published_on)}
                        {showMember && ` · ${memberLabel(entry.member_name)}`}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="flex items-center gap-2">
                        <EntryStatusPill entry={entry} />
                        {entry.approved_idr != null && (
                          <EntryBonus entry={entry} />
                        )}
                      </span>
                      <ProofLink href={entry.proof_url} label="Open proof →" />
                    </div>
                    {actions(entry)}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}

      {dialog && (
        <EntryDialog
          entry={dialog.entry}
          today={today}
          onClose={() => setDialog(null)}
          onSaved={(publishedOn) => {
            setDialog(null);
            showMonth(publishedOn);
          }}
          onStale={() => {
            setDialog(null);
            refresh();
          }}
        />
      )}
      {drawer && (
        <BulkPasteDrawer
          initialTab={drawer}
          today={today}
          onClose={() => {
            setDrawer(null);
            refresh();
          }}
          onSaved={(publishedOn) => {
            setDrawer(null);
            showMonth(publishedOn);
          }}
        />
      )}
    </div>
  );
}

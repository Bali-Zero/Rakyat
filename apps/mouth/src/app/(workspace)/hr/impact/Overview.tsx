import React from "react";
import {
  ArrowRight,
  CalendarDays,
  ChevronDown,
  Clock3,
  LockKeyhole,
  ShieldCheck,
} from "lucide-react";
import { ImpactScene } from "./ImpactScene";
import {
  at,
  dateLabel,
  monthLabel,
  money,
  type Statement,
} from "./impact-types";
import s from "./impact.module.css";

function findNext(data: Statement) {
  const all = data.groups.flatMap((g) => g.items);
  if (data.award.state !== "missing") all.push(data.award);
  const priority = data.owner
    ? ["disputed", "changed", "observed", "pending", "unavailable"]
    : data.automatic
      ? ["rejected", "observed", "unavailable"]
      : ["rejected", "missing"];
  for (const state of priority) {
    const item = all.find(
      (i) => i.state === state && i.actions.length > 0 && !i.moved,
    );
    if (item) return item;
  }
  return null;
}
function reveal(key: string) {
  const item = document.getElementById("metric-" + key);
  const parent = item?.closest("details");
  if (parent) parent.open = true;
  item?.focus({ preventScroll: true });
  item?.scrollIntoView({ block: "start" });
}

function reviewStatus(data: Statement, live: boolean) {
  if (data.amount !== null) {
    if (live) return "Owner-confirmed · " + money(data.amount);
    return data.can_sign ? "Ready for sign-off" : "Verified by owner";
  }
  if (live && data.provisional != null) return "Awaiting owner confirmation";
  if (data.pending) return null;
  return data.owner ? "Check the sources" : "What counts this month";
}

function missingLabel(data: Statement) {
  if (!data.missing) return "";
  if (data.automatic) return data.missing + " not linked";
  return data.missing === 1
    ? "1 needs evidence"
    : data.missing + " need evidence";
}

export function Overview({
  data,
  navigate,
  sign,
}: {
  data: Statement;
  navigate: (month: string) => void;
  sign: () => void;
}) {
  const preview = data.view_only;
  const observer = data.observer;
  const signed = Boolean(data.signed_at);
  const linked = data.bonus_enabled || data.bonus;
  const posted = signed && data.bonus;
  const live = !!data.checked_at && !signed;
  const total = live ? (data.provisional ?? null) : data.amount;
  const next = signed || preview || observer ? null : findNext(data);
  const held = data.groups.some((g) =>
    g.items.some((i) => ["disputed", "changed", "pending"].includes(i.state)),
  );
  const status = reviewStatus(data, live);
  const coverage = [
    data.automatic ? data.automatic + " automatic" : "",
    missingLabel(data),
    data.unconfigured
      ? data.unconfigured === 1
        ? "1 needs an agreed target"
        : data.unconfigured + " need an agreed target"
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
  const title = preview
    ? "Monthly limit"
    : live
      ? "Estimate so far"
      : signed && data.checked_at
        ? posted || (observer && linked && data.amount)
          ? "Signed monthly bonus"
          : linked
            ? "No monthly bonus"
            : "Signed estimate"
        : "Verified estimate";
  const noValue = signed
    ? "No verified amount"
    : !live
      ? "Not verified yet"
      : held
        ? "Under review"
        : "Waiting for data";
  return (
    <>
      <header className={s.heading}>
        <div>
          <h1>{data.owner && !preview ? "Review impact" : "My impact"}</h1>
          <span className={s.kicker}>
            <LockKeyhole aria-hidden size={14} />
            {linked ? "Private pilot" : "Private simulation"} ·{" "}
            {data.owner
              ? preview
                ? "Owner view"
                : "Owner review"
              : observer
                ? "Read only"
                : "Member view"}
          </span>
        </div>
        <label className={s.month}>
          <CalendarDays size={17} aria-hidden />
          <select
            aria-label="Month"
            disabled={preview}
            value={data.month}
            onChange={(e) => navigate(e.target.value)}
          >
            {data.months.map((m) => (
              <option value={m} key={m}>
                {monthLabel(m)}
              </option>
            ))}
          </select>
          {!preview && <ChevronDown size={16} aria-hidden />}
        </label>
      </header>
      <section className={s.hero} aria-label={title}>
        <div className={s.landscape}>
          <ImpactScene />
          <div className={s.balance}>
            <span className={s.kicker}>{title}</span>
            <div className={s.figure} aria-live="polite" aria-atomic="true">
              {preview
                ? money(data.cap)
                : total === null
                  ? noValue
                  : money(total)}
            </div>
            {preview ? (
              <span className={s.caption}>
                Across six areas · separate innovation award
              </span>
            ) : (
              <>
                {total !== null && (
                  <progress
                    aria-label={
                      live
                        ? "Estimated share of monthly limit"
                        : "Verified share of monthly limit"
                    }
                    value={total}
                    max={data.cap}
                  />
                )}
                <span>
                  Monthly limit <b>{money(data.cap)}</b>
                </span>
                <span className={s.period}>
                  <span>
                    {dateLabel(data.period[0])} – {dateLabel(data.period[1])}
                  </span>
                  <span>
                    {signed
                      ? "Signed"
                      : data.closed
                        ? "Period ended"
                        : "In progress"}
                  </span>
                </span>
              </>
            )}
          </div>
        </div>
        <div className={s.next}>
          {preview ? (
            <div>
              <b>View only</b>
              <p>Open an area to see the targets, examples and amounts.</p>
              <p>
                The 90-day pilot has not started. Team activity earns no
                individual credit.
              </p>
            </div>
          ) : observer ? (
            <div>
              <b>Read-only summary</b>
              <p>
                {data.signed_at
                  ? "Signed off by the owner."
                  : "Awaiting owner sign-off."}{" "}
                Only the owner and member can review evidence.
              </p>
            </div>
          ) : data.signed_at ? (
            <div>
              <b className={s.kicker}>
                <ShieldCheck size={18} aria-hidden />
                Month signed off
              </b>
              <p>{at(data.signed_at)} · This statement is locked.</p>
              {posted && (
                <p>
                  My impact · {monthLabel(posted.month)} bonus ·{" "}
                  {money(posted.amount_idr)}
                  {" · "}
                  {posted.status === "paid"
                    ? "Paid"
                    : posted.status === "reversed"
                      ? "Reversed"
                      : "Approved, awaiting payment"}
                  {posted.run && posted.run !== posted.month
                    ? " · " + monthLabel(posted.run) + " run"
                    : ""}
                </p>
              )}
            </div>
          ) : (
            <>
              <div className={s.review}>
                <b>{status ?? data.pending + " awaiting review"}</b>
                {status && data.pending > 0 && (
                  <p>{data.pending} awaiting review</p>
                )}
                {coverage && <p>{coverage}</p>}
              </div>
              {data.can_sign ? (
                <button className={s.primary} onClick={sign}>
                  {data.bonus ? "Review and add bonus" : "Sign off month"}{" "}
                  <ArrowRight size={16} aria-hidden />
                </button>
              ) : next ? (
                <button
                  type="button"
                  aria-controls={"metric-" + next.key}
                  className={s.primary}
                  onClick={() => reveal(next.key)}
                >
                  {data.owner
                    ? "Review"
                    : next.reading
                      ? "View"
                      : next.state === "rejected"
                        ? "Correct"
                        : "Add evidence"}{" "}
                  · {next.title}
                  <ArrowRight size={16} aria-hidden />
                </button>
              ) : (
                <p>
                  {data.owner
                    ? data.closed
                      ? data.automatic
                        ? "Check unlinked measures and any exceptions."
                        : "Waiting for evidence from the member."
                      : "Only results you verify after the period ends can be signed off."
                    : data.automatic
                      ? "Measurements update automatically when sources are linked."
                      : "Check the review history for each result."}
                </p>
              )}
            </>
          )}
        </div>
      </section>
      <div className={s.note}>
        {live && data.checked_at && (
          <small>
            <Clock3 size={14} aria-hidden />
            <span>
              Checked {at(data.checked_at)} · Refreshes every minute while
              visible
            </span>
          </small>
        )}
        <p>
          {preview
            ? "These limits explain the rules. No bonus has been assigned. Evidence and sign-off are disabled."
            : linked
              ? "Only the verified monthly amount enters the bonus register at owner sign-off. Salary stays unchanged. The innovation award is separate."
              : "90-day simulation only. No payment or change to salary. The owner signs off each month."}
        </p>
      </div>
    </>
  );
}

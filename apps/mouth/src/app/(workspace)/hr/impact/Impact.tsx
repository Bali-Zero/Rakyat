"use client";

import React, { useState } from "react";
import {
  ArrowRight,
  ChevronDown,
  ClipboardCheck,
  Clock3,
  Gauge,
  Lightbulb,
  LockKeyhole,
  MessagesSquare,
  ShieldCheck,
  Users,
  Sparkles,
} from "lucide-react";
import { EvidenceDialog } from "./EvidenceDialog";
import {
  actions,
  at,
  dateLabel,
  money,
  monthLabel,
  stateLabel,
  type Action,
  type Context,
  type Group,
  type Measure,
  type Save,
  type Statement,
} from "./impact-types";
import s from "./impact.module.css";

const icons: Record<string, typeof Clock3> = {
  time: Clock3,
  customers: Users,
  protection: ShieldCheck,
  experience: MessagesSquare,
  reliability: Gauge,
  initiative: Lightbulb,
};
type Selection = { action: Action; item?: Measure };

function goals(item: Measure) {
  if (item.state === "unconfigured")
    return "Baseline and target still to be agreed";
  if (item.target)
    return (
      "Baseline " +
      item.target[0] / 100 +
      "% · Target " +
      item.target[1] / 100 +
      "%"
    );
  return null;
}

function Level({ item }: { item: Measure }) {
  const value = item.observed;
  return (
    <>
      <p>{item.measure}</p>
      {goals(item) && <p className={s.tip}>{goals(item)}</p>}
      <div className={s.levels}>
        {item.steps.map(([threshold, amount]) => (
          <span key={threshold}>
            {item.unit === "IDR"
              ? money(threshold)
              : item.unit
                ? threshold + " " + item.unit
                : "When met"}
            <ArrowRight size={14} aria-label="earns" />
            <b>{money(amount)}</b>
          </span>
        ))}
      </div>
      {item.steps.length > 1 && (
        <small>Only the highest step reached counts.</small>
      )}
      {item.rates && (
        <p>
          Sample rate · {item.rates[0]} before, {item.rates[1]} now (rounded)
        </p>
      )}
      {value !== null && (
        <p>
          <b>Measured</b> ·{" "}
          {item.unit === "IDR"
            ? money(value)
            : item.unit
              ? value + " " + item.unit
              : value
                ? "Requirement met"
                : "Requirement not met"}
        </p>
      )}
      <p>
        <b>Example</b> · {item.example}
      </p>
      <p>
        <b>Evidence needed</b> · {item.evidence}
      </p>
    </>
  );
}

function Detail({
  item,
  open,
  signed,
}: {
  item: Measure;
  open: (v: Selection) => void;
  signed: boolean;
}) {
  return (
    <article className={s.detail} id={"metric-" + item.key} tabIndex={-1}>
      <div className={s.between}>
        <h3>{item.title}</h3>
        <span className={s.state} data-state={item.state}>
          {stateLabel[item.state]}
          {item.amount !== null ? " · " + money(item.amount) : ""}
        </span>
      </div>
      <Level item={item} />
      {item.source && (
        <p>
          Source · <b>{item.source}</b>
        </p>
      )}
      {item.values && (
        <details className={s.history}>
          <summary>Reported figures</summary>
          {Object.entries(item.fields).map(([key, label]) => (
            <div key={key} className={s.between}>
              <span>{label}</span>
              <b>{item.values?.[key].toLocaleString("en-GB")}</b>
            </div>
          ))}
        </details>
      )}
      {item.history.length > 0 && (
        <details className={s.history}>
          <summary>Review history ({item.history.length})</summary>
          <ol>
            {item.history.map((h) => (
              <li key={h.revision}>
                <span>
                  {h.by} · {stateLabel[h.state]}
                </span>
                <br />
                {h.reason}
                <small>{at(h.at)}</small>
              </li>
            ))}
          </ol>
        </details>
      )}
      {!signed && item.actions.length > 0 && (
        <div className={s.buttons}>
          {item.actions.map((action, i) => (
            <button
              key={action}
              className={i === 0 && action !== "reject" ? s.primary : undefined}
              onClick={() => open({ action, item })}
            >
              {action === "submit" &&
              (item.state === "rejected" || item.state === "pending")
                ? "Submit correction"
                : actions[action]}
            </button>
          ))}
        </div>
      )}
    </article>
  );
}

function areaLabel(group: Group) {
  if (group.amount !== null) return money(group.amount);
  const states = group.items.map((i) => i.state);
  if (states.includes("disputed")) return stateLabel.disputed;
  if (states.includes("pending")) return stateLabel.pending;
  if (states.includes("rejected")) return stateLabel.rejected;
  if (states.every((v) => v === "unconfigured")) return stateLabel.unconfigured;
  return stateLabel.missing;
}

function Activity({ context }: { context: Context | null | undefined }) {
  const fields = [
    ["handoffs", "WhatsApp handoffs"],
    ["matched_day", "Matched within a day"],
    ["matched", "CRM clients matched"],
    ["writers", "Clients messaging in the portal"],
    ["settled", "Paid cases reconciled"],
    ["dated_invoices", "Invoices with a paid date"],
  ] as const;
  return (
    <details className={s.box}>
      <summary>
        <span>Team activity · context only</span>
        <ChevronDown size={16} aria-hidden />
      </summary>
      <div className={s.detail}>
        <p>
          These totals never increase the estimate. A matched enquiry or paid
          invoice alone cannot prove a new customer or an individual
          contribution.
        </p>
        {context ? (
          <>
            <p>
              Compare {context.days} complete days per period. Handoffs have{" "}
              {context.handoff_days} days with a full day of follow-up.
            </p>
            <table>
              <thead>
                <tr>
                  <th scope="col">Starting</th>
                  {context.from.map((v) => (
                    <th key={v} scope="col">
                      {dateLabel(v)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {fields.map(([field, name]) => (
                  <tr key={field}>
                    <th scope="row">{name}</th>
                    {context.samples.map((a, i) => (
                      <td key={i}>{a[field]}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        ) : (
          <p>
            Comparison unavailable. Check the source and allow time for
            observations to mature.
          </p>
        )}
        <p>
          Use an independent source for attribution, staff feedback, elapsed
          time and performance. A code change proves delivery only.
        </p>
      </div>
    </details>
  );
}

function findNext(data: Statement) {
  const all = data.groups.flatMap((g) => g.items);
  if (data.award.state !== "missing") all.push(data.award);
  const priority = data.owner
    ? ["disputed", "pending"]
    : ["rejected", "missing"];
  for (const state of priority) {
    const item = all.find((i) => i.state === state && i.actions.length > 0);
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

export function Impact({
  data,
  navigate,
  save,
}: {
  data: Statement;
  navigate: (month: string) => void;
  save: Save;
}) {
  const [selected, pick] = useState<Selection | null>(null);
  const signed = Boolean(data.signed_at);
  const next = signed ? null : findNext(data);
  return (
    <div className={s.page} data-sentry-block="" data-private="">
      <header className={s.between}>
        <div>
          <span className={s.kicker}>
            <LockKeyhole size={14} aria-hidden />
            Private simulation · {data.owner ? "Owner review" : "Member view"}
          </span>
          <h1>{data.owner ? "Review impact" : "My impact"}</h1>
        </div>
        <label className={s.month}>
          <small>Month</small>
          <select
            value={data.month}
            aria-label="Month"
            onChange={(e) => navigate(e.target.value)}
          >
            {data.months.map((m) => (
              <option value={m} key={m}>
                {monthLabel(m)}
              </option>
            ))}
          </select>
        </label>
      </header>
      <section className={s.hero} aria-label="Verified estimate">
        <div>
          <span className={s.kicker}>
            <ClipboardCheck size={16} aria-hidden />
            Verified estimate
          </span>
          <div className={s.figure}>
            {data.amount === null
              ? signed
                ? "No verified amount"
                : "Not verified yet"
              : money(data.amount)}
          </div>
          <span>Monthly limit · {money(data.cap)}</span>
          <progress
            aria-label="Verified share of monthly limit"
            aria-hidden={data.amount === null}
            value={data.amount ?? 0}
            max={data.cap}
          />
          <small>
            {dateLabel(data.period[0])} – {dateLabel(data.period[1])} ·{" "}
            {signed ? "Signed" : data.closed ? "Period ended" : "In progress"}
          </small>
        </div>
        <div className={s.next}>
          {data.signed_at ? (
            <>
              <b>Month signed off</b>
              <p>{at(data.signed_at)} · This statement is locked.</p>
            </>
          ) : (
            <>
              <b>{data.pending} awaiting review</b>
              <p>
                {data.missing} need evidence · {data.unconfigured} need an
                agreed target
              </p>
              {data.can_sign ? (
                <button onClick={() => pick({ action: "sign" })}>
                  Sign off month <ArrowRight size={16} aria-hidden />
                </button>
              ) : next ? (
                <button onClick={() => reveal(next.key)}>
                  {data.owner
                    ? "Review"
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
                      ? "Waiting for evidence from the member."
                      : "Check sources now. Confirm results when the period ends."
                    : "Check the review history for each result."}
                </p>
              )}
            </>
          )}
        </div>
      </section>
      <p className={s.note}>
        90-day simulation only. No payment or change to salary. Only
        independently verified results count.
      </p>
      <section className={s.list} aria-label="Six monthly areas">
        {data.groups.map((g) => {
          const Icon = icons[g.name] ?? Lightbulb;
          const pending = g.items.filter((i) =>
            ["pending", "disputed"].includes(i.state),
          ).length;
          return (
            <details key={g.name} className={s.group}>
              <summary>
                <span className={s.badge}>
                  <Icon size={19} aria-hidden />
                </span>
                <span className={s.title}>
                  {g.title}
                  <small>
                    Up to {money(g.cap)}
                    {pending ? " · " + pending + " in review" : ""}
                  </small>
                </span>
                <span className={s.value}>{areaLabel(g)}</span>
                <ChevronDown className={s.chev} size={16} aria-hidden />
              </summary>
              {g.items.map((item) => (
                <Detail
                  key={item.key}
                  item={item}
                  open={pick}
                  signed={signed}
                />
              ))}
            </details>
          );
        })}
      </section>
      <details className={s.box}>
        <summary>
          <Sparkles size={18} aria-hidden />
          <span className={s.title}>
            Innovation award<small>One-off · Outside the monthly limit</small>
          </span>
          <span className={s.value}>
            {data.award.amount === null
              ? stateLabel[data.award.state]
              : money(data.award.amount)}
          </span>
          <ChevronDown size={16} aria-hidden />
        </summary>
        <Detail item={data.award} open={pick} signed={signed} />
      </details>
      {data.owner && <Activity context={data.context} />}
      <footer>
        Count a benefit only once, even across months. Ask for a review before
        the month is signed. Dates use Bali time.
      </footer>
      {selected && (
        <EvidenceDialog
          {...selected}
          data={data}
          save={save}
          dismiss={() => pick(null)}
        />
      )}
    </div>
  );
}

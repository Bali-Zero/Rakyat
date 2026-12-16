"use client";

import React, { useRef, useState } from "react";
import {
  ArrowRight,
  ChevronDown,
  Check,
  ChevronsDownUp,
  ChevronsUpDown,
  Clock3,
  Gauge,
  Lightbulb,
  MessagesSquare,
  ShieldCheck,
  Users,
  Sparkles,
} from "lucide-react";
import { Measurement, nextStep } from "./Measurement";
import { Overview } from "./Overview";
import { EvidenceDialog } from "./EvidenceDialog";
import {
  actions,
  at,
  dateLabel,
  money,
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
      item.target
        .slice(1)
        .map((goal) => goal / 100 + "%")
        .join(" and ")
    );
  return null;
}

function Level({ item, observer }: { item: Measure; observer?: boolean }) {
  const value = observer ? null : item.observed;
  const active =
    item.state === "verified"
      ? item.amount
      : item.state === "observed"
        ? item.provisional
        : null;
  return (
    <>
      <p>{item.measure}</p>
      {goals(item) && <p className={s.tip}>{goals(item)}</p>}
      <div className={s.levels}>
        {item.steps.map(([threshold, amount]) => (
          <span key={threshold} data-reached={amount === active}>
            {amount === active && <Check size={15} aria-label="Current step" />}
            <span>
              {item.unit === "IDR"
                ? money(threshold)
                : item.unit
                  ? threshold + " " + item.unit
                  : item.target && item.target.length > 2
                    ? "At " + item.target[threshold] / 100 + "%"
                    : "When met"}
            </span>
            <ArrowRight size={14} aria-label="earns" />
            <b>{money(amount)}</b>
          </span>
        ))}
      </div>
      {item.steps.length > 1 && (
        <small>Only the highest step reached counts.</small>
      )}
      {!observer && item.rates && (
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
                ? item.target && item.target.length > 2
                  ? "Goal of " + item.target[value] / 100 + "% met"
                  : "Requirement met"
                : "Requirement not met"}
        </p>
      )}
      <div className={s.guidance}>
        <p>
          <b>Evidence needed</b> {item.evidence}
        </p>
        <p>
          <b>Example</b> {item.example}
        </p>
      </div>
    </>
  );
}

function Detail({
  item,
  open,
  signed,
  viewOnly,
  observer,
  checked,
}: {
  item: Measure;
  open: (v: Selection) => void;
  signed: boolean;
  viewOnly?: boolean;
  observer?: boolean;
  checked?: string;
}) {
  return (
    <article className={s.detail} id={"metric-" + item.key} tabIndex={-1}>
      <div className={s.between}>
        <h3>{item.title}</h3>
        <span className={s.state} data-state={item.state}>
          {viewOnly ? "Not scored" : resultLabel(item.state, signed)}
          {item.amount !== null
            ? " · " + money(item.amount)
            : item.provisional != null
              ? " · " + money(item.provisional)
              : ""}
        </span>
      </div>
      {observer ? null : viewOnly ? (
        item.source_name && (
          <p className={s.tip}>
            {item.related
              ? item.related + " recorded for the team this month."
              : "Source · " + item.source_name}
          </p>
        )
      ) : (
        <Measurement item={item} signed={signed} checked={checked} />
      )}
      <Level item={item} observer={observer} />
      {!observer && item.source && (
        <p>
          Source · <b>{item.source}</b>
        </p>
      )}
      {!observer && item.values && (
        <details className={s.history}>
          <summary>
            {item.reading ? "What was measured" : "Reported figures"}
          </summary>
          {Object.entries(item.fields).map(([key, label]) => (
            <div key={key} className={s.between}>
              <span>{label}</span>
              <b>
                {item.values?.[key]?.toLocaleString("en-GB") ?? "Unavailable"}
              </b>
            </div>
          ))}
        </details>
      )}
      {!observer && item.correction && (
        <p className={s.tip}>{item.correction}</p>
      )}
      {!observer && item.history.length > 0 && (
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
      {!viewOnly && !observer && !signed && item.actions.length > 0 && (
        <div className={s.buttons}>
          {item.actions.map((action, i) => (
            <button
              key={action}
              className={
                i === 0 &&
                action !== "reject" &&
                !(action === "submit" && item.source_name)
                  ? s.primary
                  : undefined
              }
              onClick={() => open({ action, item })}
            >
              {action === "submit" &&
              !item.moved &&
              (item.state === "rejected" || item.state === "pending")
                ? "Submit correction"
                : action === "submit" && item.source_name
                  ? "Add missing evidence"
                  : action === "verify" && item.reading
                    ? "Review measurement"
                    : actions[action]}
            </button>
          ))}
        </div>
      )}
    </article>
  );
}

function resultLabel(state: Measure["state"], signed: boolean) {
  return signed && state === "missing"
    ? "No evidence recorded"
    : stateLabel[state];
}

function areaLabel(group: Group, signed: boolean) {
  if (group.provisional != null) return money(group.provisional);
  if (group.amount !== null) return money(group.amount);
  const states = group.items.map((i) => i.state);
  if (states.includes("unavailable")) return stateLabel.unavailable;
  if (states.includes("changed")) return stateLabel.changed;
  if (states.includes("disputed")) return stateLabel.disputed;
  if (states.includes("pending")) return stateLabel.pending;
  if (states.includes("rejected")) return stateLabel.rejected;
  if (states.every((v) => v === "unconfigured")) return stateLabel.unconfigured;
  return resultLabel("missing", signed);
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
    <details className={s.team}>
      <summary>
        <span className={s.title}>Team activity · context only</span>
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

function UploadPreview({ data }: { data: Statement }) {
  const preview = data.usage_preview;
  if (
    !preview ||
    !data.owner ||
    data.observer ||
    data.view_only ||
    data.closed ||
    data.revision ||
    data.signed_at
  )
    return null;
  const { service, baseline, before, current } = preview;
  const label = service
    .replaceAll("_", " ")
    .replace(/^.|\b[a-z](?=\d)/g, (c) => c.toUpperCase());
  return (
    <section className={s.measurement} aria-label="Portal upload preview">
      <div className={s.between}>
        <b>Portal uploads · {label}</b>
        <small>Owner preview · Excluded from the bonus</small>
      </div>
      <p>
        <b>
          {current[0]} of {current[1]}
        </b>{" "}
        clients uploaded a document to a new case since{" "}
        {dateLabel(data.period[0])}. From {dateLabel(baseline[0])}{" "}
        {baseline[0].slice(0, 4)} to {dateLabel(baseline[1])}{" "}
        {baseline[1].slice(0, 4)}, {before[0]} of {before[1]} did so.
      </p>
      <small>
        Each client counts once across all portal upload paths. Check access and
        individual contribution before agreeing a target.
      </small>
    </section>
  );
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
  const viewOnly = data.view_only;
  const observer = data.observer;
  const signed = Boolean(data.signed_at);
  const groups = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);
  function disclosures() {
    return Array.from(
      groups.current?.querySelectorAll<HTMLDetailsElement>(
        ":scope > details",
      ) ?? [],
    );
  }
  function toggleAll() {
    for (const group of disclosures()) group.open = !expanded;
    setExpanded(!expanded);
  }
  return (
    <div className={s.page} data-sentry-block="" data-private="">
      <Overview
        data={data}
        navigate={navigate}
        sign={() => pick({ action: "sign" })}
      />
      <UploadPreview data={data} />
      <section aria-label="Six monthly areas">
        <div className={s.listTitle}>
          <h2>Monthly breakdown</h2>
          {!viewOnly && (
            <button
              type="button"
              aria-controls="monthly-areas"
              onClick={toggleAll}
            >
              {expanded ? (
                <ChevronsDownUp size={16} aria-hidden />
              ) : (
                <ChevronsUpDown size={16} aria-hidden />
              )}
              {expanded ? "Collapse all" : "Expand all"}
            </button>
          )}
        </div>
        <div ref={groups} id="monthly-areas" className={s.list}>
          {data.groups.map((g) => {
            const Icon = icons[g.name] ?? Lightbulb;
            const pending = g.items.filter((i) =>
              [
                "pending",
                "disputed",
                "changed",
                "observed",
                "unavailable",
              ].includes(i.state),
            ).length;
            const guide =
              !observer &&
              g.items.find(
                (i) => i.reading && i.state === "observed" && nextStep(i),
              );
            return (
              <details
                key={g.name}
                className={s.group}
                onToggle={() =>
                  setExpanded(disclosures().every((group) => group.open))
                }
              >
                <summary>
                  <span className={s.badge}>
                    <Icon size={19} aria-hidden />
                  </span>
                  <span className={s.title}>
                    <span>{g.title}</span>
                    <small>
                      Up to {money(g.cap)}
                      {pending ? " · " + pending + " in review" : ""}
                      {guide && (
                        <span className={s.nextStep}>{nextStep(guide)}</span>
                      )}
                    </small>
                  </span>
                  <span
                    className={s.value}
                    data-amount={
                      !viewOnly && (g.provisional != null || g.amount !== null)
                    }
                  >
                    {viewOnly
                      ? g.items.length === 1
                        ? "1 measure"
                        : g.items.length + " measures"
                      : areaLabel(g, signed)}
                  </span>
                  <ChevronDown className={s.chev} size={16} aria-hidden />
                </summary>
                {g.items.map((item) => (
                  <Detail
                    key={item.key}
                    item={item}
                    viewOnly={viewOnly}
                    observer={observer}
                    open={pick}
                    signed={signed}
                    checked={data.checked_at}
                  />
                ))}
              </details>
            );
          })}
        </div>
      </section>
      {data.extra && !viewOnly && (
        <p className={s.tip} data-testid="extra-step">
          Extra step · {money(data.extra.cap)} when workflows, passports,
          invitations, completion, usage and replies all reach their highest
          step ·{" "}
          {data.extra.amount
            ? "Earned"
            : data.extra.provisional
              ? "On track"
              : "Not reached"}
        </p>
      )}
      <details className={s.box}>
        <summary>
          <span className={s.badge}>
            <Sparkles size={19} aria-hidden />
          </span>
          <span className={s.title}>
            Innovation award<small>One-off · Outside the monthly limit</small>
          </span>
          <span
            className={s.value}
            data-amount={
              !viewOnly &&
              (data.award.provisional != null || data.award.amount !== null)
            }
          >
            {viewOnly
              ? "See levels"
              : data.award.provisional != null
                ? money(data.award.provisional)
                : data.award.amount === null
                  ? resultLabel(data.award.state, signed)
                  : money(data.award.amount)}
          </span>
          <ChevronDown className={s.chev} size={16} aria-hidden />
        </summary>
        <Detail
          item={data.award}
          viewOnly={viewOnly}
          observer={observer}
          open={pick}
          signed={signed}
          checked={data.checked_at}
        />
      </details>
      {data.owner && !observer && <Activity context={data.context} />}
      <footer>
        Count a benefit only once, even across months.{" "}
        {!viewOnly &&
          !signed &&
          !observer &&
          !data.owner &&
          "Ask for a review before the month is signed. "}
        Dates use Bali time.
      </footer>
      {!viewOnly && !observer && selected && (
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

"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  ArrowDownRight, ArrowUpRight, CheckCircle2, ChevronLeft, ChevronRight,
  LockKeyhole, ShieldCheck, X, ExternalLink, Timer, Users, HandCoins,
  CopyCheck, MousePointerClick, Gauge, Sprout,
} from "lucide-react";
import s from "./impact.module.css";

type Rule = { label: string; unit: string; goal: string; steps: [number, number][] };
type Proof = {
  id: number;
  start_day: number;
  pr: number;
  metric: string;
  state: "pending" | "verified" | "returned";
  digest: string;
  totals: number[];
  sizes: number[];
  amount: number;
  lift: number;
  observed: number;
  control: number;
  submitted_at: string;
  reviewed_at: string | null;
};
type Signal = {
  matched: number;
  writers: number;
  settled: number;
  handoffs: number;
  matched_day: number;
};
export type Statement = {
  owner: boolean;
  closed: boolean;
  month: string;
  current: string;
  version: string;
  rules: Record<string, Rule>;
  records: Proof[];
  signals: [Signal, Signal] | null;
  lag: number;
  days: [number, number];
};
type Evidence = {
  action: "verify" | "submit" | "return";
  metric: string;
  pr: number;
  rows: string;
  attested: boolean;
  record?: number;
  start_day: number;
};
type Props = { data: Statement; save: (e: Evidence) => Promise<void> };
const icons = {
  time: Timer, leads: Users, paid: HandCoins, quality: CopyCheck,
  portal: MousePointerClick, speed: Gauge, margin: Sprout,
};
const guides: Record<string, string> = {
  time: "Use active minutes per task, including corrections. Match task types and exclude waiting time.",
  leads: "Count one qualified prospect per eligible visitor. Check consent and CRM source. Exclude existing clients, staff, tests and bots.",
  paid: "Use a separate cohort of new prospects. Require a settled first invoice, no reversal and identical observation windows. Exclude enquiries already rewarded.",
  quality: "Use every eligible entry attempt. Confirm duplicates against the registry. At least ten baseline duplicates are required.",
  portal: "Use every eligible task started. Count a completion only if no staff intervention was needed within the agreed window.",
  speed: "Count every eligible client card opening. Success means under two seconds. Match device, connection and cache state.",
  margin: "Use contribution per eligible case after delivery costs, running costs and refunds. Exclude benefits already credited elsewhere.",
};
const money = (n: number) => "Rp " + n.toLocaleString("id-ID");
const num = (n: number) => n.toLocaleString("en-GB", { maximumFractionDigits: 4 });
const delta = (n: number) => (n > 0 ? "+" : "") + num(n);
const status = { pending: "In review", verified: "Verified", returned: "Returned" };

export function shift(month: string, by: number) {
  const [year, m] = month.split("-").map(Number);
  return new Date(Date.UTC(year, m - 1 + by, 1)).toISOString().slice(0, 7);
}
const period = (month: string) =>
  new Date(month + "-01T00:00:00Z").toLocaleDateString("en-GB", {
    month: "long", year: "numeric", timeZone: "UTC",
  });
const day = (stamp: string) =>
  new Date(stamp).toLocaleString("en-GB", {
    timeZone: "Asia/Makassar", day: "numeric", month: "short",
    year: "numeric", hour: "2-digit", minute: "2-digit",
  });

function value(p: Proof, r: Rule, i: number) {
  const ratio = p.totals[i] / p.sizes[i];
  if (r.goal === "IDR") return money(Math.round(ratio));
  if (r.goal === "hours") return num(ratio) + " min";
  return num(Math.round(ratio * 10000) / 100) + "%";
}

function Handoffs({ pair, lag }: { pair: [Signal, Signal]; lag: number }) {
  const [prev, now] = pair;
  const sufficient = Math.min(prev.handoffs, now.handoffs) >= 30;
  const rate = (r: Signal) => 100 * r.matched_day / r.handoffs;
  const pct = (n: number) => Math.round(n * 100) / 100;
  return (
    <div className={s.handoffs}>
      <b>Website to WhatsApp · Matched in 24 hours</b>
      <div className={s.compare}>
        {sufficient ? (
          <>
            <strong>{num(pct(rate(now)))}%</strong>
            <span>{delta(pct(rate(now) - rate(prev)))} points</span>
            <small>vs {num(pct(rate(prev)))}% previously</small>
          </>
        ) : <span>Fewer than 30 handoffs in at least one period</span>}
      </div>
      <small>
        {num(now.matched_day)} of {num(now.handoffs)} handoffs · Previous {num(prev.matched_day)} of {num(prev.handoffs)}
        {lag ? " · Last day excluded from both periods to allow 24 hours" : ""}
      </small>
    </div>
  );
}

function Source({ data }: { data: Statement }) {
  const labels = { matched: "Matched contacts", writers: "Portal senders", settled: "Paid cases logged" };
  const signals = data.signals;
  return (
    <section aria-label="Business activity" className={s.section}>
      <h2>Business activity</h2>
      <p>
        Team totals · {data.closed ? "Full months" : "First " + data.days[1] + " completed days in each month"} · Excluded from the bonus
      </p>
      {signals?.length === 2 ? (
        <div className={s.context}>
          {(Object.keys(labels) as (keyof typeof labels)[]).map((k) => {
            const before = signals[0][k], now = signals[1][k], diff = now - before;
            return (
              <div key={k}>
                <span>{labels[k]}</span>
                <div className={s.compare}>
                  <strong>{num(now)}</strong>
                  <span>
                    {diff > 0 ? <ArrowUpRight size={14}/> : diff < 0 ? <ArrowDownRight size={14}/> : null}
                    {before ? delta(Math.round(diff * 1000 / before) / 10) + "%" : "No base"}
                  </span>
                </div>
                <small>{num(before)} previous · {delta(diff)} change</small>
              </div>
            );
          })}
        </div>
      ) : (
        <p role="status">{data.days[1] === 0 ? "No completed days yet." : "Activity data unavailable. No estimate was substituted."}</p>
      )}
      {signals?.length === 2 && <Handoffs pair={signals} lag={data.lag}/>}
      <details>
        <summary>What the numbers mean</summary>
        <p>Distinct customers matched to enquiries, customers who wrote in the portal and cases logged as paid in reconciliation. Counts can include returning customers. The 24-hour rate counts website handoffs by creation date, including repeat visits. A match is not a qualified prospect. Growth alone does not establish individual impact.</p>
      </details>
    </section>
  );
}

export function validFormat(rows: string, metric: string, pr: number) {
  const [header, ...lines] = rows.replace(/^\uFEFF/, "").trim().split(/\r?\n/);
  const format = /^20\d\d-\d\d-\d\d,[a-z]+,\d{1,7},(control|exposed),[a-f0-9]{64},-?\d{1,10}$/;
  return header === "day,metric,pr,group,event_hash,value" && lines.length > 0 &&
    lines.length <= 12000 && lines.every((line) => {
      const cols = line.split(",");
      return format.test(line) && cols[1] === metric && cols[2] === String(pr);
    });
}

function Review({ data, metric, onClose, save }: Props & { metric: string; onClose: () => void }) {
  const history = data.records.filter((p) => p.metric === metric);
  const p = history.find((x) => x.state !== "returned");
  const rule = data.rules[metric];
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [file, setFile] = useState<File>();
  const [checked, setChecked] = useState(false);
  const [pr, setPr] = useState("");
  const [back, setBack] = useState(false);
  const number = p?.pr ?? Number(pr);
  const [first, setFirst] = useState("");
  const startDay = p?.start_day ?? Number(first.slice(-2));
  const lastDay = Math.min(...data.days);
  const eligible = (p || first.startsWith(data.month + "-")) && startDay > 0 && startDay <= lastDay - 6;
  useEffect(() => {
    const d = dialog.current!;
    d.showModal();
    return () => d.close();
  }, []);
  const act = async (action: Evidence["action"]) => {
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      let rows = "";
      if (action !== "return") {
        if (!file || file.size > 1500000 || !checked) {
          setError("Select a CSV up to 1.5 MB and confirm the checks.");
          return;
        }
        rows = await file.text();
        if (!validFormat(rows, metric, number)) {
          setError("Check the six columns, event hashes, metric and PR. Remove any personal details.");
          return;
        }
      }
      await save({ action, metric, pr: number, rows, record: p?.id, attested: checked, start_day: startDay });
      onClose();
    } catch (err) {
      const code = (err as { statusCode?: number })?.statusCode;
      setError(code === 409 ? "Evidence differs, the change was already claimed or the review changed. Refresh and check."
        : code === 422 ? "Check dates, sample sizes, unique event hashes and values."
        : "Could not confirm this action. Refresh before trying again.");
    } finally {
      setBusy(false);
    }
  };
  const canWrite = data.closed && (data.owner ? p?.state === "pending" : !p);
  return (
    <dialog aria-labelledby="impact-detail" className={s.drawer} ref={dialog}
      onCancel={(e) => { e.preventDefault(); if (!busy) onClose(); }}>
      <div className={s.drawerTitle}>
        <h2 id="impact-detail">{rule.label}</h2>
        <button aria-label="Close details" disabled={busy} onClick={onClose}><X size={19}/></button>
      </div>
      <p>{period(data.month)} · {rule.unit}</p>
      {data.closed && startDay > 0 && (
        <p>
          {startDay === 1 ? "Two complete months" : eligible ? "Days " + startDay + "–" + lastDay + " in both months" : "Fewer than seven matched days. No estimate."}
          {" · "}Bali time
        </p>
      )}
      {p && (
        <>
          <div className={s.summary}>
            <div><b>{delta(p.lift)} {rule.goal}</b><span>{status[p.state]}</span></div>
            <strong>{money(p.amount)}</strong>
          </div>
          <table>
            <caption>Each value includes its sample size.</caption>
            <thead><tr><th>Group</th><th>Previous</th><th>Selected</th></tr></thead>
            <tbody>
              {[0, 2].map((i) => (
                <tr key={i}>
                  <th>{i ? "Control" : "Exposed"}</th>
                  {[i, i + 1].map((j) => <td key={j}>{value(p, rule, j)}<small>n = {num(p.sizes[j])}</small></td>)}
                </tr>
              ))}
            </tbody>
          </table>
          <p>Observed improvement {delta(p.observed)} · Control improvement {delta(p.control)} · Credited {delta(p.lift)} {rule.goal}.</p>
          <a href={"https://github.com/Bali-Zero/Rakyat/pull/" + p.pr} target="_blank" rel="noreferrer">
            Review PR #{p.pr} <ExternalLink size={13}/>
          </a>
          <p className={s.hash}>SHA-256 · {p.digest}</p>
        </>
      )}
      <h3>How to qualify</h3>
      <p>{guides[metric]}</p>
      {rule.steps.map(([limit, pay]) => (
        <div key={limit} className={s.step}>
          <span>{num(limit)} {rule.goal}</span><b>{money(pay)}</b>
        </div>
      ))}
      <p>
        Compare the selected month with {period(shift(data.month, -1))}. Subtract any improvement in a comparable group unaffected by the release. A worse control cannot increase the result. Only the highest tier counts.
      </p>
      <details>
        <summary>Evidence format and checks</summary>
        <p>
          Use independent source exports, one row per eligible observation and at least 30 rows per group in each month.
          Use Bali dates, a single deployed PR, metric <b>{metric}</b>, group <b>exposed</b> or <b>control</b> and unique pseudonymous 64-character lowercase hex event hashes.
          No personal details. The last column is {metric === "time" ? "whole minutes (0–1440)" : metric === "margin" ? "net IDR, up to ±1 billion" : "0 or 1"}.
          Include successes and failures. Limit 12,000 rows.
        </p>
        <code>day,metric,pr,group,event_hash,value</code>
        <p>
          Confirm ownership, release timing, coverage and comparable cohorts. From day one use full months.
          For a later release start on the first fully exposed day in both months. Stop on the last day common to both months. At least seven comparable days are required.
          Exclude tests and concurrent changes. Matching files prove row equality. Review attribution separately. Only totals, sample sizes, fingerprints and decision metadata are retained.
        </p>
      </details>
      {canWrite ? (
        <div className={s.entry}>
          <h3>{data.owner ? "Independent review" : "Submit evidence"}</h3>
          {!data.owner && <label>Release PR number<input type="number" min="1" max="9999999" value={pr}
            onChange={(e) => { setPr(e.target.value); setChecked(false); }}/></label>}
          {!data.owner && (
            <label>First full day after release · Bali time
              <input type="date" min={data.month + "-01"} max={data.month + "-" + (lastDay - 6)}
                value={first} onChange={(e) => { setFirst(e.target.value); setChecked(false); }}/>
            </label>
          )}
          <label>{data.owner ? "Independent export" : "Monthly export"}
            <input type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0]); setChecked(false); }}/>
          </label>
          <label className={s.attest}>
            <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)}/>
            I checked release ownership, coverage, attribution and exclusions against the source. No benefit is claimed twice.
          </label>
          <button className={s.cta} disabled={busy || !file || !checked || !number || !eligible}
            onClick={() => act(data.owner ? "verify" : "submit")}>
            {data.owner ? "Verify matching evidence" : "Send for review"}
          </button>
          {data.owner && (
            <button className={s.undo} disabled={busy} onClick={() => back ? act("return") : setBack(true)}>
              {back ? "Confirm return for correction" : "Return for correction"}
            </button>
          )}
          {error && <p role="alert">{error}</p>}
        </div>
      ) : (
        <p>{!data.closed ? "The month is still open. Evidence can be submitted after close."
          : p?.state === "verified" ? "Verification recorded. No payroll entry was created."
          : data.owner ? "Waiting for a submission." : "Waiting for independent review."}</p>
      )}
      {history.length > 0 && (
        <>
          <h3>Review history · Bali time</h3>
          {history.map((h) => (
            <p key={h.id}>#{h.pr} · Submitted {day(h.submitted_at)}<br/>
              {status[h.state]} {h.reviewed_at && day(h.reviewed_at)} · From day {h.start_day}</p>
          ))}
        </>
      )}
    </dialog>
  );
}

export function Impact({ data, navigate, save }: Props & { navigate: (month: string) => void }) {
  const [selected, setSelected] = useState("");
  const entries = Object.entries(data.rules);
  const verified = data.records.filter((p) => p.state === "verified");
  const amount = verified.reduce((n, p) => n + p.amount, 0);
  const max = entries.reduce((sum, [, r]) => sum + r.steps[r.steps.length - 1][1], 0);
  const pending = data.records.filter((p) => p.state === "pending").length;
  return (
    <div className={s.page}>
      <div className={s.head}>
        <div>
          <span className={s.private}><LockKeyhole size={13}/> Private · {data.owner ? "Owner view" : "Member view"}</span>
          <h1>Monthly impact</h1>
        </div>
        <div className={s.month}>
          <button disabled={data.month === "2000-01"} aria-label="Previous month" onClick={() => navigate(shift(data.month, -1))}>
            <ChevronLeft size={18}/>
          </button>
          <strong>{period(data.month)}</strong>
          <button disabled={data.month >= data.current} aria-label="Next month" onClick={() => navigate(shift(data.month, 1))}>
            <ChevronRight size={18}/>
          </button>
        </div>
      </div>
      <section className={s.hero} aria-label="Verified bonus estimate">
        <svg className={s.engrave} viewBox="0 0 420 220" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
          {Array.from({ length: 32 }, (_, i) => (
            <path key={i} d={"M " + (i * 9 - 10) + " 260 C " + (i * 10 - 20) + " 80 " + (268 + i * 4) + " " + (248 - i * 6) + " " + (152 + i * 9) + " -40"}/>
          ))}
        </svg>
        <span className={s.private}><ShieldCheck size={17}/> Verified estimate</span>
        <div className={s.figure}>{verified.length ? money(amount) : data.closed ? "No verified results" : "In progress"}</div>
        <p>{verified.length} of {entries.length} measures verified · {pending} in review</p>
        <div className={s.heroFoot}>
          <span>Monthly limit <b>{money(max)}</b></span>
          <span>Simulation only · No payroll change</span>
        </div>
      </section>
      <section className={s.section}>
        <h2>Individual results</h2>
        <p>{data.closed ? "Compared with " + period(shift(data.month, -1)) + " · Select a measure for its calculation and evidence."
          : "The comparison opens after the last day of the month in Bali. Select a measure to prepare evidence."}</p>
        <div className={s.rows}>
          {entries.map(([key, r]) => {
            const p = data.records.find((q) => q.metric === key);
            const active = p && p.state !== "returned";
            const Icon = icons[key as keyof typeof icons] || Sprout;
            return (
              <button className={s.row} key={key} onClick={() => setSelected(key)}>
                <Icon className={s.mark} size={19} strokeWidth={1.7}/>
                <span className={s.name}>
                  <b>{r.label}</b>
                  <small>{active ? delta(p.lift) + " " + r.goal : "Target · " + num(r.steps[0][0]) + " " + r.goal}</small>
                </span>
                <span className={s.status} data-state={p?.state}>
                  {p?.state === "verified" && <CheckCircle2 size={14}/>}
                  {p ? status[p.state] : data.closed ? "No evidence" : "Open"}
                </span>
                <span className={s.money}>
                  {active ? money(p.amount) : "—"}<small>of {money(r.steps[r.steps.length - 1][1])}</small>
                </span>
                <ChevronRight size={16} className={s.chevron}/>
              </button>
            );
          })}
        </div>
      </section>
      <Source data={data}/>
      <footer><LockKeyhole size={14}/> Only the member and owner can review this statement. · {data.version}</footer>
      {selected && <Review metric={selected} data={data} save={save} onClose={() => setSelected("")}/>}
    </div>
  );
}

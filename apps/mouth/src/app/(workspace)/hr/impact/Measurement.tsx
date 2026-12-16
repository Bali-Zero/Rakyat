import React from "react";
import { at, money, type Measure } from "./impact-types";
import s from "./impact.module.css";

export function nextStep(item: Measure) {
  if (item.observed === null) return null;
  const next = item.steps.find(([threshold]) => threshold > item.observed!);
  if (!next)
    return item.steps.length > 1 ? "Highest step reached" : "Requirement met";
  const distance = Math.ceil((next[0] - item.observed) * 100 - 1e-7) / 100;
  if (item.unit === "IDR") return money(distance) + " more to the next step";
  if (item.unit === "% fewer")
    return distance + " percentage points to the target";
  if (item.unit) {
    const left = item.key === "time" ? distance : Math.ceil(distance);
    const singular: Record<string, string> = {
      hours: "hour",
      enquiries: "enquiry",
      customers: "customer",
    };
    return (
      left +
      " more " +
      (left === 1 ? (singular[item.unit] ?? item.unit) : item.unit) +
      " to reach " +
      money(next[1])
    );
  }
  if (item.target)
    return (
      (item.key === "contacts" || item.key === "replies"
        ? "Reduce to "
        : "Reach ") +
      item.target[
        Math.min(Math.floor(item.observed) + 1, item.target.length - 1)
      ] /
        100 +
      "%"
    );
  return "Requirement not yet met";
}

function lag(checked: string, through: string) {
  const seconds = Math.max(
    0,
    Math.round((Date.parse(checked) - Date.parse(through)) / 1000),
  );
  if (seconds < 60) return "under a minute";
  if (seconds < 3600) return Math.floor(seconds / 60) + " min";
  if (seconds < 86400) return Math.floor(seconds / 3600) + " h";
  return Math.floor(seconds / 86400) + " d";
}

export function Measurement({
  item,
  signed,
  checked,
}: {
  item: Measure;
  signed: boolean;
  checked?: string;
}) {
  const r = item.reading;
  if (!r) {
    if (!item.source_name || signed || item.source) return null;
    return (
      <p className={s.tip}>
        <b>
          {item.related
            ? item.related + " recorded for the team. "
            : item.source_name + ". "}
        </b>
        {item.state === "unconfigured"
          ? "An agreed target is needed first."
          : item.actions.includes("submit")
            ? "No automatic result for this measure. Add evidence only for a documented individual contribution."
            : "No automatic result for this measure. Check the source and the individual contribution before review."}
      </p>
    );
  }
  const stamp = r.through ?? r.observed_at;
  const next = nextStep(item);
  const held =
    item.state === "disputed" ||
    item.state === "changed" ||
    item.state === "rejected";
  return (
    <div className={s.measurement}>
      <div className={s.between}>
        <b>{r.origin}</b>
        {r.expected > 0 && (
          <span>
            {r.counted} of {r.expected} records checked
          </span>
        )}
      </div>
      {stamp && (
        <small>
          {r.through ? "Covered through " : "Last observation "}
          {at(stamp)}
          {!signed && checked && <> · Data age {lag(checked, stamp)}</>}
        </small>
      )}
      {r.comparison && (
        <small>
          Comparison · {at(r.comparison[0])} to {at(r.comparison[1])}{" "}
          (exclusive)
        </small>
      )}
      {item.key === "speed" &&
        item.values?.before != null &&
        item.values.after != null && (
          <p>
            Before {item.values.before} ms · Now {item.values.after} ms
          </p>
        )}
      {r.baseline_note && <small>{r.baseline_note}</small>}
      {!signed && (
        <>
          <p>
            {r.status !== "ready"
              ? r.detail
              : held
                ? "Excluded until the owner completes a new check."
                : item.state === "verified"
                  ? "Checked by the owner."
                  : r.detail}
          </p>
          {next && !held && <b>{next}</b>}
        </>
      )}
    </div>
  );
}

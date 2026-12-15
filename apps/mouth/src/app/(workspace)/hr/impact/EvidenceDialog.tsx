"use client";

import React, {
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { X } from "lucide-react";
import {
  actions,
  money,
  monthLabel,
  type Action,
  type Decision,
  type Measure,
  type Save,
  type Statement,
} from "./impact-types";
import s from "./impact.module.css";

const confirms: Record<Action, string> = {
  submit: "Submit evidence",
  verify: "Confirm independent check",
  reject: "Confirm rejection",
  release: "Allow resubmission",
  dispute: "Record request",
  sign: "Confirm and lock month",
};
const checks: Record<Action, string> = {
  submit:
    "This work was authorised. The records are complete, eligible and not used for another benefit.",
  verify:
    "I independently checked the original records, authorisation, attribution, exclusions and any overlap across months and awards.",
  reject:
    "I checked the source and recorded the reason for returning this result.",
  release:
    "I checked that this unused evidence belongs to another month. I allow it to be submitted there for a new review.",
  dispute:
    "I want this decision checked. Its estimate will be excluded while it is under review.",
  sign: "I reviewed the evidence, exclusions and missing results. Lock this statement as a simulation only.",
};
const codePattern = "[A-Za-z0-9]{10,32}";

export function EvidenceDialog({
  action,
  item,
  data,
  save,
  dismiss,
}: {
  action: Action;
  item?: Measure;
  data: Statement;
  save: Save;
  dismiss: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLElement | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const measured =
    !item?.reading && (action === "submit" || action === "verify");
  const dispute = action === "dispute" && !!item?.reading;
  const booking =
    action === "sign" && data.bonus?.status === "ready" ? data.bonus : null;
  const latest =
    item &&
    [...data.groups.flatMap((g) => g.items), data.award].find(
      (i) => i.key === item.key,
    );
  const changed = item?.reading
    ? item.reading.token !== latest?.reading?.token
    : action === "sign" && !data.can_sign;
  useLayoutEffect(() => {
    // The dialog can be temporarily hidden while access is rechecked.
    if (!trigger.current && document.activeElement instanceof HTMLElement)
      trigger.current = document.activeElement;
    const opener = trigger.current;
    const el = dialog.current!;
    el.showModal();
    return () => {
      el.close();
      if (opener?.isConnected) opener.focus();
    };
  }, []);

  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (saving || changed) return;
    const form = new FormData(e.currentTarget);
    const decision: Decision = {
      action,
      metric: item?.key ?? "",
      plan: data.plan,
      revision: data.revision,
      attested: form.get("attested") === "on",
    };
    if (booking)
      decision.bonus = { month: booking.month, amount_idr: booking.amount_idr };
    if (item?.reading) decision.reading = item.reading.token;
    if (measured && item) {
      const refs = String(form.get("benefits") ?? "")
        .trim()
        .toUpperCase()
        .split(/[\s,]+/);
      if (
        refs.length > 128 ||
        refs.some((x) => !new RegExp("^" + codePattern + "$").test(x)) ||
        new Set(refs).size !== refs.length
      ) {
        setError(
          "Enter up to 128 distinct benefit codes, each with 10–32 letters or digits.",
        );
        return;
      }
      decision.benefits = refs;
      decision.source = String(form.get("source") ?? "").toUpperCase();
      decision.values = Object.fromEntries(
        Object.keys(item.fields).map((key) => [key, Number(form.get(key))]),
      );
    } else if (action === "dispute" || action === "reject") {
      decision.reason = String(form.get("reason") ?? "");
    }
    setError("");
    setSaving(true);
    try {
      await save(decision);
      dismiss();
    } catch (err) {
      const status = (err as { statusCode?: number }).statusCode;
      setError(
        (status === 409 || status === 422) && err instanceof Error
          ? err.message
          : "Could not confirm the change. Close this form and reload before retrying.",
      );
      setSaving(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      aria-labelledby="proofTitle"
      className={s.dialog}
      onCancel={(e) => {
        e.preventDefault();
        if (!saving) dismiss();
      }}
    >
      <form onSubmit={send} autoComplete="off">
        <div className={s.between}>
          <span className={s.kicker}>
            {monthLabel(data.month)} ·{" "}
            {booking
              ? "Bonus approval"
              : data.bonus_enabled
                ? "Private pilot"
                : "Simulation"}
          </span>
          <button
            type="button"
            disabled={saving}
            aria-label="Close"
            className={s.icon}
            onClick={dismiss}
          >
            <X size={20} aria-hidden />
          </button>
        </div>
        <h2 id="proofTitle">
          {actions[action]}
          {item ? " · " + item.title : ""}
        </h2>
        {item?.can_refile && (action === "submit" || action === "dispute") && (
          <p className={s.tip}>
            Saving a change here cancels permission to move this evidence. To
            correct the month, close this form and select the correct month
            first.
          </p>
        )}
        {action === "release" && (
          <p className={s.tip}>
            This result stays rejected here. Before either month is signed, the
            member can submit the same source and all benefit codes once under
            the same measure in the correct month. No amount is approved.
          </p>
        )}
        {item?.reading && !changed && (
          <div className={s.tip}>
            <b>{item.reading.origin}</b>
            <p>
              {item.reading.counted} of {item.reading.expected} records checked
            </p>
            {item.values &&
              Object.entries(item.values).map(([k, v]) => (
                <div className={s.between} key={k}>
                  <span>{item.fields[k]}</span>
                  <b>{v.toLocaleString("en-GB")}</b>
                </div>
              ))}
            <p>
              {dispute
                ? "Choose what needs checking. This amount will be held for review."
                : item.evidence}
            </p>
          </div>
        )}
        {measured && item && (
          <>
            <p>{item.evidence}</p>
            {action === "submit" && item.state === "pending" && (
              <p className={s.tip}>
                The new figures replace your pending submission. Both versions
                stay in the review history.
              </p>
            )}
            {action === "verify" && (
              <p className={s.tip}>
                Recreate the figures from the private source. Only an exact
                match can be verified.
              </p>
            )}
            <fieldset disabled={saving}>
              <legend>Private evidence</legend>
              <p id="source-note">
                Copy the reference for this measurement from the agreed private
                record. Never enter names, links or customer details.
              </p>
              <label>
                Source code
                <input
                  name="source"
                  type="text"
                  required
                  pattern={codePattern}
                  minLength={10}
                  maxLength={32}
                  aria-describedby="source-note"
                  placeholder="10–32 letters or digits"
                  readOnly={action === "verify"}
                  defaultValue={item.moved ? "" : (item.source ?? "")}
                />
              </label>
              <label>
                Benefit codes
                <textarea
                  name="benefits"
                  required
                  maxLength={4352}
                  rows={2}
                  aria-describedby="key-note"
                />
              </label>
              <small id="key-note">
                One stable code per distinct benefit, 10–32 letters or digits.
                Separate with a space. Use the same code if a result appears
                elsewhere.
              </small>
            </fieldset>
            <fieldset disabled={saving}>
              <legend>Observed results</legend>
              <p>{item.measure}</p>
              <div className={s.inputs}>
                {Object.entries(item.fields).map(([key, title]) => (
                  <label key={key}>
                    {title}
                    <input
                      type="number"
                      name={key}
                      defaultValue={
                        action === "submit" && !item.moved
                          ? item.values?.[key]
                          : undefined
                      }
                      required
                      inputMode="numeric"
                      min={0}
                      max={item.key === "innovation" ? 1e14 : 1e8}
                      step={1}
                    />
                  </label>
                ))}
              </div>
            </fieldset>
          </>
        )}
        {(action === "reject" || action === "dispute") && (
          <label>
            Reason
            <select name="reason" required defaultValue="" disabled={saving}>
              <option disabled value="">
                Choose a reason
              </option>
              {Object.entries(data.reasons[action]).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
        )}
        {action === "sign" && (
          <div className={s.tip}>
            <b>
              {booking ? "Verified monthly bonus" : "Monthly estimate"} ·{" "}
              {data.amount === null ? "No verified amount" : money(data.amount)}
            </b>
            {booking && booking.month !== data.month && (
              <p>
                The {monthLabel(data.month)} bonus run is closed. This bonus
                will go into the next open run, {monthLabel(booking.month)}.
              </p>
            )}
            <p>
              Separate award ·{" "}
              {data.award.amount === null
                ? "No verified amount"
                : money(data.award.amount)}
            </p>
            <p>
              Only verified evidence counts. This closes reviews and corrections
              for the month. Any unused permission to correct the month will
              expire.{" "}
              {booking
                ? "The bonus run handles payment separately."
                : "No payment will be made."}
            </p>
          </div>
        )}
        {changed ? (
          <p role="alert" className={s.error}>
            The source changed while this form was open. Close it and check the
            new figures before continuing.
          </p>
        ) : (
          !dispute && (
            <label className={s.check}>
              <input
                type="checkbox"
                required
                name="attested"
                disabled={saving}
              />
              <span>
                {booking
                  ? `I approve ${money(booking.amount_idr)} for the ${monthLabel(booking.month)} bonus run. I checked that this benefit has not been paid or recorded elsewhere. The separate award is excluded.`
                  : action === "sign" && data.bonus_enabled
                    ? "I reviewed the evidence. Lock this month without adding a bonus."
                    : checks[action]}
              </span>
            </label>
          )
        )}
        {error && (
          <p className={s.error} role="alert">
            {error}
          </p>
        )}
        <div className={s.buttons}>
          <button
            type="submit"
            className={s.primary}
            disabled={saving || changed}
          >
            {saving
              ? "Saving…"
              : booking
                ? "Sign and add bonus"
                : confirms[action]}
          </button>
          <button type="button" disabled={saving} onClick={dismiss}>
            Cancel
          </button>
        </div>
      </form>
    </dialog>
  );
}

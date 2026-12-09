"use client";

/**
 * The two pieces of "Open" in the block "What this leads to": the small form of a row and the
 * group "Opened". Presentational, like `PracticeLeadsToLinks.tsx`: the form's state lives in the
 * rows' component, the write in the block.
 */

import Link from "next/link";
import { useEffect, useId, useRef } from "react";
import {
  STATUS_LABELS,
  type PracticeStatus,
} from "@/lib/api/crm/state-machine";
import { formatDate } from "@/lib/format/date";
import type {
  LeadsToLink,
  LeadsToOpened,
  LeadsToPeriods,
} from "@/lib/types/practice-leads-to";
import styles from "./PracticeLeadsTo.module.css";

const DATE_OPTIONS: Intl.DateTimeFormatOptions = {
  year: "numeric",
  month: "long",
  day: "numeric",
};

export interface LinkControls {
  register: (id: string, element: HTMLElement | null) => void;
  focusOn: (id: string) => void;
}

/** What a person has filled in the form of "Open". The `requestId` is made when the form opens. */
export interface OpenFormState {
  requestId: string;
  typeId: number | null;
  acknowledged: boolean;
  notify: boolean;
  /** The period keys ticked, on a period link. */
  periods: string[];
  /** The company chosen, on a period link that does not know its company. */
  companyId: number | null;
}

export interface OpenRequest {
  practice_type_id: number;
  request_id: string;
  acknowledged?: true;
  notify_client: boolean;
  periods?: string[];
  company_id?: number;
}

export interface OpenedRow {
  link: LeadsToLink;
  entry: LeadsToOpened;
}

export function newOpenForm(): OpenFormState {
  return {
    requestId: crypto.randomUUID(),
    typeId: null,
    acknowledged: false,
    notify: false,
    periods: [],
    companyId: null,
  };
}

/** The type that would be opened: the only one of the link, else the one chosen while the link still has it. */
function typeOf(link: LeadsToLink, state: OpenFormState): number | null {
  const { types } = link.to;
  if (types.length === 1) return types[0].id;
  return types.some((type) => type.id === state.typeId) ? state.typeId : null;
}

/** The picker of a period link; null for any other link, which is opened as before. */
function pickerOf(link: LeadsToLink): LeadsToPeriods | null {
  return link.one_per === "period" ? link.periods : null;
}

/** What is selected: the ticks that are still free in the link as last read, ascending. */
function selectedOf(picker: LeadsToPeriods, state: OpenFormState): string[] {
  const free = picker.offered
    .filter((entry) => entry.held_by === null)
    .map((entry) => entry.period_key);
  return state.periods.filter((key) => free.includes(key)).sort();
}

/** The company chosen, counted only while the link does not know it and the id is still offered. */
function companyOf(
  picker: LeadsToPeriods,
  state: OpenFormState,
): number | null {
  if (picker.company !== null) return null;
  const chosen = picker.company_candidates.some(
    (c) => c.id === state.companyId,
  );
  return chosen ? state.companyId : null;
}

/** The request the form would send, or null while a choice or a tick is missing. */
export function openRequestOf(
  link: LeadsToLink,
  state: OpenFormState,
): OpenRequest | null {
  const type = typeOf(link, state);
  if (type === null) return null;
  if (link.earliest && !state.acknowledged) return null;
  const picker = pickerOf(link);
  const periods = picker === null ? [] : selectedOf(picker, state);
  const company = picker === null ? null : companyOf(picker, state);
  if (picker !== null) {
    if (periods.length === 0) return null;
    if (picker.company === null && company === null) return null;
  }
  return {
    practice_type_id: type,
    request_id: state.requestId,
    ...(link.earliest ? { acknowledged: true as const } : {}),
    notify_client: state.notify,
    ...(picker === null ? {} : { periods }),
    ...(company === null ? {} : { company_id: company }),
  };
}

// A row of the picker keeps a 32 px target (WCAG 2.5.8 asks 24); the module is not edited for it.
const ROW = { minHeight: 32, alignItems: "center" } as const;

interface PickerProps {
  picker: LeadsToPeriods;
  state: OpenFormState;
  busy: boolean;
  onChange: (patch: Partial<OpenFormState>) => void;
}

/** The company and the periods of a period link. A new request id for every change of either: a request names one set of periods. */
function PeriodPicker({ picker, state, busy, onChange }: PickerProps) {
  const base = useId();
  const chosen = selectedOf(picker, state);
  const company = companyOf(picker, state);
  const { company_candidates: candidates, offered } = picker;
  const tick = (key: string, on: boolean) =>
    onChange({
      periods: on ? [...chosen, key] : chosen.filter((k) => k !== key),
      requestId: crypto.randomUUID(),
    });
  return (
    <>
      {picker.company !== null ? (
        <p className={styles.small}>{`Company: ${picker.company.name}`}</p>
      ) : candidates.length > 0 ? (
        <div className={styles.choices}>
          <label htmlFor={`${base}-company`} className={styles.formLabel}>
            Which company?
          </label>
          <select
            id={`${base}-company`}
            className={styles.select}
            value={company === null ? "" : String(company)}
            disabled={busy}
            onChange={(event) =>
              onChange({
                companyId:
                  event.target.value === "" ? null : Number(event.target.value),
                requestId: crypto.randomUUID(),
              })
            }
          >
            <option value="">Choose a company</option>
            {candidates.map((entry) => (
              <option key={entry.id} value={String(entry.id)}>
                {entry.name}
              </option>
            ))}
          </select>
        </div>
      ) : (
        <p className={styles.quiet}>
          No active company is linked to this client: link one before opening
          this service.
        </p>
      )}
      {offered.length === 0 ? (
        <p className={styles.quiet}>No period is offered for this service.</p>
      ) : (
        <fieldset className={styles.choices}>
          <legend className={styles.formLabel}>Which periods?</legend>
          {offered.map((entry, index) => {
            const holder = entry.held_by;
            const holderId = `${base}-held-${index}`;
            const words =
              holder === null
                ? [
                    entry.period_label,
                    entry.due_date === null ? "" : ` · due ${entry.due_date}`,
                    entry.overdue ? " · overdue" : "",
                  ].join("")
                : entry.period_label;
            return (
              <div key={entry.period_key}>
                <label className={styles.choice} style={ROW}>
                  <input
                    type="checkbox"
                    checked={
                      holder === null && chosen.includes(entry.period_key)
                    }
                    disabled={busy || holder !== null}
                    aria-describedby={holder === null ? undefined : holderId}
                    onChange={(event) =>
                      tick(entry.period_key, event.target.checked)
                    }
                  />
                  {words}
                </label>
                {holder === null ? null : (
                  <p id={holderId} className={styles.small}>
                    {"practice_id" in holder ? (
                      <Link
                        href={`/process/${holder.practice_id}`}
                        className={styles.practiceLink}
                      >
                        {`Held by practice #${holder.practice_id}`}
                      </Link>
                    ) : (
                      "Held by another practice"
                    )}
                  </p>
                )}
              </div>
            );
          })}
        </fieldset>
      )}
    </>
  );
}

interface FormProps {
  link: LeadsToLink;
  state: OpenFormState;
  busy: boolean;
  controls: LinkControls;
  onChange: (patch: Partial<OpenFormState>) => void;
  onSubmit: () => void;
  onCancel: () => void;
  /** True once, when the form is first drawn after the person pressed "Open": then it takes the focus. */
  takeFocus: () => boolean;
}

export function OpenForm({
  link,
  state,
  busy,
  controls,
  onChange,
  onSubmit,
  onCancel,
  takeFocus,
}: FormProps) {
  const selectId = useId();
  const root = useRef<HTMLDivElement>(null);
  // A form drawn again (its row moved, the block rendered again) takes nothing.
  const asked = useRef(takeFocus);
  useEffect(() => {
    if (asked.current()) {
      root.current
        ?.querySelector<HTMLElement>("select, input:not(:disabled)")
        ?.focus();
    }
  }, []);
  const { types } = link.to;
  const chosen = typeOf(link, state);
  const picker = pickerOf(link);
  return (
    <div
      ref={root}
      className={styles.form}
      data-testid="leads-to-open-form"
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        event.stopPropagation();
        // "Cancel" is disabled while a write is in flight, and so is Escape: the form keeps its request.
        if (!busy) onCancel();
      }}
    >
      {types.length === 1 ? (
        <p className={styles.formLabel}>{types[0].name}</p>
      ) : (
        <div className={styles.choices}>
          <label htmlFor={selectId} className={styles.formLabel}>
            Which service?
          </label>
          <select
            id={selectId}
            className={styles.select}
            value={chosen === null ? "" : String(chosen)}
            disabled={busy}
            onChange={(event) =>
              onChange({
                typeId:
                  event.target.value === "" ? null : Number(event.target.value),
              })
            }
          >
            <option value="">Choose a service</option>
            {types.map((type) => (
              <option key={type.id} value={String(type.id)}>
                {type.name}
              </option>
            ))}
          </select>
        </div>
      )}
      {link.earliest ? (
        <label className={styles.choice}>
          <input
            type="checkbox"
            checked={state.acknowledged}
            disabled={busy}
            onChange={(event) =>
              onChange({ acknowledged: event.target.checked })
            }
          />
          {`I have read the timing: ${link.earliest}`}
        </label>
      ) : null}
      {picker === null ? null : (
        <PeriodPicker
          picker={picker}
          state={state}
          busy={busy}
          onChange={onChange}
        />
      )}
      <label className={styles.choice}>
        <input
          type="checkbox"
          checked={state.notify}
          disabled={busy}
          onChange={(event) => onChange({ notify: event.target.checked })}
        />
        Send the client the kickoff message (WhatsApp and email)
      </label>
      <p className={styles.quiet}>
        The client sees the new practice in the portal at once.
      </p>
      <div className={styles.actions}>
        <button
          type="button"
          ref={(element) => controls.register(`open-it:${link.id}`, element)}
          className={styles.action}
          disabled={busy || openRequestOf(link, state) === null}
          onClick={onSubmit}
        >
          Open it
        </button>
        <button
          type="button"
          className={styles.action}
          disabled={busy}
          onClick={onCancel}
        >
          Cancel
        </button>
      </div>
    </div>
  );
}

function isStatus(status: string): status is PracticeStatus {
  return Object.prototype.hasOwnProperty.call(STATUS_LABELS, status);
}

/** The status as the page shows it elsewhere, else the stored text. */
function statusText(status: string): string {
  return isStatus(status) ? STATUS_LABELS[status] : status;
}

export function OpenedGroup({
  rows,
  controls,
}: {
  rows: OpenedRow[];
  controls: LinkControls;
}) {
  if (rows.length === 0) return null;
  return (
    <div className={styles.group} data-testid="leads-to-opened">
      <h4 className={styles.heading}>Opened</h4>
      <ul className={styles.list}>
        {rows.map(({ link, entry }) => (
          <li key={entry.practice_id} className={styles.item}>
            <span className={styles.label}>{link.to.label}</span>
            <p className={styles.reason}>
              <Link
                href={`/process/${entry.practice_id}`}
                className={styles.practiceLink}
                ref={(element) =>
                  controls.register(`opened:${entry.practice_id}`, element)
                }
              >
                {entry.name ?? link.to.label}
              </Link>
            </p>
            <p className={styles.small}>
              {[
                statusText(entry.status),
                formatDate(entry.opened_at, "en", DATE_OPTIONS),
              ]
                .filter((part) => part !== "")
                .join(", ")}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

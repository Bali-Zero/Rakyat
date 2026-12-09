"use client";

/**
 * The desk's lists to tidy, read only: practices without a period (B), practices of an inactive
 * company with an open duty (C), and periods to review (D). They are three more lists of the one
 * read "Due this period" makes (`GET /api/crm/duties/due`, the same query key, so one request feeds
 * both). Nothing is written from here: every row links to its practice, whose page already offers
 * Set period and Release. A failed read is said once, by "Due this period".
 */

import { useId } from "react";
import {
  reviewReasonText,
  type DutyDesk,
  type InactiveOpenRow,
  type ReviewRow,
  type WithoutPeriodRow,
} from "@/lib/types/duty-desk";
import { periodLabel } from "@/lib/types/practice-periods";
import { DeskLink, LedgerRow, LedgerSection } from "./desk";
import { NOTE } from "./DueThisPeriod";
import { useDutyDesk } from "./_lib/useDutyDesk";

const ROW = "border-b border-[var(--bz-border)] [overflow-wrap:anywhere]";
const ACTIONS =
  "flex flex-wrap items-center gap-x-2 gap-y-1.5 pb-2 pl-[34px] md:pl-[42px]";

const plural = (n: number, one: string, many: string) =>
  `${n} ${n === 1 ? one : many}`;
const assignee = (who: string | null) => who ?? "Unassigned";

function PracticeLink({ id }: { id: number }) {
  return <DeskLink href={`/process/${id}`}>Go to practice #{id}</DeskLink>;
}

function WithoutPeriod({
  rows,
  titleId,
}: {
  rows: WithoutPeriodRow[];
  titleId: string;
}) {
  return (
    <LedgerSection
      ordinal="B"
      title="Practices without a period"
      titleId={titleId}
      meta={plural(rows.length, "open practice", "open practices")}
      className="mt-6 w-full"
    >
      <p className={`${NOTE} py-1.5`}>Set each period on the practice page.</p>
      <ul>
        {rows.map((row) => {
          const company =
            row.company_name ??
            (row.company_id !== null
              ? `Company #${row.company_id}`
              : "No company");
          const client =
            row.client_name ??
            (row.client_id !== null ? `Client #${row.client_id}` : "No client");
          return (
            <li
              key={row.practice_id}
              data-testid="without-period-row"
              className={ROW}
            >
              <LedgerRow
                primary={row.practice_type_name}
                secondary={`${company} · ${client}`}
                state={
                  <span className={NOTE}>{assignee(row.assigned_to)}</span>
                }
                trailing={`#${row.practice_id}`}
                className="border-b-0"
              />
              <div className={ACTIONS}>
                <PracticeLink id={row.practice_id} />
              </div>
            </li>
          );
        })}
      </ul>
    </LedgerSection>
  );
}

function InactiveOpen({
  rows,
  desk,
  titleId,
}: {
  rows: InactiveOpenRow[];
  desk: DutyDesk;
  titleId: string;
}) {
  const labelOf = (key: string) =>
    desk.duties.find((d) => d.key === key)?.label ?? key;
  return (
    <LedgerSection
      ordinal="C"
      title="Inactive company, open duty"
      titleId={titleId}
      meta={plural(rows.length, "practice", "practices")}
      className="mt-6 w-full"
    >
      <p className={`${NOTE} py-1.5`}>
        Open practices holding a period on a company marked inactive.
      </p>
      <ul>
        {rows.map((row) => (
          <li
            key={row.practice_id}
            data-testid="inactive-company-row"
            className={ROW}
          >
            <LedgerRow
              primary={row.company_name ?? `Company #${row.company_id}`}
              secondary={row.claims
                .map(
                  (c) =>
                    `${labelOf(c.duty_key)} · ${periodLabel(c.period_key)}`,
                )
                .join(", ")}
              state={<span className={NOTE}>{assignee(row.assigned_to)}</span>}
              trailing={`#${row.practice_id}`}
              className="border-b-0"
            />
            <div className={ACTIONS}>
              <PracticeLink id={row.practice_id} />
            </div>
          </li>
        ))}
      </ul>
    </LedgerSection>
  );
}

function ToReview({ rows, titleId }: { rows: ReviewRow[]; titleId: string }) {
  return (
    <LedgerSection
      ordinal="D"
      title="To review"
      titleId={titleId}
      meta={plural(rows.length, "period", "periods")}
      className="mt-6 w-full"
    >
      <ul>
        {rows.map((row) => (
          <li key={row.claim_id} data-testid="to-review-row" className={ROW}>
            <LedgerRow
              primary={`${row.duty_label} · ${periodLabel(row.period_key)}`}
              secondary={`${row.company_name ?? `Company #${row.company_id}`} · practice #${row.practice_id}`}
              state={<span className={NOTE}>{assignee(row.assigned_to)}</span>}
              trailing={row.state === "done" ? "Completed" : undefined}
              className="border-b-0"
            />
            <div className="pb-1 pl-[34px] md:pl-[42px]">
              {row.reasons.map((code) => (
                <p key={code} className={NOTE}>
                  {reviewReasonText(code, row)}
                </p>
              ))}
              <p className={NOTE}>
                {row.state === "done"
                  ? "Completed practice: the period stays as its history."
                  : "Release it on the practice page if it no longer applies."}
              </p>
            </div>
            <div className={ACTIONS}>
              <PracticeLink id={row.practice_id} />
            </div>
          </li>
        ))}
      </ul>
    </LedgerSection>
  );
}

export function ListsToTidy({ identity }: { identity: string }) {
  const ids = [useId(), useId(), useId()];
  const desk = useDutyDesk(identity).data;
  if (!desk) return null;
  return (
    <>
      {desk.practices_without_period.length > 0 ? (
        <WithoutPeriod rows={desk.practices_without_period} titleId={ids[0]} />
      ) : null}
      {desk.inactive_company_open_duty.length > 0 ? (
        <InactiveOpen
          rows={desk.inactive_company_open_duty}
          desk={desk}
          titleId={ids[1]}
        />
      ) : null}
      {desk.to_review.length > 0 ? (
        <ToReview rows={desk.to_review} titleId={ids[2]} />
      ) : null}
    </>
  );
}

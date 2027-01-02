import { Fragment } from "react";
import type { ReconciliationInboxItem } from "@/lib/api/workspace/accounting.api";
import { CcAmount } from "./CcAmount";
import { ccD, ccHasDate, ccMon } from "./ccFormat";
import {
  SITUATION_CLASS,
  situationForLight,
  type Situation,
} from "./ReconciliationTabs";

const OPENED_ROW = "bg-[var(--cc-sel)]";

type GroupKey = "ready" | "review" | "choose" | "paid" | "nomatch";

// The red heading is an instruction and claims nothing about amounts: red means no invoice of
// the company has the amount, yet the panel can still offer one (a small difference it accepts,
// an invoice of another company).
/** The group headings' words, also read by the To do summary line above the list. */
export const GROUP_TITLES: Record<GroupKey, string> = {
  ready: "Ready",
  review: "Check the transfer",
  choose: "Pick the invoice",
  paid: "Check the paid invoice",
  nomatch: "Look for the invoice",
};

const GROUPS: { key: GroupKey; situation: Situation; title: string }[] = [
  { key: "ready", situation: "confirm", title: GROUP_TITLES.ready },
  { key: "review", situation: "choose", title: GROUP_TITLES.review },
  { key: "choose", situation: "choose", title: GROUP_TITLES.choose },
  { key: "paid", situation: "choose", title: GROUP_TITLES.paid },
  { key: "nomatch", situation: "nomatch", title: GROUP_TITLES.nomatch },
];

/** The groups in the list's order, for the To do summary line. */
export const GROUP_KEYS: GroupKey[] = GROUPS.map(({ key }) => key);

// A row to pick on which no open invoice has the amount, of its own company or promoted from
// another, while some already marked paid have it: its panel opens on the paid invoices of the
// amount. Nothing is preselected, and a row the link check demoted from recorded lands here too.
// A count absent (an older backend) or null (not counted) keeps the row under Pick: never claim
// what the data cannot show.
const groupKeyFor = (item: ReconciliationInboxItem): GroupKey => {
  const situation = situationForLight(item.light);
  if (situation === "confirm" || situation === "link") return "ready";
  if (!item.applied_idr && item.review) return "review";
  if (
    situation === "choose" &&
    item.open_candidates === 0 &&
    item.other_company_candidates === 0 &&
    item.recorded_candidates > 0
  )
    return "paid";
  return situation;
};

/** The rows in the list's order: group after group, each keeping the order it was given in. */
export const inListOrder = (
  rows: ReconciliationInboxItem[],
): ReconciliationInboxItem[] =>
  GROUPS.flatMap(({ key }) => rows.filter((item) => groupKeyFor(item) === key));

/** How many rows each group of the list holds. */
export const groupCounts = (
  rows: ReconciliationInboxItem[],
): Record<GroupKey, number> => {
  const counts: Record<GroupKey, number> = {
    ready: 0,
    review: 0,
    choose: 0,
    paid: 0,
    nomatch: 0,
  };
  for (const item of rows) counts[groupKeyFor(item)] += 1;
  return counts;
};

/** On a phone the opened transfer sits under the list: a tap takes her to it. */
function showOpenedOnPhone() {
  if (!window.matchMedia?.("(max-width: 767px)").matches) return;
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document
    .getElementById("cc-opened")
    ?.scrollIntoView?.({ block: "start", behavior: still ? "auto" : "smooth" });
}

// Counts describe the receiving company's pools before the panel cuts the lists.
// They cannot establish why a link was refused or rule out an invoice elsewhere.
function reviewHint(item: ReconciliationInboxItem): string | null {
  if (groupKeyFor(item) === "ready") return null;
  if ((item.applied_idr ?? 0) > 0)
    return "Part of this transfer is already used.";
  const clue = item.review;
  switch (clue?.reason) {
    case "interest":
      return "The bank lists interest. Check this before looking for an invoice.";
    case "refund":
      return "The bank lists a refund. Check the original payment.";
    case "less":
      return `The transfer is for less than ${clue.number}. Check for another payment or fees.`;
    case "sender": {
      const history = [
        clue.clients > 1 && `payments for ${clue.clients} clients`,
        clue.set_aside > 1 && `${clue.set_aside} transfers set aside`,
      ].filter(Boolean);
      if (history.length)
        return `This sender name appears on ${history.join(" and ")}. Check who this is for.`;
    }
  }
  if (item.light === "red") return "No clear match. Check the invoice number.";
  if ((item.other_company_candidates ?? 0) > 0)
    return "Check the company on the invoice.";
  if (item.open_strong && item.recorded_strong)
    return "Both open and paid invoices fit.";
  if (item.open_strong > 1) return "More than one open invoice fits.";
  if (item.recorded_strong > 1) return "Several paid invoices look possible.";
  if (item.recorded_strong === 1)
    return "Check what is already recorded on the paid invoice.";
  if (item.open_candidates && item.recorded_candidates)
    return `${item.open_candidates} open and ${item.recorded_candidates} paid. The amounts are close. Check who paid and when.`;
  if (item.open_candidates > 1)
    return `${item.open_candidates} open invoices are close in amount. Check who paid and when.`;
  if (item.recorded_candidates)
    return item.recorded_candidates === 1
      ? "Check the payer and date on the paid invoice."
      : `${item.recorded_candidates} paid invoices are close in amount. Check who paid and when.`;
  return "Check the payer, date and amount.";
}

export function TransferList({
  rows,
  openedId,
  onOpen,
}: {
  rows: ReconciliationInboxItem[];
  openedId: number | null;
  onOpen: (id: number) => void;
}) {
  return (
    <ul
      aria-label="Transfers"
      className="min-h-0 scroll-pt-9 overflow-y-auto rounded-[14px] max-md:max-h-72 cc-list border border-[var(--cc-edge)] bg-[var(--cc-card)]"
    >
      {GROUPS.map(({ key, situation, title }) => {
        const items = rows.filter((item) => groupKeyFor(item) === key);
        if (items.length === 0) return null;
        return (
          <Fragment key={key}>
            <li
              data-testid={`cc-group-${key}`}
              className={`${SITUATION_CLASS[situation]} sticky top-0 z-10 flex items-center gap-2 border-b border-[var(--cc-hair)] bg-[var(--cc-wash)] px-[22px] py-2 text-xs font-semibold text-[var(--cc-tx)]`}
            >
              <span
                aria-hidden="true"
                className="h-2 w-2 rounded-full bg-[var(--cc-mark)]"
              />
              <h2>{`${title} (${items.length})`}</h2>
            </li>
            {items.map((item) => {
              const opened = item.txn_id === openedId;
              const validDate = ccHasDate(item.txn_date);
              const hint = reviewHint(item);
              return (
                <li key={item.txn_id}>
                  <button
                    type="button"
                    data-testid={`inbox-row-${item.txn_id}`}
                    aria-current={opened ? "true" : undefined}
                    onClick={() => {
                      onOpen(item.txn_id);
                      showOpenedOnPhone();
                    }}
                    className={`${SITUATION_CLASS[situationForLight(item.light)]} relative grid min-h-[72px] w-full grid-cols-[40px_minmax(0,1fr)_auto] items-center gap-4 border-b border-[var(--cc-hair)] px-[22px] py-3 text-left text-[var(--cc-tx)] ${opened ? OPENED_ROW : ""}`}
                  >
                    {opened && (
                      <span
                        aria-hidden="true"
                        data-testid="cc-marker"
                        className="absolute bottom-2.5 left-0 top-2.5 w-1 rounded-r bg-[var(--cc-mark)]"
                      />
                    )}
                    <span className="flex flex-col items-start leading-none">
                      {validDate ? (
                        <>
                          <b className="font-serif text-xl font-semibold leading-none">
                            {ccD(item.txn_date)}
                          </b>
                          <span className="mt-[3px] text-xs text-[var(--cc-tx-2)]">
                            {ccMon(item.txn_date)}
                          </span>
                        </>
                      ) : (
                        <span className="text-xs text-[var(--cc-tx-2)]">
                          {item.txn_date}
                        </span>
                      )}
                    </span>
                    {item.payer_name ? (
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <span className="truncate text-sm font-medium">
                          {item.payer_name}
                        </span>
                        <span className="truncate text-xs text-[var(--cc-tx-2)]">
                          {item.description}
                        </span>
                      </span>
                    ) : (
                      <span className="line-clamp-2 text-sm font-medium [overflow-wrap:anywhere]">
                        {item.description || "(no memo)"}
                      </span>
                    )}
                    <span className="text-base font-medium">
                      <CcAmount value={item.amount_idr} />
                    </span>
                    {hint && (
                      <span className="col-span-2 col-start-2 -mt-2 text-xs font-medium text-[var(--cc-tx-2)]">
                        {hint}
                      </span>
                    )}
                  </button>
                </li>
              );
            })}
          </Fragment>
        );
      })}
    </ul>
  );
}

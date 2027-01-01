"use client";

/**
 * Prices and splits: per service what the client pays, what it costs, what the partner is owed and what stays with
 * us, direct and through the reseller. Confidential: the server answers the owner and the accountant only. Every
 * amount and both names come from the server; none is in this file.
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { Money } from "@balizero/core";
import {
  EYEBROW,
  Field,
  FOCUS,
  Masthead,
  Notice,
  SERIF_SECTION,
} from "@/components/workspace/r19";
import {
  accountingApi,
  type SplitListResponse,
  type SplitService,
} from "@/lib/api/workspace/accounting.api";
import { logger } from "@/lib/logger";
import { normalise } from "@/lib/practice-type-suggest";

const day = (iso: string) =>
  new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(`${iso}T00:00:00Z`));

/** The services in the list's own order, under the section they carry. */
function bySection(rows: SplitService[]): [string, SplitService[]][] {
  const sections = new Map<string, SplitService[]>();
  for (const row of rows)
    sections.set(row.section, [...(sections.get(row.section) ?? []), row]);
  return [...sections];
}

/**
 * The services that answer what was typed: every part starts at a word of theirs, in any order. Capitals never matter,
 * and the spaces after that word do not either ("c-1", "2years"). Never from the middle of a word: that finds "tsp"
 * inside "Dependent/Spouse". The codes carry words the names lack ("extend").
 */
function find(rows: SplitService[], typed: string): SplitService[] {
  const parts = normalise(typed).split(" ");
  return rows.filter((row) => {
    const words = normalise(
      [row.service, row.section, ...row.practice_codes].join(" "),
    ).split(" ");
    const tails = words.map((_, at) => words.slice(at).join(""));
    const has = (part: string) => tails.some((tail) => tail.startsWith(part));
    return parts.every(has) || has(parts.join(""));
  });
}

const CELL = "px-3 py-2.5 text-right align-top tabular-nums";
/** The first column of a channel: a hairline parts direct clients from the reseller. */
const EDGE = "border-l border-[var(--bz-border)]";

/** An amount, and struck through under it what it was in the list before when that differs. */
function Amount({
  value,
  before,
  strong = false,
  none = "—",
}: {
  value: number | null;
  before?: number | null;
  strong?: boolean;
  none?: string;
}) {
  if (value === null)
    return <span className="text-[var(--tx-secondary)]">{none}</span>;
  return (
    <>
      <Money
        value={value}
        className={
          strong ? "font-semibold text-[var(--state-success)]" : undefined
        }
      />
      {before !== undefined && before !== null && before !== value && (
        <span className="block text-xs text-[var(--tx-secondary)]">
          <span className="sr-only">was </span>
          <s>
            <Money value={before} />
          </s>
        </span>
      )}
    </>
  );
}

function ServiceRow({ row }: { row: SplitService }) {
  const before = row.previous;
  const share = row.partner_share_idr;
  const sold = row.reseller_price_idr !== null;
  return (
    <tr className="border-b border-[var(--bz-border)] hover:bg-[var(--bz-card-hover)]">
      <th
        scope="row"
        className="sticky left-0 bg-[var(--bz-base)] px-3 py-2.5 text-left align-top font-medium text-[var(--tx-pure)]"
      >
        {row.service}
        {row.note && (
          <span className="block text-xs font-normal text-[var(--tx-secondary)]">
            {row.note}
          </span>
        )}
      </th>
      <td className={`${CELL} ${EDGE}`}>
        <Amount value={row.price_idr} before={before?.price_idr} />
      </td>
      <td className={CELL}>
        <Amount value={row.cost_idr} before={before?.cost_idr} />
      </td>
      <td className={CELL}>
        <Amount
          value={share}
          before={before?.partner_share_idr}
          none="Not in the list"
        />
      </td>
      <td className={CELL}>
        <Amount value={row.margin_idr} before={before?.margin_idr} strong />
      </td>
      <td className={`${CELL} ${EDGE}`}>
        <Amount
          value={row.reseller_price_idr}
          before={before?.reseller_price_idr}
        />
      </td>
      <td className={CELL}>
        <Amount
          value={sold ? (row.reseller_partner_share_idr ?? share) : null}
          before={
            // No reseller price in the list before: there was no share on that channel.
            sold && before && before.reseller_price_idr !== null
              ? (before.reseller_partner_share_idr ?? before.partner_share_idr)
              : null
          }
          none={sold ? "Not in the list" : undefined}
        />
      </td>
      <td className={CELL}>
        <Amount
          value={row.reseller_margin_idr}
          before={before?.reseller_margin_idr}
          strong
        />
      </td>
    </tr>
  );
}

const HEAD = `${EYEBROW} px-3 py-2 text-right align-bottom`;

function SplitTable({
  list,
  rows: shown,
}: {
  list: NonNullable<SplitListResponse["list"]>;
  rows: SplitService[];
}) {
  return (
    // Focusable: on a phone the table scrolls sideways, and a keyboard must reach it. `relative` keeps the hidden "was"
    // of a far column inside the box: outside it, that word made the whole page wider than the screen.
    <div
      role="region"
      aria-label="Prices and splits"
      tabIndex={0}
      className={`relative overflow-x-auto ${FOCUS}`}
    >
      <table className="w-full min-w-[60rem] border-collapse text-[13px]">
        {/* A width of its own: the column stays in place on a phone, and a long note would cover the amounts. */}
        <colgroup>
          <col className="w-36 sm:w-52" />
        </colgroup>
        <colgroup span={4} />
        <colgroup span={3} />
        <thead>
          <tr>
            <td />
            <th
              scope="colgroup"
              colSpan={4}
              className={`${EDGE} px-3 pt-2 text-left font-medium`}
            >
              Direct client
            </th>
            <th
              scope="colgroup"
              colSpan={3}
              className={`${EDGE} px-3 pt-2 text-left font-medium`}
            >
              Through {list.reseller_label}
            </th>
          </tr>
          <tr className="border-b border-[var(--tx-pure)]">
            <th
              scope="col"
              className={`${EYEBROW} px-3 py-2 text-left align-bottom`}
            >
              Service
            </th>
            <th scope="col" className={`${HEAD} ${EDGE}`}>
              Price
            </th>
            <th scope="col" className={HEAD}>
              Cost
            </th>
            <th scope="col" className={HEAD}>
              To {list.partner_label}
            </th>
            <th scope="col" className={HEAD}>
              Our margin
            </th>
            <th scope="col" className={`${HEAD} ${EDGE}`}>
              Price
            </th>
            <th scope="col" className={HEAD}>
              To {list.partner_label}
            </th>
            <th scope="col" className={HEAD}>
              Our margin
            </th>
          </tr>
        </thead>
        {bySection(shown).map(([section, rows]) => (
          <tbody key={section}>
            <tr>
              <th
                scope="rowgroup"
                colSpan={8}
                className="px-3 pb-1.5 pt-6 text-left text-base text-[var(--tx-pure)]"
                style={SERIF_SECTION}
              >
                {section}
              </th>
            </tr>
            {rows.map((row) => (
              <ServiceRow key={row.service} row={row} />
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}

export default function SplitsPage() {
  // null: the newest list.
  const [wanted, setWanted] = useState<string | null>(null);
  // Kept across dates: the same service in the list before.
  const [typed, setTyped] = useState("");
  // Each answer carries the date it was asked for, so no list shows under another's date.
  const [answer, setAnswer] = useState<{
    wanted: string | null;
    data: SplitListResponse;
  } | null>(null);
  const [failure, setFailure] = useState<{
    wanted: string | null;
    refused: boolean;
  } | null>(null);

  useEffect(() => {
    let current = true;
    accountingApi
      .getSplits(wanted ?? undefined)
      .then((data) => {
        if (!current) return;
        setAnswer({ wanted, data });
        setFailure(null);
      })
      .catch((err: unknown) => {
        if (!current) return;
        const refused =
          (err as { statusCode?: unknown } | null)?.statusCode === 403;
        setFailure({ wanted, refused });
        if (!refused)
          logger.error("accounting splits load failed", {}, err as Error);
      });
    return () => {
      current = false;
    };
  }, [wanted]);

  const failed = failure?.wanted === wanted ? failure : null;
  const data = !failed && answer?.wanted === wanted ? answer.data : null;
  const list = data?.list ?? null;
  const found = list ? find(list.rows, typed) : [];
  // The dates stay in the menu while another list loads.
  const versions = failed?.refused ? [] : (answer?.data.versions ?? []);

  return (
    <div className="p-6 max-sm:p-0">
      <Link
        href="/accounting"
        className="mb-4 inline-flex items-center gap-1.5 text-sm font-semibold text-[var(--bz-text-2)] hover:text-[var(--bz-text-1)] max-sm:min-h-11"
      >
        <ArrowLeft className="h-4 w-4" /> Back to Accounting
      </Link>
      <Masthead
        eyebrow="Confidential"
        title="Prices and splits"
        sub="What the client pays, what it costs, what we owe and what stays with us. Only the owner and the accountant can open this page."
        actions={
          versions.length > 0 ? (
            <label className="flex items-center gap-2 text-sm text-[var(--bz-text-2)]">
              Valid from
              <select
                className="rounded border border-[var(--line-control)] bg-[var(--bz-card)] px-2 py-1 max-sm:min-h-11 max-sm:text-base"
                value={wanted ?? versions[0]}
                onChange={(event) => setWanted(event.target.value)}
              >
                {versions.map((version) => (
                  <option key={version} value={version}>
                    {day(version)}
                  </option>
                ))}
              </select>
            </label>
          ) : undefined
        }
      />
      {failed ? (
        <Notice role="alert">
          {failed.refused
            ? "This page is only for the owner and the accountant."
            : "The list could not be loaded. Reload the page; if it happens again, tell Zero."}
        </Notice>
      ) : !data ? (
        <p role="status" className="text-sm text-[var(--tx-secondary)]">
          Loading the list…
        </p>
      ) : !list ? (
        <Notice tone="wait">No list has been saved yet.</Notice>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
            <Field
              id="find-service"
              label="Find a service"
              type="search"
              autoComplete="off"
              placeholder="C1, EPO, investor extend"
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
              wrapperClassName="w-full max-w-sm"
            />
            {list.previous_valid_from && (
              <p className="text-xs text-[var(--tx-secondary)]">
                Struck through: the amount in the list of{" "}
                {day(list.previous_valid_from)}.
              </p>
            )}
          </div>
          {/* Always here, so a screen reader hears it change. */}
          <p
            role="status"
            className="break-words text-sm text-[var(--tx-secondary)]"
          >
            {typed.trim() &&
              (found.length > 0
                ? `${found.length} of ${list.rows.length} services`
                : `No service here answers “${typed.trim()}”.`)}
          </p>
          {found.length > 0 && <SplitTable list={list} rows={found} />}
        </>
      )}
    </div>
  );
}

"use client";

import { useRouter } from "next/navigation";
import {
  EYEBROW,
  FOCUS,
  LedgerSection,
  NumberedList,
  StatePill,
} from "@/components/workspace/r19";
import { formatCardDate } from "./documentValidity";
import type {
  ClientLeadsTo,
  ClientLeadsToRow,
} from "@/lib/types/client-leads-to";

export function groupServicesByCompany(rows: ClientLeadsToRow[]): {
  company: ClientLeadsToRow["company"];
  rows: ClientLeadsToRow[];
}[] {
  const groups = new Map<
    number | null,
    { company: ClientLeadsToRow["company"]; rows: ClientLeadsToRow[] }
  >();
  for (const row of rows) {
    const id = row.company?.id ?? null;
    const group = groups.get(id);
    if (group) group.rows.push(row);
    else groups.set(id, { company: row.company, rows: [row] });
  }
  return Array.from(groups.values()).sort((a, b) => {
    if (!a.company) return b.company ? 1 : 0;
    if (!b.company) return -1;
    const aName = a.company.name.toLowerCase();
    const bName = b.company.name.toLowerCase();
    return (
      (aName < bName ? -1 : aName > bName ? 1 : 0) ||
      a.company.id - b.company.id
    );
  });
}

export function servicesStillNeededShown(
  read: ClientLeadsTo | null | undefined,
): boolean {
  return (
    !!read &&
    (read.rows.some((row) => row.state !== "covered") ||
      read.practices.some((practice) => practice.unanswered > 0))
  );
}

export function ServicesStillNeeded({
  n,
  read,
}: {
  n: number;
  read: ClientLeadsTo;
}) {
  const router = useRouter();
  if (!servicesStillNeededShown(read)) return null;
  const rows = read.rows.filter((row) => row.state !== "covered");
  const headings = rows.some((row) => row.company !== null);
  const covered = read.rows.length - rows.length;
  const unanswered = read.practices.filter(
    (practice) => practice.unanswered > 0,
  );
  // A finger gets the 44px of an r19 row; a pointer keeps the sentence tight.
  const button = (id: number, label: string) => (
    <button
      type="button"
      className={`${FOCUS} underline underline-offset-4 hover:text-[var(--tx-pure)] [@media(hover:none)]:inline-flex [@media(hover:none)]:min-h-11 [@media(hover:none)]:items-center`}
      onClick={() => router.push(`/process/${id}`)}
      aria-label={`Go to ${label}`}
    >
      {label}
    </button>
  );
  // Copper is a person, never a status (r19 law 1): no state of the read says
  // who acts next, so no row takes the tone "you".
  const status: Record<
    Exclude<ClientLeadsToRow["state"], "covered">,
    { tone: "ours" | "wait"; label: string }
  > = {
    missing: { tone: "wait", label: "Not opened" },
    unclear: { tone: "ours", label: "To check" },
    periodic: { tone: "wait", label: "Recurring" },
  };
  return (
    <LedgerSection
      n={n}
      tone="wait"
      title="Services this client may still need"
    >
      <div className="space-y-4 py-4">
        {groupServicesByCompany(rows).map((group) => (
          <div key={group.company?.id ?? "none"} className="space-y-2">
            {headings && (
              <h3 className={EYEBROW}>
                {group.company?.name ?? "No company recorded"}
              </h3>
            )}
            <NumberedList
              items={group.rows.flatMap((row) => {
                if (row.state === "covered") return [];
                const latest = row.has[0];
                const oneLink = row.from.every(
                  (source) => source.link_id === row.from[0]?.link_id,
                );
                return [
                  {
                    id: `${row.to.key}-${row.from.map((source) => source.link_id).join("-")}`,
                    title: row.to.label,
                    tone: status[row.state].tone,
                    right: <StatePill {...status[row.state]} />,
                    detail: (
                      <>
                        {oneLink && row.reason && (
                          <span className="block">{row.reason}</span>
                        )}
                        {oneLink && row.earliest && (
                          <span className="block">
                            Earliest: {row.earliest}
                          </span>
                        )}
                        {oneLink && row.state === "periodic" && row.period && (
                          <span className="block">Every {row.period}</span>
                        )}
                        {latest ? (
                          <span className="block">
                            Already has:{" "}
                            {button(
                              latest.practice_id,
                              `${latest.type_name ?? "Practice"} #${latest.practice_id}`,
                            )}{" "}
                            (opened {formatCardDate(latest.created_at, true)})
                            {row.has.length > 1 &&
                              ` and ${row.has.length - 1} more`}
                          </span>
                        ) : (
                          row.state === "periodic" &&
                          row.covered_periods.length === 0 && (
                            <span className="block">None opened yet.</span>
                          )
                        )}
                        {row.state === "periodic" &&
                          row.covered_periods.length > 0 && (
                            <span className="block">
                              Covered:{" "}
                              {row.covered_periods.map(
                                ({ period_key: key, held_by: by }, i) => (
                                  <span key={key}>
                                    {i > 0 && ", "}
                                    {"practice_id" in by
                                      ? button(
                                          by.practice_id,
                                          `${key} (#${by.practice_id})`,
                                        )
                                      : `${key} (another practice)`}
                                  </span>
                                ),
                              )}
                            </span>
                          )}
                        {row.state === "unclear" && (
                          <span className="block">
                            {row.one_per === "person"
                              ? "One per person: check whether someone else still needs it."
                              : "It exists for another company or with no company recorded: check whether it covers this one."}
                          </span>
                        )}
                        {!oneLink && (
                          <span className="block">
                            Each practice below suggests it for its own reason.
                          </span>
                        )}
                        <span className="block">
                          Suggested by:{" "}
                          {row.from.map((source, i) => (
                            <span
                              key={`${source.practice_id}-${source.link_id}`}
                            >
                              {i > 0 && ", "}
                              {button(
                                source.practice_id,
                                `${source.type_name ?? "Practice"} #${source.practice_id}`,
                              )}
                            </span>
                          ))}
                        </span>
                      </>
                    ),
                  },
                ];
              })}
            />
          </div>
        ))}
        {covered > 0 && (
          <p className="text-sm text-[var(--tx-secondary)]">
            {rows.length === 0
              ? covered === 1
                ? "1 service is already covered by a practice of this client."
                : `${covered} services are already covered by practices of this client.`
              : covered === 1
                ? "1 more is already covered by a practice of this client."
                : `${covered} more are already covered by practices of this client.`}
          </p>
        )}
        {unanswered.length > 0 && (
          <div className="space-y-2">
            <h3 className={EYEBROW}>Answers that could change this list</h3>
            <p className="text-sm text-[var(--tx-secondary)]">
              A service is suggested only once its questions are answered.
            </p>
            {unanswered.map((practice) => (
              <p key={practice.id}>
                {button(
                  practice.id,
                  `${practice.type.name ?? "Practice"} #${practice.id}: ${practice.unanswered} ${practice.unanswered === 1 ? "question" : "questions"} not answered`,
                )}
              </p>
            ))}
          </div>
        )}
      </div>
    </LedgerSection>
  );
}

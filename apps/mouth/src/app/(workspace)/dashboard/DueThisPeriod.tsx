"use client";

/**
 * "Due this period" on the desk: one line per proposal of `GET /api/crm/duties/due`, and the four
 * things staff do with it: Add to #id, Set the period of #id, Open, Not needed, Stop from here. The
 * server decides who sees what; this draws what it receives. Resume is on the client's Tax tab.
 *
 * Nothing outlives the section. `mounted` is true while it is mounted (again true after the
 * development double mount): after every await a section that is gone sets no state and says
 * nothing. `busyRef` lets one write run at a time in the whole section.
 */

import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useTeamMembers } from "@/hooks/useTeamMembers";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  dayOf,
  firstOfPair,
  parseDecisionAnswer,
  parseDutyDesk,
  parseOpenAnswer,
  parseTaxMembers,
  proposalKey,
  refOf,
  refusalOf,
  stopEffect,
  type DutyDesk,
  type DutyProposal,
} from "@/lib/types/duty-desk";
import { DeskLink, LedgerRow, LedgerSection } from "./desk";
import { dutyDeskKey, useDutyDesk } from "./_lib/useDutyDesk";

const UNREAD = "What is due could not be read.";
const NOT_OPENED = "The practice was not opened. Try again.";
const NOT_RECORDED = "The decision was not recorded. Try again.";
const NOT_SET = "The period was not set. Try again.";
const GONE = "This proposal is no longer on your desk.";
const ASSIGNEE =
  "Assign the proposal's consultant or an active member of the tax team.";
const INACTIVE = "This company is inactive: nothing can be opened for it.";
const STOP_UNSURE =
  "The stop could not be confirmed. Try again: it is never recorded twice.";
const STOP_UNCHECKED =
  "The desk could not be checked, so nothing was stopped. Try again.";
const STOP_REASON = "The reason must be 1 to 500 characters.";
const NO_CLIENT = "Link a client to this company to stop this duty.";

export const BUTTON =
  "min-h-11 md:min-h-8 focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]";
export const FIELD =
  "w-full max-w-[320px] border border-[var(--line-control)] bg-[var(--bz-card)] px-2 py-1.5 text-[12px] text-[var(--tx-pure)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]";
export const NOTE = "text-[11px] leading-[1.5] text-[var(--tx-secondary)]";

type Kind = "open" | "decide" | "stop";
type FocusPlace =
  | { to: "opener"; key: string; kind: Kind }
  | { to: "status" }
  | { to: "heading" };
/** `from` is where the focus was when the target was set. */
type FocusTarget = FocusPlace & { from: Element | null };

/** What the person is told, whether to read again, and whether the form keeps its request id. */
export interface Said {
  message: string;
  reread: boolean;
  holder: number | null;
  freshId: boolean;
}

export function say(err: unknown, fallback: string): Said {
  const refusal = refusalOf(err);
  const base = {
    message: fallback,
    reread: false,
    holder: null,
    freshId: false,
  };
  const { status, code, message } = refusal;
  if (status === 409 && code !== null && message !== null) {
    const said = { ...base, message, reread: true, holder: refusal.holder };
    if (code === "assignee_not_allowed")
      return { ...said, message: ASSIGNEE, reread: false };
    if (code === "company_inactive") return { ...said, message: INACTIVE };
    if (code === "request_id_reused") return { ...said, freshId: true };
    return said;
  }
  if (status === 404 && message !== null) {
    return {
      ...base,
      message: message === "Not found" ? GONE : message,
      reread: true,
    };
  }
  if (status === 403 && message !== null) return { ...base, message };
  return base;
}

const companyOf = (p: DutyProposal) =>
  p.company_name ?? `Company #${p.company_id}`;
const labelOf = (p: DutyProposal) => `${p.title} · ${companyOf(p)}`;
/** The client a stop is shown under: the proposal's own, else the first linked (the server's order). */
function clientOf(p: DutyProposal): { id: number; name: string } {
  const entry =
    p.clients.find((c) => c.client_id === p.client_id) ?? p.clients[0];
  return {
    id: entry.client_id,
    name: entry.client_name ?? `Client #${entry.client_id}`,
  };
}

const consultantOf = (p: DutyProposal) =>
  p.consultant ? (p.consultant.name ?? p.consultant.email) : "Unassigned";

function dueOf(p: DutyProposal): string {
  if (p.due_date === null) return "No date";
  return `${p.overdue ? "Overdue" : "Due"} ${p.overdue ? "· " : ""}${dayOf(p.due_date)}`;
}

export function DueThisPeriod({ identity }: { identity: string }) {
  const titleId = useId();
  const query = useDutyDesk(identity);
  const desk = query.data;
  const ctl = useDueActions(identity, titleId, query.dataUpdatedAt, desk);
  // A failed read says so once, here: also when the last good read held no proposal (a 404, `null`, stays silent).
  if (
    query.isError &&
    (desk === undefined || (desk !== null && desk.proposals.length === 0))
  ) {
    return (
      <LedgerSection
        ordinal="A"
        title="Due this period"
        titleId={titleId}
        className="mt-6 w-full"
      >
        <div className="flex flex-wrap items-center gap-3 py-3">
          <p role="alert" className="text-[12px] text-[var(--state-warning)]">
            {UNREAD}
          </p>
          <Button
            size="sm"
            variant="outline"
            className={BUTTON}
            onClick={() => void query.refetch()}
          >
            Retry
          </Button>
        </div>
      </LedgerSection>
    );
  }
  if (!desk || desk.proposals.length === 0) return null;
  return (
    <DueSection
      desk={desk}
      ctl={ctl}
      titleId={titleId}
      failed={query.isError}
      retry={() => void query.refetch()}
    />
  );
}

/** The section's state and writes. It lives in the outer component, so a write that is in flight survives a read that empties the section. */
function useDueActions(
  identity: string,
  titleId: string,
  readAt: number,
  desk: DutyDesk | null | undefined,
) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const mounted = useRef(true);
  const [editor, setEditor] = useState<{ key: string; kind: Kind } | null>(
    null,
  );
  const [opened, setOpened] = useState<{ id: number; text: string } | null>(
    null,
  );
  const [stopped, setStopped] = useState<{
    text: string;
    link: { href: string; text: string } | null;
  } | null>(null);
  const [held, setHeld] = useState<{
    key: string;
    practice: number;
    seen: boolean;
  } | null>(null);
  // A holder link lives until the next read after the refusal's own re-read.
  const lastRead = useRef(readAt);
  useEffect(() => {
    if (lastRead.current === readAt) return;
    lastRead.current = readAt;
    setHeld((h) => (h === null ? null : h.seen ? null : { ...h, seen: true }));
  }, [readAt]);
  const focusNext = useRef<FocusTarget | null>(null);
  const openers = useRef(new Map<string, HTMLButtonElement | null>());
  const statusRef = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  // Focus moves only when it is on nothing: never from where the person has gone meanwhile.
  useEffect(() => {
    const target = focusNext.current;
    if (busy || target === null) return;
    const active = document.activeElement;
    if (active && active !== document.body) {
      // Still in the editor where the gesture left it: it is about to leave, so the target waits for the render that removes it.
      if (active !== target.from || !active.closest("form"))
        focusNext.current = null;
      return;
    }
    focusNext.current = null;
    if (target.to === "opener") {
      openers.current.get(`${target.key}|${target.kind}`)?.focus();
    } else if (target.to === "status") {
      statusRef.current?.querySelector("a")?.focus();
    } else {
      const heading = document.getElementById(titleId);
      heading?.setAttribute("tabindex", "-1");
      heading?.focus();
    }
  });

  // A Stop editor whose row has lost its linked clients closes for good: nothing can be stopped there.
  const stopUnlinked =
    editor?.kind === "stop" &&
    (desk?.proposals ?? []).some(
      (p) => proposalKey(p) === editor.key && p.clients.length === 0,
    );
  useEffect(() => {
    if (!stopUnlinked) return;
    focusNext.current = { to: "heading", from: document.activeElement };
    setEditor(null);
  }, [stopUnlinked]);

  const reread = useCallback(
    () => queryClient.invalidateQueries({ queryKey: dutyDeskKey(identity) }),
    [queryClient, identity],
  );

  /** One write at a time in the section; the write's own re-read is awaited inside it. */
  const run = useCallback(async (task: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setHeld(null);
    try {
      await task();
    } finally {
      busyRef.current = false;
      if (mounted.current) setBusy(false);
    }
  }, []);

  const closeEditor = (target: FocusPlace | null) => {
    focusNext.current = target && { ...target, from: document.activeElement };
    setEditor(null);
  };

  const toggle = (key: string, kind: Kind) =>
    setEditor((current) =>
      current?.key === key && current.kind === kind ? null : { key, kind },
    );

  const putPeriod = (proposal: DutyProposal, practiceId: number) =>
    run(async () => {
      const key = proposalKey(proposal);
      let said: Said | null = null;
      try {
        const raw = await api.put<unknown>(
          `/api/crm/practices/${practiceId}/periods`,
          {
            duty_key: proposal.duty_key,
            period_key: proposal.period_key,
            company_id: proposal.company_id,
          },
        );
        if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
          said = { ...say(null, NOT_SET), reread: true };
        }
      } catch (err) {
        said = say(err, NOT_SET);
      }
      if (!mounted.current) return;
      if (said === null) {
        toast.success(`Period set on practice #${practiceId}`, {
          description: proposal.title,
        });
        focusNext.current = { to: "heading", from: document.activeElement };
        await reread();
        return;
      }
      toast.error(said.message);
      if (said.holder !== null)
        setHeld({ key, practice: said.holder, seen: false });
      if (said.reread) await reread();
    });

  const showOpened = (value: { id: number; text: string } | null) => {
    setStopped(null);
    setOpened(value);
  };
  const showStopped = (value: NonNullable<typeof stopped>) => {
    setOpened(null);
    setStopped(value);
  };

  return {
    busy,
    editor,
    opened,
    setOpened: showOpened,
    stopped,
    showStopped,
    held,
    mounted,
    openers,
    statusRef,
    run,
    reread,
    closeEditor,
    toggle,
    putPeriod,
  };
}

type Actions = ReturnType<typeof useDueActions>;

function DueSection({
  desk,
  titleId,
  failed,
  retry,
  ctl,
}: {
  desk: DutyDesk;
  titleId: string;
  failed: boolean;
  retry: () => void;
  ctl: Actions;
}) {
  const {
    busy,
    editor,
    opened,
    setOpened,
    stopped,
    showStopped,
    held,
    mounted,
    openers,
    statusRef,
    run,
    reread,
    closeEditor,
    toggle,
    putPeriod,
  } = ctl;
  const rows = firstOfPair(desk.proposals);
  const overdue = desk.proposals.filter((p) => p.overdue).length;

  return (
    <LedgerSection
      ordinal="A"
      title="Due this period"
      titleId={titleId}
      meta={`${desk.proposals.length} due · ${overdue} overdue · as of ${dayOf(desk.as_of)}`}
      className="mt-6 w-full"
    >
      {failed ? (
        <div className="flex flex-wrap items-center gap-3 py-2">
          <p role="alert" className="text-[12px] text-[var(--state-warning)]">
            {UNREAD}
          </p>
          <Button
            size="sm"
            variant="outline"
            className={BUTTON}
            onClick={retry}
          >
            Retry
          </Button>
        </div>
      ) : null}
      {stopped !== null ? (
        <p
          ref={statusRef}
          role="status"
          className="flex flex-wrap items-center gap-x-3 border-b border-[var(--bz-border)] py-1.5 text-[12px] text-[var(--tx-pure)]"
        >
          <span>{stopped.text}</span>
          {stopped.link !== null ? (
            <DeskLink href={stopped.link.href}>{stopped.link.text}</DeskLink>
          ) : null}
        </p>
      ) : null}
      {opened !== null ? (
        <p
          ref={statusRef}
          role="status"
          className="flex flex-wrap items-center gap-x-3 border-b border-[var(--bz-border)] py-1.5 text-[12px] text-[var(--tx-pure)]"
        >
          <span>{opened.text}</span>
          <DeskLink href={`/process/${opened.id}`}>
            Go to practice #{opened.id}
          </DeskLink>
        </p>
      ) : null}
      <ul>
        {desk.proposals.map((proposal, index) => {
          const key = proposalKey(proposal);
          const label = labelOf(proposal);
          const mine = editor?.key === key ? editor.kind : null;
          const setPeriod = proposal.set_period_of;
          const hiddenSet = setPeriod.filter((r) => refOf(r) === null);
          const addTo = refOf(proposal.add_to);
          const duty = desk.duties.find((d) => d.key === proposal.duty_key);
          const canOpen = setPeriod.length === 0 && proposal.clients.length > 0;
          const opener = (kind: Kind) => (el: HTMLButtonElement | null) => {
            openers.current.set(`${key}|${kind}`, el);
          };
          return (
            <li
              key={key}
              data-testid="due-proposal"
              data-overdue={String(proposal.overdue)}
              className="border-b border-[var(--bz-border)] [overflow-wrap:anywhere]"
            >
              <LedgerRow
                primary={proposal.title}
                secondary={companyOf(proposal)}
                state={
                  <span className="text-[11px] text-[var(--tx-secondary)]">
                    {consultantOf(proposal)}
                  </span>
                }
                trailing={
                  <span
                    className={
                      proposal.overdue ? "text-[var(--state-warning)]" : ""
                    }
                  >
                    {dueOf(proposal)}
                  </span>
                }
                className="border-b-0"
              />
              <Details proposal={proposal} first={rows[index]} />
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5 pb-2 pl-[34px] md:pl-[42px]">
                {addTo !== null ? (
                  <Button
                    size="sm"
                    variant="outline"
                    className={BUTTON}
                    disabled={busy}
                    aria-label={`Add to #${addTo}: ${label}`}
                    onClick={() => void putPeriod(proposal, addTo)}
                  >
                    Add to #{addTo}
                  </Button>
                ) : null}
                {setPeriod.map((ref, at) => {
                  const id = refOf(ref);
                  if (id === null) return null;
                  return (
                    <Button
                      key={`set-${id}-${at}`}
                      size="sm"
                      variant="outline"
                      className={BUTTON}
                      disabled={busy}
                      aria-label={`Set the period of #${id}: ${label}`}
                      onClick={() => void putPeriod(proposal, id)}
                    >
                      Set the period of #{id}
                    </Button>
                  );
                })}
                {hiddenSet.map((_, at) => (
                  <span key={`hidden-${at}`} className={NOTE}>
                    A practice of this company has no period yet (not visible to
                    you).
                  </span>
                ))}
                {canOpen && duty && duty.open_types.length > 0 ? (
                  <Button
                    ref={opener("open")}
                    size="sm"
                    className={BUTTON}
                    disabled={busy}
                    aria-expanded={mine === "open"}
                    aria-label={`Open: ${label}`}
                    onClick={() => toggle(key, "open")}
                  >
                    Open
                  </Button>
                ) : null}
                {canOpen && duty && duty.open_types.length === 0 ? (
                  <span className={NOTE}>No active service for this duty</span>
                ) : null}
                <Button
                  ref={opener("decide")}
                  size="sm"
                  variant="outline"
                  className={BUTTON}
                  disabled={busy}
                  aria-expanded={mine === "decide"}
                  aria-label={`Not needed: ${label}`}
                  onClick={() => toggle(key, "decide")}
                >
                  Not needed
                </Button>
                {proposal.clients.length > 0 ? (
                  <Button
                    ref={opener("stop")}
                    size="sm"
                    variant="outline"
                    className={BUTTON}
                    disabled={busy}
                    aria-expanded={mine === "stop"}
                    aria-label={`Stop from here: ${label}`}
                    onClick={() => toggle(key, "stop")}
                  >
                    Stop from here
                  </Button>
                ) : (
                  <span className={NOTE}>{NO_CLIENT}</span>
                )}
              </div>
              {held !== null && held.key === key ? (
                <p className="pb-2 pl-[34px] md:pl-[42px]">
                  <DeskLink href={`/process/${held.practice}`}>
                    Held by practice #{held.practice}
                  </DeskLink>
                </p>
              ) : null}
              {mine === "open" && duty ? (
                <OpenEditor
                  proposal={proposal}
                  types={duty.open_types}
                  busy={busy}
                  run={run}
                  isMounted={() => mounted.current}
                  reread={reread}
                  onCancel={() =>
                    closeEditor({ to: "opener", key, kind: "open" })
                  }
                  onDone={(id, text) => {
                    toast.success(`Practice #${id} opened`, {
                      description: proposal.title,
                    });
                    setOpened({ id, text });
                    closeEditor({ to: "status" });
                  }}
                />
              ) : null}
              {mine === "decide" ||
              (mine === "stop" && proposal.clients.length > 0) ? (
                <DecideEditor
                  key={mine}
                  decision={mine === "stop" ? "stop_from" : "not_needed"}
                  proposals={desk.proposals}
                  proposal={proposal}
                  busy={busy}
                  run={run}
                  isMounted={() => mounted.current}
                  reread={reread}
                  onCancel={() =>
                    closeEditor({
                      to: "opener",
                      key,
                      kind: mine === "stop" ? "stop" : "decide",
                    })
                  }
                  onDone={() => {
                    if (mine === "stop") {
                      const client = clientOf(proposal);
                      toast.success(
                        `Stopped from ${proposal.period_label}: ${proposal.duty_label}`,
                        { description: companyOf(proposal) },
                      );
                      showStopped({
                        text: `Stopped: ${proposal.duty_label} of ${companyOf(proposal)} from ${proposal.period_label}.`,
                        link: {
                          href: `/clients/${client.id}?tab=tax`,
                          text: `Tax tab of ${client.name}`,
                        },
                      });
                      closeEditor({ to: "status" });
                      return;
                    }
                    toast.success(`Not needed: ${proposal.title}`, {
                      description: label,
                    });
                    closeEditor({ to: "heading" });
                  }}
                  onGone={() => {
                    showStopped({
                      text: `${label} is no longer on your desk. Nothing was stopped.`,
                      link: null,
                    });
                    closeEditor({ to: "heading" });
                  }}
                />
              ) : null}
            </li>
          );
        })}
      </ul>
    </LedgerSection>
  );
}

function Details({
  proposal,
  first,
}: {
  proposal: DutyProposal;
  first: boolean;
}) {
  const { clients, client_id: chosen, dates } = proposal;
  const client = clients.find((c) => c.client_id === chosen);
  let clientLine = "No client is linked to this company";
  if (client) {
    clientLine = `Client: ${client.client_name ?? `Client #${client.client_id}`}`;
  } else if (clients.length > 0) {
    clientLine = `Client to choose (${clients.length} linked)`;
  }
  const earlier = proposal.earlier_without_practice;
  return (
    <div className={`${NOTE} space-y-0.5 pb-1.5 pl-[34px] md:pl-[42px]`}>
      <p>{clientLine}</p>
      {proposal.closure_on_file.map((ref, at) => {
        const id = refOf(ref);
        return id === null ? (
          <p key={at}>Closure on file (a practice not visible to you)</p>
        ) : (
          <p key={at}>
            <DeskLink href={`/process/${id}`}>Closure on file (#{id})</DeskLink>
          </p>
        );
      })}
      {first && earlier > 0 ? (
        <p>
          {earlier === 1
            ? "1 earlier period without a practice"
            : `${earlier} earlier periods without a practice`}
        </p>
      ) : null}
      {dates.length > 0 ? (
        <details>
          <summary
            className="min-h-6 cursor-pointer"
            aria-label={`Dates (${dates.length}): ${labelOf(proposal)}`}
          >
            Dates ({dates.length})
          </summary>
          <ul className="pl-3">
            {dates.map((date) => (
              <li key={date.rule_id}>
                {[
                  date.rule_name,
                  dayOf(date.due_date),
                  ...(date.overdue ? ["overdue"] : []),
                  ...(date.condition ? [date.condition.label] : []),
                ].join(" · ")}
                {date.needs_review_reason ? (
                  <span className="block">{date.needs_review_reason}</span>
                ) : null}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

interface EditorProps {
  proposal: DutyProposal;
  busy: boolean;
  run: (task: () => Promise<void>) => Promise<void>;
  isMounted: () => boolean;
  reread: () => Promise<unknown>;
  onCancel: () => void;
}

export function Refusal({
  text,
  holder,
}: {
  text: string | null;
  holder: number | null;
}) {
  if (text === null) return null;
  return (
    <div role="alert" className="text-[12px] text-[var(--state-warning)]">
      <p>{text}</p>
      {holder !== null ? (
        <DeskLink href={`/process/${holder}`}>
          Held by practice #{holder}
        </DeskLink>
      ) : null}
    </div>
  );
}

function OpenEditor({
  proposal,
  types,
  busy,
  run,
  isMounted,
  reread,
  onCancel,
  onDone,
}: EditorProps & {
  types: { practice_type_id: number; name: string }[];
  onDone: (practiceId: number, text: string) => void;
}) {
  const ids = [useId(), useId(), useId()];
  const roster = useTeamMembers();
  const members = parseTaxMembers(roster.data).filter(
    (m) => m.email !== proposal.consultant?.email.trim().toLowerCase(),
  );
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());
  const [client, setClient] = useState(
    proposal.client_id === null ? "" : String(proposal.client_id),
  );
  const tier = proposal.latest_claim.practice_type_id;
  const [service, setService] = useState(
    types.some((t) => t.practice_type_id === tier) ? String(tier) : "",
  );
  const [assignee, setAssignee] = useState("");
  const [refusal, setRefusal] = useState<{
    text: string;
    holder: number | null;
  } | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (busy || client === "" || service === "") return;
    void run(async () => {
      const body: Record<string, unknown> = {
        client_id: Number(client),
        company_id: proposal.company_id,
        duty_key: proposal.duty_key,
        period_key: proposal.period_key,
        practice_type_id: Number(service),
        request_id: requestId,
      };
      if (assignee !== "") body.assigned_to = assignee;
      let said: Said | null = null;
      let answer = null;
      try {
        answer = parseOpenAnswer(
          await api.post<unknown>("/api/crm/duties/open", body),
        );
        if (answer === null) said = { ...say(null, NOT_OPENED), reread: true };
      } catch (err) {
        said = say(err, NOT_OPENED);
      }
      if (!isMounted()) return;
      if (said === null && answer !== null) {
        onDone(
          answer.practice_id,
          `Opened practice #${answer.practice_id} · ${labelOf(proposal)}`,
        );
        await reread();
        return;
      }
      if (said === null) return;
      setRefusal({ text: said.message, holder: said.holder });
      if (said.freshId) setRequestId(crypto.randomUUID());
      if (said.reread) await reread();
    });
  };

  const keys = (event: KeyboardEvent) => {
    if (event.key === "Escape" && !busy) onCancel();
  };

  return (
    <form
      aria-label={`Open ${labelOf(proposal)}`}
      onSubmit={submit}
      onKeyDown={keys}
      className="grid gap-2 pb-3 pl-[34px] md:pl-[42px]"
    >
      <Refusal text={refusal?.text ?? null} holder={refusal?.holder ?? null} />
      <label htmlFor={ids[0]} className={NOTE}>
        Client
      </label>
      <select
        id={ids[0]}
        className={FIELD}
        value={client}
        disabled={busy}
        onChange={(e) => setClient(e.target.value)}
      >
        <option value="">Choose a client</option>
        {proposal.clients.map((c) => (
          <option key={c.client_id} value={String(c.client_id)}>
            {c.client_name ?? `Client #${c.client_id}`}
          </option>
        ))}
      </select>
      <label htmlFor={ids[1]} className={NOTE}>
        Service
      </label>
      <select
        id={ids[1]}
        className={FIELD}
        value={service}
        disabled={busy}
        onChange={(e) => setService(e.target.value)}
      >
        <option value="">Choose a service</option>
        {types.map((t) => (
          <option key={t.practice_type_id} value={String(t.practice_type_id)}>
            {t.name}
          </option>
        ))}
      </select>
      <label htmlFor={ids[2]} className={NOTE}>
        Assign to
      </label>
      <select
        id={ids[2]}
        className={FIELD}
        value={assignee}
        disabled={busy}
        onChange={(e) => setAssignee(e.target.value)}
      >
        <option value="">{consultantOf(proposal)}</option>
        {members.map((m) => (
          <option key={m.email} value={m.email}>
            {m.label}
          </option>
        ))}
      </select>
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          size="sm"
          className={BUTTON}
          disabled={busy || client === "" || service === ""}
        >
          Open practice
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          className={BUTTON}
          disabled={busy}
          onClick={onCancel}
        >
          Cancel
        </Button>
      </div>
    </form>
  );
}

function DecideEditor({
  decision,
  proposals,
  proposal,
  busy,
  run,
  isMounted,
  reread,
  onCancel,
  onDone,
  onGone,
}: EditorProps & {
  decision: "not_needed" | "stop_from";
  proposals: readonly DutyProposal[];
  onDone: () => void;
  onGone: () => void;
}) {
  const stop = decision === "stop_from";
  const fieldId = useId();
  const countId = useId();
  const effectIds = [useId(), useId(), useId()];
  const [requestId, setRequestId] = useState(() => crypto.randomUUID());
  const [reason, setReason] = useState("");
  const [refusal, setRefusal] = useState<string | null>(null);
  const sent = useRef<string | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const trimmed = reason.trim();
  const valid = trimmed.length >= 1 && trimmed.length <= 500;
  const effect = stop ? stopEffect(proposals, proposal) : null;
  const client = stop ? clientOf(proposal) : null;

  useEffect(() => {
    if (stop) field.current?.focus();
  }, [stop]);

  /** A stop first re-reads this company's proposals: only a row still there is stopped. */
  const check = async (): Promise<"ok" | "gone" | "missing" | "failed"> => {
    try {
      const fresh = parseDutyDesk(
        await api.get<unknown>(
          `/api/crm/duties/due?company_id=${proposal.company_id}`,
        ),
      );
      if (fresh === null) return "failed";
      const key = proposalKey(proposal);
      return fresh.proposals.some((p) => proposalKey(p) === key)
        ? "ok"
        : "missing";
    } catch (err) {
      return refusalOf(err).status === 404 ? "gone" : "failed";
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (busy || !valid) return;
    void run(async () => {
      if (stop && sent.current !== requestId) {
        const checked = await check();
        if (!isMounted()) return;
        if (checked === "failed") {
          setRefusal(STOP_UNCHECKED);
          return;
        }
        if (checked === "gone") {
          setRefusal(GONE);
          await reread();
          return;
        }
        if (checked === "missing") {
          onGone();
          await reread();
          return;
        }
      }
      let said: Said | null = null;
      let unsure = false;
      try {
        const answer = parseDecisionAnswer(
          await api.post<unknown>("/api/crm/duties/decisions", {
            company_id: proposal.company_id,
            duty_key: proposal.duty_key,
            period_key: proposal.period_key,
            decision: stop ? "stop_from" : "not_needed",
            reason: trimmed,
            request_id: requestId,
          }),
        );
        if (answer === null && !stop)
          said = { ...say(null, NOT_RECORDED), reread: true };
      } catch (err) {
        if (stop) {
          const { status } = refusalOf(err);
          if (status === null || status === 0 || status >= 500) {
            unsure = true;
          } else if (status === 422) {
            said = { ...say(null, STOP_REASON) };
          } else {
            said = say(err, STOP_UNSURE);
          }
        } else {
          said = say(err, NOT_RECORDED);
        }
      }
      if (!isMounted()) return;
      if (unsure) {
        sent.current = requestId;
        setRefusal(STOP_UNSURE);
        return;
      }
      if (said === null) {
        onDone();
        await reread();
        return;
      }
      sent.current = null;
      setRefusal(said.message);
      if (said.freshId) setRequestId(crypto.randomUUID());
      if (said.reread) await reread();
    });
  };

  const keys = (event: KeyboardEvent) => {
    if (event.key === "Escape" && !busy) onCancel();
  };

  const stays = effect === null ? [] : effect.before.map((p) => p.period_label);
  const replacing = effect?.replacing ?? 0;
  const second = [
    stays.length > 0
      ? `${stays.join(" and ")} ${stays.length === 1 ? "stays" : "stay"} on the desk.`
      : null,
    replacing > 0
      ? replacing === 1
        ? "1 earlier period without a practice will take its place."
        : `${replacing} earlier periods without a practice will take their place.`
      : null,
  ].filter((part) => part !== null);
  const described = stop
    ? [
        effectIds[0],
        second.length > 0 ? effectIds[1] : null,
        effectIds[2],
        countId,
      ]
        .filter((id) => id !== null)
        .join(" ")
    : countId;

  return (
    <form
      aria-label={
        stop
          ? `Stop from here ${labelOf(proposal)}`
          : `Not needed ${labelOf(proposal)}`
      }
      onSubmit={submit}
      onKeyDown={keys}
      className="grid gap-2 pb-3 pl-[34px] md:pl-[42px]"
    >
      <Refusal text={refusal} holder={null} />
      {stop ? (
        <>
          <p id={effectIds[0]} className="text-[12px] text-[var(--tx-pure)]">
            {proposal.duty_label} of {companyOf(proposal)} will no longer be
            proposed from {proposal.period_label} on: this row and every later
            period leave the desk.
          </p>
          {second.length > 0 ? (
            <p id={effectIds[1]} className={NOTE}>
              {second.join(" ")}
            </p>
          ) : null}
          <p id={effectIds[2]} className={NOTE}>
            The stop is shown on the Tax tab of {client?.name}, where Resume
            undoes it. No practice is opened or cancelled, and no one is
            notified.
          </p>
        </>
      ) : null}
      <label htmlFor={fieldId} className={NOTE}>
        Reason
      </label>
      <textarea
        ref={field}
        id={fieldId}
        className={cn(FIELD, "max-w-[420px]")}
        rows={3}
        maxLength={500}
        value={reason}
        disabled={busy}
        aria-describedby={described}
        onChange={(e) => setReason(e.target.value)}
      />
      <span id={countId} className={NOTE}>
        {reason.length}/500
      </span>
      {stop ? null : (
        <p className={NOTE}>
          {proposal.period_label} of {proposal.duty_label} will not be proposed
          again for {companyOf(proposal)}.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          size="sm"
          className={BUTTON}
          disabled={busy || !valid}
        >
          {stop ? `Stop from ${proposal.period_label}` : "Save"}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          className={BUTTON}
          disabled={busy}
          onClick={onCancel}
        >
          Cancel
        </Button>
      </div>
    </form>
  );
}

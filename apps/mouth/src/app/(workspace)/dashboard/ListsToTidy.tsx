"use client";

/**
 * The desk's lists to tidy: practices without a period (B), practices of an inactive company with
 * an open duty (C), and periods to review (D). They are three more lists of the one read "Due this
 * period" makes (`GET /api/crm/duties/due`, the same query key, so one request feeds both). A
 * failed read is said once, by "Due this period".
 *
 * Two writes are made from here: Set period on a practice of B (the period of its primary duty,
 * for a company the person chooses or confirms) and Release on an open period of D. All their
 * state lives in `useListActions`, called by `ListsToTidy`, so a read that empties a list never
 * drops a write in flight. Nothing outlives the component: after every await, a component that is
 * gone sets no state and says nothing.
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
import { api } from "@/lib/api";
import { workDayOf } from "@/lib/format/work-day";
import {
  parseCompanyDuties,
  type CompanyDutiesRead,
} from "@/lib/types/company-duties";
import {
  refusalOf,
  reviewReasonText,
  type DutyDesk,
  type InactiveOpenRow,
  type ReviewRow,
  type WithoutPeriodRow,
} from "@/lib/types/duty-desk";
import {
  parsePracticeSubjectRead,
  type PracticeSubjectRead,
} from "@/lib/types/practice-subject";
import {
  periodLabel,
  periodOptions,
  primaryDuty,
} from "@/lib/types/practice-periods";
import { DeskLink, LedgerRow, LedgerSection } from "./desk";
import { BUTTON, FIELD, NOTE, Refusal, say, type Said } from "./DueThisPeriod";
import { dutyDeskKey, useDutyDesk } from "./_lib/useDutyDesk";

const NOT_SET = "The period was not set. Try again.";
const NOT_RELEASED = "The period was not released. Try again.";
const ROW = "border-b border-[var(--bz-border)] [overflow-wrap:anywhere]";
const ACTIONS =
  "flex flex-wrap items-center gap-x-2 gap-y-1.5 pb-2 pl-[34px] md:pl-[42px]";
/** The refusals after which the two company reads are read again. */
const COMPANY_CODES = [
  "company_mismatch",
  "company_not_linked",
  "company_not_found",
];

const plural = (n: number, one: string, many: string) =>
  `${n} ${n === 1 ? one : many}`;
const assignee = (who: string | null) => who ?? "Unassigned";
const isObject = (raw: unknown) =>
  raw !== null && typeof raw === "object" && !Array.isArray(raw);

const companyOf = (row: WithoutPeriodRow) =>
  row.company_name ??
  (row.company_id !== null ? `Company #${row.company_id}` : "No company");

interface CompanyOption {
  id: number;
  name: string;
}

/** What the two company reads of an open editor say. */
type Reads =
  | { kind: "loading" }
  | { kind: "failed" }
  | {
      kind: "ready";
      subject: PracticeSubjectRead;
      duties: CompanyDutiesRead;
    };

interface Editor {
  row: WithoutPeriodRow;
  today: string;
  duty: { key: string; label: string; unit: "month" | "quarter" | "year" };
  options: string[];
  choice: string;
  /** The select's value: a company id as text, or "". */
  company: string;
  touched: boolean;
  reads: Reads;
  refusal: { text: string; holder: number | null } | null;
}

/** How the Company field draws, from the reads and the row (4.8.2). */
type CompanyView =
  | { kind: "loading" }
  | { kind: "failed" }
  | { kind: "fixed"; id: number; name: string }
  | { kind: "blocked"; text: string }
  | { kind: "none" }
  | { kind: "select"; options: CompanyOption[]; whyNot: string | null };

function companyView(row: WithoutPeriodRow, reads: Reads): CompanyView {
  if (reads.kind !== "ready") return { kind: reads.kind };
  const { subject, candidates } = reads.subject;
  const known = new Map(reads.duties.companies.map((c) => [c.company_id, c]));
  if (subject !== null) {
    if (subject.linked && known.get(subject.company_id)?.active === true) {
      return {
        kind: "fixed",
        id: subject.company_id,
        name: subject.company_name,
      };
    }
    const why =
      subject.linked && known.has(subject.company_id)
        ? "inactive"
        : "no longer linked to this client";
    return {
      kind: "blocked",
      text: `This practice is about ${subject.company_name}, which is ${why}: change the company on the practice page.`,
    };
  }
  const options = candidates
    .filter((c) => known.get(c.company_id)?.active === true)
    .map((c) => ({ id: c.company_id, name: c.company_name }));
  if (options.length === 0) return { kind: "none" };
  let whyNot: string | null = null;
  if (
    row.company_id !== null &&
    !options.some((o) => o.id === row.company_id)
  ) {
    const reason =
      known.get(row.company_id)?.active === false
        ? "it is inactive"
        : "it is not linked to this client";
    whyNot = `The invoice company ${companyOf(row)} cannot be used: ${reason}.`;
  }
  return { kind: "select", options, whyNot };
}

/** The company the Save would send, or null. */
function companyOfEditor(editor: Editor): CompanyOption | null {
  const view = companyView(editor.row, editor.reads);
  if (view.kind === "fixed") return { id: view.id, name: view.name };
  if (view.kind === "select")
    return view.options.find((o) => String(o.id) === editor.company) ?? null;
  return null;
}

/** The invoice company, when it can be offered: the one prefill. */
function prefillOf(row: WithoutPeriodRow, reads: Reads): string {
  const view = companyView(row, reads);
  if (
    view.kind === "select" &&
    row.company_id !== null &&
    view.options.some((o) => o.id === row.company_id)
  )
    return String(row.company_id);
  return "";
}

type FocusPlace =
  { to: "opener"; practice: number } | { to: "heading"; section: 0 | 1 | 2 };
/** `from` is where the focus was when the target was set. */
type FocusTarget = FocusPlace & { from: Element | null };

/** The state and the writes. It lives in the outer component (see the header). */
function useListActions(
  identity: string,
  desk: DutyDesk | null | undefined,
  ids: string[],
) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const mounted = useRef(true);
  const readToken = useRef(0);
  const [editor, setEditor] = useState<Editor | null>(null);
  const focusNext = useRef<FocusTarget | null>(null);
  const openers = useRef(new Map<number, HTMLButtonElement | null>());

  const dropReads = useCallback(() => {
    readToken.current++;
  }, []);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      dropReads();
    };
  }, [dropReads]);

  const drawn = [
    (desk?.practices_without_period.length ?? 0) > 0,
    (desk?.inactive_company_open_duty.length ?? 0) > 0,
    (desk?.to_review.length ?? 0) > 0,
  ];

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
      openers.current.get(target.practice)?.focus();
      return;
    }
    const at = [0, 1, 2]
      .filter((i) => i >= target.section)
      .find((i) => drawn[i]);
    const heading = at === undefined ? null : document.getElementById(ids[at]);
    heading?.setAttribute("tabindex", "-1");
    heading?.focus();
  });

  const reread = useCallback(
    () => queryClient.invalidateQueries({ queryKey: dutyDeskKey(identity) }),
    [queryClient, identity],
  );

  // An editor whose row has left list B never comes back on its own.
  const stillListed =
    editor === null ||
    (desk?.practices_without_period ?? []).some(
      (r) => r.practice_id === editor.row.practice_id,
    );
  useEffect(() => {
    if (!stillListed) {
      readToken.current++;
      setEditor(null);
    }
  }, [stillListed]);

  /** One write at a time across B and D; the write's own re-read is awaited inside it. */
  const run = useCallback(async (task: () => Promise<void>) => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try {
      await task();
    } finally {
      busyRef.current = false;
      if (mounted.current) setBusy(false);
    }
  }, []);

  /** The two company reads of an editor: plain GETs, dropped when they arrive late. */
  const loadReads = useCallback(async (row: WithoutPeriodRow) => {
    const mine = ++readToken.current;
    let reads: Reads;
    try {
      const [subjectRaw, dutiesRaw] = await Promise.all([
        api.get<unknown>(
          `/api/crm/practices/${row.practice_id}/subject-company`,
        ),
        row.client_id === null
          ? Promise.resolve(null)
          : api.get<unknown>(
              `/api/crm/duties/companies?client_id=${row.client_id}`,
            ),
      ]);
      const subject = parsePracticeSubjectRead(subjectRaw);
      const duties =
        row.client_id === null
          ? { client_id: 0, companies: [] }
          : parseCompanyDuties(dutiesRaw, row.client_id);
      reads =
        subject === null || duties === null
          ? { kind: "failed" }
          : { kind: "ready", subject, duties };
    } catch {
      reads = { kind: "failed" };
    }
    if (!mounted.current || mine !== readToken.current) return;
    setEditor((e) => {
      if (e === null || e.row.practice_id !== row.practice_id) return e;
      const company = e.touched ? e.company : prefillOf(e.row, reads);
      return { ...e, reads, company };
    });
  }, []);

  const closeEditor = (target: FocusPlace | null) => {
    readToken.current++;
    focusNext.current = target && { ...target, from: document.activeElement };
    setEditor(null);
  };

  const open = (row: WithoutPeriodRow) => {
    if (desk === null || desk === undefined) return;
    if (editor?.row.practice_id === row.practice_id) {
      closeEditor({ to: "opener", practice: row.practice_id });
      return;
    }
    const kinds = row.duty_keys.map((k) =>
      desk.duties.find((d) => d.key === k)!,
    );
    const duty = primaryDuty(kinds);
    if (duty === null) return;
    const today = workDayOf();
    const options = periodOptions(duty.unit, today, row.suggested_period_key);
    const suggestion = row.suggested_period_key;
    setEditor({
      row,
      today,
      duty: { key: duty.key, label: duty.label, unit: duty.unit },
      options,
      choice:
        suggestion !== null && options.includes(suggestion) ? suggestion : "",
      company: "",
      touched: false,
      reads: { kind: "loading" },
      refusal: null,
    });
    void loadReads(row);
  };

  const retry = () => {
    if (editor === null) return;
    const row = editor.row;
    setEditor({ ...editor, reads: { kind: "loading" } });
    void loadReads(row);
  };

  const choosePeriod = (choice: string) =>
    setEditor((e) => (e === null ? e : { ...e, choice, refusal: null }));
  const chooseCompany = (company: string) =>
    setEditor((e) => (e === null ? e : { ...e, company, touched: true }));

  const save = (current: Editor) => {
    const company = companyOfEditor(current);
    if (company === null || current.choice === "") return;
    const { row, duty, choice } = current;
    return run(async () => {
      setEditor((e) => (e === null ? e : { ...e, refusal: null }));
      let said: Said | null = null;
      let code: string | null = null;
      try {
        const raw = await api.put<unknown>(
          `/api/crm/practices/${row.practice_id}/periods`,
          { duty_key: duty.key, period_key: choice, company_id: company.id },
        );
        if (!isObject(raw)) said = { ...say(null, NOT_SET), reread: true };
      } catch (err) {
        said = say(err, NOT_SET);
        code = refusalOf(err).code;
      }
      if (!mounted.current) return;
      if (said === null) {
        toast.success(`Period set on practice #${row.practice_id}`, {
          description: `${duty.label} · ${periodLabel(choice)} · ${company.name}`,
        });
        closeEditor({ to: "heading", section: 0 });
        await reread();
        return;
      }
      setEditor((e) =>
        e === null || e.row.practice_id !== row.practice_id
          ? e
          : { ...e, refusal: { text: said.message, holder: said.holder } },
      );
      if (code !== null && COMPANY_CODES.includes(code)) void loadReads(row);
      if (said.reread) {
        await reread();
        if (!mounted.current) return;
        const listed = queryClient
          .getQueryData<DutyDesk | null>(dutyDeskKey(identity))
          ?.practices_without_period.some(
            (r) => r.practice_id === row.practice_id,
          );
        if (listed !== true) {
          closeEditor(null);
          toast.error(said.message);
        }
      }
    });
  };

  const release = (row: ReviewRow) =>
    run(async () => {
      let said: Said | null = null;
      try {
        const raw = await api.delete<unknown>(
          `/api/crm/practices/${row.practice_id}/periods/${row.claim_id}`,
        );
        if (!isObject(raw)) said = { ...say(null, NOT_RELEASED), reread: true };
      } catch (err) {
        said = say(err, NOT_RELEASED);
      }
      if (!mounted.current) return;
      if (said === null) {
        toast.success("Period released", {
          description: `${row.duty_label} · ${periodLabel(row.period_key)} · practice #${row.practice_id}`,
        });
        focusNext.current = {
          to: "heading",
          section: 2,
          from: document.activeElement,
        };
        await reread();
        return;
      }
      toast.error(said.message);
      if (said.reread) await reread();
    });

  return {
    busy,
    editor,
    openers,
    open,
    retry,
    choosePeriod,
    chooseCompany,
    save,
    release,
    cancel: () =>
      editor !== null &&
      closeEditor({ to: "opener", practice: editor.row.practice_id }),
  };
}

type Actions = ReturnType<typeof useListActions>;

function PracticeLink({ id }: { id: number }) {
  return <DeskLink href={`/process/${id}`}>Go to practice #{id}</DeskLink>;
}

function CompanyField({
  editor,
  ctl,
  fieldId,
  noteId,
}: {
  editor: Editor;
  ctl: Actions;
  fieldId: string;
  noteId: string;
}) {
  const { row } = editor;
  const view = companyView(row, editor.reads);
  const chosen = companyOfEditor(editor);
  const page = <PracticeLink id={row.practice_id} />;
  if (view.kind === "loading")
    return <p className={NOTE}>Reading the companies…</p>;
  if (view.kind === "failed")
    return (
      <div className="flex flex-wrap items-center gap-2">
        <p className={NOTE}>The companies could not be read.</p>
        <Button
          type="button"
          size="sm"
          variant="outline"
          className={BUTTON}
          disabled={ctl.busy}
          onClick={ctl.retry}
        >
          Retry
        </Button>
      </div>
    );
  if (view.kind === "fixed")
    return (
      <div className="grid gap-1">
        <p className="text-[12px] text-[var(--tx-pure)]">
          Company: {view.name}
        </p>
        <p className={NOTE}>
          This practice is about {view.name}. To record the period for another
          company, change the company on the practice page.
        </p>
        <div>{page}</div>
      </div>
    );
  if (view.kind === "blocked")
    return (
      <div className="grid gap-1">
        <p className={NOTE}>{view.text}</p>
        <div>{page}</div>
      </div>
    );
  if (view.kind === "none")
    return (
      <p className={NOTE}>
        No active company is linked to this client: link one on the client page.
      </p>
    );
  const prefilled =
    !editor.touched &&
    row.company_id !== null &&
    editor.company === String(row.company_id);
  return (
    <div className="grid gap-1">
      <label htmlFor={fieldId} className={NOTE}>
        Company
      </label>
      <select
        id={fieldId}
        className={FIELD}
        value={chosen === null ? "" : editor.company}
        disabled={ctl.busy}
        aria-describedby={noteId}
        onChange={(e) => ctl.chooseCompany(e.target.value)}
      >
        {chosen === null ? <option value="">Choose a company</option> : null}
        {view.options.map((o) => (
          <option key={o.id} value={String(o.id)}>
            {o.name}
          </option>
        ))}
      </select>
      <div id={noteId} className="grid gap-1">
        {view.whyNot !== null ? <p className={NOTE}>{view.whyNot}</p> : null}
        {prefilled && chosen !== null ? (
          <p className={NOTE}>
            Prefilled with the invoice company. Change it if the taxes belong to
            another company.
          </p>
        ) : null}
        {chosen !== null ? (
          <p className={NOTE}>
            The period is recorded for {chosen.name}, and the practice becomes
            about this company.
          </p>
        ) : null}
      </div>
    </div>
  );
}

function SetPeriodEditor({
  editor,
  desk,
  ctl,
}: {
  editor: Editor;
  desk: DutyDesk;
  ctl: Actions;
}) {
  const ids = [useId(), useId(), useId()];
  const periodRef = useRef<HTMLSelectElement>(null);
  useEffect(() => {
    periodRef.current?.focus();
  }, []);
  const { row, duty } = editor;
  const view = companyView(row, editor.reads);
  const others = row.duty_keys
    .filter((k) => k !== duty.key)
    .map((k) => desk.duties.find((d) => d.key === k)?.label ?? k);
  const saveDrawn = view.kind !== "blocked" && view.kind !== "none";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (ctl.busy) return;
    void ctl.save(editor);
  };
  const keys = (event: KeyboardEvent) => {
    if (event.key === "Escape" && !ctl.busy) ctl.cancel();
  };
  return (
    <form
      aria-label={`Set period of #${row.practice_id}`}
      onSubmit={submit}
      onKeyDown={keys}
      className="grid gap-2 pb-3 pl-[34px] md:pl-[42px]"
    >
      <CompanyField
        editor={editor}
        ctl={ctl}
        fieldId={ids[0]}
        noteId={ids[1]}
      />
      <label htmlFor={ids[2]} className={NOTE}>
        Period of {duty.label}
      </label>
      <select
        id={ids[2]}
        ref={periodRef}
        className={FIELD}
        value={editor.choice}
        disabled={ctl.busy}
        onChange={(e) => ctl.choosePeriod(e.target.value)}
      >
        {editor.choice === "" ? (
          <option value="">Choose a period</option>
        ) : null}
        {editor.options.map((key) => (
          <option key={key} value={key}>
            {periodLabel(key)}
          </option>
        ))}
      </select>
      {others.length > 0 ? (
        <p className={NOTE}>
          Other duties of this service are added on the practice page:{" "}
          {others.join(", ")}.
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {saveDrawn ? (
          <Button
            type="submit"
            size="sm"
            className={BUTTON}
            disabled={
              ctl.busy ||
              editor.choice === "" ||
              companyOfEditor(editor) === null
            }
          >
            Save
          </Button>
        ) : null}
        <Button
          type="button"
          size="sm"
          variant="outline"
          className={BUTTON}
          disabled={ctl.busy}
          onClick={ctl.cancel}
        >
          Cancel
        </Button>
      </div>
      <Refusal
        text={editor.refusal?.text ?? null}
        holder={editor.refusal?.holder ?? null}
      />
    </form>
  );
}

function WithoutPeriod({
  rows,
  desk,
  ctl,
  titleId,
}: {
  rows: WithoutPeriodRow[];
  desk: DutyDesk;
  ctl: Actions;
  titleId: string;
}) {
  const { busy, editor, openers } = ctl;
  return (
    <LedgerSection
      ordinal="B"
      title="Practices without a period"
      titleId={titleId}
      meta={plural(rows.length, "open practice", "open practices")}
      className="mt-6 w-full"
    >
      <ul>
        {rows.map((row) => {
          const company = companyOf(row);
          const client =
            row.client_name ??
            (row.client_id !== null ? `Client #${row.client_id}` : "No client");
          const mine = editor?.row.practice_id === row.practice_id;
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
                <Button
                  ref={(el) => {
                    openers.current.set(row.practice_id, el);
                  }}
                  size="sm"
                  variant="outline"
                  className={BUTTON}
                  disabled={busy}
                  aria-expanded={mine}
                  aria-label={`Set period of #${row.practice_id}: ${row.practice_type_name} · ${company}`}
                  onClick={() => ctl.open(row)}
                >
                  Set period
                </Button>
                <PracticeLink id={row.practice_id} />
              </div>
              {mine && editor !== null ? (
                <SetPeriodEditor editor={editor} desk={desk} ctl={ctl} />
              ) : null}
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

function ToReview({
  rows,
  ctl,
  titleId,
}: {
  rows: ReviewRow[];
  ctl: Actions;
  titleId: string;
}) {
  return (
    <LedgerSection
      ordinal="D"
      title="To review"
      titleId={titleId}
      meta={plural(rows.length, "period", "periods")}
      className="mt-6 w-full"
    >
      <ul>
        {rows.map((row) => {
          const period = periodLabel(row.period_key);
          return (
            <li key={row.claim_id} data-testid="to-review-row" className={ROW}>
              <LedgerRow
                primary={`${row.duty_label} · ${period}`}
                secondary={`${row.company_name ?? `Company #${row.company_id}`} · practice #${row.practice_id}`}
                state={
                  <span className={NOTE}>{assignee(row.assigned_to)}</span>
                }
                trailing={row.state === "done" ? "Completed" : undefined}
                className="border-b-0"
              />
              <div className="pb-1 pl-[34px] md:pl-[42px]">
                {row.reasons.map((code) => (
                  <p key={code} className={NOTE}>
                    {reviewReasonText(code, row)}
                  </p>
                ))}
                {row.state === "done" ? (
                  <p className={NOTE}>
                    Completed practice: the period stays as its history.
                  </p>
                ) : null}
              </div>
              <div className={ACTIONS}>
                {row.state === "open" ? (
                  <Button
                    size="sm"
                    variant="outline"
                    className={BUTTON}
                    disabled={ctl.busy}
                    aria-label={`Release ${row.duty_label} · ${period} of #${row.practice_id}`}
                    onClick={() => void ctl.release(row)}
                  >
                    Release
                  </Button>
                ) : null}
                <PracticeLink id={row.practice_id} />
              </div>
            </li>
          );
        })}
      </ul>
    </LedgerSection>
  );
}

export function ListsToTidy({ identity }: { identity: string }) {
  const ids = [useId(), useId(), useId()];
  const desk = useDutyDesk(identity).data;
  const ctl = useListActions(identity, desk, ids);
  if (!desk) return null;
  return (
    <>
      {desk.practices_without_period.length > 0 ? (
        <WithoutPeriod
          rows={desk.practices_without_period}
          desk={desk}
          ctl={ctl}
          titleId={ids[0]}
        />
      ) : null}
      {desk.inactive_company_open_duty.length > 0 ? (
        <InactiveOpen
          rows={desk.inactive_company_open_duty}
          desk={desk}
          titleId={ids[1]}
        />
      ) : null}
      {desk.to_review.length > 0 ? (
        <ToReview rows={desk.to_review} ctl={ctl} titleId={ids[2]} />
      ) : null}
    </>
  );
}

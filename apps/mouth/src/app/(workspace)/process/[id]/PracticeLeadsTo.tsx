"use client";

/**
 * "What this leads to": the services this practice may lead to, and the closed questions that
 * decide which of them apply. One block in the side column, in both looks of the practice page.
 *
 * The block is an addition, not a gate: while the first read is in flight, when it fails, when
 * its body is not the shape of the contract and when it has no link, nothing is drawn.
 *
 * Nothing outlives the block. `mounted` is true while it is mounted (again true after the
 * development double mount); after every await a block that is gone sets no state and says
 * nothing. `newest` numbers every request the block starts: a read that is not the newest when it
 * answers is dropped. One answer at a time (`busy`), for the whole block.
 *
 * Nothing outlives the practice either. `generation` is bumped whenever the block starts for
 * another url; a request remembers the generation it started in and, after an await in another
 * one, sets no state, starts no read and shows no toast. What is drawn (the read, the busy flag,
 * the spoken note) is stored with the url it belongs to and drawn only for the current url, so a
 * block whose practice changed draws nothing until the new practice's read answers.
 *
 * Answers and decisions are the same kind of write: `perform` is the one place that holds the
 * guard, the busy flag, the counters and the generation check. A decision answers with the read.
 */

import Link from "next/link";
import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import {
  coveredOf,
  parsePracticeLeadsTo,
  type LeadsToCovered,
  type LeadsToFactOf,
  type LeadsToLink,
  type LeadsToQuestion,
  type PracticeLeadsTo as PracticeLeadsToRead,
} from "@/lib/types/practice-leads-to";
import {
  isSetAside,
  PracticeLeadsToLinks,
  type LinkControls,
  type SetAsideLink,
} from "./PracticeLeadsToLinks";
import type { OpenedRow, OpenRequest } from "./PracticeLeadsToOpen";
import styles from "./PracticeLeadsTo.module.css";

const NOT_SAVED = "The answer was not saved. Try again.";
const DECISION_NOT_SAVED = "The decision was not saved. Try again.";
const DECISION_FORBIDDEN = "You cannot make this decision on this practice.";
const OPEN_NOT_SAVED =
  'The page does not know whether the service was opened. Press "Open it" again: it is the same request and does not open a second practice.';
const OPEN_FORBIDDEN = "You cannot open a service from this practice.";
// A refusal after which what is drawn is no longer true: the block reads again.
const STALE_CODES: readonly string[] = [
  "practice_closed",
  "link_not_available",
];
// After these a refused opening reads again: what is drawn is no longer true.
const OPEN_STALE_CODES: readonly string[] = [
  ...STALE_CODES,
  "link_does_not_apply",
  "type_not_in_group",
  "link_already_opened",
  "case_changed",
  "periods_already_claimed",
  "company_required",
  "acknowledgement_required",
];

const HEADINGS: ReadonlyArray<[LeadsToFactOf, string]> = [
  ["company", "About this company"],
  ["person", "About the permit holder"],
  ["practice", "For this practice only"],
];

interface Props {
  practiceId: number;
  canEdit: boolean;
  cockpit: boolean;
  /** Called once each time the backend accepted a write of the block. */
  onChanged?: () => void;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function detailOf(err: unknown): Record<string, unknown> | null {
  if (!(err instanceof ApiError)) return null;
  if (err.status !== 409 && err.status !== 422) return null;
  const detail = (err.data as { detail?: unknown } | undefined)?.detail;
  return isPlainObject(detail) ? detail : null;
}

/** What the person is told: the sentence of the API on a 409 or a 422 when it sent one, else the generic one. */
function refusalOf(err: unknown, generic: string): string {
  const detail = detailOf(err);
  if (detail !== null && typeof detail.message === "string") {
    if (detail.message.trim() !== "") return detail.message;
  }
  return generic;
}

function isStale(err: unknown, codes: readonly string[] = STALE_CODES) {
  const code = detailOf(err)?.code;
  return (
    err instanceof ApiError &&
    err.status === 409 &&
    typeof code === "string" &&
    codes.includes(code)
  );
}

/** A link that is one per case and was opened is drawn in "Opened" only. */
const isCaseOpened = (link: LeadsToLink) =>
  link.one_per === "case" && link.opened.length > 0;

/** Where each link is drawn: the one place the block and its spoken sentence agree on. */
function partition(read: PracticeLeadsToRead) {
  const live = read.links.filter((link) => !isCaseOpened(link));
  return {
    suggested: live.filter(
      (link) => link.applies === "yes" && link.decision === null,
    ),
    waiting: live.filter(
      (link) => link.applies === "unknown" && link.decision === null,
    ),
    setAside: live.filter(isSetAside),
    notRelevant: live.filter((link) => link.applies === "no").length,
    opened: read.links.flatMap((link) =>
      link.opened.map((entry): OpenedRow => ({ link, entry })),
    ),
  };
}

/** What the API answers to an opening: the practice and whether it already existed. */
function openingOf(body: unknown): {
  practiceId: number | null;
  already: boolean;
  /** The periods the new practice holds; null when the answer has no such list. */
  claimed: string[] | null;
  /** The periods asked for that another practice held; entries of a wrong shape are dropped. */
  alreadyClaimed: LeadsToCovered[];
} {
  if (!isPlainObject(body)) {
    return {
      practiceId: null,
      already: false,
      claimed: null,
      alreadyClaimed: [],
    };
  }
  const id = body.practice_id;
  const { claimed, already_claimed: held } = body;
  return {
    practiceId: typeof id === "number" && Number.isInteger(id) ? id : null,
    already: body.already === true,
    claimed: Array.isArray(claimed)
      ? claimed.filter((key): key is string => typeof key === "string")
      : null,
    alreadyClaimed: Array.isArray(held)
      ? held.flatMap((entry) => coveredOf(entry) ?? [])
      : [],
  };
}

/** The words of an opening that carried periods: what the new practice covers and what was already held. */
function coverageOf(opening: ReturnType<typeof openingOf>): string {
  const { already, claimed, alreadyClaimed } = opening;
  const held =
    alreadyClaimed.length === 0
      ? ""
      : ` Already held, not claimed: ${alreadyClaimed
          .map(({ period_key: key, held_by: by }) => {
            const who =
              "practice_id" in by
                ? `practice #${by.practice_id}`
                : "another practice";
            return `${key} (${who})`;
          })
          .join(", ")}.`;
  if (!already) {
    return `${claimed?.length ? ` Covers ${claimed.join(", ")}.` : ""}${held}`;
  }
  // A replay: the practice may have been cancelled since, so the words never say it is open.
  if (claimed === null && held === "") return "";
  const covered = claimed?.length
    ? ` Covered by the practice opened by this request: ${claimed.join(", ")}.`
    : " None of the periods of this request is covered by that practice now.";
  return `${covered}${held}`;
}

/** What a screen reader hears after an answer was saved and the map read again. */
function mapSummary(read: PracticeLeadsToRead): string {
  const { suggested, waiting, setAside, notRelevant, opened } = partition(read);
  const asideText = setAside.length > 0 ? `, ${setAside.length} set aside` : "";
  const openedText = opened.length > 0 ? `, ${opened.length} opened` : "";
  return `${suggested.length} suggested, ${waiting.length} depending on an answer, ${notRelevant} not relevant${asideText}${openedText}.`;
}

/**
 * A button that is disabled: it cannot hold the focus for the person. Buttons only: the text
 * area of the form is disabled only while a write is in flight, and the rule runs after it.
 */
function isDisabledControl(element: Element): boolean {
  return element instanceof HTMLButtonElement && element.disabled;
}

/** What a read gave: the read drawn, "failed" (nothing new drawn) or "dropped" (stale: nothing said). */
type Reread = PracticeLeadsToRead | "failed" | "dropped";

interface WriteSpec {
  /** The control pressed: it gets the focus back after a refusal, if the focus is on nothing. */
  focus: string;
  send: () => Promise<unknown>;
  saved: (body: unknown) => Promise<void>;
  refused: (err: unknown) => Promise<void> | void;
}

/** The last opening that carried periods: its words and the practice it opened. */
interface OpeningResult {
  sentence: string;
  practiceId: number | null;
}

interface View {
  url: string;
  read: PracticeLeadsToRead | null;
  note: string;
  result: OpeningResult | null;
}

export function PracticeLeadsTo({
  practiceId,
  canEdit,
  cockpit,
  onChanged,
}: Props) {
  const url = `/api/crm/practices/${practiceId}/leads-to`;
  const idBase = useId();
  const titleId = `${idBase}-title`;
  const [view, setView] = useState<View | null>(null);
  const [epoch, setEpoch] = useState(0);
  const [busyState, setBusyState] = useState<{
    url: string;
    id: number;
  } | null>(null);
  const current = view !== null && view.url === url ? view : null;
  const read = current?.read ?? null;
  const note = current?.note ?? "";
  const result = current?.result ?? null;
  const busy = busyState !== null && busyState.url === url;
  const busyRef = useRef(false);
  const newest = useRef(0);
  const writes = useRef(0);
  const generation = useRef(0);
  const mounted = useRef(true);
  const controls = useRef(new Map<string, HTMLElement>());
  const section = useRef<HTMLElement>(null);
  // The answer just pressed: it gets the focus back once the block is enabled again, if the
  // focus is on nothing.
  const refocus = useRef<string | null>(null);

  // A read that fails or has a wrong body draws nothing the first time; read again after an
  // answer, it keeps what the block shows.
  const load = useCallback(
    async (
      first: boolean,
      note?: string,
      result?: OpeningResult,
    ): Promise<Reread> => {
      const mine = ++newest.current;
      const gen = generation.current;
      let next: PracticeLeadsToRead | null = null;
      try {
        next = parsePracticeLeadsTo(await api.get<unknown>(url));
      } catch {
        next = null;
      }
      if (!mounted.current || gen !== generation.current) return "dropped";
      if (mine !== newest.current) return "dropped";
      if (first) setView({ url, read: next, note: "", result: null });
      else if (next !== null) {
        setView({
          url,
          read: next,
          note: note ?? mapSummary(next),
          result: result ?? null,
        });
      }
      return next ?? "failed";
    },
    [url],
  );

  useEffect(() => {
    mounted.current = true;
    // Another url is another practice: what was started for the old one is stale from here on.
    generation.current += 1;
    busyRef.current = false;
    refocus.current = null;
    void load(true);
    return () => {
      mounted.current = false;
    };
  }, [load]);

  useLayoutEffect(() => {
    if (busy || refocus.current === null) return;
    const wanted = controls.current.get(refocus.current);
    refocus.current = null;
    const active = document.activeElement;
    // Lost: on nothing, or on a control of this block that is disabled (browsers differ on which).
    const lost =
      !active ||
      active === document.body ||
      (section.current?.contains(active) === true && isDisabledControl(active));
    if (!lost) return;
    const usable = wanted !== undefined && !isDisabledControl(wanted);
    if (usable) wanted.focus();
    // Whatever the reason the control cannot have it or did not take it (gone, disabled), the title does.
    if (!usable || document.activeElement !== wanted) {
      controls.current.get("title")?.focus();
    }
  });

  if (read === null || read.links.length === 0) return null;
  const { questions, closed } = read;
  const actions = read.can_act && !closed;

  async function perform(spec: WriteSpec) {
    if (busyRef.current) return;
    const gen = generation.current;
    const id = ++writes.current;
    busyRef.current = true;
    setBusyState({ url, id });
    refocus.current = spec.focus;
    // The write numbers the counter, so a read that started before it loses when it answers.
    newest.current += 1;
    try {
      const body = await spec.send();
      // The write happened, whatever becomes of the block: the page is told first. A listener
      // that throws must not make an accepted write read as a refused one.
      try {
        onChanged?.();
      } catch {
        // The block's own re-read below still runs.
      }
      if (!mounted.current || gen !== generation.current) return;
      await spec.saved(body);
    } catch (err) {
      if (!mounted.current || gen !== generation.current) return;
      await spec.refused(err);
    } finally {
      // A write of another practice never releases the guard of the block's current practice.
      if (gen === generation.current) busyRef.current = false;
      if (mounted.current) {
        setBusyState((held) => (held !== null && held.id === id ? null : held));
      }
    }
  }

  async function answer(question: LeadsToQuestion, value: string) {
    if (!canEdit || closed) return;
    if (question.source === "confirmed" && question.value === value) return;
    await perform({
      focus: `${question.key}\u0000${value}`,
      send: () =>
        api.put<unknown>(
          `/api/crm/practices/${practiceId}/situation/${encodeURIComponent(question.key)}`,
          { value },
        ),
      saved: async () => {
        await load(false);
      },
      refused: (err) => {
        toast.error(refusalOf(err, NOT_SAVED));
      },
    });
  }

  /** A decision answers with the read: it is drawn as it came; a body that does not parse is read again. */
  async function decide(
    request: () => Promise<unknown>,
    focus: string,
    words: (read: PracticeLeadsToRead) => { note: string; focus: string },
  ) {
    if (!actions) return;
    await perform({
      focus,
      send: request,
      saved: async (body) => {
        const next = parsePracticeLeadsTo(body);
        if (next === null) {
          await load(false);
          return;
        }
        const said = words(next);
        refocus.current = said.focus;
        setView({ url, read: next, note: said.note, result: null });
      },
      refused: async (err) => {
        // After a 403 the `can_act` of what is drawn is stale: say so and read again.
        const forbidden = err instanceof ApiError && err.status === 403;
        toast.error(
          forbidden ? DECISION_FORBIDDEN : refusalOf(err, DECISION_NOT_SAVED),
        );
        if (forbidden || isStale(err)) await load(false);
      },
    });
  }

  const decisionUrl = (link: LeadsToLink) =>
    `/api/crm/practices/${practiceId}/leads-to/${link.id}/decision`;

  const onLater = (link: LeadsToLink) =>
    decide(
      () => api.put<unknown>(decisionUrl(link), { state: "later" }),
      `later:${link.id}`,
      () => ({
        note: `${link.to.label} set aside for later.`,
        focus: `back:${link.id}`,
      }),
    );

  const onNotNeeded = (link: LeadsToLink, reason: string) =>
    decide(
      () =>
        api.put<unknown>(decisionUrl(link), { state: "not_needed", reason }),
      `save:${link.id}`,
      () => ({
        note: `${link.to.label} set aside as not needed.`,
        focus: `back:${link.id}`,
      }),
    );

  const onBringBack = (link: SetAsideLink) =>
    decide(
      () => api.delete<unknown>(decisionUrl(link)),
      `back:${link.id}`,
      () => ({
        note: `${link.to.label} brought back.`,
        focus: `later:${link.id}`,
      }),
    );

  const openUrl = (link: LeadsToLink) =>
    `/api/crm/practices/${practiceId}/leads-to/${link.id}/open`;

  /**
   * An opening answers with the practice, not the read: the form closes, then the block reads
   * again; the sentence and the focus follow what that read drew.
   */
  const onOpen = (link: LeadsToLink, request: OpenRequest) =>
    perform({
      focus: `open-it:${link.id}`,
      send: () => api.post<unknown>(openUrl(link), request),
      saved: async (body) => {
        const opening = openingOf(body);
        const { practiceId, already } = opening;
        const plain = `${link.to.label} ${already ? "was already opened" : "opened"}.`;
        const sentence =
          request.periods === undefined
            ? plain
            : `${plain}${coverageOf(opening)}`;
        const shown =
          request.periods === undefined ? undefined : { sentence, practiceId };
        setEpoch((n) => n + 1);
        // The write names the link of the practice; when it is not drawn the effect gives the title.
        if (practiceId !== null) refocus.current = `opened:${practiceId}`;
        const reread = await load(false, sentence, shown);
        if (reread === "dropped") return;
        if (
          reread === "failed" ||
          practiceId === null ||
          !reread.links.some((item) =>
            item.opened.some((opened) => opened.practice_id === practiceId),
          )
        ) {
          toast.success(`${sentence} Reload the page to see it in the list.`);
        }
        if (reread === "failed") {
          setView((held) =>
            held !== null && held.url === url
              ? { ...held, note: sentence, result: shown ?? null }
              : held,
          );
        }
      },
      refused: async (err) => {
        // After a 403 the `can_act` of what is drawn is stale: say so and read again.
        const forbidden = err instanceof ApiError && err.status === 403;
        toast.error(
          forbidden ? OPEN_FORBIDDEN : refusalOf(err, OPEN_NOT_SAVED),
        );
        if (forbidden || isStale(err, OPEN_STALE_CODES)) await load(false);
      },
    });

  const registry: LinkControls = {
    register: (id, element) => {
      if (element) controls.current.set(id, element);
      else controls.current.delete(id);
    },
    focusOn: (id) => controls.current.get(id)?.focus(),
  };

  const { suggested, waiting, setAside, notRelevant, opened } = partition(read);

  return (
    <section
      ref={section}
      className={cockpit ? `${styles.block} ${styles.cockpit}` : styles.block}
      data-testid="practice-leads-to"
      aria-labelledby={titleId}
    >
      <h3
        id={titleId}
        ref={(element) => registry.register("title", element)}
        tabIndex={-1}
        className={styles.title}
      >
        What this leads to
      </h3>
      <p className={styles.visuallyHidden} role="status">
        {note}
      </p>
      {result === null ? null : (
        <p className={styles.quiet} data-testid="leads-to-claimed">
          {result.sentence}
          {result.practiceId === null ? null : (
            <>
              {" "}
              <Link
                href={`/process/${result.practiceId}`}
                className={styles.practiceLink}
              >
                {`Practice #${result.practiceId}`}
              </Link>
            </>
          )}
        </p>
      )}
      {closed ? (
        <p className={styles.quiet} data-testid="leads-to-closed">
          This practice is closed: nothing here can be changed.
        </p>
      ) : null}

      {HEADINGS.map(([fact, heading]) => {
        const asked = questions.filter((q) => q.fact_of === fact);
        if (asked.length === 0) return null;
        return (
          <div key={fact} data-testid={`leads-to-questions-${fact}`}>
            <h4 className={styles.heading}>{heading}</h4>
            {asked.map((question) => {
              const labelId = `${idBase}-${question.key}`;
              const stored = question.answers.find(
                (a) => a.value === question.value,
              );
              const confirmed = question.source === "confirmed";
              return (
                <div
                  key={question.key}
                  className={styles.question}
                  role="group"
                  aria-labelledby={labelId}
                  data-testid="leads-to-question"
                >
                  <p id={labelId} className={styles.questionText}>
                    {question.question}
                  </p>
                  <div className={styles.answers}>
                    {question.answers.map((option) => (
                      <button
                        key={option.value}
                        type="button"
                        ref={(element) =>
                          registry.register(
                            `${question.key}\u0000${option.value}`,
                            element,
                          )
                        }
                        className={styles.answer}
                        aria-pressed={
                          confirmed && question.value === option.value
                        }
                        disabled={!canEdit || closed || busy}
                        onClick={() => void answer(question, option.value)}
                      >
                        {confirmed && question.value === option.value ? (
                          <span className={styles.tick} aria-hidden="true">
                            {"✓"}
                          </span>
                        ) : null}
                        {option.label}
                      </button>
                    ))}
                  </div>
                  {stored && !confirmed ? (
                    <p className={styles.suggested}>
                      {`Suggested: ${stored.label}`}
                    </p>
                  ) : null}
                </div>
              );
            })}
          </div>
        );
      })}

      <PracticeLeadsToLinks
        suggested={suggested}
        waiting={waiting}
        setAside={setAside}
        opened={opened}
        epoch={epoch}
        questions={questions}
        actions={actions}
        busy={busy}
        controls={registry}
        onOpen={(link, request) => void onOpen(link, request)}
        onLater={(link) => void onLater(link)}
        onNotNeeded={(link, reason) => void onNotNeeded(link, reason)}
        onBringBack={(link) => void onBringBack(link)}
      />

      {notRelevant > 0 ? (
        <p className={styles.quiet} data-testid="leads-to-not-relevant">
          {`${notRelevant} not relevant with these answers`}
        </p>
      ) : null}
    </section>
  );
}

"use client";

import { useState, type ReactNode } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import {
  acceptResponse,
  isSameIdentity,
  readSessionIdentity,
  useSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";
import { workDayOf } from "@/lib/format/work-day";

export type FilingAnswer = "issued" | "refused" | "more_documents";

export interface Filing {
  filed_on: string;
  authority_reference: string | null;
  usual_days: { min: number; max: number } | null;
  expected_by: string | null;
  working_days_since: number | null;
  answered_on: string | null;
  answer: FilingAnswer | null;
  followups: Array<{ noted_on: string; note: string }>;
}

type Reply = { filing: Filing | null };
type Draft = "filing" | "followup" | "answer";

export const ANSWER_TEXT: Record<FilingAnswer, string> = {
  issued: "Issued",
  refused: "Refused",
  more_documents: "More documents requested",
};
const DRAFT_TITLE: Record<Draft, string> = {
  filing: "Record the filing",
  followup: "Add a follow-up",
  answer: "Record the answer",
};
const dayFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const link =
  "text-sm font-semibold text-[var(--bz-accent)] underline disabled:opacity-50";

/** "2026-12-22" → "22 Dec 2026", the same civil day whatever the browser's zone. */
export function showDay(day: string): string {
  const [y, m, d] = day.split("-").map(Number);
  return dayFormat.format(new Date(Date.UTC(y, m - 1, d)));
}

type Props = { practiceId: number; canEdit: boolean; onChanged: () => void };

export function FilingCard(props: Props) {
  const identity = useSessionIdentity();
  if (!identity) return null;
  return (
    <StaffFilingCard
      key={JSON.stringify([props.practiceId, identity.sub, identity.epoch])}
      {...props}
      identity={identity}
    />
  );
}

function StaffFilingCard({
  practiceId,
  canEdit,
  onChanged,
  identity,
}: Props & { identity: SessionIdentity }) {
  const url = `/api/crm/practices/${practiceId}/filing`;
  async function request(path: string, body?: unknown): Promise<Reply> {
    if (!isSameIdentity(readSessionIdentity(), identity))
      throw new Error("Session changed. Reload the practice.");
    const response = await api.requestWithCredential<Reply>(
      path,
      body === undefined
        ? undefined
        : { method: "POST", body: JSON.stringify(body) },
    );
    if (!acceptResponse(response, identity))
      throw new Error("Session changed. Reload the practice.");
    return response.data;
  }
  const { data, error, mutate } = useSWR<Reply>(
    [url, identity.sub, identity.epoch],
    () => request(url),
    { shouldRetryOnError: false },
  );
  const [draft, setDraft] = useState<Draft | null>(null);
  const [day, setDay] = useState("");
  const [text, setText] = useState("");
  const [answer, setAnswer] = useState<FilingAnswer | "">("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  const frame = (children: ReactNode) => (
    <section
      className="rounded-xl border border-[var(--bz-border)] bg-[var(--bz-card)] p-5 mb-6 text-sm"
      aria-label="At the authority"
      data-testid="filing-card"
    >
      <h2 className="text-base font-semibold mb-2">At the authority</h2>
      {children}
    </section>
  );
  if (error)
    return frame(
      <p role="alert">The filing could not be read. Reload the practice.</p>,
    );
  if (!data) return null;

  const filing = data.filing ?? null;
  const waiting = filing !== null && filing.answer === null;
  const today = workDayOf();
  const earliest = draft === "filing" ? undefined : filing?.filed_on;
  const note = text.trim();
  const ready =
    !busy &&
    day !== "" &&
    day <= today &&
    (earliest === undefined || day >= earliest) &&
    (draft !== "followup" || (note.length > 0 && note.length <= 1000)) &&
    (draft !== "answer" || answer !== "") &&
    (draft !== "filing" || note.length <= 120);

  function open(next: Draft) {
    setDraft(next);
    setDay(today);
    setText("");
    setAnswer("");
    setProblem("");
  }

  async function submit() {
    if (!draft || !ready) return;
    const [path, body] =
      draft === "filing"
        ? [
            url,
            { filed_on: day, ...(note ? { authority_reference: note } : {}) },
          ]
        : draft === "followup"
          ? [`${url}/followups`, { noted_on: day, note }]
          : [`${url}/answer`, { answered_on: day, answer }];
    setBusy(true);
    setProblem("");
    try {
      await mutate(await request(path, body), { revalidate: false });
      setDraft(null);
      onChanged();
    } catch (e) {
      setProblem(
        e instanceof ApiError && e.detail
          ? e.detail
          : e instanceof Error
            ? e.message
            : "Not saved. Please retry.",
      );
      await mutate().catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  return frame(
    <>
      {filing === null ? (
        <p>Not filed yet.</p>
      ) : (
        <>
          <p>
            Filed on{" "}
            <time dateTime={filing.filed_on}>{showDay(filing.filed_on)}</time>
            {filing.authority_reference &&
              ` · reference ${filing.authority_reference}`}
          </p>
          {filing.usual_days && (
            <p>
              Usually {filing.usual_days.min}–{filing.usual_days.max} working
              days
              {filing.expected_by && (
                <>
                  {" · expected by "}
                  <time dateTime={filing.expected_by}>
                    {showDay(filing.expected_by)}
                  </time>
                </>
              )}
            </p>
          )}
          {waiting && filing.working_days_since !== null && (
            <p>
              {filing.working_days_since}{" "}
              {filing.working_days_since === 1 ? "working day" : "working days"}{" "}
              since filing
            </p>
          )}
          {filing.followups.length > 0 && (
            <ul className="mt-2 border-l-2 border-[var(--bz-accent)] pl-3">
              {filing.followups.map((f, i) => (
                <li key={`${f.noted_on}-${i}`} className="break-words">
                  <time dateTime={f.noted_on}>{showDay(f.noted_on)}</time> ·{" "}
                  {f.note}
                </li>
              ))}
            </ul>
          )}
          {filing.answer && filing.answered_on && (
            <p className="mt-2 font-semibold">
              Answer on{" "}
              <time dateTime={filing.answered_on}>
                {showDay(filing.answered_on)}
              </time>
              : {ANSWER_TEXT[filing.answer]}
            </p>
          )}
        </>
      )}
      {canEdit && !draft && (
        <div className="mt-3 flex flex-wrap gap-4">
          {waiting ? (
            <>
              <button
                type="button"
                className={link}
                onClick={() => open("followup")}
              >
                {DRAFT_TITLE.followup}
              </button>
              <button
                type="button"
                className={link}
                onClick={() => open("answer")}
              >
                {DRAFT_TITLE.answer}
              </button>
            </>
          ) : (
            <button
              type="button"
              className={link}
              onClick={() => open("filing")}
            >
              {filing === null ? DRAFT_TITLE.filing : "Record a new filing"}
            </button>
          )}
        </div>
      )}
      {canEdit && draft && (
        <form
          className="mt-3 space-y-2"
          aria-label={DRAFT_TITLE[draft]}
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <label className="block">
            {draft === "filing"
              ? "Filing day"
              : draft === "followup"
                ? "Follow-up day"
                : "Answer day"}
            <input
              type="date"
              className="mt-1 block rounded border p-2"
              value={day}
              min={earliest}
              max={today}
              required
              disabled={busy}
              onChange={(e) => setDay(e.target.value)}
            />
          </label>
          {draft === "answer" ? (
            <label className="block">
              Answer
              <select
                className="mt-1 block rounded border p-2"
                value={answer}
                required
                disabled={busy}
                onChange={(e) => setAnswer(e.target.value as FilingAnswer | "")}
              >
                <option value="">Choose…</option>
                {(Object.keys(ANSWER_TEXT) as FilingAnswer[]).map((a) => (
                  <option key={a} value={a}>
                    {ANSWER_TEXT[a]}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <label className="block">
              {draft === "filing"
                ? "Authority reference (optional)"
                : "What was done or heard"}
              {draft === "filing" ? (
                <input
                  className="mt-1 block w-full rounded border p-2"
                  value={text}
                  maxLength={120}
                  disabled={busy}
                  onChange={(e) => setText(e.target.value)}
                />
              ) : (
                <textarea
                  className="mt-1 block w-full rounded border p-2"
                  value={text}
                  maxLength={1000}
                  required
                  disabled={busy}
                  onChange={(e) => setText(e.target.value)}
                />
              )}
            </label>
          )}
          {problem && <p role="alert">{problem}</p>}
          <div className="flex gap-4">
            <button type="submit" className={link} disabled={!ready}>
              {busy ? "Saving…" : "Save"}
            </button>
            <button
              type="button"
              className="text-sm underline"
              disabled={busy}
              onClick={() => setDraft(null)}
            >
              Cancel
            </button>
          </div>
        </form>
      )}
    </>,
  );
}

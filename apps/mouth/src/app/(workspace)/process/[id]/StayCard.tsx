"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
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
import { showDay } from "./FilingCard";

export type ExtensionAnswer = "opened" | "not_needed";

export interface Stay {
  entry_date: string | null;
  entry_source: "proposed" | "confirmed" | null;
  stay_days: number | null;
  end_of_stay: string | null;
  extension: {
    from: string | null;
    service: { code: string; name: string };
    answer: ExtensionAnswer | null;
    practice_id: number | null;
  } | null;
}

type Reply = { stay: Stay | null; created?: number | null };

const ENTRY_AHEAD_DAYS = 365;
const link =
  "text-sm font-semibold text-[var(--bz-accent)] underline disabled:opacity-50";

/** "2026-12-12" plus n days, as a civil day. */
export function addDays(day: string, n: number): string {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
}

type Props = { practiceId: number; canEdit: boolean; onChanged: () => void };

export function StayCard(props: Props) {
  const identity = useSessionIdentity();
  if (!identity) return null;
  return (
    <StaffStayCard
      key={JSON.stringify([props.practiceId, identity.sub, identity.epoch])}
      {...props}
      identity={identity}
    />
  );
}

function StaffStayCard({
  practiceId,
  canEdit,
  onChanged,
  identity,
}: Props & { identity: SessionIdentity }) {
  const url = `/api/crm/practices/${practiceId}/stay`;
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
  const [drafting, setDrafting] = useState(false);
  const [day, setDay] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  const frame = (children: ReactNode) => (
    <section
      className="rounded-xl border border-[var(--bz-border)] bg-[var(--bz-card)] p-5 mb-6 text-sm"
      aria-label="The clock"
      data-testid="stay-card"
    >
      <h2 className="text-base font-semibold">The clock</h2>
      <p className="mb-2 text-[var(--bz-text-muted)]">Dates that now run</p>
      {children}
    </section>
  );
  if (error)
    return frame(
      <p role="alert">The dates could not be read. Reload the practice.</p>,
    );
  if (!data?.stay) return null;

  const stay = data.stay;
  const extension = stay.extension;
  const latest = addDays(workDayOf(), ENTRY_AHEAD_DAYS);
  const ready = !busy && day !== "" && day <= latest;

  async function send(path: string, body: unknown, after?: () => void) {
    setBusy(true);
    setProblem("");
    try {
      const reply = await request(path, body);
      await mutate({ stay: reply.stay }, { revalidate: false });
      after?.();
      if (reply.created != null) onChanged();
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

  function openDraft() {
    setDrafting(true);
    setDay(stay.entry_date ?? workDayOf());
    setProblem("");
  }

  return frame(
    <>
      <ul className="space-y-1">
        <li>
          {stay.entry_date ? (
            <>
              <time dateTime={stay.entry_date}>{showDay(stay.entry_date)}</time>
              {" · enters Indonesia"}
              {stay.entry_source === "proposed" && " · proposed, not confirmed"}
            </>
          ) : (
            "Entry day not recorded yet."
          )}
        </li>
        {extension?.from && (
          <li>
            <time dateTime={extension.from}>{showDay(extension.from)}</time>
            {" · the extension can be filed from this day"}
          </li>
        )}
        {stay.end_of_stay && stay.stay_days !== null && (
          <li>
            <time dateTime={stay.end_of_stay}>{showDay(stay.end_of_stay)}</time>
            {` · last day of the ${stay.stay_days}-day stay`}
          </li>
        )}
      </ul>

      {canEdit && !drafting && (
        <div className="mt-3 flex flex-wrap gap-4">
          {stay.entry_source === "proposed" && (
            <button
              type="button"
              className={link}
              disabled={busy}
              onClick={() => void send(`${url}/entry/confirm`, {})}
            >
              Confirm the entry day
            </button>
          )}
          <button
            type="button"
            className={link}
            disabled={busy}
            onClick={openDraft}
          >
            {stay.entry_date ? "Change the entry day" : "Record the entry day"}
          </button>
        </div>
      )}

      {canEdit && drafting && (
        <form
          className="mt-3 space-y-2"
          aria-label="Entry day"
          onSubmit={(e) => {
            e.preventDefault();
            if (ready)
              void send(`${url}/entry`, { entry_date: day }, () =>
                setDrafting(false),
              );
          }}
        >
          <label className="block">
            Day the client enters Indonesia
            <input
              type="date"
              className="mt-1 block rounded border p-2"
              value={day}
              max={latest}
              required
              disabled={busy}
              onChange={(e) => setDay(e.target.value)}
            />
          </label>
          <div className="flex gap-4">
            <button type="submit" className={link} disabled={!ready}>
              {busy ? "Saving…" : "Save"}
            </button>
            <button
              type="button"
              className="text-sm underline"
              disabled={busy}
              onClick={() => setDrafting(false)}
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {extension && (
        <div className="mt-4 border-t border-[var(--bz-border)] pt-3">
          {extension.answer === "opened" ? (
            <p>
              {`${extension.service.name} opened in Inquiry`}
              {extension.practice_id != null && (
                <>
                  {" · "}
                  <Link
                    href={`/process/${extension.practice_id}`}
                    className={link}
                  >
                    Go to the extension
                  </Link>
                </>
              )}
            </p>
          ) : extension.answer === "not_needed" ? (
            <p>{`${extension.service.name}: not needed.`}</p>
          ) : stay.entry_date ? (
            <>
              <p className="font-semibold">{`Next: ${extension.service.name}`}</p>
              <p>
                Kita can open the extension now and keep it in Inquiry. Papers
                verified here, such as passport and photo, are proposed there
                for a person to confirm.
              </p>
              {canEdit && (
                <div className="mt-2 flex flex-wrap gap-4">
                  <button
                    type="button"
                    className={link}
                    disabled={busy}
                    onClick={() =>
                      void send(`${url}/extension`, { answer: "open" })
                    }
                  >
                    Open the extension
                  </button>
                  <button
                    type="button"
                    className={link}
                    disabled={busy}
                    onClick={() =>
                      void send(`${url}/extension`, { answer: "not_needed" })
                    }
                  >
                    Not needed
                  </button>
                </div>
              )}
            </>
          ) : (
            <p>Record the entry day to see when the extension can be filed.</p>
          )}
        </div>
      )}

      {problem && (
        <p role="alert" className="mt-2">
          {problem}
        </p>
      )}
    </>,
  );
}

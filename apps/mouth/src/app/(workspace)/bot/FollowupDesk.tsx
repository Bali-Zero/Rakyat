"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { z } from "zod";
import {
  useSessionIdentity,
  type SessionIdentity,
  isSameIdentity,
  readSessionIdentity,
} from "@/lib/auth/session-identity";
import { readWhatsApp } from "@/lib/crm/whatsapp";
import BotStatus from "./BotStatus";

const count = z.number().int().nonnegative();
const instant = z.iso.datetime({ offset: true });
const item = z.object({
  thread_id: count.positive(),
  client_id: count.positive().nullable(),
  assignee: z.string().min(1),
  questions: count.positive(),
  latest_at: instant,
  since: instant,
  staff_pending: z.boolean(),
  window_open: z.boolean(),
  draft: z.string().min(1),
  language: z.string(),
  delivery: z.string().nullable(),
  reason: z.enum([
    "human",
    "manual",
    "uncertain",
    "failed",
    "delayed",
    "unconfirmed",
  ]),
  topic: z.enum([
    "price",
    "timing",
    "quote_time",
    "visa",
    "status",
    "documents",
    "media",
    "human",
    "other",
  ]),
});
const response = z.object({
  scope: z.enum(["mine", "all"]),
  latest_confirmed_send_at: instant.nullable(),
  delivery: z.object({
    confirmed: count,
    sent: count,
    waiting: count,
    failed: count,
  }),
  followups: z.array(item),
});
type Ticket = z.infer<typeof item>;
type Desk = z.infer<typeof response>;
const reasons = {
  human: "Asked for a person",
  manual: "Waiting for staff",
  uncertain: "Needs verification",
  failed: "Reply failed",
  delayed: "Reply delayed",
  unconfirmed: "Delivery unconfirmed",
};
const topics = {
  price: "Price",
  timing: "Timing",
  quote_time: "Price and timing",
  visa: "Visa",
  status: "Application status",
  documents: "Documents",
  media: "Check the message",
  human: "Personal assistance",
  other: "General question",
};
const date = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Makassar",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
const format = (s: string) => date.format(new Date(s));

function Followup({
  ticket: t,
  identity,
  refreshing,
}: {
  ticket: Ticket;
  identity: SessionIdentity;
  refreshing: boolean;
}) {
  const [copy, setCopy] = useState("Copy draft");
  const reviewLanguage = !["en", "id", "it", "ru", "uk"].includes(t.language);
  return (
    <li className="border-b border-[var(--bz-border)] py-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold text-[var(--tx-pure)]">
          {topics[t.topic]} · Thread #{t.thread_id}
        </h3>
        <strong className="text-sm text-[var(--bz-copper-text)]">
          {t.assignee}
        </strong>
      </div>
      <p className="mt-1 text-sm">
        {reasons[t.reason]} ·{" "}
        <span>
          {t.questions} {t.questions === 1 ? "question" : "questions"}
        </span>{" "}
        · Since {format(t.since)}
      </p>
      <div className="mt-2 flex flex-wrap gap-x-4 text-sm text-[var(--tx-secondary)]">
        {t.client_id ? (
          <Link className="underline" href={`/clients/${t.client_id}`}>
            Client #{t.client_id}
          </Link>
        ) : (
          <span>Check the contact in the inbox</span>
        )}
        <span>Latest question {format(t.latest_at)}</span>
        {t.delivery && <span>Bot reply · {t.delivery}</span>}
      </div>
      {t.staff_pending && (
        <p className="mt-2">
          A staff reply is pending. Check delivery before replying again.
        </p>
      )}
      {!t.window_open && (
        <p className="mt-2">
          Reply window closed. Review the conversation before any contact.
        </p>
      )}
      <details className="mt-3 rounded-lg bg-[var(--bz-card)] px-4">
        <summary className="cursor-pointer py-3 text-sm font-medium">
          Review draft
        </summary>
        {reviewLanguage && (
          <p className="text-sm">
            Check the language first. This draft is in English.
          </p>
        )}
        <p
          lang={reviewLanguage ? "en" : t.language}
          className="max-w-prose pb-3 leading-6"
        >
          {t.draft}
        </p>
        {!refreshing &&
          !t.staff_pending &&
          t.window_open &&
          !reviewLanguage && (
            <button
              type="button"
              className="mb-2 min-h-11 font-medium underline"
              onClick={async () => {
                try {
                  if (!isSameIdentity(identity, readSessionIdentity())) return;
                  await navigator.clipboard.writeText(t.draft);
                  setCopy("Copied");
                } catch {
                  setCopy("Select the text to copy");
                }
              }}
            >
              {copy}
            </button>
          )}
      </details>
    </li>
  );
}

function Results({
  desk,
  identity,
  refreshing,
}: {
  desk: Desk;
  identity: SessionIdentity;
  refreshing: boolean;
}) {
  const d = desk.delivery;
  return (
    <section className="mt-7">
      <h2 className="text-lg font-semibold">
        Automatic replies · last 30 days
      </h2>
      <p className="text-sm text-[var(--tx-secondary)]">
        {desk.scope === "all" ? "All conversations" : "Assigned to you"}
      </p>
      <dl className="my-4 grid grid-cols-2 gap-4 border-y border-[var(--bz-border)] py-4 sm:grid-cols-4">
        {Object.entries({
          "Delivered or read": d.confirmed,
          "Sent, unconfirmed": d.sent,
          "In progress": d.waiting,
          Failed: d.failed,
        }).map(([label, n]) => (
          <div key={label} className="flex flex-col-reverse">
            <dt className="text-sm text-[var(--tx-secondary)]">{label}</dt>
            <dd className="text-3xl tabular-nums">{n}</dd>
          </div>
        ))}
      </dl>
      <p className="text-sm">
        {desk.latest_confirmed_send_at
          ? "Latest confirmed reply sent " +
            format(desk.latest_confirmed_send_at)
          : "No confirmed reply in this period."}
      </p>
      <h2 className="mt-8 text-lg font-semibold">
        Awaiting a confirmed staff reply · {desk.followups.length}
      </h2>
      <p className="mt-1 max-w-prose text-sm text-[var(--tx-secondary)]">
        Oldest first, including earlier questions. Review the latest draft
        against the inbox. Nothing sends from this page.
      </p>
      {desk.followups.length ? (
        <ul>
          {desk.followups.map((t) => (
            <Followup
              key={JSON.stringify([
                t.thread_id,
                t.latest_at,
                t.draft,
                t.staff_pending,
                t.window_open,
              ])}
              ticket={t}
              identity={identity}
              refreshing={refreshing}
            />
          ))}
        </ul>
      ) : (
        <p className="py-4">No conversations awaiting follow-up.</p>
      )}
    </section>
  );
}

function StaffDesk({ identity }: { identity: SessionIdentity }) {
  const [loaded, setLoaded] = useState(-1);
  const [desk, setDesk] = useState<Desk | null>(null);
  const [failed, setFailed] = useState(false);
  const [revision, refresh] = useState(0);
  useEffect(() => {
    let active = true;
    // The shared API client also owns a network timeout. Revoke this
    // view independently if a late response outlives the request timeout.
    const timeout = setTimeout(() => {
      active = false;
      setDesk(null);
      setFailed(true);
    }, 10000);
    async function check() {
      try {
        const data = await readWhatsApp<unknown>(identity);
        if (active) {
          setDesk(response.parse(data));
          setLoaded(revision);
          setFailed(false);
        }
      } catch {
        if (active) {
          setDesk(null);
          setFailed(true);
        }
      } finally {
        clearTimeout(timeout);
      }
    }
    void check();
    const timer = setTimeout(() => refresh((n) => n + 1), 30000);
    return () => {
      active = false;
      clearTimeout(timeout);
      clearTimeout(timer);
    };
  }, [identity, revision]);
  if (failed)
    return (
      <div role="alert" className="p-6">
        Could not verify staff access or load the desk.{" "}
        <button className="underline" onClick={() => window.location.reload()}>
          Reload
        </button>
      </div>
    );
  if (!desk) return <p role="status">Checking your conversations…</p>;
  return (
    <BotStatus
      refreshing={loaded !== revision}
      onRefresh={() => refresh((n) => n + 1)}
    >
      {loaded !== revision && <p role="status">Refreshing conversations…</p>}
      <Results
        desk={desk}
        identity={identity}
        refreshing={loaded !== revision}
      />
    </BotStatus>
  );
}

export default function FollowupDesk() {
  const identity = useSessionIdentity();
  const [hidden, setHidden] = useState(false);
  useEffect(() => {
    const visibility = () => setHidden(document.hidden);
    visibility();
    document.addEventListener("visibilitychange", visibility);
    return () => document.removeEventListener("visibilitychange", visibility);
  }, []);
  if (hidden) return null;
  if (!identity)
    return <p role="status">Sign in to view WhatsApp conversations.</p>;
  return (
    <StaffDesk
      key={JSON.stringify([identity.sub, identity.epoch])}
      identity={identity}
    />
  );
}

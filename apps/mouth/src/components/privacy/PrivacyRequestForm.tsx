"use client";

import {
  useEffect,
  useId,
  useRef,
  useState,
  type CSSProperties,
  type FormEvent,
} from "react";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import type { Locale } from "@/i18n/types";
import { REQUEST_COPY, REQUEST_KINDS, type RequestKind } from "./request-copy";

interface Receipt {
  reference: string;
  due_at: string;
}

const PRIVACY_EMAIL = "privacy@balizero.com";

// Read on the paper of the site and on the portal, whose tokens differ: text and lines follow the
// colour of the surface. Copper only draws lines: as small text on the paper it is too pale to read.
const ACCENT = "var(--bz-copper-text, var(--r19-copper))";
const LINE = "1px solid color-mix(in srgb, currentColor 45%, transparent)";
const FIELD: CSSProperties = {
  width: "100%",
  minHeight: 44,
  padding: "10px 12px",
  border: LINE,
  borderRadius: 4,
  background: "transparent",
  color: "inherit",
  fontSize: 16,
};
const FOCUS =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2";

/** A moment as the person reads it: their language, Bali time. */
export const baliTime = (iso: string, locale: Locale) =>
  new Date(iso).toLocaleString(locale === "en" ? "en-GB" : locale, {
    dateStyle: "long",
    timeStyle: "short",
    timeZone: "Asia/Makassar",
  });

async function send(portal: boolean, body: Record<string, unknown>) {
  if (portal) return api.post<Receipt>("/api/portal/privacy-requests", body);
  const answer = await fetch("/api/public/privacy-requests", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    // As the portal's own client: a person does not wait longer than this.
    signal: AbortSignal.timeout(30_000),
  });
  if (!answer.ok) throw new ApiError("not sent", answer.status);
  return (await answer.json()) as Receipt;
}

/**
 * A person's request about their own data. On the site anybody can send it; on the portal
 * (`portal`) the login already says who is asking, so only the request itself is filled in.
 */
export function PrivacyRequestForm({
  locale = "en",
  portal = false,
  onSettled,
}: {
  locale?: Locale;
  portal?: boolean;
  /** After every attempt, a failed one too: the server may have kept the request. */
  onSettled?: () => void;
}) {
  const copy = REQUEST_COPY[locale];
  const said = portal ? { ...copy, ...copy.portal } : copy;
  const id = useId();
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<
    | "contactMissing"
    | "detailsMissing"
    | "check"
    | "tooMany"
    | "failed"
    | "unsure"
    | null
  >(null);
  // The page is static: until its scripts run, a press would be the browser's own, which loses the
  // request and, without `method="post"`, writes the person's data in the address.
  const [ready, setReady] = useState(false);
  useEffect(() => setReady(true), []);
  // The form and the receipt replace each other, and the button that was pressed goes with them:
  // the keyboard goes on from the top of what took its place.
  const receiptRef = useRef<HTMLDivElement>(null);
  const firstField = useRef<HTMLSelectElement>(null);
  const swapped = useRef(false);
  useEffect(() => {
    if (swapped.current) (receiptRef.current ?? firstField.current)?.focus();
    swapped.current = true;
  }, [receipt]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending) return;
    const form = new FormData(event.currentTarget);
    const text = (key: string) => String(form.get(key) ?? "").trim();
    // As copied from a page or a contact: direction marks nobody sees, other spaces, hyphens
    // and minus signs. The server takes only the plain ones.
    const phone = text("phone")
      .replace(/[\u200E\u200F\u202A-\u202E\u2066-\u2069]/g, "")
      .replace(/\s/g, " ")
      .replace(/[\p{Pd}\u2212]/gu, "-")
      .trim();
    if (!portal && !text("email") && !phone) {
      setProblem("contactMissing");
      return;
    }
    if (text("details").length < 3) {
      setProblem("detailsMissing");
      return;
    }
    setSending(true);
    setProblem(null);
    try {
      const made = await send(portal, {
        kind: text("kind") as RequestKind,
        details: text("details"),
        language: locale,
        ...(portal
          ? {}
          : {
              name: text("name"),
              email: text("email") || null,
              phone: phone || null,
              on_behalf_of: text("behalf"),
            }),
      });
      setReceipt(made);
    } catch (failure) {
      const status = failure instanceof ApiError ? failure.statusCode : 0;
      setProblem(
        status === 429
          ? "tooMany"
          : status === 422 && !portal
            ? "check"
            : // No answer, or one of a server in trouble: the request may be there all the same.
              status >= 400 && status < 500
              ? "failed"
              : "unsure",
      );
    } finally {
      setSending(false);
      onSettled?.();
    }
  }

  if (receipt) {
    const due = baliTime(receipt.due_at, locale);
    return (
      <div
        ref={receiptRef}
        role="status"
        tabIndex={-1}
        className="space-y-3 rounded p-5"
        style={{ border: LINE }}
      >
        <p className="text-lg font-bold">{copy.sentTitle}</p>
        <p>{copy.sentNumber.replace("{reference}", receipt.reference)}</p>
        <p>{copy.sentDeadline.replace("{due}", due)}</p>
        <p className="text-sm">{said.sentNext}</p>
        <button
          type="button"
          onClick={() => setReceipt(null)}
          className={`min-h-11 text-sm underline ${FOCUS}`}
        >
          {copy.another}
        </button>
      </div>
    );
  }

  return (
    <form method="post" onSubmit={submit} className="space-y-5">
      <div className="space-y-1">
        <label htmlFor={`${id}-kind`} className="block text-sm font-semibold">
          {copy.kindLabel}
        </label>
        <select
          ref={firstField}
          id={`${id}-kind`}
          name="kind"
          className={FOCUS}
          style={FIELD}
          defaultValue="access"
        >
          {REQUEST_KINDS.map((kind) => (
            <option key={kind} value={kind}>
              {copy.kinds[kind]}
            </option>
          ))}
        </select>
      </div>

      {!portal && (
        <>
          <div className="space-y-1">
            <label
              htmlFor={`${id}-name`}
              className="block text-sm font-semibold"
            >
              {copy.name}
            </label>
            <input
              id={`${id}-name`}
              name="name"
              required
              minLength={2}
              maxLength={120}
              autoComplete="name"
              className={FOCUS}
              style={FIELD}
            />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <label
                htmlFor={`${id}-email`}
                className="block text-sm font-semibold"
              >
                {copy.email}
              </label>
              <input
                id={`${id}-email`}
                name="email"
                type="email"
                maxLength={254}
                autoComplete="email"
                aria-describedby={`${id}-contact`}
                className={FOCUS}
                style={FIELD}
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor={`${id}-phone`}
                className="block text-sm font-semibold"
              >
                {copy.phone}
              </label>
              <input
                id={`${id}-phone`}
                name="phone"
                type="tel"
                maxLength={32}
                pattern="[0-9+\(\)\s.\p{Pd}\u2212\u200E\u200F\u202A-\u202E\u2066-\u2069]{6,32}"
                autoComplete="tel"
                aria-describedby={`${id}-contact`}
                className={FOCUS}
                style={FIELD}
              />
            </div>
          </div>
          <p id={`${id}-contact`} className="text-sm">
            {copy.contactHint}
          </p>
          <div className="space-y-1">
            <label
              htmlFor={`${id}-behalf`}
              className="block text-sm font-semibold"
            >
              {copy.behalfLabel}
            </label>
            <select
              id={`${id}-behalf`}
              name="behalf"
              className={FOCUS}
              style={FIELD}
              defaultValue="self"
            >
              {(["self", "child", "represented"] as const).map((who) => (
                <option key={who} value={who}>
                  {copy.behalf[who]}
                </option>
              ))}
            </select>
          </div>
        </>
      )}

      <div className="space-y-1">
        <label
          htmlFor={`${id}-details`}
          className="block text-sm font-semibold"
        >
          {copy.details}
        </label>
        <textarea
          id={`${id}-details`}
          name="details"
          required
          minLength={3}
          maxLength={4000}
          rows={5}
          aria-describedby={`${id}-details-hint`}
          className={FOCUS}
          style={FIELD}
        />
        <p id={`${id}-details-hint`} className="text-sm">
          {copy.detailsHint}
        </p>
      </div>

      {problem && (
        <p role="alert" className="text-sm font-semibold">
          {said[problem]}
          {(problem === "failed" || problem === "unsure") && (
            <>
              {" "}
              <a href={`mailto:${PRIVACY_EMAIL}`} className="underline">
                {PRIVACY_EMAIL}
              </a>
            </>
          )}
        </p>
      )}

      <button
        type="submit"
        disabled={!ready || sending}
        className={`min-h-11 rounded px-5 py-2 text-sm font-semibold disabled:opacity-60 ${FOCUS}`}
        style={{ border: `2px solid ${ACCENT}`, color: "inherit" }}
      >
        {sending ? copy.sending : copy.send}
      </button>
    </form>
  );
}

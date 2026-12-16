"use client";

import { useRouter } from "next/navigation";
import { useContext, useRef, useState } from "react";
import { CalendarPlus, Check, MessageCircle, PlaneLanding } from "lucide-react";
import { PaymentAvailability } from "./PaymentAvailability";
import { AppWizard, useFunnelApp, type WizardStep } from "@balizero/core";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";
import { WhatsAppLeadButton } from "@/components/lead/WhatsAppLeadButton";
import type { CaseType, Purpose } from "@/components/garuda/declineEducation";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import {
  SUBMITTED_CHECK_PREFIX,
  formatVoaNationality,
  getVoaNationalityOptions,
  voaCopy,
  type VoaCopyKey,
} from "./voa-copy";
import { useVoaLocale } from "./useVoaLocale";

/**
 * GARUDA VOA — public eligibility wizard (owner decision 5, "Concept A — The
 * Stamp"). Answers become the exact `EligibilityCheckRequest` body defined
 * in `products/garuda-voa/contracts/openapi.yaml` — every field name below
 * matches the frozen contract, nothing renamed on the way to the wire.
 *
 * Constraint 5a ("the public funnel is ENGLISH. All of it.") is still what
 * this surface SERVES: `VOA_LOCALE_RULING` ships as `english-by-default`, so
 * every visitor who does not type `?lang=id` — including one whose site
 * language preference is Bahasa — reads English. The copy moved to
 * `voa-copy.ts` in BOTH languages because the 2026-09-19 mandate's accent (6)
 * asks for EN/ID parity and the two owner statements collide; `voa-locale.ts`
 * holds the collision in one variable and explains the resolution. Nothing on
 * the wire changes with the language: the public API emits reason CODES.
 */

const CASE_TYPES: {
  id: CaseType;
  labelKey: VoaCopyKey;
  hintKey: VoaCopyKey;
}[] = [
  {
    id: "issuance",
    labelKey: "case.issuance.label",
    hintKey: "case.issuance.hint",
  },
  {
    id: "extension",
    labelKey: "case.extension.label",
    hintKey: "case.extension.hint",
  },
];

const PURPOSES: { id: Purpose; labelKey: VoaCopyKey }[] = [
  { id: "tourism", labelKey: "purpose.tourism" },
  { id: "family", labelKey: "purpose.family" },
  { id: "transit", labelKey: "purpose.transit" },
  { id: "business-meeting", labelKey: "purpose.business-meeting" },
];

const PINNED_NATIONALITY_LABEL_KEYS: Partial<Record<string, VoaCopyKey>> = {
  USA: "nationality.USA",
  GBR: "nationality.GBR",
  ITA: "nationality.ITA",
  DEU: "nationality.DEU",
  FRA: "nationality.FRA",
  AUS: "nationality.AUS",
  CAN: "nationality.CAN",
  NLD: "nationality.NLD",
  SGP: "nationality.SGP",
};

const labelStyle: React.CSSProperties = {
  margin: 0,
  fontFamily: "var(--font-serif, Georgia, serif)",
  fontSize: "clamp(1.1rem, 2.6vw, 1.3rem)",
};

/**
 * MEASURED ON PRODUCTION, and the number is why this is `--tx-tertiary` and
 * not the subtle divider token it used to be. The boundary read
 * `--color-border-subtle` at 1.42:1 against the field's own fill, under SC
 * 1.4.11's 3:1 for the boundary of a user-interface component — and the fill
 * itself (`--surface-raised`) is only 1.09:1 against the page ground, so the
 * 1px rule was the ONLY thing making these look like fields at all. It now
 * measures 4.18:1. The same swap, for the same reason, cured the verdict
 * screen's entry field (PR 6912).
 */
const fieldStyle: React.CSSProperties = {
  padding: "0.6rem 0.7rem",
  borderRadius: 4,
  border: "1px solid var(--tx-tertiary)",
  background: "var(--surface-raised)",
  color: "var(--text-primary)",
  fontSize: "1rem",
  fontFamily: "inherit",
  minHeight: 44,
};

export default function VoaEligibilityPage() {
  const router = useRouter();
  const paymentsLive = useContext(PaymentAvailability);
  const locale = useVoaLocale();
  const t = voaCopy(locale);
  const tracker = useFunnelApp("visa_voa");
  const [submitError, setSubmitError] = useState<React.ReactNode>(null);
  const [submitting, setSubmitting] = useState(false);
  // Synchronous twin of `submitting`: a second tap can land before React has
  // re-rendered the disabled button, and every attempt mints its own
  // Idempotency-Key, so a duplicate POST would create a second result row.
  const inFlight = useRef(false);
  const pinnedNationalityLabels = Object.fromEntries(
    Object.entries(PINNED_NATIONALITY_LABEL_KEYS).map(([iso, key]) => [
      iso,
      t(key!),
    ]),
  );
  const nationalityOptions = getVoaNationalityOptions(
    locale,
    pinnedNationalityLabels,
  );

  // A civil date has no offset. Spell out the month so travellers can
  // double-check the browser's local numeric date convention.
  const dateHint = (day?: string) => {
    if (!day) return null;
    const date = new Date(day + "T00:00:00Z");
    if (Number.isNaN(date.getTime())) return null;
    return (
      <time dateTime={day}>
        {date.toLocaleDateString(locale === "en" ? "en-GB" : "id-ID", {
          day: "numeric",
          month: "long",
          year: "numeric",
          timeZone: "UTC",
        })}
      </time>
    );
  };

  const steps: WizardStep[] = [
    {
      id: "case_type",
      title: t("step.case.title"),
      summary: (v) => {
        const picked = CASE_TYPES.find((c) => c.id === v);
        return picked ? t(picked.labelKey) : "?";
      },
      render: ({ value, setValue }) => (
        <div>
          <h2>{t("step.case.question")}</h2>
          <div className="voa-options">
            {CASE_TYPES.map((c) => {
              const Icon = c.id === "issuance" ? PlaneLanding : CalendarPlus;
              return (
                <button
                  key={c.id}
                  type="button"
                  className="voa-choice"
                  aria-pressed={value === c.id}
                  onClick={() => setValue(c.id)}
                >
                  <Icon aria-hidden="true" size={26} strokeWidth={1.6} />
                  <span>
                    <strong>{t(c.labelKey)}</strong>
                    <small>{t(c.hintKey)}</small>
                  </span>
                  <span className="voa-choice-mark" aria-hidden="true">
                    {value === c.id && <Check size={15} strokeWidth={3} />}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      ),
      validate: (v) => (v ? null : t("validate.pickOne")),
    },
    {
      id: "purpose",
      title: t("step.purpose.title"),
      summary: (v) => {
        const picked = PURPOSES.find((p) => p.id === v);
        return picked ? t(picked.labelKey) : "?";
      },
      render: ({ value, setValue }) => (
        <div>
          <h2>{t("step.purpose.question")}</h2>
          <div className="voa-options">
            {PURPOSES.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setValue(p.id)}
                aria-pressed={value === p.id}
                className="voa-choice voa-purpose"
              >
                {t(p.labelKey)}
                <span className="voa-choice-mark" aria-hidden="true">
                  {value === p.id && <Check size={15} strokeWidth={3} />}
                </span>
              </button>
            ))}
          </div>
        </div>
      ),
      validate: (v) => (v ? null : t("validate.pickOne")),
    },
    {
      id: "trip",
      title: t("step.trip.title"),
      summary: (v) => {
        const trip = v as
          { nationality?: string; travellers?: number } | undefined;
        return trip?.nationality
          ? t((trip.travellers ?? 1) === 1 ? "trip.single" : "trip.summary", {
              nationality: formatVoaNationality(
                trip.nationality,
                locale,
                pinnedNationalityLabels[trip.nationality],
              ),
              travellers: trip.travellers ?? 1,
            })
          : "?";
      },
      render: ({ value, setValue }) => {
        const v =
          (value as {
            nationality?: string;
            travellers?: number;
            self_pay?: boolean;
          }) ?? {};
        return (
          <div style={{ display: "grid", gap: "var(--space-4, 1.2rem)" }}>
            <div>
              <p style={labelStyle}>{t("trip.nationality.question")}</p>
              <select
                value={v.nationality ?? ""}
                onChange={(e) =>
                  setValue({ ...v, nationality: e.target.value })
                }
                style={{
                  ...fieldStyle,
                  marginTop: "var(--space-2, 0.5rem)",
                  width: "100%",
                  maxWidth: 320,
                }}
                aria-label={t("trip.nationality.aria")}
              >
                <option value="">{t("trip.nationality.placeholder")}</option>
                {nationalityOptions.map((n) => (
                  <option key={n.iso} value={n.iso}>
                    {n.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <p style={labelStyle}>{t("trip.travellers.question")}</p>
              <input
                type="number"
                min={1}
                inputMode="numeric"
                value={v.travellers ?? 1}
                onChange={(e) =>
                  setValue({
                    ...v,
                    travellers:
                      e.target.value === "" ? "" : Number(e.target.value),
                  })
                }
                style={{
                  ...fieldStyle,
                  marginTop: "var(--space-2, 0.5rem)",
                  width: 100,
                }}
                aria-label={t("trip.travellers.aria")}
              />
            </div>
            <label
              style={{
                display: "flex",
                alignItems: "center",
                gap: "0.5rem",
                fontSize: "1rem",
              }}
            >
              <input
                type="checkbox"
                checked={v.self_pay ?? true}
                onChange={(e) => setValue({ ...v, self_pay: e.target.checked })}
              />
              {t("trip.selfPay")}
            </label>
          </div>
        );
      },
      validate: (v) => {
        const trip = v as
          { nationality?: string; travellers?: number } | undefined;
        if (!trip?.nationality) return t("validate.pickNationality");
        const count = trip.travellers ?? 1;
        return Number.isSafeInteger(count) && count >= 1
          ? null
          : t("validate.travellers");
      },
    },
    {
      id: "dates",
      title: t("step.dates.title"),
      summary: () => t("step.dates.summary"),
      render: ({ value, values: allValues, setValue }) => {
        const activeCaseType = allValues.case_type as CaseType | undefined;
        const v =
          (value as {
            entry_date?: string;
            passport_expiry_date?: string;
            voa_expiry_date?: string;
            extension_already_used?: boolean;
            retention_notice_acknowledged?: boolean;
          }) ?? {};
        return (
          <div style={{ display: "grid", gap: "var(--space-4, 1.2rem)" }}>
            <div>
              <p style={labelStyle}>
                {activeCaseType === "extension"
                  ? t("dates.entryPast")
                  : t("dates.entry.question")}
              </p>
              <input
                type="date"
                value={v.entry_date ?? ""}
                onChange={(e) => setValue({ ...v, entry_date: e.target.value })}
                style={{ ...fieldStyle, marginTop: "var(--space-2, 0.5rem)" }}
                aria-label={t("dates.entry.aria")}
              />
              {dateHint(v.entry_date)}
            </div>
            <div>
              <p style={labelStyle}>{t("dates.passport.question")}</p>
              <input
                type="date"
                value={v.passport_expiry_date ?? ""}
                onChange={(e) =>
                  setValue({ ...v, passport_expiry_date: e.target.value })
                }
                style={{ ...fieldStyle, marginTop: "var(--space-2, 0.5rem)" }}
                aria-label={t("dates.passport.aria")}
              />
              {dateHint(v.passport_expiry_date)}
            </div>
            {activeCaseType === "extension" ? (
              <>
                <div>
                  <p style={labelStyle}>{t("dates.voaExpiry.question")}</p>
                  <input
                    type="date"
                    value={v.voa_expiry_date ?? ""}
                    onChange={(e) =>
                      setValue({ ...v, voa_expiry_date: e.target.value })
                    }
                    style={{
                      ...fieldStyle,
                      marginTop: "var(--space-2, 0.5rem)",
                    }}
                    aria-label={t("dates.voaExpiry.aria")}
                  />
                  {dateHint(v.voa_expiry_date)}
                </div>
                <label
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "0.5rem",
                    fontSize: "1rem",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={v.extension_already_used ?? false}
                    onChange={(e) =>
                      setValue({
                        ...v,
                        extension_already_used: e.target.checked,
                      })
                    }
                  />
                  {t("dates.extensionUsed")}
                </label>
              </>
            ) : null}
            <label
              style={{
                display: "flex",
                alignItems: "flex-start",
                gap: "0.5rem",
                fontSize: "0.92rem",
                color: "var(--color-text-muted)",
              }}
            >
              <input
                type="checkbox"
                checked={v.retention_notice_acknowledged ?? false}
                onChange={(e) =>
                  setValue({
                    ...v,
                    retention_notice_acknowledged: e.target.checked,
                  })
                }
                aria-label={t("dates.retention.aria")}
              />
              {t("dates.retention")}
            </label>
          </div>
        );
      },
      validate: (v, allValues) => {
        const activeCaseType = allValues.case_type as CaseType | undefined;
        const answered = v as
          | {
              entry_date?: string;
              passport_expiry_date?: string;
              voa_expiry_date?: string;
              retention_notice_acknowledged?: boolean;
            }
          | undefined;
        if (!answered?.entry_date || !answered?.passport_expiry_date)
          return t("validate.bothDates");
        if (activeCaseType === "extension" && !answered.voa_expiry_date) {
          return t("validate.voaExpiry");
        }
        if (!answered.retention_notice_acknowledged)
          return t("validate.retention");
        return null;
      },
    },
  ];

  const onComplete = async (values: Record<string, unknown>) => {
    if (inFlight.current) return false;
    inFlight.current = true;
    setSubmitError(null);
    setSubmitting(true);
    const trip =
      (values.trip as {
        nationality?: string;
        travellers?: number;
        self_pay?: boolean;
      }) ?? {};
    const dates =
      (values.dates as {
        entry_date?: string;
        passport_expiry_date?: string;
        voa_expiry_date?: string;
        extension_already_used?: boolean;
        retention_notice_acknowledged?: boolean;
      }) ?? {};
    const requestCaseType = values.case_type as CaseType;

    const body = {
      case_type: requestCaseType,
      nationality: trip.nationality,
      entry_date: dates.entry_date,
      passport_expiry_date: dates.passport_expiry_date,
      purpose: values.purpose as Purpose,
      travellers: trip.travellers ?? 1,
      self_pay: trip.self_pay ?? true,
      // Contract forbids voa_expiry_date/extension_already_used=true on issuance
      // (openapi.yaml EligibilityCheckRequest allOf) — only ever sent for extension.
      ...(requestCaseType === "extension"
        ? {
            voa_expiry_date: dates.voa_expiry_date,
            extension_already_used: dates.extension_already_used ?? false,
          }
        : { extension_already_used: false }),
      retention_notice_acknowledged:
        dates.retention_notice_acknowledged ?? false,
    };

    tracker.formSubmitted(Object.keys(body));
    // Captured OUTSIDE the catch, mirroring visa/match's W0b fix: the
    // failure event must carry the real HTTP status, never a swallowed
    // "network error" default — see funnel-app.ts's Law 2 payload note.
    let status: number | null = null;
    try {
      const res = await fetch("/api/visa/voa/eligibility-checks", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key":
            globalThis.crypto?.randomUUID?.() ??
            `voa-${Date.now()}-${Math.random()}`,
        },
        body: JSON.stringify(body),
      });
      status = res.status;
      if (res.status === 201) {
        const location = res.headers.get("Location");
        const resultId = location?.split("/").pop();
        if (resultId) {
          if (typeof window !== "undefined") {
            try {
              window.sessionStorage.setItem(
                `${SUBMITTED_CHECK_PREFIX}${resultId}`,
                JSON.stringify({
                  case_type: requestCaseType,
                  nationality: trip.nationality ?? "",
                  purpose: values.purpose as Purpose,
                  travellers: trip.travellers ?? 1,
                  self_pay: trip.self_pay ?? true,
                  extension_already_used:
                    requestCaseType === "extension"
                      ? (dates.extension_already_used ?? false)
                      : false,
                }),
              );
            } catch {
              /* ignore sessionStorage quota / privacy errors */
            }
          }
          router.push(`/visa/voa/${resultId}`);
          return;
        }
      }
      throw new Error(`unexpected status ${res.status}`);
    } catch {
      // Only a failure re-arms the button. On success the guard stays armed
      // until navigation unmounts the page: re-arming while `router.push` is
      // still resolving would re-open the very window this guard closes. A
      // retry keeps minting a fresh Idempotency-Key — a replayed key does not
      // re-issue the session cookie and would 404 the result page.
      inFlight.current = false;
      setSubmitting(false);
      tracker.formSubmitFailed("/api/visa/voa/eligibility-checks", status);
      setSubmitError(
        <>
          {t("error.eligibility.lead")}
          <a
            href={buildWhatsAppLink("visa", t("hero.wa.message"))}
            target="_blank"
            rel="noopener noreferrer"
            style={{ color: "var(--tx-pure)", textDecoration: "underline" }}
          >
            {t("error.eligibility.link")}
          </a>
          .
        </>,
      );
      return false;
    }
  };

  return (
    <>
      {/*
       * The funnel KNOWS its content language, so it takes ownership of
       * `<html lang>` through the site's own protocol (i18n/content-locale.ts:
       * a page that knows wins, the provider yields) instead of inventing a
       * second writer for the same attribute. A screen reader announcing
       * Indonesian copy with an English voice is a WCAG 3.1.1/3.1.2 failure,
       * and under the ruling in force this simply re-states `en`.
       */}
      <ContentLangSync locale={locale} />
      <main className="voa-journey" data-funnel="visa">
        <header className="voa-arrival">
          <div className="voa-intro">
            <h1>{t("frame.title")}</h1>
            <p>{t("frame.subtitle")}</p>
          </div>
        </header>
        <div className="voa-desk">
          <div className="voa-hero-wa">
            <p className="voa-hero-wa__line">{t("hero.wa.line")}</p>
            <WhatsAppLeadButton
              source="garuda_voa"
              className="voa-hero-wa__cta"
              fallbackHref={buildWhatsAppLink("visa", t("hero.wa.message"))}
              whatsappContext={[
                {
                  label: t("lead.context.pageLabel"),
                  value: t("lead.context.pageValue"),
                },
              ]}
              context={{ surface: "voa_hero" }}
            >
              <MessageCircle size={17} aria-hidden="true" />
              {t("hero.wa.cta")}
            </WhatsAppLeadButton>
          </div>
          <div className="voa-questions">
            <AppWizard
              steps={steps}
              labels={{
                stepOf: (current, total) =>
                  t("wizard.stepOf", { current, total }),
                back: t("wizard.back"),
                next: t("wizard.next"),
                finish: t("wizard.finish"),
              }}
              persistKey="bz.garuda_voa.wizard"
              onStepChange={(step, total) =>
                tracker.wizardStep(step + 1, total)
              }
              onAbandon={(step) => tracker.wizardAbandoned(step)}
              onComplete={onComplete}
              pending={submitting}
            />
            {submitting ? (
              <p style={{ color: "var(--color-text-muted)" }} role="status">
                {t("status.checking")}
              </p>
            ) : null}
            {submitError ? (
              <p
                role="alert"
                style={{
                  color: "var(--tx-pure)",
                  margin: 0,
                  borderLeft: "3px solid var(--bz-border)",
                  paddingLeft: "0.75rem",
                }}
              >
                {submitError}
              </p>
            ) : null}
          </div>
          <p className="voa-payment-note">
            {paymentsLive ? t("payment.online") : t("payment.assisted")}
          </p>
        </div>
      </main>
    </>
  );
}

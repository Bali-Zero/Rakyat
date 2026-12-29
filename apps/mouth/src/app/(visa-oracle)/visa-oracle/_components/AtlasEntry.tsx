"use client";

import { useId, useState, type ReactNode } from "react";
import type { Language } from "../_lib/flow";
import { translate, type I18nKey } from "../_lib/i18n";
import { planDays, suggestPlan, type PlanHint } from "../_lib/plan-hint";
import { QUESTIONS } from "../_lib/tree";
import styles from "./AtlasEntry.module.css";

type Location = "yes" | "no" | "unsure";
export function AtlasEntry({
  language,
  start,
  children,
}: {
  language: Language;
  start: (location: Location | undefined, hint: PlanHint) => void;
  children: ReactNode;
}) {
  const id = language === "id";
  const t = (key: I18nKey) => translate(language, key);
  const name = useId();
  const [chosen, setChosen] = useState<Location>();
  const [plan, setPlan] = useState<PlanHint>({});
  const [typed, setTyped] = useState(false);
  const suggested = chosen === undefined && !!plan.location;
  const selected = chosen ?? plan.location;
  const options = [
    ...QUESTIONS.in_indonesia.options,
    { key: "unsure", labelI18nKey: "notsure.trigger" },
  ];
  const summary = [
    plan.category && t(`q.category.opt.${plan.category}`),
    plan.days && planDays(plan.days, language),
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className={styles.landing}>
      <div className={styles.intro}>
        <h1 className="oracle-headline" tabIndex={-1}>
          Visa <em>Oracle</em>
        </h1>
        <h2>{t("framing.title")}</h2>
        <p>{t("framing.body")}</p>
      </div>
      <div className={styles.card}>
        <fieldset>
          <legend>{t("q.in_indonesia")}</legend>
          <p>{t("why.in_indonesia")}</p>
          {options.map((o) => (
            <label key={o.key} className={styles.choice}>
              <input
                type="radio"
                name={name}
                checked={selected === o.key}
                onClick={() => {
                  // A click on a preselected radio does not fire change.
                  if (suggested && selected === o.key) setChosen(selected);
                }}
                onChange={() => setChosen(o.key as Location)}
              />
              {t(o.labelI18nKey as I18nKey)}
            </label>
          ))}
        </fieldset>
        <details className={styles.plan}>
          <summary>
            {id ? "Jelaskan rencana Anda" : "Describe your plans"}
          </summary>
          <label>
            {id
              ? "Opsional. Jangan sertakan data pribadi."
              : "Optional. Leave out personal details."}
            <input
              type="text"
              autoComplete="off"
              spellCheck={false}
              autoCorrect="off"
              maxLength={140}
              className="ph-no-capture"
              data-sentry-block=""
              data-hj-suppress=""
              placeholder={
                id
                  ? "Saya di luar Indonesia, liburan 21 hari"
                  : "I'm outside Indonesia, a 21-day holiday"
              }
              onChange={(event) => {
                const value = event.currentTarget.value;
                setPlan(suggestPlan(value));
                setTyped(!!value.trim());
              }}
            />
          </label>
        </details>
        <div role="status" className={styles.hint}>
          {suggested && (
            <p>
              {id
                ? "Jawaban yang disarankan. Periksa pilihan lokasi di atas."
                : "Suggested answer. Check your location above."}
            </p>
          )}
          {summary && (
            <p>
              {id ? "Periksa saat ditanya nanti. " : "Check when asked. "}
              <strong>{summary}</strong>
            </p>
          )}
          {plan.tax && (
            <p>
              <a href="/services/tax">
                {id ? "Lihat layanan pajak" : "Explore tax services"}
              </a>
            </p>
          )}
          {typed && !summary && !plan.location && !plan.tax && (
            <p>
              {id
                ? "Kami belum yakin. Lanjutkan dengan pertanyaan terpandu."
                : "We couldn’t tell. Continue with the guided questions."}
            </p>
          )}
        </div>
        <button
          type="button"
          className={styles.start}
          onClick={() => start(selected, plan)}
        >
          {suggested
            ? id
              ? "Konfirmasi dan mulai"
              : "Confirm and start"
            : t("framing.cta")}{" "}
          <span aria-hidden="true">→</span>
        </button>
        {children}
      </div>
    </div>
  );
}

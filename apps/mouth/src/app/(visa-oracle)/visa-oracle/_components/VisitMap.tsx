import { useId } from "react";
import { PencilLine } from "lucide-react";
import { candidateDisplayName } from "./OutcomeSheet";
import { formatFactDisplay } from "./ConfirmationCard";
import type { Language } from "../_lib/flow";
import type { OutcomeViewModel } from "../_lib/outcome-view-model";
import type { OracleFacts } from "../_lib/tree";
import {
  compareVisits,
  c1References,
  verifiedVisit,
  singleVisit,
  visitHeadline,
  visitTotal,
  visitRecordDay,
} from "../_lib/visit-diff";
import { isCurrentAssessment } from "../_lib/evaluation-expiry";
import { stayCopy } from "../_lib/stay-details";
import { trustedPrimarySourceUrl } from "../_lib/trusted-source-url";
import { translate } from "../_lib/i18n";
import styles from "./VisitMap.module.css";

type Visit = { outcome: OutcomeViewModel; facts: OracleFacts };
type Props = Visit & {
  language: Language;
  edit: (id: string) => void;
  now: number;
  previous?: Visit;
  packChanged?: boolean;
};

// A denial has no itinerary, but it can carry a pack-change notice.
// Only use a bounded public assessment on either side of that notice.
function live(out: OutcomeViewModel, now: number) {
  if (out.provenance !== "ENGINE") return false;
  if (out.state === "SUPPORTED_CANDIDATES")
    return isCurrentAssessment(out, now);
  if (out.state !== "NO_SUPPORTED_PATH") return false;
  const a = out.assessment;
  return (
    !!a?.ruleset &&
    Number.isFinite(a.displayUntilMs) &&
    Date.parse(a.evaluatedAtIso) <= now + 60_000 &&
    now < (a.displayUntilMs ?? 0)
  );
}

export function VisitMap({
  outcome,
  facts,
  language,
  edit,
  previous,
  packChanged = false,
  now,
}: Props) {
  const tableId = useId();
  const days = Number(facts.stay_days);
  const t = (en: string, id: string) => (language === "id" ? id : en);
  const packNotice = t(
    "The two checks used different rule packs. Review the latest result.",
    "Kedua pemeriksaan menggunakan paket aturan yang berbeda. Tinjau hasil terbaru.",
  );
  if (!live(outcome, now)) return null;
  const previousLive = !previous || live(previous.outcome, now);
  const updated = previousLive && packChanged;
  if (!verifiedVisit(outcome) || !singleVisit(facts))
    return updated ? <p role="status">{packNotice}</p> : null;
  const unit = (value: number) => t(value === 1 ? "day" : "days", "hari");
  const limit = Math.max(
    days,
    ...outcome.candidates.map((c) => c.initialStay!.days),
  );
  const candidate = updated
    ? "rules"
    : previousLive &&
      previous &&
      compareVisits(
        previous.outcome,
        outcome,
        previous.facts,
        facts,
        language,
        now,
      );
  const changes = candidate === "expired" ? undefined : candidate;
  const sources = outcome.sources.filter(
    (s) =>
      s.primary &&
      s.freshness === "CURRENT" &&
      trustedPrimarySourceUrl(s.url) &&
      outcome.candidates.some((c) =>
        c.decisionReasons.some((r) => r.sourceIds.includes(s.id)),
      ),
  );
  const rules = c1References(outcome, days, language);
  const needsExtension = outcome.candidates.some(
    (c) => c.initialStay?.coverage === "extension",
  );
  const title = t("Your visit", "Kunjungan Anda");
  const showFacts = ["category", "entry_pattern"].filter(
    (k) => facts[k] && facts[k] !== "unsure",
  );
  return (
    <section aria-label={title} className={styles.card}>
      <div className={styles.actions}>
        <strong>{title}</strong>
        <button type="button" onClick={() => edit("stay_days")}>
          <PencilLine aria-hidden="true" size={16} />
          {t("Edit stay", "Ubah durasi")}
        </button>
      </div>
      {Array.isArray(changes) && changes.length > 0 && previous ? (
        <table className={styles.changes}>
          <caption>{t("What changed", "Yang berubah")}</caption>
          <thead>
            <tr>
              <th id={tableId + "-before"} scope="col">
                {t("Before", "Sebelum")}{" "}
                <b>
                  {previous.facts.stay_days}{" "}
                  {unit(Number(previous.facts.stay_days))}
                </b>
              </th>
              <th id={tableId + "-now"} scope="col">
                {t("Now", "Sekarang")}{" "}
                <b>
                  {days} {unit(days)}
                </b>
              </th>
            </tr>
          </thead>
          {changes.map((r, i) => (
            <tbody key={r.label}>
              <tr>
                <th id={tableId + "-" + i} colSpan={2} scope="rowgroup">
                  {r.label}
                </th>
              </tr>
              <tr>
                <td headers={tableId + "-" + i + " " + tableId + "-before"}>
                  {r.before}
                </td>
                <td headers={tableId + "-" + i + " " + tableId + "-now"}>
                  {r.after}
                </td>
              </tr>
            </tbody>
          ))}
        </table>
      ) : (
        <>
          <h2 className={styles.legend}>
            <i aria-hidden="true" />
            {days} {unit(days)}
          </h2>
          {!changes && (
            <p className={styles.lead}>
              {visitHeadline(outcome.candidates[0], language, days)}
            </p>
          )}
          {changes && (
            <p role="status">
              {typeof changes === "string"
                ? {
                    rules: packNotice,
                    facts: t(
                      "Other answers changed too. This is a new assessment.",
                      "Jawaban lain juga berubah. Ini penilaian baru.",
                    ),
                    unavailable: t(
                      "The results cannot be compared.",
                      "Hasil tidak dapat dibandingkan.",
                    ),
                  }[changes]
                : needsExtension
                  ? t(
                      "The listed options, initial stay limits, documents and available totals are unchanged. Check how many extensions you need.",
                      "Opsi, batas awal masa tinggal, dokumen, dan total yang tersedia tetap sama. Periksa jumlah perpanjangan yang diperlukan.",
                    )
                  : t(
                      "No change to the listed options, stay conditions, documents or available totals.",
                      "Opsi, ketentuan tinggal, dokumen, dan total yang tersedia tetap sama.",
                    )}
            </p>
          )}
        </>
      )}
      {Array.isArray(changes) && changes.length > 0 && (
        <p className={styles.legend}>
          <i aria-hidden="true" />
          {t("Your stay", "Durasi Anda")} · {days} {unit(days)}
        </p>
      )}
      <ul>
        {outcome.candidates.map((c) => {
          const period = c.initialStay!;
          const copy = stayCopy(language, period)!;
          return (
            <li key={c.id}>
              <b>{c.code}</b>
              <div>
                <strong>
                  {t("Option", "Opsi")} {c.rank} ·{" "}
                  {candidateDisplayName(c.code, c.name[language])}
                </strong>
                <span className={styles.price}>
                  {t("Full stay", "Seluruh masa tinggal")} ·{" "}
                  {visitTotal(c, language)}
                </span>
                <span>{copy.initial}</span>
                {copy.condition && <span> {copy.condition}</span>}
              </div>
              <span className={styles.rail} aria-hidden="true">
                <span style={{ width: (100 * period.days) / limit + "%" }} />
                <i style={{ left: (100 * days) / limit + "%" }} />
              </span>
            </li>
          );
        })}
      </ul>
      <div className={styles.actions}>
        {showFacts.map((k) => (
          <button
            type="button"
            key={k}
            onClick={() => edit(k)}
            aria-label={
              formatFactDisplay(language, k, facts[k]) +
              " · " +
              t("Edit", "Ubah")
            }
          >
            <PencilLine aria-hidden="true" size={15} />
            {formatFactDisplay(language, k, facts[k])}
          </button>
        ))}
      </div>
      {sources.length > 0 && (
        <details>
          <summary>
            {t("Sources", "Sumber")} ({sources.length + rules.length})
          </summary>
          {sources.map((s) => (
            <p key={s.id}>
              <b>
                {outcome.candidates
                  .filter((c) =>
                    c.decisionReasons.some((r) => r.sourceIds.includes(s.id)),
                  )
                  .map((c) => c.code)
                  .join(" · ")}
              </b>{" "}
              <a href={s.url} target="_blank" rel="noopener noreferrer">
                {s.title}
              </a>
              <br />
              {translate(language, "outcome.source_dates", {
                effective: visitRecordDay(s.effectiveAtIso) ?? "—",
                observed: visitRecordDay(s.observedAtIso) ?? "—",
              })}
            </p>
          ))}
          {rules.map((r) => (
            <p key={r.url}>
              <b>{t("C1 extension rules", "Aturan perpanjangan C1")}</b>{" "}
              <a href={r.url} target="_blank" rel="noopener noreferrer">
                {r.title}
              </a>
              <br />
              {r.detail}
            </p>
          ))}
        </details>
      )}
    </section>
  );
}

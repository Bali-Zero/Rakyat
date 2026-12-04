import { ExternalLink } from "lucide-react";
import type { Language } from "../_lib/flow";
import { translate, type I18nKey } from "../_lib/i18n";
import type { OracleFacts } from "../_lib/tree";

const national = {
  label: "social.source.national",
  url: "https://www.imigrasi.go.id/wna/daftar-visa-indonesia/C6",
} as const;
const decree = {
  label: "social.source.decree",
  url: "https://kemenimipas.go.id/attachments/2025/peraturan/20250813_09_Kepmen_No_M.IP-08.GR.01.01_Th_2025_Tentang_Klasifikasi_Visa.pdf#page=14",
} as const;
const volunteer = {
  label: "social.source.programme",
  url: "https://jakartapusat.imigrasi.go.id/layanan/warga-negara-asing-wna/visa-republik-indonesia/c6b-visa-program-sukarelawan",
} as const;

interface SocialCheck {
  heading: I18nKey;
  details: I18nKey[];
  sources: readonly { label: I18nKey; url: string }[];
}

export function socialActivityCheck(facts: OracleFacts): SocialCheck | null {
  if (facts.category !== "other" || facts.other_purpose !== "volunteer")
    return null;
  if (facts.other_paid_activity !== "no") {
    const source =
      facts.other_paid_activity === "yes"
        ? facts.social_payment_source
        : "unknown";
    const explanation =
      source === "indonesia"
        ? "social.review.local"
        : source === "overseas"
          ? "social.review.overseas"
          : "social.review.unknown_pay";
    return {
      heading: "social.review.pay",
      details: [explanation],
      sources: [national],
    };
  }
  if (
    facts.social_activity !== "aid" &&
    facts.social_activity !== "programme"
  ) {
    return {
      heading: "social.review.unclear",
      details: ["social.review.unclear_detail"],
      sources: [],
    };
  }
  const organised = facts.social_activity === "programme";
  return {
    heading: organised ? "social.review.programme" : "social.review.aid",
    details: [
      organised ? "social.review.programme_detail" : "social.review.aid_detail",
      facts.social_filing_sponsor === "yes"
        ? "social.review.sponsor_yes"
        : "social.review.sponsor_needed",
      facts.social_activity_letter === "yes"
        ? "social.review.letter_yes"
        : "social.review.letter_needed",
      "social.review.limits",
    ],
    sources: organised ? [national, decree, volunteer] : [national, decree],
  };
}

export function SocialActivityReview({
  language,
  check,
}: {
  language: Language;
  check: SocialCheck;
}) {
  return (
    <section aria-labelledby="social-review-heading">
      <h2 id="social-review-heading" className="oracle-outcome__section-title">
        {translate(language, check.heading)}
      </h2>
      <p>{translate(language, check.details[0])}</p>
      {check.details.length > 1 && (
        <ul className="oracle-action-list">
          {check.details.slice(1).map((key) => (
            <li key={key}>{translate(language, key)}</li>
          ))}
        </ul>
      )}
      {check.sources.length > 0 && (
        <ul className="oracle-source-list">
          {check.sources.map((source) => (
            <li key={source.url}>
              <a href={source.url} target="_blank" rel="noopener noreferrer">
                {translate(language, source.label)}{" "}
                <ExternalLink aria-hidden="true" size={14} />
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

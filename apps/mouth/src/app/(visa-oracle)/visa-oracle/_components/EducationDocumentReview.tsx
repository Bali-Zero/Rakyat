"use client";

import { useEffect, useRef } from "react";
import { ExternalLink } from "lucide-react";
import type { Language } from "../_lib/flow";
import { translate } from "../_lib/i18n";
import type { OutcomeViewModel } from "../_lib/outcome-view-model";
import type { OracleFacts } from "../_lib/tree";

const classification =
  "https://kemenimipas.go.id/attachments/2025/peraturan/20250813_09_Kepmen_No_M.IP-08.GR.01.01_Th_2025_Tentang_Klasifikasi_Visa.pdf";

const programmes = [
  {
    question: "study_kek_campus",
    title: "education.e30e.title",
    clarification: "education.e30e.unknown",
    documents: "education.e30e.documents",
    decree: classification + "#page=59",
    rule: "https://www.peraturan.go.id/files/bn959-2021.pdf#page=15",
    ruleTitle: "education.kek_rule",
  },
  {
    question: "study_formal_exchange",
    title: "education.e30f.title",
    clarification: "education.e30f.unknown",
    documents: "education.e30f.documents",
    decree: classification + "#page=60",
    rule: "https://www.peraturan.go.id/files/permenkumham-no-22-tahun-2023.pdf#page=29",
    ruleTitle: "education.study_rule",
  },
] as const;

// State, reasons, assessment reference and notices still belong to the engine.
// An ordinary school/university candidate cannot price a specialised programme.
export function getStudyPresentation(
  outcome: OutcomeViewModel,
  facts: OracleFacts,
) {
  const items = programmes
    .filter(
      ({ question }) =>
        facts.category === "study" &&
        ["yes", "unknown"].includes(facts[question]),
    )
    .map((item) => ({
      ...item,
      needsClarification: facts[item.question] === "unknown",
    }));
  const candidates = items.length
    ? outcome.candidates.filter(
        ({ code }) => !["E30", "E30A", "E30B"].includes(code),
      )
    : outcome.candidates;
  const primary =
    outcome.state === "SUPPORTED_CANDIDATES" &&
    items.length > 0 &&
    candidates.length === 0;
  return { items, candidates, primary };
}

export function EducationDocumentReview({
  language,
  presentation: { items, primary },
}: {
  language: Language;
  presentation: ReturnType<typeof getStudyPresentation>;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (primary) heading.current?.focus();
  }, [primary]);
  if (!items.length) return null;
  const Heading = primary ? "h1" : "h2";
  return (
    <section aria-labelledby="education-review-heading">
      <Heading
        ref={heading}
        tabIndex={primary ? -1 : undefined}
        id="education-review-heading"
        className={
          primary ? "oracle-headline" : "oracle-outcome__section-title"
        }
      >
        {translate(language, "education.review")}
      </Heading>
      <p>{translate(language, "education.intro")}</p>
      {items.map((item) => (
        <section
          key={item.question}
          aria-label={translate(language, item.title)}
          style={{ marginTop: "var(--space-6)" }}
        >
          <h3 className="oracle-outcome__section-title">
            {translate(language, item.title)}
          </h3>
          {item.needsClarification && (
            <p>{translate(language, item.clarification)}</p>
          )}
          <p>{translate(language, item.documents)}</p>
          <ul className="oracle-source-list">
            <li>
              <a href={item.decree} target="_blank" rel="noopener noreferrer">
                {translate(language, "education.classification")}
                <ExternalLink aria-hidden="true" size={14} />
              </a>
            </li>
            <li>
              <a href={item.rule} target="_blank" rel="noopener noreferrer">
                {translate(language, item.ruleTitle)}
                <ExternalLink aria-hidden="true" size={14} />
              </a>
            </li>
          </ul>
        </section>
      ))}
    </section>
  );
}

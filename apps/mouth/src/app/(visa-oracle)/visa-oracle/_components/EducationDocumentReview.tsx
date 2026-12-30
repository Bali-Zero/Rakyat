"use client";

import { useEffect, useRef } from "react";
import { ExternalLink } from "lucide-react";
import type { Language } from "../_lib/flow";
import { translate } from "../_lib/i18n";
import { getStudyPresentation } from "../_lib/study-presentation";

export { getStudyPresentation };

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

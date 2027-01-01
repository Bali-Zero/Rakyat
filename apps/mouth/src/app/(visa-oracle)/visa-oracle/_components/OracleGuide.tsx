import { Fragment, type Ref, useEffect } from "react";
import type { Language } from "../_lib/flow";
import { GUIDE } from "../_lib/guide";
import { oracleInternalHref } from "../_lib/oracle-locale";

export function OracleGuide({
  language,
  taxLinkRef,
}: {
  language: Language;
  taxLinkRef?: Ref<HTMLAnchorElement>;
}) {
  const copy = GUIDE[language];
  // The visit toggle uses history.replaceState to keep the interview in
  // memory. Next does not request new server metadata on that transition.
  useEffect(() => {
    document.title = copy.title;
    const set = (selector: string, value: string) => {
      document.querySelectorAll<HTMLMetaElement>(selector).forEach((tag) => {
        tag.content = value;
      });
    };
    set(
      'meta[name="description"],meta[property="og:description"],meta[name="twitter:description"]',
      copy.description,
    );
    set('meta[property="og:title"],meta[name="twitter:title"]', copy.title);
    set('meta[property="og:locale"]', copy.locale);
    set(
      'meta[property="og:locale:alternate"]',
      language === "id" ? "en_US" : "id_ID",
    );
  }, [copy, language]);

  const other = language === "id" ? "en" : "id";
  return (
    <section
      className="oracle-guide"
      lang={language}
      aria-labelledby="visa-oracle-guide-heading"
    >
      <h2 id="visa-oracle-guide-heading">{copy.heading}</h2>
      <noscript>
        <p>
          {copy.noScript}{" "}
          <a lang={other} href={oracleInternalHref("/visa-oracle", other)}>
            {other === "id" ? "Bahasa Indonesia" : "English"}
          </a>
        </p>
      </noscript>
      <p>{copy.prepare}</p>
      <p>{copy.limits}</p>
      <h3>{copy.faq}</h3>
      <dl>
        {copy.questions.map(([question, answer]) => (
          <Fragment key={question}>
            <dt>{question}</dt>
            <dd>{answer}</dd>
          </Fragment>
        ))}
        <dt>{copy.tax}</dt>
        <dd>
          {copy.referral}{" "}
          {/* Use document navigation. Restoring a cached router segment can
              revive the language from before the visit toggle. */}
          <a ref={taxLinkRef} href="/services/tax">
            {copy.link}
          </a>
        </dd>
      </dl>
    </section>
  );
}
